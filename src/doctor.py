"""Kurulum ve sağlık kontrolü (`src/doctor.py`).

Her kontrol saf ve ayrı test edilebilir bir fonksiyondur; ağ, alt süreç ve
dosya sistemi çağrıları parametre ile enjekte edilebilir. `python src/manage.py doctor`
veya `python src/doctor.py [--offline]` ile çalıştırılır.

Kullanım:
  python src/doctor.py
  python src/doctor.py --offline
"""

from __future__ import annotations

import argparse
import importlib
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import requests

# Doğrudan `python src/doctor.py` çağrılarını destekle
if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.agy_client import check_agy_session, find_agy_executable
from src.utils import (
    BRAIN_DIR,
    CONFIG_DIR,
    ROOT_DIR,
    STATE_DIR,
    load_all_modules,
    load_global_config,
    load_yaml,
)

TELEGRAM_API_BASE = "https://api.telegram.org"
BASIC_SOURCE_URLS = [
    "https://export.arxiv.org",
    "https://api.openalex.org",
    "https://hn.algolia.com",
]
LISTENER_TASK_NAME = "SecondBrainAuthorListener"
SCHEDULED_TASKS = (
    "SecondBrainWeeklyMotor",
    LISTENER_TASK_NAME,
    "SecondBrainAuthorRequests",
)
PLACEHOLDER_MARKERS = ("<kendini", "kendini 1-2 cümleyle tanıt", "yer tutucu")
IMPORT_NAME_MAP = {
    "pyyaml": "yaml",
    "beautifulsoup4": "bs4",
    "python-dotenv": "dotenv",
    "pillow": "PIL",
}
STATUS_ICONS = {"ok": "✅", "warn": "⚠️", "fail": "❌"}
STILL_ACTIVE = 259


@dataclass(frozen=True)
class CheckResult:
    """Tek bir sağlık kontrolünün sonucu."""

    name: str
    status: str  # "ok" | "warn" | "fail"
    message: str
    hint: str = ""


def _scrub(text: str, secret: str) -> str:
    """Hata mesajlarından gizli değeri (token) çıkarır."""
    if secret:
        text = text.replace(secret, "***")
    return text


def _resp_ok(resp: Any) -> bool:
    ok = getattr(resp, "ok", None)
    if isinstance(ok, bool):
        return ok
    status = getattr(resp, "status_code", None)
    if isinstance(status, int):
        return 200 <= status < 400
    return False


def parse_env_file(path: Path) -> dict[str, str]:
    """`.env` dosyasını satır satır ayrıştırır; yorumları ve boş satırları yoksayar."""
    if not path.exists():
        return {}
    values: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export "):].strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        values[key] = value
    return values


def check_python_version(version_info: Any = None) -> CheckResult:
    """Python sürümü >= 3.11 mi?"""
    vi = version_info if version_info is not None else sys.version_info
    major, minor = int(vi[0]), int(vi[1])
    current = f"{major}.{minor}"
    if (major, minor) >= (3, 11):
        return CheckResult("Python sürümü", "ok", f"Python {current} (>= 3.11)")
    return CheckResult(
        "Python sürümü",
        "fail",
        f"Python {current} bulundu; en az 3.11 gerekli",
        "https://www.python.org/downloads/ adresinden Python 3.11+ kurun ve .venv'i yeniden oluşturun.",
    )


def check_venv(venv_python: Path | None = None) -> CheckResult:
    """`.venv` sanal ortamı var mı?"""
    target = venv_python or (ROOT_DIR / ".venv" / "Scripts" / "python.exe")
    if Path(target).exists():
        return CheckResult(".venv", "ok", f"Sanal ortam bulundu: {target}")
    return CheckResult(
        ".venv",
        "warn",
        "Sanal ortam (.venv) bulunamadı",
        "scripts\\setup.ps1 çalıştırın (Python 3.11+ ve .venv oluşturur).",
    )


def _requirements_package_names(requirements_path: Path) -> list[str]:
    names: list[str] = []
    for raw_line in requirements_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        pkg = re.split(r"[<>=!~;\[\s]", line, maxsplit=1)[0].strip()
        if pkg:
            names.append(pkg)
    return names


