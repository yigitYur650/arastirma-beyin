"""OpenAlex REST API üzerinden CAPTCHA'sız akademik yayın taraması."""

from __future__ import annotations

import datetime as dt
import time
from typing import Any

from ..utils import extract_doi
from .base import REQUEST_TIMEOUT, FetchContext, clean_whitespace

SOURCE_NAME = "openalex"
DESCRIPTION = "OpenAlex akademik tarama + .edu.tr DOI etiketleme"
BYPASS_KEYWORD_FILTER = True


def _reconstruct_openalex_abstract(inv_index: dict[str, list[int]] | None) -> str:
    if not inv_index or not isinstance(inv_index, dict):
        return ""
    positions: list[tuple[int, str]] = []
    for word, idxs in inv_index.items():
        if isinstance(idxs, list):
            for pos in idxs:
                positions.append((pos, word))
    positions.sort(key=lambda pair: pair[0])
    return " ".join(word for _, word in positions)[:1600]


def fetch(source_cfg: dict[str, Any], ctx: FetchContext) -> list[dict[str, Any]]:
    """OpenAlex REST API üzerinden akademik yayınları çeker; kapalı erişimlileri .edu.tr DOI ile işaretler."""
    if not source_cfg.get("enabled"):
        return []
    queries = source_cfg.get("queries") or []
    days_back = int(source_cfg.get("days_back") or 45)
    since_date = (dt.date.today() - dt.timedelta(days=days_back)).isoformat()
    items: list[dict[str, Any]] = []
    per_query = max(2, ctx.max_items // max(1, len(queries)))

    for query in queries:
        params = {
            "search": query,
            "filter": f"from_publication_date:{since_date}",
            "sort": "cited_by_count:desc,publication_date:desc",
            "per-page": per_query,
        }
        try:
            resp = ctx.session.get("https://api.openalex.org/works", params=params, timeout=REQUEST_TIMEOUT)
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            print(f"  [WARN] OpenAlex hatası ({query}): {exc}")
            continue

        for work in data.get("results", []):
            title = clean_whitespace(work.get("display_name") or work.get("title") or "")
            if not title:
                continue
            raw_doi = work.get("doi") or ""
            doi = extract_doi(raw_doi)
            doi_url = f"https://doi.org/{doi}" if doi else raw_doi
            oa_info = work.get("open_access") or {}
            is_oa = bool(oa_info.get("is_oa"))
            oa_url = oa_info.get("oa_url") or ""
            best_loc = work.get("best_oa_location") or {}
            pdf_url = best_loc.get("pdf_url") or oa_url
            landing_url = oa_url or doi_url or (work.get("id") or "")
            abstract = _reconstruct_openalex_abstract(work.get("abstract_inverted_index"))
            cited_by = int(work.get("cited_by_count") or 0)
            pub_date = str(work.get("publication_date") or "")[:10]

            institutional = bool(not is_oa and doi)
            items.append(
                {
                    "source_type": SOURCE_NAME,
                    "title": title,
                    "url": landing_url,
                    "pdf_url": pdf_url if is_oa else "",
                    "doi": doi,
                    "doi_url": doi_url,
                    "published_at": pub_date,
                    "summary": abstract,
                    "cited_by_count": cited_by,
                    "institutional_access": institutional,
                    "access_badge": "[Kurumsal Erişim / .edu.tr DOI]" if institutional else "",
                    "points": cited_by,
                }
            )
        time.sleep(0.3)

    return items[: ctx.max_items]
