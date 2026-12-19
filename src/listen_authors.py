"""Telegram ``/yazar`` komutlarını sürekli dinleyen arka plan süreci (`src/listen_authors.py`).

Long polling (``getUpdates`` timeout=50) ile Telegram'ı okur; ``/yardim``, ``/kuyruk``,
``/durum`` ve ``/yazar`` yanıtlarını anında gönderir; kuyrukta ``pending`` varsa
``run_authors`` fonksiyonlarını ``author_run.lock`` altında çalıştırır.

Tek okuyucu kuralı: Telegram aynı bot için eşzamanlı iki ``getUpdates`` isteğine 409
Conflict döner. Bu yüzden:
  - Tek örnek: ``state/listener.pid`` dosyasındaki PID yaşıyorsa yeni örnek 0 ile çıkar.
  - ``run_authors.py`` varsayılan çalıştırmada Telegram'ı okumaz (bkz. ``--poll-once``).

Hata toleransı: boş/başarısız yanıtta üstel bekleme (2, 4, 8 ... en çok 60 sn); 409'da
30 sn; beklenmeyen hatada logla + 10 sn; agy kotasında kullanıcıya bir kez bildir ve
30 dk boyunca yeni deneme yapma.

Log: ``logs/listener_YYYY-MM-DD.log`` (UTF-8, satır başında zaman damgası). Token asla
loglanmaz.

CLI:
  --once   Tek bir döngü turu (timeout=0) yapıp çıkar (test/hata ayıklama).
"""

from __future__ import annotations

import os

# Zamanlanmis gorev dogrudan pythonw.exe calistirdigi icin ortam degiskeni oradan gelmez.
os.environ.setdefault("PYTHONUTF8", "1")

import argparse
import atexit
import datetime as dt
import sys
import time
from pathlib import Path


def _configure_stdio() -> None:
    """stdout/stderr varsa UTF-8'e cevirir; pythonw'da akislar None olabilir."""
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:  # noqa: BLE001
                pass


def _lower_priority() -> None:
    """Windows'ta surec onceligini BelowNormal (0x4000) yapar; hata olursa yok sayilir."""
    if os.name != "nt":
        return
    try:
        import ctypes
        from ctypes import wintypes

        below_normal_priority_class = 0x4000
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.SetPriorityClass.restype = wintypes.BOOL
        kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), below_normal_priority_class)
    except Exception:  # noqa: BLE001
        pass


_configure_stdio()

ROOT_DIR = Path(__file__).resolve().parent.parent

# Doğrudan `python src/listen_authors.py` çağrılarını destekle
if __package__ is None or __package__ == "":
    sys.path.insert(0, str(ROOT_DIR))

POLL_TIMEOUT_SECONDS = 50
CONFLICT_SLEEP_SECONDS = 30
ERROR_SLEEP_SECONDS = 10
NO_CREDS_SLEEP_SECONDS = 60
QUOTA_COOLDOWN_SECONDS = 30 * 60
MAX_BACKOFF_SECONDS = 60


def next_backoff(current: int) -> int:
    """Üstel geri çekilme: 0→2, 2→4, 4→8 ... en çok 60 sn döndürür (saf fonksiyon)."""
    try:
        value = int(current)
    except (TypeError, ValueError):
        value = 0
    if value < 2:
        return 2
    return min(value * 2, MAX_BACKOFF_SECONDS)


# --------------------------------------------------------------------------- tek örnek (PID dosyası)


def _pid_path() -> Path:
    from src.utils import STATE_DIR

    return STATE_DIR / "listener.pid"


def _pid_alive(pid: int) -> bool:
    """PID hâlâ çalışıyor mu? Windows'ta OpenProcess + GetExitCodeProcess == STILL_ACTIVE(259)."""
    if not isinstance(pid, int) or pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        process_query_limited_information = 0x1000
        still_active = 259
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel32.GetExitCodeProcess.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        handle = kernel32.OpenProcess(process_query_limited_information, False, int(pid))
        if not handle:
            return False
        try:
            exit_code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return False
            return int(exit_code.value) == still_active
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _read_pid(path: Path) -> int:
    try:
        return int(path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return 0


def claim_pid_file() -> bool:
    """Tek örnek kilidi: yaşayan PID varsa ``False``; değilse kendi PID'ini yazıp ``True`` döner."""
    path = _pid_path()
    existing = _read_pid(path)
    if existing and _pid_alive(existing):
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(os.getpid()), encoding="utf-8")
    return True