def check_requirements(
    requirements_path: Path | None = None,
    import_module: Callable[[str], Any] = importlib.import_module,
) -> CheckResult:
    """`requirements.txt` paketleri içe aktarılabiliyor mu?"""
    req_path = requirements_path or (ROOT_DIR / "requirements.txt")
    if not req_path.exists():
        return CheckResult(
            "Bağımlılıklar",
            "warn",
            "requirements.txt bulunamadı",
            "Depo kökünde requirements.txt olduğundan emin olun.",
        )
    packages = _requirements_package_names(req_path)
    if not packages:
        return CheckResult("Bağımlılıklar", "ok", "requirements.txt boş")
    missing: list[str] = []
    for pkg in packages:
        module_name = IMPORT_NAME_MAP.get(pkg.lower(), pkg.replace("-", "_"))
        try:
            import_module(module_name)
        except Exception:
            missing.append(pkg)
    if missing:
        return CheckResult(
            "Bağımlılıklar",
            "fail",
            f"İçe aktarılamayan paket(ler): {', '.join(missing)}",
            ".venv\\Scripts\\python.exe -m pip install -r requirements.txt",
        )
    return CheckResult("Bağımlılıklar", "ok", f"{len(packages)} paket içe aktarılabiliyor")


def check_agy(
    offline: bool = False,
    find_agy: Callable[[], str] = find_agy_executable,
    check_session: Callable[[], tuple[bool, str]] = check_agy_session,
) -> CheckResult:
    """`agy` bulundu mu ve oturum açık mı?"""
    try:
        agy_path = find_agy()
    except Exception:
        return CheckResult(
            "Antigravity CLI",
            "fail",
            "`agy` komutu bulunamadı",
            "Antigravity CLI kurun, ardından bir PowerShell'de `agy login` çalıştırın.",
        )
    if offline:
        return CheckResult(
            "Antigravity CLI",
            "warn",
            f"agy bulundu ({agy_path}); oturum kontrolü atlandı (offline)",
            "Tam kontrol için `python src/manage.py doctor` çalıştırın.",
        )
    try:
        ok, _detail = check_session()
    except Exception as exc:
        return CheckResult(
            "Antigravity CLI",
            "fail",
            f"agy oturum kontrolü başarısız ({type(exc).__name__})",
            "agy login",
        )
    if ok:
        return CheckResult("Antigravity CLI", "ok", f"agy bulundu ve oturum açık ({agy_path})")
    return CheckResult(
        "Antigravity CLI",
        "fail",
        "agy bulundu ama oturum açık değil",
        "agy login",
    )


