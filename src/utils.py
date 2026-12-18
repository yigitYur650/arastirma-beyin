"""Ortak dosya G/Ç, tarih, URL normalizasyon ve konfigürasyon yardımcıları."""

from __future__ import annotations

import datetime as dt
import json
import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import yaml

ROOT_DIR = Path(__file__).resolve().parent.parent
MODULES_DIR = ROOT_DIR / "modules"
COMMUNITY_MODULES_DIR = MODULES_DIR / "community"
ARCHIVED_MODULES_DIR = MODULES_DIR / "_archived"
CONFIG_DIR = ROOT_DIR / "config"
# Kasa kökü: `SECOND_BRAIN_DIR` ortam değişkeni tanımlıysa orası kullanılır
# (dry-run izolasyonu için), değilse gerçek Obsidian kasası `ROOT_DIR/brain`.
# Bu değer import anında çözülür; aşağıdaki tüm sabitler BRAIN_DIR'den türer.
SECOND_BRAIN_DIR = os.environ.get("SECOND_BRAIN_DIR")
BRAIN_DIR = Path(SECOND_BRAIN_DIR) if SECOND_BRAIN_DIR else ROOT_DIR / "brain"
INBOX_DIR = BRAIN_DIR / "inbox"
INBOX_PROCESSED_DIR = INBOX_DIR / "_processed"
CROSS_SYNTHESIS_DIR = BRAIN_DIR / "_cross_synthesis"
CONCEPTS_DIR = BRAIN_DIR / "_kavramlar"
DATA_RAW_DIR = ROOT_DIR / "data" / "raw"

TR_MONTHS = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"]
STATE_DIR = ROOT_DIR / "state"
LOGS_DIR = ROOT_DIR / "logs"

TRACKING_QUERY_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "ref",
    "source",
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
}

ARXIV_RE = re.compile(r"(?:arxiv\.org/(?:abs|pdf)/|arxiv:)(\d{4}\.\d{4,5})(?:v\d+)?", re.IGNORECASE)
DOI_RE = re.compile(r"(?:https?://(?:dx\.)?doi\.org/|doi:\s*)?(10\.\d{4,9}/[^\s\"'<>\]\)]+)", re.IGNORECASE)
WINDOWS_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
    "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
}


def ensure_dirs() -> None:
    """Projenin temel çalışma klasörlerini oluşturur."""
    for folder in (
        MODULES_DIR,
        COMMUNITY_MODULES_DIR,
        ARCHIVED_MODULES_DIR,
        CONFIG_DIR,
        BRAIN_DIR,
        INBOX_DIR,
        INBOX_PROCESSED_DIR,
        CROSS_SYNTHESIS_DIR,
        CONCEPTS_DIR,
        DATA_RAW_DIR,
        STATE_DIR,
        LOGS_DIR,
    ):
        folder.mkdir(parents=True, exist_ok=True)


def get_iso_week(date_obj: dt.date | None = None) -> str:
    """YYYY-Www biçiminde ISO hafta etiketi döndürür."""
    target = date_obj or dt.date.today()
    iso_year, iso_week, _ = target.isocalendar()
    return f"{iso_year}-W{iso_week:02d}"


def iso_week_to_date(week_str: str) -> dt.date:
    """YYYY-Www etiketini o haftanın Pazartesi tarihine çevirir."""
    match = re.fullmatch(r"(\d{4})-W(\d{2})", week_str.strip())
    if not match:
        raise ValueError(f"Geçersiz ISO hafta biçimi: {week_str}")
    year, week = int(match.group(1)), int(match.group(2))
    return dt.date.fromisocalendar(year, week, 1)


def iso_week_diff(week_a: str, week_b: str) -> int:
    """İki ISO haftası arasındaki hafta farkını (week_a - week_b) döndürür."""
    days = (iso_week_to_date(week_a) - iso_week_to_date(week_b)).days
    return round(days / 7)


def read_text(path: Path) -> str:
    """Dosyayı UTF-8 olarak okur."""
    return path.read_text(encoding="utf-8", errors="replace")


