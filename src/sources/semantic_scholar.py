"""Semantic Scholar Graph API üzerinden yayın taraması."""

from __future__ import annotations

import datetime as dt
import time
from typing import Any

from .base import REQUEST_TIMEOUT, FetchContext, clean_whitespace

SOURCE_NAME = "semantic_scholar"
DESCRIPTION = "Semantic Scholar API + .edu.tr DOI etiketleme"
BYPASS_KEYWORD_FILTER = True


def fetch(source_cfg: dict[str, Any], ctx: FetchContext) -> list[dict[str, Any]]:
    """Semantic Scholar Graph API üzerinden yayınları çeker (429 hız sınırında nazik bekleme)."""
    if not source_cfg.get("enabled"):
        return []
    queries = source_cfg.get("queries") or []
    days_back = int(source_cfg["days_back"]) if source_cfg.get("days_back") is not None else 60
    since_date = (dt.date.today() - dt.timedelta(days=days_back)).isoformat()
    items: list[dict[str, Any]] = []
    per_query = max(2, ctx.max_items // max(1, len(queries)))

    for query in queries:
        params: dict[str, Any] = {
            "query": query,
            "limit": per_query,
            "fields": "title,abstract,year,publicationDate,url,citationCount,isOpenAccess,openAccessPdf,externalIds,venue",
        }
        if days_back > 0:
            params["publicationDateOrYear"] = f"{since_date}:"
        data = None
        for attempt in range(2):
            try:
                resp = ctx.session.get(
                    "https://api.semanticscholar.org/graph/v1/paper/search",
                    params=params,
                    timeout=REQUEST_TIMEOUT,
                )
                if resp.status_code == 429 and attempt == 0:
                    time.sleep(2.5)
                    continue
                resp.raise_for_status()
                data = resp.json()
                break
            except Exception as exc:
                print(f"  [WARN] Semantic Scholar hatası ({query}): {exc}")
                break

        if not data:
            continue

        for paper in data.get("data", []):
            title = clean_whitespace(paper.get("title") or "")
            if not title:
                continue
            ext_ids = paper.get("externalIds") or {}
            doi = str(ext_ids.get("DOI") or "").lower().strip()
            arxiv_id = str(ext_ids.get("ArXiv") or "").strip()
            doi_url = f"https://doi.org/{doi}" if doi else ""
            is_oa = bool(paper.get("isOpenAccess"))
            oa_pdf = (paper.get("openAccessPdf") or {}).get("url") or ""
            citations = int(paper.get("citationCount") or 0)
            institutional = bool(not is_oa and doi)

            items.append(
                {
                    "source_type": SOURCE_NAME,
                    "title": title,
                    "url": oa_pdf or doi_url or (paper.get("url") or ""),
                    "pdf_url": oa_pdf,
                    "doi": doi,
                    "doi_url": doi_url,
                    "arxiv_id": arxiv_id,
                    "published_at": str(paper.get("publicationDate") or paper.get("year") or ""),
                    "summary": clean_whitespace(paper.get("abstract") or "")[:1600],
                    "cited_by_count": citations,
                    "institutional_access": institutional,
                    "access_badge": "[Kurumsal Erişim / .edu.tr DOI]" if institutional else "",
                    "points": citations,
                }
            )
        time.sleep(0.5)

    return items[: ctx.max_items]