def check_env_telegram(env_path: Path | None = None) -> CheckResult:
    """`.env` içinde Telegram token ve chat ID dolu mu?"""
    path = env_path or (ROOT_DIR / ".env")
    if not path.exists():
        return CheckResult(
            "Telegram ayarları",
            "warn",
            ".env dosyası bulunamadı",
            "scripts\\setup.ps1 çalıştırın veya src/setup_wizard.py ile Telegram'ı bağlayın.",
        )
    values = parse_env_file(path)
    missing = [k for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID") if not values.get(k, "").strip()]
    if missing:
        return CheckResult(
            "Telegram ayarları",
            "warn",
            f".env içinde eksik: {', '.join(missing)}",
            ".venv\\Scripts\\python.exe src\\setup_wizard.py veya .env dosyasını elle doldurun.",
        )
    return CheckResult("Telegram ayarları", "ok", "TELEGRAM_BOT_TOKEN ve TELEGRAM_CHAT_ID dolu")


def check_telegram_token(
    env_path: Path | None = None,
    http_get: Callable[..., Any] = requests.get,
    offline: bool = False,
    token: str | None = None,
) -> CheckResult:
    """Telegram token'ı `getMe` ile doğrular. Token asla çıktıya yazılmaz."""
    if token is None:
        path = env_path or (ROOT_DIR / ".env")
        token = parse_env_file(path).get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        return CheckResult(
            "Telegram token",
            "warn",
            "Token yok; doğrulanamadı",
            ".env içine TELEGRAM_BOT_TOKEN ekleyin.",
        )
    if offline:
        return CheckResult("Telegram token", "warn", "Token doğrulaması atlandı (offline)")
    url = f"{TELEGRAM_API_BASE}/bot{token}/getMe"
    try:
        resp = http_get(url, timeout=10)
    except Exception as exc:
        return CheckResult(
            "Telegram token",
            "warn",
            f"Telegram API'ye ulaşılamadı ({type(exc).__name__})",
            "İnternet bağlantısını kontrol edin.",
        )
    body: Any = {}
    try:
        body = resp.json()
    except Exception:
        body = {}
    if _resp_ok(resp) and isinstance(body, dict) and body.get("ok", True) is not False:
        result = body.get("result") if isinstance(body.get("result"), dict) else {}
        username = str(result.get("username") or "")
        label = f"@{username}" if username else "geçerli"
        return CheckResult("Telegram token", "ok", f"Token geçerli ({label})")
    status = getattr(resp, "status_code", "?")
    return CheckResult(
        "Telegram token",
        "fail",
        _scrub(f"Telegram token geçersiz (HTTP {status})", token),
        "BotFather'dan token'ı yeniden alın veya setup sihirbazını çalıştırın.",
    )


def is_placeholder_profile(profile: str) -> bool:
    """Okuyucu profili hâlâ şablon yer tutucusu mu?"""
    lowered = (profile or "").lower()
    return any(marker in lowered for marker in PLACEHOLDER_MARKERS)


def check_global_config(config_path: Path | None = None) -> CheckResult:
    """`config/global.yaml` okunuyor mu ve reader_profile doldurulmuş mu?"""
    path = config_path or (CONFIG_DIR / "global.yaml")
    if not path.exists():
        return CheckResult(
            "Küresel ayarlar",
            "fail",
            "config/global.yaml bulunamadı",
            "Depodaki config/global.yaml dosyasını geri yükleyin.",
        )
    try:
        data = load_yaml(path)
    except Exception as exc:
        return CheckResult(
            "Küresel ayarlar",
            "fail",
            f"config/global.yaml okunamadı ({type(exc).__name__})",
            "YAML sözdizimini kontrol edin.",
        )
    if not data:
        return CheckResult(
            "Küresel ayarlar",
            "fail",
            "config/global.yaml boş veya geçersiz",
            "config/global.yaml içeriğini kontrol edin.",
        )
    profile = str(data.get("reader_profile") or "")
    if not profile.strip():
        return CheckResult(
            "Küresel ayarlar",
            "warn",
            "reader_profile boş",
            ".venv\\Scripts\\python.exe src\\setup_wizard.py ile okuyucu profilini doldurun.",
        )
    if is_placeholder_profile(profile):
        return CheckResult(
            "Küresel ayarlar",
            "warn",
            "reader_profile hâlâ yer tutucu",
            ".venv\\Scripts\\python.exe src\\setup_wizard.py ile kendini 1-2 cümleyle tanıt.",
        )
    return CheckResult("Küresel ayarlar", "ok", "config/global.yaml okunuyor, reader_profile dolu")


def _module_has_open_source(mod: dict[str, Any]) -> bool:
    sources = mod.get("sources")
    if not isinstance(sources, dict):
        return False
    for cfg in sources.values():
        if isinstance(cfg, dict) and bool(cfg.get("enabled")):
            return True
    return False


def check_active_modules(modules: list[dict[str, Any]] | None = None) -> CheckResult:
    """En az bir aktif modül var mı?"""
    mods = modules if modules is not None else load_all_modules(include_archived=False)
    active = [m for m in mods if m.get("enabled")]
    if not active:
        return CheckResult(
            "Aktif modüller",
            "fail",
            "Aktif modül yok",
            ".venv\\Scripts\\python.exe src\\manage.py enable example-ai-trends veya catalog komutunu kullanın.",
        )
    names = ", ".join(str(m.get("id") or m.get("name") or "?") for m in active)
    return CheckResult("Aktif modüller", "ok", f"{len(active)} aktif modül: {names}")


def check_module_sources(modules: list[dict[str, Any]] | None = None) -> CheckResult:
    """Her aktif modülde en az bir açık kaynak var mı?"""
    mods = modules if modules is not None else load_all_modules(include_archived=False)
    active = [m for m in mods if m.get("enabled")]
    if not active:
        return CheckResult("Modül kaynakları", "warn", "Kontrol edilecek aktif modül yok")
    bad = [str(m.get("id") or "?") for m in active if not _module_has_open_source(m)]
    if bad:
        return CheckResult(
            "Modül kaynakları",
            "fail",
            f"Açık kaynağı olmayan aktif modül(ler): {', '.join(bad)}",
            "modules/<id>.yaml içinde en az bir kaynağı `enabled: true` yapın.",
        )
    return CheckResult("Modül kaynakları", "ok", f"{len(active)} aktif modülde açık kaynak var")


def check_source_reachability(
    http_get: Callable[..., Any] = requests.get,
    offline: bool = False,
    urls: list[str] | tuple[str, ...] | None = None,
) -> CheckResult:
    """Temel veri kaynaklarına erişilebiliyor mu (10 sn zaman aşımı)?"""
    if offline:
        return CheckResult("Veri kaynakları", "warn", "Atlandı (offline)")
    targets = list(urls if urls is not None else BASIC_SOURCE_URLS)
    failed: list[str] = []
    for url in targets:
        try:
            resp = http_get(url, timeout=10)
        except Exception:
            failed.append(url)
            continue
        if not _resp_ok(resp):
            failed.append(url)
    if failed:
        return CheckResult(
            "Veri kaynakları",
            "warn",
            f"Erişilemeyen kaynak(lar): {', '.join(failed)}",
            "İnternet bağlantısını ve güvenlik duvarını kontrol edin.",
        )
    return CheckResult("Veri kaynakları", "ok", f"{len(targets)} temel kaynağa erişildi")


def check_brain_writable(
    brain_dir: Path | None = None,
    access: Callable[[Path, int], bool] = os.access,
) -> CheckResult:
    """`brain/` klasörü yazılabilir mi?"""
    target = Path(brain_dir or BRAIN_DIR)
    if not target.exists():
        return CheckResult(
            "Kasa klasörü",
            "warn",
            f"brain/ klasörü yok: {target}",
            ".venv\\Scripts\\python.exe src\\manage.py list çalıştırın (klasörleri oluşturur).",
        )
    if access(target, os.W_OK):
        return CheckResult("Kasa klasörü", "ok", f"brain/ yazılabilir: {target}")
    return CheckResult(
        "Kasa klasörü",
        "fail",
        f"brain/ klasörüne yazılamıyor: {target}",
        "Klasör izinlerini kontrol edin.",
    )


def check_scheduled_tasks(
    run: Callable[..., Any] = subprocess.run,
    task_names: tuple[str, ...] | list[str] = SCHEDULED_TASKS,
) -> CheckResult:
    """Zamanlanmış Windows görevleri kayıtlı ve etkin mi?"""
    missing: list[str] = []
    disabled: list[str] = []
    states: dict[str, str] = {}
    for name in task_names:
        cmd = [
            "powershell",
            "-NoProfile",
            "-Command",
            f"Get-ScheduledTask -TaskName {name} | Select -Expand State",
        ]
        try:
            proc = run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=20,
            )
        except Exception:
            return CheckResult(
                "Zamanlanmış görevler",
                "warn",
                "Zamanlanmış görevler sorgulanamadı",
                "Bir PowerShell'de `Get-ScheduledTask` komutunu elle deneyin.",
            )
        output = (getattr(proc, "stdout", "") or "").strip()
        returncode = getattr(proc, "returncode", 0)
        if returncode != 0 or not output or "No MSFT_ScheduledTask" in output:
            missing.append(name)
            continue
        state = output.splitlines()[0].strip()
        states[name] = state
        if state.lower() == "disabled":
            disabled.append(name)
    if not missing and not disabled:
        summary = ", ".join(f"{n}={states.get(n, '?')}" for n in task_names)
        return CheckResult("Zamanlanmış görevler", "ok", f"{len(task_names)} görev kayıtlı ({summary})")
    parts: list[str] = []
    if missing:
        parts.append(f"Eksik: {', '.join(missing)}")
    if disabled:
        parts.append(f"Devre dışı: {', '.join(disabled)}")
    return CheckResult(
        "Zamanlanmış görevler",
        "warn",
        "; ".join(parts),
        "Kurulum: powershell -ExecutionPolicy Bypass -File scripts\\install_task_scheduler.ps1 "
        "ve scripts\\install_author_listener.ps1",
    )


