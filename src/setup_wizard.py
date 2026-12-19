"""Adım adım kurulum sihirbazı (`src/setup_wizard.py`).

Her adım idempotent ve atlanabilirdir; girdi/çıktı, HTTP, gizli giriş ve alt
süreç çağrıları enjekte edilebilir. `--non-interactive` bayrağı hiçbir şey
sormadan yalnızca durum raporu yazar.

Kullanım:
  .venv\\Scripts\\python.exe src\\setup_wizard.py
  .venv\\Scripts\\python.exe src\\setup_wizard.py --non-interactive
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

import requests
import yaml

# Doğrudan `python src/setup_wizard.py` çağrılarını destekle
if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import doctor, manage
from src.agy_client import check_agy_session, find_agy_executable
from src.doctor import (
    TELEGRAM_API_BASE,
    _resp_ok,
    format_results,
    is_placeholder_profile,
    parse_env_file,
)
from src.utils import (
    ROOT_DIR,
    load_all_modules,
    load_community_modules,
    load_yaml,
)

WIZARD_CONNECT_MESSAGE = "✅ Kurulum sihirbazı bu sohbeti bağladı."
BOTFATHER_STEPS = (
    "1) Telegram'da @BotFather'ı aç.",
    "2) /newbot yaz; bota bir ad ve kullanıcı adı ver.",
    "3) BotFather'ın verdiği token'ı kopyala.",
    "4) Token'ı aşağıya yapıştır (ekranda görünmez).",
)


def _safe_json(resp: Any) -> Any:
    try:
        return resp.json()
    except Exception:
        return {}


def find_chat_in_updates(data: Any) -> dict[str, Any] | None:
    """`getUpdates` yanıtından en son mesajın sohbetini (`chat.id` + etiket) çıkarır."""
    if not isinstance(data, dict):
        return None
    result = data.get("result")
    if not isinstance(result, list):
        return None
    for update in reversed(result):
        if not isinstance(update, dict):
            continue
        message = update.get("message") or update.get("edited_message") or update.get("channel_post")
        if not isinstance(message, dict):
            continue
        chat = message.get("chat")
        if not isinstance(chat, dict) or chat.get("id") is None:
            continue
        first = str(chat.get("first_name") or "").strip()
        last = str(chat.get("last_name") or "").strip()
        full_name = " ".join(part for part in (first, last) if part)
        title = str(chat.get("title") or "").strip()
        username = str(chat.get("username") or "").strip()
        display = full_name or title
        if display and username:
            label = f"{display} (@{username})"
        elif display:
            label = display
        elif username:
            label = f"@{username}"
        else:
            label = str(chat["id"])
        return {"id": chat["id"], "label": label, "username": username, "name": display}
    return None


def update_env_file(path: Path, updates: dict[str, str]) -> None:
    """`.env` dosyasını, diğer satır ve yorumları koruyarak anahtar=değer günceller."""
    target = Path(path)
    lines = target.read_text(encoding="utf-8").splitlines() if target.exists() else []
    seen: set[str] = set()
    out: list[str] = []
    for raw_line in lines:
        match = re.match(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=", raw_line)
        if match and match.group(1) in updates:
            key = match.group(1)
            if key in seen:
                continue
            seen.add(key)
            out.append(f"{key}={updates[key]}")
        else:
            out.append(raw_line)
    for key, value in updates.items():
        if key not in seen:
            out.append(f"{key}={value}")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")


def update_reader_profile_file(path: Path, profile: str) -> bool:
    """`global.yaml` içindeki reader_profile bloğunu metin olarak düzenler; yorumları korur."""
    clean_profile = (profile or "").strip()
    if not clean_profile:
        return False
    target = Path(path)
    text = target.read_text(encoding="utf-8") if target.exists() else ""
    lines = text.splitlines()
    profile_lines = [ln.rstrip() for ln in clean_profile.replace("\r\n", "\n").split("\n")]
    block = ["reader_profile: |"] + [f"  {ln}" if ln.strip() else "" for ln in profile_lines]

    start = None
    for idx, line in enumerate(lines):
        if re.match(r"^reader_profile\s*:", line):
            start = idx
            break
    if start is None:
        new_lines = list(lines)
        if new_lines and new_lines[-1].strip() != "":
            new_lines.append("")
        new_lines.extend(block)
    else:
        end = start + 1
        while end < len(lines) and (lines[end].startswith(" ") or lines[end].startswith("\t")):
            end += 1
        new_lines = lines[:start] + block + lines[end:]

    new_text = "\n".join(new_lines).rstrip("\n") + "\n"
    try:
        parsed = yaml.safe_load(new_text)
    except Exception:
        return False
    if not isinstance(parsed, dict) or clean_profile not in str(parsed.get("reader_profile") or ""):
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(new_text, encoding="utf-8", newline="\n")
    return True


def update_yaml_scalar_file(path: Path, key: str, value: str) -> bool:
    """Tek bir üst düzey YAML anahtarını metin olarak günceller; yorumları korur."""
    target = Path(path)
    text = target.read_text(encoding="utf-8") if target.exists() else ""
    lines = text.splitlines()
    new_line = f"{key}: {json.dumps(value, ensure_ascii=False)}"
    replaced = False
    for idx, line in enumerate(lines):
        if re.match(rf"^{re.escape(key)}\s*:", line):
            lines[idx] = new_line
            replaced = True
            break
    if not replaced:
        lines.append(new_line)
    new_text = "\n".join(lines).rstrip("\n") + "\n"
    try:
        parsed = yaml.safe_load(new_text)
    except Exception:
        return False
    if not isinstance(parsed, dict) or str(parsed.get(key)) != value:
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(new_text, encoding="utf-8", newline="\n")
    return True


def _drive_root(drive: dict[str, Any]) -> str:
    root = drive.get("Root") or drive.get("root") or ""
    if root:
        return str(root).replace("\\", "/").rstrip("/") or str(root)
    name = str(drive.get("Name") or drive.get("name") or "").strip().rstrip(":")
    return f"{name}:" if name else ""


def detect_google_drive(
    drives: list[dict[str, Any]],
    isdir: Callable[[str], bool] = os.path.isdir,
) -> list[dict[str, str]]:
    """Sürücü listesinde Google Drive birimini/klasörünü bulur ve NotebookLM yolunu önerir."""
    candidates: list[dict[str, str]] = []
    for drive in drives:
        if not isinstance(drive, dict):
            continue
        root = _drive_root(drive)
        if not root:
            continue
        desc = str(drive.get("Description") or drive.get("description") or "").lower()
        folder = ""
        for name in ("My Drive", "Drive'ım"):
            if isdir(f"{root}/{name}"):
                folder = name
                break
        if not folder and "google drive" in desc:
            folder = "My Drive"
        if not folder:
            continue
        path = f"{root}/{folder}/NotebookLM/SecondBrain"
        candidates.append({"drive": root, "folder": folder, "path": path})
    return candidates


def list_windows_drives(run: Callable[..., Any] = subprocess.run) -> list[dict[str, Any]]:
    """PowerShell `Get-PSDrive` ile dosya sistemi sürücülerini listeler."""
    cmd = [
        "powershell",
        "-NoProfile",
        "-Command",
        "Get-PSDrive -PSProvider FileSystem | Select-Object Name,Root,Description | ConvertTo-Json -Compress",
    ]
    try:
        proc = run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20)
    except Exception:
        return []
    if getattr(proc, "returncode", 1) != 0:
        return []
    try:
        data = json.loads((getattr(proc, "stdout", "") or "").strip() or "[]")
    except Exception:
        return []
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        return []
    return [item for item in data if isinstance(item, dict)]


class SetupWizard:
    """Etkileşimli/etkileşimsiz kurulum sihirbazı."""

    def __init__(
        self,
        *,
        ask: Callable[[str], str] = input,
        say: Callable[[str], Any] = print,
        ask_secret: Callable[[str], str] | None = None,
        http_get: Callable[..., Any] = requests.get,
        http_post: Callable[..., Any] = requests.post,
        run: Callable[..., Any] = subprocess.run,
        find_agy: Callable[[], str] = find_agy_executable,
        check_session: Callable[[], tuple[bool, str]] = check_agy_session,
        env_path: Path | None = None,
        config_path: Path | None = None,
        root_dir: Path | None = None,
        drives: list[dict[str, Any]] | None = None,
        isdir: Callable[[str], bool] = os.path.isdir,
        mkdir: Callable[..., Any] = Path.mkdir,
        use_module: Callable[[str], int] | None = None,
        set_enabled: Callable[[str, bool], int] | None = None,
        run_doctor: Callable[..., list[doctor.CheckResult]] = doctor.run_all,
        non_interactive: bool = False,
    ) -> None:
        self.ask = ask
        self.say = say
        self.ask_secret = ask_secret or getpass.getpass
        self.http_get = http_get
        self.http_post = http_post
        self.run_cmd = run
        self.find_agy = find_agy
        self.check_session = check_session
        self.root_dir = Path(root_dir) if root_dir is not None else ROOT_DIR
        self.env_path = Path(env_path) if env_path is not None else self.root_dir / ".env"
        self.config_path = (
            Path(config_path) if config_path is not None else self.root_dir / "config" / "global.yaml"
        )
        self.drives = drives
        self.isdir = isdir
        self.mkdir = mkdir
        self.use_module = use_module or manage.cmd_use
        self.set_enabled = set_enabled or manage._set_module_enabled
        self.run_doctor = run_doctor
        self.non_interactive = non_interactive

    # ------------------------------------------------------------------ yardımcılar

    def _confirm(self, prompt: str, default_yes: bool = True) -> bool:
        if self.non_interactive:
            return False
        suffix = "[E/h]" if default_yes else "[e/H]"
        try:
            answer = self.ask(f"{prompt} {suffix} ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return False
        if not answer:
            return default_yes
        return answer in ("e", "evet", "y", "yes")

    def _ask_text(self, prompt: str) -> str:
        if self.non_interactive:
            return ""
        try:
            return self.ask(prompt).strip()
        except (EOFError, KeyboardInterrupt):
            return ""

    # ------------------------------------------------------------------ 1) agy

    def step_agy(self) -> bool:
        self.say("\n=== 1/7 · Antigravity CLI (agy) ===")
        try:
            agy_path = self.find_agy()
        except Exception:
            self.say("❌ `agy` bulunamadı. Antigravity CLI'yı kurup tekrar deneyin.")
            return False
        self.say(f"agy bulundu: {agy_path}")
        if self._session_ok():
            self.say("✅ agy oturumu açık.")
            return True
        for attempt in range(1, 4):
            self.say(
                "agy oturumu açık değil. Yeni bir PowerShell'de `agy login` çalıştır, bitince Enter'a bas"
                f" (deneme {attempt}/3)."
            )
            self._ask_text("Hazır olunca Enter'a bas...")
            if self._session_ok():
                self.say("✅ agy oturumu açık.")
                return True
        self.say("⚠️ agy oturumu doğrulanamadı; `agy login` sonrası sihirbazı tekrar çalıştırabilirsin.")
        return False

    def _session_ok(self) -> bool:
        try:
            ok, _detail = self.check_session()
        except Exception:
            return False
        return bool(ok)

    # ------------------------------------------------------------------ 2) Telegram

    def _telegram_get_me(self, token: str) -> tuple[dict[str, Any] | None, str]:
        try:
            resp = self.http_get(f"{TELEGRAM_API_BASE}/bot{token}/getMe", timeout=10)
        except Exception as exc:
            return None, f"Telegram'a ulaşılamadı ({type(exc).__name__})."
        body = _safe_json(resp)
        if not _resp_ok(resp) or not isinstance(body, dict) or body.get("ok") is False:
            status = getattr(resp, "status_code", "?")
            return None, f"Token geçersiz görünüyor (HTTP {status})."
        result = body.get("result") if isinstance(body.get("result"), dict) else {}
        return result, str(result.get("username") or "")

    def _telegram_latest_chat(self, token: str) -> dict[str, Any] | None:
        try:
            resp = self.http_get(
                f"{TELEGRAM_API_BASE}/bot{token}/getUpdates",
                params={"timeout": 20, "allowed_updates": '["message"]'},
                timeout=30,
            )
        except Exception:
            return None
        body = _safe_json(resp)
        if not _resp_ok(resp):
            return None
        return find_chat_in_updates(body)

    def _telegram_send(self, token: str, chat_id: str, text: str) -> bool:
        try:
            resp = self.http_post(
                f"{TELEGRAM_API_BASE}/bot{token}/sendMessage",
                json={"chat_id": chat_id, "text": text},
                timeout=15,
            )
        except Exception:
            return False
        return _resp_ok(resp)

    def step_telegram(self) -> bool:
        self.say("\n=== 2/7 · Telegram botu ===")
        values = parse_env_file(self.env_path)
        existing_token = values.get("TELEGRAM_BOT_TOKEN", "").strip()
        existing_chat = values.get("TELEGRAM_CHAT_ID", "").strip()
        if existing_token and existing_chat:
            self.say(f"✅ zaten ayarlı: Telegram bağlı (chat_id: {existing_chat}).")
            if not self._confirm("Telegram ayarlarını değiştirmek ister misin?", default_yes=False):
                return True

        token = ""
        if existing_token:
            new_token = self._ask_text("Yeni bot token'ı (boş bırak = mevcut kalsın): ")
            token = new_token or existing_token
        else:
            self.say("BotFather ile 4 adımda bot oluştur:")
            for line in BOTFATHER_STEPS:
                self.say("  " + line)
            if self.non_interactive:
                return False
            try:
                token = self.ask_secret("Bot token: ").strip()
            except (EOFError, KeyboardInterrupt):
                token = ""
        if not token:
            self.say("Token girilmedi, Telegram adımı atlandı.")
            return False

        result, username_or_error = self._telegram_get_me(token)
        if result is None:
            self.say(f"❌ {username_or_error} Telegram adımı atlandı.")
            return False
        username = username_or_error
        self.say(f"✅ Bot doğrulandı: @{username}" if username else "✅ Bot doğrulandı.")
        mention = f"@{username}" if username else "botuna"
        self.say(f"Telegram'da {mention} adresine /start yaz, sonra Enter'a bas.")

        chat: dict[str, Any] | None = None
        for attempt in range(1, 4):
            self._ask_text("Hazır olunca Enter'a bas...")
            chat = self._telegram_latest_chat(token)
            if chat:
                break
            self.say(f"Mesaj bulunamadı (deneme {attempt}/3). /start yazdığından emin ol.")

        if chat is None:
            if self._confirm("Sohbeti otomatik bulamadım. Chat ID'yi elle girmek ister misin?", default_yes=True):
                manual = self._ask_text("Telegram chat ID: ")
                if manual:
                    chat = {"id": manual, "label": "elle girilen sohbet"}
            if chat is None:
                self.say("Telegram adımı atlandı.")
                return False

        if not self._confirm(f"Bu sohbet sen misin: {chat['label']}?", default_yes=True):
            self.say("Tamam, Telegram adımı atlandı.")
            return False

        update_env_file(
            self.env_path,
            {"TELEGRAM_BOT_TOKEN": token, "TELEGRAM_CHAT_ID": str(chat["id"])},
        )
        self.say("✅ .env güncellendi (diğer satırlar korundu).")
        if self._telegram_send(token, str(chat["id"]), WIZARD_CONNECT_MESSAGE):
            self.say("✅ Bağlantı mesajı Telegram'a gönderildi.")
        else:
            self.say("⚠️ Bağlantı mesajı gönderilemedi; Telegram'da /start yazıp tekrar deneyebilirsin.")
        return True

    # ------------------------------------------------------------------ 3) Okuyucu profili

    def step_reader_profile(self) -> bool:
        self.say("\n=== 3/7 · Okuyucu profili ===")
        data = load_yaml(self.config_path)
        current = str(data.get("reader_profile") or "")
        if current.strip() and not is_placeholder_profile(current):
            self.say("✅ zaten ayarlı: okuyucu profili dolu.")
            if not self._confirm("Okuyucu profilini değiştirmek ister misin?", default_yes=False):
                return True
        profile = self._ask_text("Kendini 1-2 cümleyle tanıt (rolün, hedefin): ")
        if not profile:
            self.say("Boş bırakıldı, okuyucu profili adımı atlandı.")
            return False
        if update_reader_profile_file(self.config_path, profile):
            self.say("✅ Okuyucu profili config/global.yaml dosyasına yazıldı (yorumlar korundu).")
            return True
        self.say("❌ Okuyucu profili yazılamadı (YAML doğrulanamadı).")
        return False

    # ------------------------------------------------------------------ 4) Modüller

    def step_modules(self) -> None:
        self.say("\n=== 4/7 · Modüller ===")
        installed = load_all_modules(include_archived=False)
        installed_ids = {str(m.get("id")) for m in installed}
        catalog = [m for m in load_community_modules() if str(m.get("id")) not in installed_ids]
        entries: list[dict[str, Any]] = [{"module": m, "installed": True} for m in installed]
        entries.extend({"module": m, "installed": False} for m in catalog)
        if not entries:
            self.say("Hiç modül bulunamadı.")
            return
        for idx, entry in enumerate(entries, start=1):
            mod = entry["module"]
            mod_id = str(mod.get("id") or "?")
            name = str(mod.get("name") or mod_id)
            desc = str(mod.get("description") or "").strip() or str(mod.get("synthesis_lens") or "").strip()
            if len(desc) > 90:
                desc = desc[:87].rstrip() + "..."
            if entry["installed"]:
                state = "açık" if mod.get("enabled") else "kapalı"
            else:
                state = "katalog"
            suffix = f" — {desc}" if desc else ""
            self.say(f"  {idx}. [{state}] {name} ({mod_id}){suffix}")

        raw = self._ask_text(
            "Açık kalacak modüllerin numaralarını virgülle yaz (Enter: değiştirme): "
        )
        if not raw:
            self.say("Modüller değiştirilmedi.")
            return
        selected: set[int] = set()
        for part in raw.replace(";", ",").split(","):
            part = part.strip()
            if part.isdigit():
                number = int(part)
                if 1 <= number <= len(entries):
                    selected.add(number)
        if not selected:
            self.say("Geçerli numara seçilmedi, modüller değiştirilmedi.")
            return
        failed: list[str] = []
        for idx, entry in enumerate(entries, start=1):
            mod = entry["module"]
            mod_id = str(mod.get("id"))
            if idx in selected:
                if not entry["installed"]:
                    if self.use_module(mod_id) != 0:
                        failed.append(mod_id)
                elif not mod.get("enabled"):
                    if self.set_enabled(mod_id, True) != 0:
                        failed.append(mod_id)
            elif entry["installed"] and mod.get("enabled"):
                if self.set_enabled(mod_id, False) != 0:
                    failed.append(mod_id)
        if failed:
            self.say(f"⚠️ Bazı modüller güncellenemedi: {', '.join(failed)}")
        else:
            self.say("✅ Modül ayarları güncellendi.")

    # ------------------------------------------------------------------ 5) Drive

    def step_drive(self) -> bool:
        self.say("\n=== 5/7 · Google Drive / NotebookLM ===")
        data = load_yaml(self.config_path)
        current = str(data.get("rclone_remote") or "").strip()
        if current:
            self.say(f"✅ zaten ayarlı: rclone_remote = {current}")
            if not self._confirm("rclone hedefini değiştirmek ister misin?", default_yes=False):
                return True
        drives = self.drives if self.drives is not None else list_windows_drives(self.run_cmd)
        candidates = detect_google_drive(drives, isdir=self.isdir)
        if candidates:
            candidate = candidates[0]
            path = candidate["path"]
            if self._confirm(
                f"Google Drive bulundu. rclone_remote olarak şu yol kullanılsın mı: {path}?",
                default_yes=True,
            ):
                if not update_yaml_scalar_file(self.config_path, "rclone_remote", path):
                    self.say("❌ rclone_remote config/global.yaml dosyasına yazılamadı.")
                    return False
                try:
                    self.mkdir(Path(path), parents=True, exist_ok=True)
                except Exception as exc:
                    self.say(f"⚠️ Klasör oluşturulamadı ({type(exc).__name__}); Drive açık mı?")
                self.say(f"✅ rclone_remote ayarlandı: {path}")
                return True
            self.say("Google Drive adımı atlandı.")
            return False

        self.say("Google Drive klasörü bulunamadı. İki yol var:")
        self.say(
            "  1) Google Drive masaüstü uygulamasını kurup oturum aç; rclone_remote'u Drive klasörüne ver "
            "(ör. G:/Drive'ım/NotebookLM/SecondBrain)."
        )
        self.say(
            "  2) `rclone config` ile remote tanımla; rclone_remote = gdrive:NotebookLM/SecondBrain "
            "(README: scripts/setup_gdrive_rclone.ps1)."
        )
        self.say("Bu adım atlandı.")
        return False

    # ------------------------------------------------------------------ 6) Zamanlanmış görevler

    def _run_ps_script(self, script_path: Path) -> bool:
        cmd = [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script_path),
        ]
        try:
            proc = self.run_cmd(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
            )
        except Exception as exc:
            self.say(f"❌ {script_path.name} çalıştırılamadı ({type(exc).__name__}).")
            return False
        stdout = (getattr(proc, "stdout", "") or "").strip()
        stderr = (getattr(proc, "stderr", "") or "").strip()
        if stdout:
            self.say(stdout)
        if stderr:
            self.say(stderr)
        returncode = getattr(proc, "returncode", 1)
        if returncode == 0:
            self.say(f"✅ {script_path.name} tamamlandı.")
            return True
        self.say(f"❌ {script_path.name} hata kodu {returncode} ile bitti.")
        return False

    def step_tasks(self) -> None:
        self.say("\n=== 6/7 · Zamanlanmış görevler ===")
        weekly_script = self.root_dir / "scripts" / "install_task_scheduler.ps1"
        listener_script = self.root_dir / "scripts" / "install_author_listener.ps1"
        if self._confirm("Haftalık motor (Pazartesi 09:00) zamanlanmış görevi kurulsun mu?", default_yes=True):
            self._run_ps_script(weekly_script)
        if self._confirm("Telegram dinleyicisi (/yazar) zamanlanmış görevi kurulsun mu?", default_yes=True):
            self._run_ps_script(listener_script)

    # ------------------------------------------------------------------ 7) Son

    def _safe_doctor(self, offline: bool) -> list[doctor.CheckResult]:
        try:
            return self.run_doctor(offline=offline)
        except TypeError:
            return self.run_doctor()
        except Exception as exc:
            return [doctor.CheckResult("Sağlık kontrolü", "fail", f"Çalıştırılamadı ({type(exc).__name__})")]

    def step_final(self) -> None:
        self.say("\n=== 7/7 · Son kontrol ===")
        results = self._safe_doctor(offline=False)
        self.say(format_results(results))
        if any(r.status == "fail" for r in results):
            self.say("Bazı kontroller hata verdi; ipuçlarını düzeltip `python src/manage.py doctor` ile tekrar bak.")
            return
        if not self._confirm(
            "Deneme çalıştırması yapılsın mı? (birkaç dakika sürer, agy kotası kullanır)",
            default_yes=False,
        ):
            self.say("Tamam. Hazır olduğunda: .venv\\Scripts\\python.exe src\\run.py --dry-run")
            return
        self.say("Deneme çalıştırması başlıyor (src/run.py --dry-run)...")
        try:
            proc = self.run_cmd(
                [sys.executable, str(self.root_dir / "src" / "run.py"), "--dry-run"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=1800,
            )
        except Exception as exc:
            self.say(f"❌ Deneme çalıştırması başlatılamadı ({type(exc).__name__}).")
            return
        stdout = (getattr(proc, "stdout", "") or "").strip()
        stderr = (getattr(proc, "stderr", "") or "").strip()
        if stdout:
            self.say(stdout)
        if stderr:
            self.say(stderr)
        returncode = getattr(proc, "returncode", 1)
        if returncode == 0:
            self.say("✅ Deneme çalıştırması tamamlandı.")
        else:
            self.say(f"⚠️ Deneme çalıştırması {returncode} koduyla bitti.")

    # ------------------------------------------------------------------ akış

    def _report_status(self) -> None:
        self.say("=== Kurulum sihirbazı — durum raporu (etkileşimsiz) ===")
        values = parse_env_file(self.env_path)
        has_token = "var" if values.get("TELEGRAM_BOT_TOKEN", "").strip() else "yok"
        has_chat = "var" if values.get("TELEGRAM_CHAT_ID", "").strip() else "yok"
        self.say(f"- Telegram: token {has_token}, chat_id {has_chat}")
        try:
            agy_path = self.find_agy()
            self.say(f"- agy: bulundu ({agy_path})")
        except Exception:
            self.say("- agy: bulunamadı")
        cfg = load_yaml(self.config_path)
        profile = str(cfg.get("reader_profile") or "")
        if profile.strip() and not is_placeholder_profile(profile):
            self.say("- Okuyucu profili: dolu")
        else:
            self.say("- Okuyucu profili: boş veya yer tutucu")
        modules = load_all_modules(include_archived=False)
        active = [m for m in modules if m.get("enabled")]
        self.say(f"- Modüller: {len(modules)} kurulu, {len(active)} aktif")
        remote = str(cfg.get("rclone_remote") or "").strip()
        self.say(f"- rclone_remote: {remote if remote else 'boş'}")
        results = self._safe_doctor(offline=True)
        self.say(format_results(results))

    def run(self) -> int:
        if self.non_interactive:
            self._report_status()
            return 0
        self.step_agy()
        self.step_telegram()
        self.step_reader_profile()
        self.step_modules()
        self.step_drive()
        self.step_tasks()
        self.step_final()
        return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    parser = argparse.ArgumentParser(description="Modüler 2. Beyin kurulum sihirbazı")
    parser.add_argument(
        "--non-interactive",
        action="store_true",
        help="Hiçbir şey sormadan yalnızca durum raporu yaz",
    )
    args = parser.parse_args(argv)
    wizard = SetupWizard(non_interactive=args.non_interactive)
    return wizard.run()


if __name__ == "__main__":
    raise SystemExit(main())