def write_text(path: Path, content: str) -> None:
    """Dosyayı UTF-8 (LF) olarak yazar."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")


def load_yaml(path: Path) -> dict[str, Any]:
    """YAML dosyasını UTF-8 ile yükler."""
    if not path.exists():
        return {}
    data = yaml.safe_load(read_text(path))
    return data if isinstance(data, dict) else {}


def save_yaml(path: Path, data: dict[str, Any]) -> None:
    """Sözlüğü okunabilir UTF-8 YAML olarak kaydeder."""
    dumped = yaml.safe_dump(
        data,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
        width=110,
    )
    write_text(path, dumped)


def load_json(path: Path, default: Any = None) -> Any:
    """JSON dosyasını UTF-8 ile okur; yoksa veya bozuksa default döndürür."""
    if not path.exists():
        return {} if default is None else default
    try:
        return json.loads(read_text(path))
    except json.JSONDecodeError:
        return {} if default is None else default


def save_json(path: Path, data: Any) -> None:
    """Veriyi UTF-8 JSON olarak kaydeder."""
    write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def normalize_url(url: str) -> str:
    """URL içindeki takip parametrelerini ve gereksiz son eğik çizgiyi temizler."""
    if not url:
        return ""
    raw = url.strip()
    if not raw:
        return ""
    parsed = urlparse(raw)
    scheme = (parsed.scheme or "https").lower()
    netloc = parsed.netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    path = parsed.path.rstrip("/") or ""
    if "arxiv.org" in netloc and path.startswith("/pdf/"):
        path = "/abs/" + path[len("/pdf/"):].removesuffix(".pdf")
    clean_query = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in TRACKING_QUERY_PARAMS
    ]
    return urlunparse((scheme, netloc, path, "", urlencode(clean_query), ""))


def extract_arxiv_id(text: str | None) -> str:
    """Metin veya URL içinden normalize edilmiş ArXiv kimliğini (YYMM.NNNNN) çıkarır."""
    if not text:
        return ""
    match = ARXIV_RE.search(text)
    return match.group(1) if match else ""


def extract_doi(text: str | None) -> str:
    """Metin veya URL içinden küçük harfli DOI çıkarır."""
    if not text:
        return ""
    match = DOI_RE.search(text)
    if not match:
        return ""
    return match.group(1).rstrip(".,;)").lower()


def title_fingerprint(title: str) -> str:
    """Başlık eşleştirmesi için noktalama ve boşluklardan arındırılmış parmak izi üretir."""
    if not title:
        return ""
    lowered = title.replace("İ", "i").replace("I", "ı").lower()
    cleaned = re.sub(r"[^a-z0-9çğıöşü]+", " ", lowered)
    tokens = [tok for tok in cleaned.split() if len(tok) > 1]
    return " ".join(tokens[:16])


def slugify(text: str) -> str:
    """Modül veya dosya adı için ASCII URL dostu slug üretir."""
    tr_map = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
    ascii_text = text.translate(tr_map).lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    return slug or "custom-module"


def count_words(text: str) -> int:
    """Metindeki yaklaşık kelime sayısını döndürür."""
    return len(re.findall(r"\S+", text or ""))


def sanitize_filename(name: str, max_len: int = 72) -> str:
    """Windows ve Obsidian kurallarına uygun, Türkçe karakterleri koruyan okunaklı ad döndürür."""
    cleaned = re.sub(r'[<>:"/\\|?*\[\]#^\x00-\x1f]+', " ", str(name or ""))
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip(" .")
    if not cleaned or cleaned.upper() in WINDOWS_RESERVED_NAMES:
        return f"{cleaned or 'Not'}_dosya"
    return cleaned


def format_week_tr(week: str) -> str:
    """ISO haftasını Pazartesi tarihine göre okunaklı Türkçe etikete çevirir (ör. '14 Ara 2026')."""
    try:
        monday = iso_week_to_date(week)
        return f"{monday.day} {TR_MONTHS[monday.month - 1]} {monday.year}"
    except ValueError:
        return week


def living_knowledge_filename(module_cfg: dict[str, Any]) -> str:
    """Modül ana bilgi dosyası adını döndürür."""
    label = sanitize_filename(str(module_cfg.get("name") or module_cfg["id"]))
    return f"{label} - Ana Bilgi.md"


def changelog_filename(module_cfg: dict[str, Any]) -> str:
    """Modül arşiv günlüğü dosyası adını döndürür."""
    label = sanitize_filename(str(module_cfg.get("name") or module_cfg["id"]))
    return f"{label} - Arşiv Günlüğü.md"


def weekly_report_filename(module_cfg: dict[str, Any], week: str) -> str:
    """Haftalık modül raporu dosyası adını döndürür."""
    label = sanitize_filename(str(module_cfg.get("name") or module_cfg["id"]))
    return f"{format_week_tr(week)} - {label}.md"


def cross_brief_filename(week: str) -> str:
    """Haftalık çapraz sentez dosyası adını döndürür."""
    return f"{format_week_tr(week)} - Haftalık Çapraz Fırsatlar.md"


def wikilink_stem(rel_path: str | Path) -> str:
    """Obsidian wikilink için `.md` uzantısız ve `/` ayraçlı göreli yol döndürür."""
    p_str = str(rel_path).replace("\\", "/")
    return p_str[:-3] if p_str.lower().endswith(".md") else p_str


def load_global_config() -> dict[str, Any]:
    """config/global.yaml ayarlarını varsayılanlarla birleştirerek döndürür."""
    defaults: dict[str, Any] = {
        "language": "tr",
        "max_weekly_web_queries": 12,
        "living_knowledge_max_words": 1800,
        "rclone_remote": "",
        "github_repo_url": "",
        "drive_folder_url": "",
        "agy_model": "",
        "agy_effort": "medium",
        "agy_timeout_seconds": 180,
        "max_items_per_source": 15,
        "arxiv_pdf_max_papers": 5,
        "theses_window_weeks": 4,
    }
    loaded = load_yaml(CONFIG_DIR / "global.yaml")
    defaults.update({k: v for k, v in loaded.items() if v is not None})
    return defaults


def load_watchlist() -> list[dict[str, str]]:
    """config/watchlist.yaml içindeki takip konularını döndürür."""
    data = load_yaml(CONFIG_DIR / "watchlist.yaml")
    items = data.get("watchlist", [])
    if not isinstance(items, list):
        return []
    normalized: list[dict[str, str]] = []
    for entry in items:
        if isinstance(entry, str) and entry.strip():
            normalized.append({"topic": entry.strip(), "module_id": "all", "note": ""})
        elif isinstance(entry, dict) and entry.get("topic"):
            normalized.append(
                {
                    "topic": str(entry["topic"]).strip(),
                    "module_id": str(entry.get("module_id", "all")).strip() or "all",
                    "note": str(entry.get("note", "")).strip(),
                }
            )
    return normalized


def load_all_modules(include_archived: bool = False) -> list[dict[str, Any]]:
    """modules/*.yaml altındaki tüm modülleri yükler."""
    modules: list[dict[str, Any]] = []
    for path in sorted(MODULES_DIR.glob("*.yaml")):
        if path.name.startswith("_"):
            continue
        cfg = load_yaml(path)
        if not cfg:
            continue
        cfg.setdefault("id", path.stem)
        cfg["_path"] = str(path)
        cfg["_archived"] = False
        modules.append(cfg)
    if include_archived and ARCHIVED_MODULES_DIR.exists():
        for path in sorted(ARCHIVED_MODULES_DIR.glob("*.yaml")):
            cfg = load_yaml(path)
            if not cfg:
                continue
            cfg.setdefault("id", path.stem)
            cfg["_path"] = str(path)
            cfg["_archived"] = True
            modules.append(cfg)
    return modules


def load_community_modules() -> list[dict[str, Any]]:
    """modules/community/*.yaml altındaki topluluk katalog modüllerini yükler."""
    if not COMMUNITY_MODULES_DIR.exists():
        return []
    modules: list[dict[str, Any]] = []
    for path in sorted(COMMUNITY_MODULES_DIR.glob("*.yaml")):
        if path.name.startswith("_"):
            continue
        cfg = load_yaml(path)
        if not cfg:
            continue
        cfg.setdefault("id", path.stem)
        cfg["_path"] = str(path)
        modules.append(cfg)
    return modules


def ensure_module_brain_dirs(module_id: str) -> Path:
    """Bir modülün brain/<id>/ klasör yapısını oluşturur."""
    mod_dir = BRAIN_DIR / module_id
    (mod_dir / "weekly").mkdir(parents=True, exist_ok=True)
    return mod_dir