def _is_pid_alive(pid: int) -> bool:
    """PID'nin canlı olup olmadığını kontrol eder (Windows: OpenProcess/GetExitCodeProcess)."""
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32
            process_query_limited_information = 0x1000
            handle = kernel32.OpenProcess(process_query_limited_information, False, int(pid))
            if not handle:
                return False
            try:
                exit_code = ctypes.c_ulong()
                if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                    return False
                return int(exit_code.value) == STILL_ACTIVE
            finally:
                kernel32.CloseHandle(handle)
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _query_task_state(name: str, run: Callable[..., Any]) -> str:
    """`Get-ScheduledTask` ile bir görevin durumunu döndürür; bulunamazsa boş string."""
    cmd = [
        "powershell",
        "-NoProfile",
        "-Command",
        f"Get-ScheduledTask -TaskName {name} | Select -Expand State",
    ]
    try:
        proc = run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
    except Exception:
        return ""
    output = (getattr(proc, "stdout", "") or "").strip()
    returncode = getattr(proc, "returncode", 0)
    if returncode != 0 or not output or "No MSFT_ScheduledTask" in output:
        return ""
    return output.splitlines()[0].strip()


def check_listener_process(
    pid_path: Path | None = None,
    is_alive: Callable[[int], bool] | None = None,
    run: Callable[..., Any] | None = None,
    task_name: str = LISTENER_TASK_NAME,
) -> CheckResult:
    """`state/listener.pid` içindeki süreç ya da zamanlanmış dinleyici görevi çalışıyor mu?"""
    path = pid_path or (STATE_DIR / "listener.pid")
    hint = "Dinleyiciyi kurmak için scripts\\install_author_listener.ps1 çalıştırın."
    if not path.exists():
        task_state = _query_task_state(task_name, run or subprocess.run)
        if task_state.lower() == "running":
            return CheckResult(
                "Telegram dinleyicisi",
                "ok",
                f"{task_name} görevi çalışıyor (pid dosyası henüz yok)",
            )
        return CheckResult("Telegram dinleyicisi", "warn", "state/listener.pid yok (dinleyici çalışmıyor)", hint)
    try:
        raw = path.read_text(encoding="utf-8", errors="replace").strip()
        pid = int(raw.splitlines()[0].strip())
    except Exception:
        return CheckResult("Telegram dinleyicisi", "warn", "state/listener.pid okunamadı", hint)
    alive_fn = is_alive or _is_pid_alive
    try:
        alive = bool(alive_fn(pid))
    except Exception:
        alive = False
    if alive:
        return CheckResult("Telegram dinleyicisi", "ok", f"Dinleyici çalışıyor (PID {pid})")
    return CheckResult("Telegram dinleyicisi", "warn", f"Dinleyici çalışmıyor (PID {pid} canlı değil)", hint)


