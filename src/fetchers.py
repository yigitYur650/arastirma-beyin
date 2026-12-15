"""Dinamik çoklu kaynak orkestratörü (`src/fetchers.py`).

Tüm veri kaynakları `src/sources/` altındaki tak-çıkar eklentilerden
otomatik keşfedilir (`discover_sources()`). Yeni bir kaynak eklemek için
`src/sources/_template.py` şablonunu kopyalamanız yeterlidir.
"""

from __future__ import annotations

import re
from typing import Any

from .db import SeenDatabase
from .sources import discover_sources
from .sources.base import FetchContext, make_session
from .utils import DATA_RAW_DIR, STATE_DIR, save_json

DEFAULT_BYPASS_SOURCES = {"yc_rfs", "arxiv", "openalex", "semantic_scholar"}


def _compile_keyword_patterns(keywords: list[str] | str | None) -> list[re.Pattern[str]]:
    if isinstance(keywords, str):
        raw_list = [keywords]
    elif isinstance(keywords, list):
        raw_list = [str(k) for k in keywords]
    else:
        raw_list = []

    patterns: list[re.Pattern[str]] = []
    for kw in raw_list:
        cleaned = kw.lower().strip()
        if not cleaned:
            continue
        # Kelime sınırı eşleşmesi ('crypto' -> 'cryptography' veya 'yc' -> 'policy' yanlış eşleşmesini önler)
        patterns.append(re.compile(r"(?<!\w)" + re.escape(cleaned) + r"(?!\w)"))
    return patterns


def filter_items_by_keywords(
    items: list[dict[str, Any]],
    focus_keywords: list[str],
    exclude_keywords: list[str],
    bypass_sources: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Öğeleri `exclude_keywords` ile eler ve `focus_keywords` eşleşmesine göre puanlar."""
    focus_patterns = _compile_keyword_patterns(focus_keywords)
    exclude_patterns = _compile_keyword_patterns(exclude_keywords)
    bypass = bypass_sources if bypass_sources is not None else DEFAULT_BYPASS_SOURCES

    filtered: list[dict[str, Any]] = []
    for item in items:
        haystack = " ".join(
            [
                str(item.get("title") or ""),
                str(item.get("summary") or ""),
                str(item.get("extracted_text") or ""),
            ]
        ).lower()

        if any(rx.search(haystack) for rx in exclude_patterns):
            continue

        hits = sum(1 for rx in focus_patterns if rx.search(haystack))
        source_type = str(item.get("source_type") or "")
        base_source = source_type.split(":", 1)[0]
        if focus_patterns and hits == 0 and source_type not in bypass and base_source not in bypass:
            continue

        enriched = dict(item)
        enriched["keyword_hits"] = hits
        filtered.append(enriched)

    return filtered


def fetch_module_sources(
    module_cfg: dict[str, Any],
    global_cfg: dict[str, Any],
    db: SeenDatabase,
    week: str,
    dry_run: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    """Bir modülün tüm etkin kaynak eklentilerini çalıştırır, filtreler, tekilleştirir ve kaydeder."""
    module_id = module_cfg["id"]
    sources_cfg = module_cfg.get("sources") or {}
    max_items = 3 if dry_run else int(global_cfg.get("max_items_per_source", 15))
    max_pdfs = 2 if dry_run else int(global_cfg.get("arxiv_pdf_max_papers", 5))

    registry = discover_sources()
    ctx = FetchContext(
        session=make_session(),
        max_items=max_items,
        max_pdfs=max_pdfs,
        state_dir=STATE_DIR,
        data_raw_dir=DATA_RAW_DIR,
        module_id=module_id,
        week=week,
        dry_run=dry_run,
        force=force,
    )

    collected: list[dict[str, Any]] = []
    for source_name, cfg in sources_cfg.items():
        if not isinstance(cfg, dict) or not cfg.get("enabled"):
            continue
        plugin = registry.get(source_name)
        if not plugin:
            print(
                f"  [WARN] Bilinmeyen kaynak eklentisi: '{source_name}' "
                f"(src/sources/{source_name}.py bulunamadı)."
            )
            continue
        try:
            fetched = plugin["fetch"](cfg, ctx)
            if isinstance(fetched, list):
                collected.extend(fetched)
        except Exception as exc:
            print(f"  [WARN] Kaynak eklentisi hatası ({source_name}): {exc}")

    bypass_sources = {
        name for name, meta in registry.items() if meta.get("bypass_keyword_filter")
    } or DEFAULT_BYPASS_SOURCES

    pre_filtered = filter_items_by_keywords(
        collected,
        module_cfg.get("focus_keywords") or [],
        module_cfg.get("exclude_keywords") or [],
        bypass_sources=bypass_sources,
    )
    deduped, stats = db.deduplicate_and_boost(
        pre_filtered, module_id=module_id, week=week, force=force or dry_run
    )

    raw_payload = {
        "module_id": module_id,
        "week": week,
        "dry_run": dry_run,
        "stats": {
            "fetched_total": len(collected),
            "after_keyword_filter": len(pre_filtered),
            **stats,
        },
        "items": deduped,
    }
    suffix = "_dryrun" if dry_run else ""
    save_json(DATA_RAW_DIR / f"{week}_{module_id}{suffix}.json", raw_payload)
    return raw_payload
