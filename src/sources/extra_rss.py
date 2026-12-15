"""Modüle özel ek RSS/Atom beslemeleri."""

from __future__ import annotations

import datetime as dt
from typing import Any

import feedparser
from bs4 import BeautifulSoup

from .base import REQUEST_TIMEOUT, FetchContext, clean_whitespace

SOURCE_NAME = "extra_rss"
DESCRIPTION = "Özel RSS/Atom akış listesi"
BYPASS_KEYWORD_FILTER = False


def _format_entry_date(entry: Any) -> str:
    parsed_tm = getattr(entry, "published_parsed", None) or getattr(entry, "updated_parsed", None)
    if parsed_tm:
        try:
            return dt.date(parsed_tm.tm_year, parsed_tm.tm_mon, parsed_tm.tm_mday).isoformat()
        except Exception:
            pass
    return str(getattr(entry, "published", "") or getattr(entry, "updated", ""))[:10]


def fetch(source_cfg: dict[str, Any], ctx: FetchContext) -> list[dict[str, Any]]:
    """Modüle özel ek RSS/Atom akışlarını çeker."""
    if not source_cfg.get("enabled"):
        return []
    urls = source_cfg.get("urls") or []
    items: list[dict[str, Any]] = []
    per_feed = max(2, ctx.max_items // max(1, len(urls)))

    for url in urls:
        try:
            resp = ctx.session.get(url, timeout=REQUEST_TIMEOUT)
            resp.raise_for_status()
            parsed = feedparser.parse(resp.text)
            for entry in parsed.entries[:per_feed]:
                title = clean_whitespace(getattr(entry, "title", ""))
                link = getattr(entry, "link", "")
                raw_sum = getattr(entry, "summary", "") or getattr(entry, "description", "") or ""
                clean_sum = BeautifulSoup(raw_sum, "html.parser").get_text(" ", strip=True)
                if title:
                    items.append(
                        {
                            "source_type": SOURCE_NAME,
                            "title": title,
                            "url": link,
                            "published_at": _format_entry_date(entry),
                            "summary": clean_sum[:900],
                            "points": 0,
                        }
                    )
        except Exception as exc:
            print(f"  [WARN] Extra RSS hatası ({url}): {exc}")
    return items[: ctx.max_items]