def _is_local_path(value: str) -> bool:
    if re.match(r"^[A-Za-z]:[\\/]", value):
        return True
    return value.startswith(("\\\\", "/", "."))


def check_rclone(
    global_cfg: dict[str, Any] | None = None,
    which: Callable[[str], str | None] = shutil.which,
    local_appdata: Path | None = None,
    access: Callable[[Path, int], bool] = os.access,
) -> CheckResult:
    """`rclone_remote` yapılandırması ve hedef erişilebilirliği."""
    cfg = global_cfg if global_cfg is not None else load_global_config()
    remote = str(cfg.get("rclone_remote") or "").strip()
    if not remote:
        return CheckResult(
            "rclone / NotebookLM",
            "warn",
            "rclone_remote boş — NotebookLM eşitlemesi kapalı",
            ".venv\\Scripts\\python.exe src\\setup_wizard.py ile Google Drive klasörünü bağlayın veya config/global.yaml içinde rclone_remote doldurun.",
        )
    if _is_local_path(remote):
        target = Path(remote)
        if not target.exists():
            return CheckResult(
                "rclone / NotebookLM",
                "warn",
                f"Yerel Drive yolu bulunamadı: {remote}",
                "Google Drive masaüstü uygulaması açık ve oturum açık mı?",
            )
        if not access(target, os.W_OK):
            return CheckResult(
                "rclone / NotebookLM",
                "fail",
                f"Yerel Drive yoluna yazılamıyor: {remote}",
                "Klasör izinlerini kontrol edin.",
            )
        return CheckResult("rclone / NotebookLM", "ok", f"Yerel Drive hedefi yazılabilir: {remote}")
    rclone_exe = which("rclone")
    if not rclone_exe:
        base = local_appdata or (Path.home() / "AppData" / "Local")
        winget_rclone = Path(base) / "Microsoft" / "WinGet" / "Links" / "rclone.exe"
        if winget_rclone.exists():
            rclone_exe = str(winget_rclone)
    if rclone_exe:
        return CheckResult("rclone / NotebookLM", "ok", f"Uzak hedef: {remote} (rclone bulundu)")
    return CheckResult(
        "rclone / NotebookLM",
        "warn",
        f"Uzak hedef tanımlı ({remote}) ama rclone.exe bulunamadı",
        "winget install Rclone.Rclone",
    )


