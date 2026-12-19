"""Yazar makale özeti kuyruğu çalıştırıcısı (`src/run_authors.py`).

Varsayılan (argümansız) çalıştırma Telegram'ı OKUMAZ: yalnızca kuyrukta ``pending`` olan
öğeleri işler. Telegram'ı sürekli dinleyen süreç ``src/listen_authors.py``'dir; aynı bot
için iki ``getUpdates`` isteği 409 Conflict ürettiğinden okuma tek yere aittir.

Kuyruk işleme mantığı modül düzeyinde yeniden kullanılabilir fonksiyonlardır:
  - ``handle_commands(cmds, queue, queue_path, token, chat_id)`` — ``/yardim``, ``/kuyruk``,
    ``/durum`` yanıtlarını ve ``/yazar`` onaylarını anında gönderir, kuyruğa ekler.
  - ``process_pending(queue, queue_path, dry_run, notify)`` — bekleyen öğeleri sırayla
    ``process_request`` ile işler; 3 başarısız denemeden sonra ``failed`` işaretlenir, kota
    hatasında kalan işlem durur ve öğe ``pending`` kalır.
``listen_authors.py`` bu fonksiyonları ve ``author_run.lock`` yardımcılarını yeniden kullanır.

CLI:
  --name "Ad Soyad"  Telegram okumadan doğrudan bu kişiyi işler (kuyruğa da kaydeder)
  --dry-run          Telegram'a hiç gitmez; kuyruk SECOND_BRAIN_DIR'in yanındaki
                     ``dryrun_author_queue.json`` dosyasına yazılır (gerçek kuyruğun kopyasıyla
                     başlar). SECOND_BRAIN_DIR ayarlı değilse logs/dryrun_brain kullanılır ve
                     rclone senkronizasyonu çalıştırılmaz.
  --poll-once        Eski davranış: Telegram'dan bir kez ``getUpdates`` ile komut çeker,
                     yanıtlar ve bekleyenleri işler (yalnızca dinleyici çalışmıyorken kullan).
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import os
import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent

# Doğrudan `python src/run_authors.py` çağrılarını destekle
if __package__ is None or __package__ == "":
    sys.path.insert(0, str(ROOT_DIR))

LOCK_MAX_AGE_SECONDS = 2 * 3600
MAX_ATTEMPTS = 3
DRY_RUN_QUEUE_NAME = "dryrun_author_queue.json"

# Kota dolunca kullanıcıya gönderilen bildirim; dinleyici bu metni görüp 30 dk duraklar.
QUOTA_NOTIFY_MESSAGE = "⚠️ Antigravity kotası doldu; kalan istekler sonraki çalıştırmaya bırakıldı."


def _dryrun_queue_path() -> Path:
    """Dry-run kuyruk yolu: ``SECOND_BRAIN_DIR``'in yanındaki ``dryrun_author_queue.json``."""
    brain = os.environ.get("SECOND_BRAIN_DIR")
    brain_dir = Path(brain) if brain else ROOT_DIR / "logs" / "dryrun_brain"
    return brain_dir.parent / DRY_RUN_QUEUE_NAME


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Yazar makale özeti kuyruğu çalıştırıcısı")
    parser.add_argument("--name", type=str, default=None, help="Telegram okumadan doğrudan bu kişiyi işle")
    parser.add_argument("--dry-run", action="store_true", help="Telegram'a gönderme; kasa logs/dryrun_brain'e yazılır")
    parser.add_argument(
        "--poll-once",
        action="store_true",
        help="Telegram'dan bir kez komut çek (yalnızca dinleyici çalışmıyorken)",
    )
    return parser


def prepare_environment(argv: list[str] | None = None) -> argparse.Namespace:
    """CLI argümanlarını ayrıştırır; ``--dry-run`` için kasa kökünü import'tan ÖNCE ayarlar."""
    args = _build_parser().parse_args(argv)
    if args.dry_run and not os.environ.get("SECOND_BRAIN_DIR"):
        os.environ["SECOND_BRAIN_DIR"] = str(ROOT_DIR / "logs" / "dryrun_brain")
    return args


def _lock_path(state_dir: Path) -> Path:
    return state_dir / "author_run.lock"


def _acquire_lock(path: Path) -> bool:
    """Kilit dosyasını oluşturur; 2 saatten taze bir kilit varsa ``False`` döner (eşzamanlılığı önler)."""
    if path.exists():
        try:
            age = time.time() - path.stat().st_mtime
            if age < LOCK_MAX_AGE_SECONDS:
                return False
        except OSError:
            pass
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.write_text(str(time.time()), encoding="utf-8")
    except OSError:
        return False
    return True