def release_pid_file() -> None:
    """PID dosyası hâlâ bu sürece aitse siler (başka örneğin dosyasını silmez)."""
    path = _pid_path()
    try:
        if _read_pid(path) == os.getpid():
            path.unlink()
    except OSError:
        pass


# --------------------------------------------------------------------------- log


class ListenerLog:
    """UTF-8 günlük dosyası ``logs/listener_YYYY-MM-DD.log``; gün değişince yeni dosya açar."""

    def __init__(self, logs_dir: Path | None = None):
        self._logs_dir = logs_dir

    def _dir(self) -> Path:
        if self._logs_dir is not None:
            return Path(self._logs_dir)
        from src.utils import LOGS_DIR

        return Path(LOGS_DIR)

    def log(self, message: str) -> None:
        now = dt.datetime.now()
        line = f"[{now.strftime('%Y-%m-%d %H:%M:%S')}] {message}"
        try:
            if sys.stdout is not None:
                print(line)
        except Exception:  # pythonw'da stdout olmayabilir  # noqa: BLE001
            pass
        try:
            path = self._dir() / f"listener_{dt.date.today().isoformat()}.log"
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8", newline="\n") as fh:
                fh.write(line + "\n")
        except OSError:
            pass


def _redact(text: str, token: str) -> str:
    """Log metninden bot token'ını temizler."""
    if token:
        return text.replace(token, "***")
    return text


# --------------------------------------------------------------------------- dinleyici