def run_all(
    offline: bool = False,
    *,
    http_get: Callable[..., Any] = requests.get,
    run: Callable[..., Any] = subprocess.run,
    find_agy: Callable[[], str] = find_agy_executable,
    check_session: Callable[[], tuple[bool, str]] = check_agy_session,
    which: Callable[[str], str | None] = shutil.which,
    modules: list[dict[str, Any]] | None = None,
    env_path: Path | None = None,
    config_path: Path | None = None,
    brain_dir: Path | None = None,
    pid_path: Path | None = None,
    requirements_path: Path | None = None,
    venv_python: Path | None = None,
    is_alive: Callable[[int], bool] | None = None,
) -> list[CheckResult]:
    """Tüm sağlık kontrollerini çalıştırır. `offline=True` ağ kontrollerini atlar."""
    mods = modules if modules is not None else load_all_modules(include_archived=False)
    cfg_path = config_path or (CONFIG_DIR / "global.yaml")
    results = [
        check_python_version(),
        check_venv(venv_python),
        check_requirements(requirements_path),
        check_agy(offline=offline, find_agy=find_agy, check_session=check_session),
        check_env_telegram(env_path),
        check_telegram_token(env_path=env_path, http_get=http_get, offline=offline),
        check_global_config(cfg_path),
        check_active_modules(mods),
        check_module_sources(mods),
        check_source_reachability(http_get=http_get, offline=offline),
        check_brain_writable(brain_dir),
        check_scheduled_tasks(run=run),
        check_listener_process(pid_path=pid_path, is_alive=is_alive, run=run),
        check_rclone(which=which),
    ]
    return results


def format_results(results: list[CheckResult]) -> str:
    """Kontrol sonuçlarını emoji + mesaj + girintili ipucu ve özet olarak biçimlendirir."""
    lines: list[str] = []
    for res in results:
        icon = STATUS_ICONS.get(res.status, "?")
        lines.append(f"{icon} {res.name} — {res.message}")
        if res.hint:
            lines.append(f"   → {res.hint}")
    ok = sum(1 for r in results if r.status == "ok")
    warn = sum(1 for r in results if r.status == "warn")
    fail = sum(1 for r in results if r.status == "fail")
    lines.append("")
    lines.append(f"Özet: {ok} tamam, {warn} uyarı, {fail} hata")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    parser = argparse.ArgumentParser(description="Modüler 2. Beyin sağlık kontrolü")
    parser.add_argument("--offline", action="store_true", help="Ağ kontrollerini atla")
    args = parser.parse_args(argv)
    results = run_all(offline=args.offline)
    print(format_results(results))
    return 1 if any(r.status == "fail" for r in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
