"""Reddit subreddit RSS akışları."""

from __future__ import annotations

import datetime as dt
import time
from typing import Any

import feedparser
from bs4 import BeautifulSoup

from .base import REQUEST_TIMEOUT, FetchContext, clean_whitespace

SOURCE_NAME = "reddit_rss"
DESCRIPTION = "Reddit haftalık RSS akışları"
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
    """Belirtilen subreddit'lerin haftalık en iyi RSS akışlarını çeker."""
    if not source_cfg.get("enabled"):
        return []
    subreddits = source_cfg.get("subreddits") or []
    items: list[dict[str, Any]] = []
    per_sub = max(2, ctx.max_items // max(1, len(subreddits)))

    for sub in subreddits:
        candidate_urls = [
            f"https://www.reddit.com/r/{sub}/top.rss?t=week",
            f"https://www.reddit.com/r/{sub}/.rss",
        ]
        parsed = None
        for rss_url in candidate_urls:
            try:
                resp = ctx.session.get(rss_url, timeout=REQUEST_TIMEOUT)
                if resp.status_code == 404:
                    continue
                if resp.status_code in (403, 429):
                    print(f"  [WARN] Reddit RSS hız/erişim sınırı r/{sub}: HTTP {resp.status_code}")
                    break
                resp.raise_for_status()
                parsed = feedparser.parse(resp.text)
                break
            except Exception as exc:
                print(f"  [WARN] Reddit RSS hatası r/{sub}: {exc}")
                break
        if parsed is None:
            continue

        for entry in parsed.entries[:per_sub]:
            title = clean_whitespace(getattr(entry, "title", ""))
            link = getattr(entry, "link", "")
            raw_summary = getattr(entry, "summary", "") or ""
            clean_summary = BeautifulSoup(raw_summary, "html.parser").get_text(" ", strip=True)
            published = _format_entry_date(entry)
            if title:
                items.append(
                    {
                        "source_type": f"reddit:{sub}",
                        "title": title,
                        "url": link,
                        "published_at": published,
                        "summary": f"[r/{sub}] {clean_summary[:900]}",
                        "points": 0,
                    }
                )
        time.sleep(0.6)

    return items[: ctx.max_items]