def _release_lock(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        pass


# --------------------------------------------------------------------------- yeniden kullanılabilir işlemler


def queue_summary(queue: list[dict]) -> str:
    """Bekleyen ve seçim bekleyen öğeleri Telegram HTML biçiminde özetler."""
    waiting = [it for it in queue if it.get("status") in ("pending", "waiting_choice")]
    if not waiting:
        return "Bekleyen istek yok."
    lines = ["Bekleyen istekler:"]
    for i, it in enumerate(waiting, 1):
        label = it.get("name") or it.get("author_id") or "?"
        state = "seçim bekliyor" if it.get("status") == "waiting_choice" else "bekliyor"
        lines.append(f"{i}. {html.escape(label)} — {state}")
    return "\n".join(lines)


def _listener_started_at() -> str:
    """``state/listener.pid`` dosyasının yazılma zamanını (dinleyici başlangıcı) okur."""
    from src.utils import STATE_DIR

    pid_file = STATE_DIR / "listener.pid"
    try:
        mtime = pid_file.stat().st_mtime
    except OSError:
        return ""
    return dt.datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M:%S")


def status_summary(queue: list[dict], started_at: str | None = None) -> str:
    """``/durum`` yanıtı: dinleyici başlangıcı, bekleyen sayısı ve son işlenen isim."""
    from src.telegram_inbox import pending_items

    started = started_at if started_at is not None else _listener_started_at()
    if not started:
        started = "bilinmiyor"
    pending_count = len(pending_items(queue))
    last = None
    for it in reversed(queue):
        if it.get("status") in ("done", "waiting_choice", "not_found"):
            last = it
            break
    if last is None:
        last_label = "—"
    else:
        label = last.get("name") or last.get("author_id") or "?"
        last_label = f"{html.escape(str(label))} ({html.escape(str(last.get('status')))})"
    lines = [
        "Dinleyici durumu:",
        f"Çalışıyor: {html.escape(started)}",
        f"Bekleyen istek: {pending_count}",
        f"Son işlenen: {last_label}",
    ]
    return "\n".join(lines)


def handle_commands(
    cmds: list[dict],
    queue: list[dict],
    queue_path: Path,
    token: str,
    chat_id: str,
) -> list[dict]:
    """Gelen Telegram komutlarını işler: anında yanıtlar, ``/yazar`` öğelerini kuyruğa ekler.

    Kuyruk ``queue_path`` dosyasına yazılır ve güncellenmiş kuyruk döndürülür.
    """
    from src.publishers import _send_message_with_html_fallback
    from src.telegram_inbox import enqueue, help_text, save_queue

    for cmd in cmds:
        c = cmd.get("cmd")
        if c == "help":
            _send_message_with_html_fallback(token, chat_id, help_text())
        elif c == "queue":
            _send_message_with_html_fallback(token, chat_id, queue_summary(queue))
        elif c == "status":
            _send_message_with_html_fallback(token, chat_id, status_summary(queue))
        elif c == "author":
            queue, added = enqueue(queue, cmd)
            if added:
                label = cmd.get("name") or cmd.get("author_id") or ""
                _send_message_with_html_fallback(token, chat_id, "✅ Sıraya alındı: " + html.escape(label))
    save_queue(queue_path, queue)
    return queue


def process_item(
    item: dict,
    queue: list[dict],
    dry_run: bool,
    notify,
    global_cfg: dict,
) -> tuple[list[dict], str]:
    """Tek kuyruk öğesini işler; ``(kuyruk, sonuç)`` döndürür (sonuç: done/quota/continue)."""
    from src.agy_client import AgyQuotaError
    from src.author_digest import process_request
    from src.telegram_inbox import update_item

    item_id = item.get("id")
    attempts = int(item.get("attempts") or 0) + 1
    queue = update_item(queue, item_id, attempts=attempts)
    try:
        status, message = process_request(item, global_cfg, dry_run=dry_run)
    except AgyQuotaError as exc:
        queue = update_item(queue, item_id, last_error=str(exc)[:300])
        notify(QUOTA_NOTIFY_MESSAGE)
        return queue, "quota"
    except Exception as exc:  # noqa: BLE001
        queue = update_item(queue, item_id, last_error=str(exc)[:300])
        if attempts >= MAX_ATTEMPTS:
            queue = update_item(queue, item_id, status="failed")
        return queue, "continue"

    if status == "done":
        queue = update_item(queue, item_id, status="done", last_error="")
        print(message)
        return queue, "done"
    if status == "waiting_choice":
        queue = update_item(queue, item_id, status="waiting_choice", last_error="")
        notify(message)
        return queue, "continue"
    queue = update_item(queue, item_id, status="not_found", last_error=message)
    notify(message)
    return queue, "continue"


def process_pending(
    queue: list[dict],
    queue_path: Path,
    dry_run: bool,
    notify,
) -> tuple[list[dict], bool]:
    """Kuyruktaki ``pending`` öğeleri sırayla işler; en az bir öğe ``done`` olduysa ikinci değer ``True``."""
    from src.telegram_inbox import pending_items, save_queue
    from src.utils import load_global_config

    global_cfg = load_global_config()
    done_any = False
    for item in pending_items(queue):
        queue, outcome = process_item(item, queue, dry_run, notify, global_cfg)
        save_queue(queue_path, queue)
        if outcome == "done":
            done_any = True
        elif outcome == "quota":
            break
    return queue, done_any


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    args = prepare_environment()

    # `src.*` importları bilinçli olarak burada yapılır: `--dry-run` için SECOND_BRAIN_DIR
    # yukarıda ayarlandığından `src.utils` sabitleri (BRAIN_DIR vb.) doğru kökle oluşur.
    from src.author_sources import normalize_name
    from src.publishers import (
        _load_telegram_creds,
        send_telegram_alert,
        sync_rclone,
    )
    from src.telegram_inbox import (
        OFFSET_PATH,
        QUEUE_PATH,
        enqueue,
        fetch_commands,
        load_queue,
        pending_items,
        save_queue,
    )
    from src.utils import STATE_DIR, ensure_dirs, load_global_config

    ensure_dirs()
    global_cfg = load_global_config()

    def run(dry_run: bool) -> int:
        if dry_run:
            # Gerçek kuyruk dosyasına hiç yazılmaz: önce gerçek kuyruğun kopyası dry-run
            # dosyasına alınır, tüm okuma/yazma oradan yapılır.
            queue_path = _dryrun_queue_path()
            initial = load_queue(QUEUE_PATH) if QUEUE_PATH.exists() else []
            save_queue(queue_path, initial)
        else:
            queue_path = QUEUE_PATH
        queue = load_queue(queue_path)
        done_any = False

        def notify(text: str) -> None:
            print(text)
            if not dry_run:
                send_telegram_alert(text)

        if args.name:
            cmd = {"cmd": "author", "name": args.name, "author_id": ""}
            queue, _added = enqueue(queue, cmd)
            save_queue(queue_path, queue)
            nkey = normalize_name(args.name)
            target = next(
                (it for it in pending_items(queue) if normalize_name(it.get("name") or "") == nkey),
                None,
            )
            if target is not None:
                queue, outcome = process_item(target, queue, dry_run, notify, global_cfg)
                save_queue(queue_path, queue)
                done_any = outcome == "done"
            else:
                print(f"  [BİLGİ] '{args.name}' zaten kuyrukta (seçim bekliyor); yeni işlem başlatılmadı.")
        elif dry_run:
            # Dry-run: Telegram'a hiç gidilmez (getUpdates/sendMessage yok, offset değişmez).
            print("[DRY-RUN] Telegram okunmadı; yalnızca kuyrukta bekleyenler işlenir")
            queue, done_any = process_pending(queue, queue_path, dry_run, notify)
        elif args.poll_once:
            token, chat_id = _load_telegram_creds()
            if token and chat_id:
                cmds = fetch_commands(token, chat_id, OFFSET_PATH)
                queue = handle_commands(cmds, queue, queue_path, token, chat_id)
            else:
                print("  [INFO] `.env` içinde Telegram kimliği yok; kuyruk işleniyor.")
            queue, done_any = process_pending(queue, queue_path, dry_run, notify)
        else:
            # Telegram'ı yalnızca dinleyici okur; burada kuyruktaki bekleyenler işlenir.
            print("[BİLGİ] Telegram'ı dinleyici (listen_authors.py) okur")
            queue, done_any = process_pending(queue, queue_path, dry_run, notify)

        if done_any and not dry_run:
            sync_rclone(global_cfg)
        return 0

    lock = _lock_path(STATE_DIR)
    if not _acquire_lock(lock):
        print(f"[LOCK] Başka bir yazar çalıştırması sürüyor ({lock}); çıkılıyor.")
        return 0

    try:
        return run(args.dry_run)
    except Exception as exc:  # noqa: BLE001
        print(f"[HATA] Yazar çalıştırması başarısız: {exc}")
        return 1
    finally:
        _release_lock(lock)


if __name__ == "__main__":
    raise SystemExit(main())
