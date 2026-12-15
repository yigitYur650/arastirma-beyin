"""GitHub Weekly Trending depoları (+ GitHub Search API yedeği)."""

from __future__ import annotations

import datetime as dt
import time
from typing import Any
from urllib.parse import quote

from bs4 import BeautifulSoup

from .base import REQUEST_TIMEOUT, FetchContext, clean_whitespace

SOURCE_NAME = "github_trending"
DESCRIPTION = "GitHub haftalık trend depolar (+ API yedeği)"
BYPASS_KEYWORD_FILTER = False


def fetch(source_cfg: dict[str, Any], ctx: FetchContext) -> list[dict[str, Any]]:
    """GitHub Weekly Trending depolarını çeker; HTML boşsa GitHub Search API yedeğine düşer."""
    if not source_cfg.get("enabled"):
        return []
    languages = source_cfg.get("languages") or [""]
    items: list[dict[str, Any]] = []
    per_lang = max(2, ctx.max_items // max(1, len(languages)))

    for lang in languages:
        slug = quote(str(lang).strip().lower().replace(" ", "-")) if lang else ""
        url = (
            f"https://github.com/trending/{slug}?since=weekly"
            if slug
            else "https://github.com/trending?since=weekly"
        )
        try:
            resp = ctx.session.get(url, timeout=REQUEST_TIMEOUT)
            resp.raise_for_status()
            soup = BeautifulSoup(resp.text, "html.parser")
            rows = soup.select("article.Box-row")
            for row in rows[:per_lang]:
                h2_a = row.select_one("h2 a")
                if not h2_a:
                    continue
                repo_path = (h2_a.get("href") or "").strip("/")
                repo_url = f"https://github.com/{repo_path}"
                desc_el = row.select_one("p")
                desc = clean_whitespace(desc_el.get_text(" ", strip=True) if desc_el else "")
                items.append(
                    {
                        "source_type": SOURCE_NAME,
                        "title": repo_path,
                        "url": repo_url,
                        "published_at": dt.date.today().isoformat(),
                        "summary": f"[{lang or 'all'}] {desc[:600]}",
                        "points": 50,
                    }
                )
        except Exception as exc:
            print(f"  [WARN] GitHub Trending hatası ({lang or 'all'}): {exc}")
        time.sleep(0.3)

    if not items:
        since = (dt.date.today() - dt.timedelta(days=14)).isoformat()
        lang_filters = " ".join(f"language:{str(l).strip()}" for l in languages if str(l).strip())
        q = f"created:>{since} stars:>50 {lang_filters}".strip()
        try:
            resp = ctx.session.get(
                "https://api.github.com/search/repositories",
                params={"q": q, "sort": "stars", "order": "desc", "per_page": ctx.max_items},
                timeout=REQUEST_TIMEOUT,
            )
            resp.raise_for_status()
            for repo in resp.json().get("items", [])[: ctx.max_items]:
                items.append(
                    {
                        "source_type": SOURCE_NAME,
                        "title": repo.get("full_name", ""),
                        "url": repo.get("html_url", ""),
                        "published_at": str(repo.get("created_at") or "")[:10],
                        "summary": clean_whitespace(repo.get("description") or "")[:600],
                        "points": int(repo.get("stargazers_count") or 0),
                    }
                )
        except Exception as exc:
            print(f"  [WARN] GitHub API yedeği başarısız: {exc}")

    return items[: ctx.max_items]
