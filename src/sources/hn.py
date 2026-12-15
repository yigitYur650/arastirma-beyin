"""Hacker News Algolia API üzerinden öne çıkan tartışmalar."""

from __future__ import annotations

import datetime as dt
import time
from typing import Any

from .base import REQUEST_TIMEOUT, FetchContext, clean_whitespace

SOURCE_NAME = "hn"
DESCRIPTION = "Hacker News (Algolia API)"
BYPASS_KEYWORD_FILTER = False


def fetch(source_cfg: dict[str, Any], ctx: FetchContext) -> list[dict[str, Any]]:
    """Hacker News Algolia API üzerinden son dönemin öne çıkan tartışmalarını çeker."""
    if not source_cfg.get("enabled"):
        return []
    queries = source_cfg.get("queries") or [""]
    min_points = int(source_cfg["min_points"]) if source_cfg.get("min_points") is not None else 15
    days_back = int(source_cfg["days_back"]) if source_cfg.get("days_back") is not None else 7
    cutoff_ts = int((dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days_back)).timestamp())

    items: list[dict[str, Any]] = []
    per_query = max(2, ctx.max_items // max(1, len(queries)))

    for query in queries:
        params = {
            "query": query,
            "tags": "story",
            "numericFilters": f"created_at_i>{cutoff_ts},points>{min_points}",
            "hitsPerPage": per_query,
        }
        try:
            resp = ctx.session.get("https://hn.algolia.com/api/v1/search", params=params, timeout=REQUEST_TIMEOUT)
            resp.raise_for_status()
            hits = resp.json().get("hits", [])
        except Exception as exc:
            print(f"  [WARN] HN Algolia hatası ({query}): {exc}")
            continue

        for hit in hits:
            title = clean_whitespace(hit.get("title") or "")
            if not title:
                continue
            obj_id = hit.get("objectID") or ""
            hn_url = f"https://news.ycombinator.com/item?id={obj_id}" if obj_id else ""
            ext_url = hit.get("url") or hn_url
            points = int(hit.get("points") or 0)
            comments = int(hit.get("num_comments") or 0)
            items.append(
                {
                    "source_type": SOURCE_NAME,
                    "title": title,
                    "url": ext_url,
                    "external_url": ext_url,
                    "discussion_url": hn_url,
                    "published_at": str(hit.get("created_at") or "")[:10],
                    "summary": f"HN {points} puan, {comments} yorum. Tartışma: {hn_url}",
                    "points": points,
                }
            )
        time.sleep(0.2)

    return items[: ctx.max_items]
