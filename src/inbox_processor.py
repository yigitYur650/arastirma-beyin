"""Kullanıcı notları/PDF'leri (`brain/inbox/`) işleyicisi."""

from __future__ import annotations

import logging
import shutil
from pathlib import Path
from typing import Any, Callable

from pypdf import PdfReader

from .agy_client import call_agy
from .utils import INBOX_DIR, INBOX_PROCESSED_DIR, read_text

logging.getLogger("pypdf").setLevel(logging.ERROR)

SUPPORTED_EXTENSIONS = {".md", ".txt", ".pdf"}


def _extract_inbox_file_text(path: Path) -> tuple[str, str]:
    """Dosya metnini ve varsa hata mesajını `(metin, hata)` olarak döndürür."""
    ext = path.suffix.lower()
    if ext in (".md", ".txt"):
        return read_text(path), ""
    if ext == ".pdf":
        try:
            reader = PdfReader(str(path))
            pages = [p.extract_text() or "" for p in reader.pages[:12]]
            return "\n".join(pages), ""
        except Exception as exc:
            return "", str(exc)
    return "", "desteklenmeyen dosya uzantısı"


def process_inbox(
    active_modules: list[dict[str, Any]],
    week: str,
    agy_cfg: dict[str, Any],
    dry_run: bool = False,
    processed_files: set[str] | None = None,
    on_file_processed: Callable[[str, str, dict[str, Any]], None] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """`brain/inbox/` içindeki dosyaları okur, `agy -p` ile modüle eşler ve `_processed/` altına taşır."""
    INBOX_DIR.mkdir(parents=True, exist_ok=True)
    INBOX_PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    routed: dict[str, list[dict[str, Any]]] = {m["id"]: [] for m in active_modules}
    if not active_modules:
        return routed

    files = [
        p
        for p in sorted(INBOX_DIR.iterdir())
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS and not p.name.startswith(".")
    ]
    if not files:
        return routed

    module_catalog = "\n".join(
        f"- id: `{m['id']}` | ad: {m.get('name', m['id'])} | odak: {', '.join((m.get('focus_keywords') or [])[:8])}"
        for m in active_modules
    )
    already_done = processed_files or set()

    for path in files:
        if path.name in already_done:
            continue

        content, err = _extract_inbox_file_text(path)
        content = content.strip()
        if err:
            print(f"  [WARN] Inbox dosyası okunamadı ve atlandı ({path.name}): {err}")
            continue
        if not content:
            print(f"  [WARN] Inbox dosyası boş veya metin çıkarılamadı ({path.name}); atlandı.")
            continue

        prompt = (
            "Aşağıdaki kullanıcı gelen kutusu (inbox) notunu/belgesini incele ve aktif araştırma "
            "modüllerinden EN UYGUN olan birine yönlendir.\n\n"
            f"Aktif Modüller:\n{module_catalog}\n\n"
            f"Dosya Adı: {path.name}\n"
            f"İçerik:\n{content[:9000]}\n\n"
            "Yalnızca şu JSON şemasıyla yanıt ver (ek metin yazma):\n"
            "{\n"
            '  "module_id": "en uygun modül id",\n'
            '  "title": "kısa Türkçe başlık",\n'
            '  "summary": "2-4 cümlelik Türkçe özet ve dış dünyayla ilişkilendirme hipotezi",\n'
            '  "key_points": ["madde 1", "madde 2"],\n'
            '  "urls": ["varsa metindeki URL veya DOI"]\n'
            "}"
        )

        result = call_agy(
            prompt=prompt,
            expect_json=True,
            enable_web_search=False,
            timeout=int(agy_cfg.get("agy_timeout_seconds", 180)),
            model=str(agy_cfg.get("agy_model", "")),
            effort=str(agy_cfg.get("agy_effort", "medium")),
        )

        target_id = str(result.get("module_id") or "").strip() if isinstance(result, dict) else ""
        if target_id not in routed:
            target_id = active_modules[0]["id"]

        title = str(result.get("title") or path.stem) if isinstance(result, dict) else path.stem
        summary = str(result.get("summary") or content[:500]) if isinstance(result, dict) else content[:500]
        key_points = result.get("key_points") if isinstance(result, dict) and isinstance(result.get("key_points"), list) else []
        urls = result.get("urls") if isinstance(result, dict) and isinstance(result.get("urls"), list) else []

        dest = INBOX_PROCESSED_DIR / f"{week}_{path.name}"
        if dest.exists():
            dest = INBOX_PROCESSED_DIR / f"{week}_{path.stem}_{int(path.stat().st_mtime)}{path.suffix}"

        inbox_item = {
            "source_type": "inbox",
            "is_inbox": True,
            "signal_badge": "[📥 KULLANICI INBOX NOTU]",
            "filename": path.name,
            "title": title,
            "url": urls[0] if urls else f"brain/inbox/_processed/{dest.name}",
            "published_at": week,
            "summary": summary,
            "key_points": key_points,
            "raw_excerpt": content[:2000],
        }
        routed[target_id].append(inbox_item)

        if dry_run:
            print(f"  [DRY-RUN INBOX] '{path.name}' -> '{target_id}' eşlendi (dosya taşınmadı).")
        else:
            shutil.move(str(path), str(dest))
            print(f"  [INBOX] '{path.name}' -> '{target_id}' modülüne eşlendi ve _processed/{dest.name} altına taşındı.")

        if on_file_processed:
            on_file_processed(path.name, target_id, inbox_item)

    return routed
