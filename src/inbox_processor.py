"""Kullanıcı notları/PDF'leri (`brain/inbox/`) işleyicisi."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from pypdf import PdfReader

from .agy_client import call_agy
from .utils import INBOX_DIR, INBOX_PROCESSED_DIR, read_text

SUPPORTED_EXTENSIONS = {".md", ".txt", ".pdf"}


def _extract_inbox_file_text(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in (".md", ".txt"):
        return read_text(path)
    if ext == ".pdf":
        try:
            reader = PdfReader(str(path))
            pages = [p.extract_text() or "" for p in reader.pages[:12]]
            return "\n".join(pages)
        except Exception as exc:
            return f"[PDF okuma hatası ({path.name}): {exc}]"
    return ""


def process_inbox(
    active_modules: list[dict[str, Any]],
    week: str,
    agy_cfg: dict[str, Any],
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

    for path in files:
        content = _extract_inbox_file_text(path).strip()
        if not content:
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

        inbox_item = {
            "source_type": "inbox",
            "is_inbox": True,
            "signal_badge": "[📥 KULLANICI INBOX NOTU]",
            "filename": path.name,
            "title": title,
            "url": urls[0] if urls else f"brain/inbox/_processed/{week}_{path.name}",
            "published_at": week,
            "summary": summary,
            "key_points": key_points,
            "raw_excerpt": content[:2000],
        }
        routed[target_id].append(inbox_item)

        dest = INBOX_PROCESSED_DIR / f"{week}_{path.name}"
        if dest.exists():
            dest = INBOX_PROCESSED_DIR / f"{week}_{path.stem}_{int(path.stat().st_mtime)}{path.suffix}"
        shutil.move(str(path), str(dest))
        print(f"  [INBOX] '{path.name}' -> '{target_id}' modülüne eşlendi ve _processed/ altına taşındı.")

    return routed