class AuthorListener:
    """Long polling döngüsü. Tek tur mantığı ``tick`` içinde, döngü ``run`` içinde."""

    def __init__(self, log: ListenerLog | None = None):
        self.log = log or ListenerLog()
        self.held_cmds: list[dict] = []
        self.backoff = 0
        self.quota_until = 0.0
        self.started_at = dt.datetime.now()

    # --- kuyruk tarafı -----------------------------------------------------

    def _drain_queue(self, token: str, chat_id: str) -> bool:
        """Kilit alınabiliyorsa komutları yanıtlar ve pending öğeleri işler.

        Dönüş: bu turda bir işlem yapıldı mı.
        """
        from src import run_authors
        from src.publishers import send_telegram_alert, sync_rclone
        from src.telegram_inbox import QUEUE_PATH, load_queue, pending_items
        from src.utils import STATE_DIR, load_global_config

        if not (self.held_cmds or pending_items(load_queue(QUEUE_PATH))):
            return False

        lock = run_authors._lock_path(STATE_DIR)
        if not run_authors._acquire_lock(lock):
            self.log.log("[LOCK] Başka bir yazar çalıştırması sürüyor; kuyruk bu turda atlandı.")
            return False

        did_work = False
        try:
            queue = load_queue(QUEUE_PATH)

            if self.held_cmds:
                if token and chat_id:
                    queue = run_authors.handle_commands(self.held_cmds, queue, QUEUE_PATH, token, chat_id)
                    self.held_cmds = []
                    did_work = True
                else:
                    self.log.log("[BİLGİ] Telegram kimliği yok; bekleyen komutlar ertelendi.")

            if pending_items(queue):
                if time.time() < self.quota_until:
                    self.log.log("[BİLGİ] Agy kotası bekleme süresi sürüyor; pending istekler bekletiliyor.")
                else:
                    quota_hit = {"value": False}

                    def notify(text: str) -> None:
                        self.log.log(_redact(text, token))
                        if text == run_authors.QUOTA_NOTIFY_MESSAGE:
                            quota_hit["value"] = True
                        try:
                            send_telegram_alert(text)
                        except Exception as exc:  # noqa: BLE001
                            self.log.log(f"[WARN] Telegram bildirimi gönderilemedi: {type(exc).__name__}")

                    queue, done_any = run_authors.process_pending(queue, QUEUE_PATH, False, notify)
                    did_work = True
                    if quota_hit["value"]:
                        self.quota_until = time.time() + QUOTA_COOLDOWN_SECONDS
                        self.log.log("[BİLGİ] Agy kotası doldu; 30 dk boyunca yeni deneme yapılmayacak.")
                    if done_any:
                        try:
                            sync_rclone(load_global_config())
                        except Exception as exc:  # noqa: BLE001
                            self.log.log(f"[WARN] rclone senkronizasyonu başarısız: {type(exc).__name__}")
        finally:
            run_authors._release_lock(lock)
        return did_work

    # --- tek tur -----------------------------------------------------------

    def tick(self, timeout: int) -> str:
        """Bir polling turu yapar. Dönen sonuç: ok / empty / conflict / no_creds."""
        from src.publishers import _load_telegram_creds
        from src.telegram_inbox import OFFSET_PATH, TelegramConflictError, fetch_commands

        try:
            token, chat_id = _load_telegram_creds()
        except Exception as exc:  # noqa: BLE001
            self.log.log(f"[HATA] Telegram kimliği okunamadı: {type(exc).__name__}")
            token, chat_id = "", ""

        if not token or not chat_id:
            self.log.log("[BİLGİ] `.env` içinde Telegram kimliği yok; dinleme atlandı, kuyruk işleniyor.")
            try:
                self._drain_queue("", "")
            except Exception as exc:  # noqa: BLE001
                self.log.log(f"[HATA] Kuyruk işlenirken hata: {type(exc).__name__}")
            return "no_creds"

        started = time.monotonic()
        try:
            cmds = fetch_commands(token, chat_id, OFFSET_PATH, timeout=timeout)
        except TelegramConflictError:
            self.log.log(
                "[UYARI] Telegram 409 Conflict: aynı bot için başka bir okuyucu var; 30 sn beklenecek."
            )
            return "conflict"
        elapsed = time.monotonic() - started

        if cmds:
            self.held_cmds.extend(cmds)
            self.log.log(f"[BİLGİ] {len(cmds)} komut alındı.")

        try:
            self._drain_queue(token, chat_id)
        except Exception as exc:  # noqa: BLE001
            self.log.log(
                f"[HATA] Kuyruk işlenirken beklenmeyen hata: {type(exc).__name__}: "
                f"{_redact(str(exc), token)}"
            )
            return "empty"

        if cmds:
            return "ok"
        # Long polling başarılı olduysa istek timeout kadar beklerdi; hızlı boş dönüş ağ/HTTP hatasıdır.
        if timeout > 0 and elapsed >= timeout * 0.8:
            return "ok"
        return "empty"

    # --- döngü -------------------------------------------------------------

    def run(self, once: bool = False) -> int:
        try:
            if once:
                self.log.log(f"Dinleyici tek tur çalışıyor (--once, PID={os.getpid()}).")
                outcome = self.tick(0)
                self.log.log(f"Tek tur bitti: {outcome}")
                return 0

            self.log.log(f"Dinleyici başladı (PID={os.getpid()}, timeout={POLL_TIMEOUT_SECONDS}).")
            while True:
                try:
                    outcome = self.tick(POLL_TIMEOUT_SECONDS)
                except KeyboardInterrupt:
                    raise
                except Exception as exc:  # noqa: BLE001
                    self.log.log(f"[HATA] Beklenmeyen hata: {type(exc).__name__}")
                    self.backoff = 0
                    time.sleep(ERROR_SLEEP_SECONDS)
                    continue

                if outcome == "ok":
                    self.backoff = 0
                elif outcome == "conflict":
                    self.backoff = 0
                    time.sleep(CONFLICT_SLEEP_SECONDS)
                elif outcome == "empty":
                    self.backoff = next_backoff(self.backoff)
                    self.log.log(f"[BİLGİ] Boş/başarısız Telegram yanıtı; {self.backoff} sn bekleniyor.")
                    time.sleep(self.backoff)
                else:  # no_creds
                    time.sleep(NO_CREDS_SLEEP_SECONDS)
        except KeyboardInterrupt:
            self.log.log("Dinleyici Ctrl+C ile durduruldu.")
            return 0
        finally:
            self.log.log(f"Dinleyici durduruldu (PID={os.getpid()}).")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Telegram /yazar komutlarını sürekli dinler")
    parser.add_argument(
        "--once",
        action="store_true",
        help="Tek bir döngü turu (timeout=0) yapıp çıkar (test/hata ayıklama)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    _lower_priority()

    args = _build_parser().parse_args(argv)
    log = ListenerLog()

    if not claim_pid_file():
        log.log("Dinleyici zaten çalışıyor (state/listener.pid); ikinci örnek başlatılmadı.")
        return 0

    atexit.register(release_pid_file)
    try:
        listener = AuthorListener(log=log)
        return listener.run(once=args.once)
    finally:
        release_pid_file()


if __name__ == "__main__":
    raise SystemExit(main())
