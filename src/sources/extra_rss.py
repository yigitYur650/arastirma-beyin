"""Modüle özel ek RSS/Atom beslemeleri."""

from __future__ import annotations

from typing import Any

import feedparser
from bs4 import BeautifulSoup

from .base import REQUEST_TIMEOUT, FetchContext, clean_whitespace

SOURCE_NAME = "extra_rss"
DESCRIPTION = "Özel RSS/Atom akış listesi"
BYPASS_KEYWORD_FILTER = False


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
                raw_sum = getattr(entry, "summary", "") or ""
                clean_sum = BeautifulSoup(raw_sum, "html.parser").get_text(" ", strip=True)
                if title:
                    items.append(
                        {
                            "source_type": SOURCE_NAME,
                            "title": title,
                            "url": link,
                            "published_at": str(getattr(entry, "published", ""))[:16],
                            "summary": clean_sum[:900],
                            "points": 0,
                        }
                    )
        except Exception as exc:
            print(f"  [WARN] Extra RSS hatası ({url}): {exc}")
    return items[: ctx.max_items]
