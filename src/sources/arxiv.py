"""ArXiv XML API + geçici PDF indirip pypdf ile Abstract & Limitations/Conclusion kesimi."""

from __future__ import annotations

import datetime as dt
import hashlib
import logging
import re
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import requests
from pypdf import PdfReader

from ..utils import extract_arxiv_id
from .base import REQUEST_TIMEOUT, FetchContext, clean_whitespace

logging.getLogger("pypdf").setLevel(logging.ERROR)

SOURCE_NAME = "arxiv"
DESCRIPTION = "ArXiv XML API + PDF Limitations/Conclusion kesimi"
BYPASS_KEYWORD_FILTER = True
MAX_PDF_BYTES = 25 * 1024 * 1024

SECTION_HEADING_RE = re.compile(
    r"(?im)^(?:\d+(?:\.\d+)*\.?\s+|[IVX]+\.\s+)?("
    r"abstract|"
    r"limitations?(?:\s+and\s+future\s+work)?|"
    r"threats?\s+to\s+validity|"
    r"future\s+work|"
    r"discussion(?:\s+and\s+conclusions?)?|"
    r"conclusions?(?:\s+and\s+future\s+work)?|"
    r"concluding\s+remarks"
    r")\b.*$"
)


def _extract_arxiv_pdf_sections(pdf_url: str, tmp_dir: Path, session: requests.Session) -> str:
    """Geçici ArXiv PDF indirir; Abstract + Limitations/Future Work/Discussion/Conclusion keser."""
    tmp_dir.mkdir(parents=True, exist_ok=True)
    arxiv_id = extract_arxiv_id(pdf_url) or hashlib.sha1(pdf_url.encode("utf-8")).hexdigest()[:10]
    pdf_path = tmp_dir / f"{arxiv_id}.pdf"
    try:
        resp = session.get(pdf_url, timeout=35, stream=True)
        resp.raise_for_status()
        ctype = str(resp.headers.get("Content-Type") or "").lower()
        if ctype and "pdf" not in ctype and "octet-stream" not in ctype:
            return ""
        total = 0
        with pdf_path.open("wb") as fh:
            for chunk in resp.iter_content(chunk_size=65536):
                if chunk:
                    total += len(chunk)
                    if total > MAX_PDF_BYTES:
                        return ""
                    fh.write(chunk)

        reader = PdfReader(str(pdf_path))
        page_texts: list[str] = []
        for page in reader.pages:
            try:
                page_texts.append(page.extract_text() or "")
            except Exception:
                page_texts.append("")

        full_text = "\n".join(page_texts)
        if not full_text.strip():
            return ""

        matches = list(SECTION_HEADING_RE.finditer(full_text))
        selected_chunks: list[str] = []
        target_keys = ("limitation", "threat", "future", "discussion", "conclu")

        for idx, match in enumerate(matches):
            heading_lower = match.group(1).lower()
            if any(k in heading_lower for k in target_keys):
                start = match.start()
                end = matches[idx + 1].start() if idx + 1 < len(matches) else len(full_text)
                snippet = clean_whitespace(full_text[start:end])[:2200]
                if snippet:
                    selected_chunks.append(snippet)

        if not selected_chunks:
            tail_pages = "\n".join(page_texts[-2:]) if len(page_texts) >= 2 else full_text
            selected_chunks.append("[Son 2 Sayfa Kesimi]\n" + clean_whitespace(tail_pages)[-2400:])

        return "\n\n".join(selected_chunks)[:3500]
    except Exception as exc:
        print(f"    [WARN] ArXiv PDF kesimi başarısız ({pdf_url}): {exc}")
        return ""
    finally:
        if pdf_path.exists():
            try:
                pdf_path.unlink()
            except OSError:
                pass


def fetch(source_cfg: dict[str, Any], ctx: FetchContext) -> list[dict[str, Any]]:
    """ArXiv XML API üzerinden makaleleri ve seçili PDF Limitations/Conclusion bölümlerini çeker."""
    if not source_cfg.get("enabled"):
        return []
    categories = source_cfg.get("categories") or []
    raw_query = str(source_cfg.get("query") or "").strip()
    if not categories and not raw_query:
        return []

    days_back = int(source_cfg["days_back"]) if source_cfg.get("days_back") is not None else 21
    cutoff_date = (dt.date.today() - dt.timedelta(days=days_back)).isoformat()

    cat_expr = " OR ".join(f"cat:{c}" for c in categories)
    if cat_expr and raw_query:
        search_query = f"({cat_expr}) AND ({raw_query})"
    else:
        search_query = cat_expr or raw_query

    params = {
        "search_query": search_query,
        "start": 0,
        "max_results": max(ctx.max_items * 2, ctx.max_items),
        "sortBy": "submittedDate",
        "sortOrder": "descending",
    }
    try:
        resp = ctx.session.get("https://export.arxiv.org/api/query", params=params, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        root = ET.fromstring(resp.content)
    except Exception as exc:
        print(f"  [WARN] ArXiv API hatası: {exc}")
        return []

    ns = {"atom": "http://www.w3.org/2005/Atom"}
    tmp_dir = ctx.data_raw_dir / "tmp_pdfs"
    items: list[dict[str, Any]] = []
    pdf_count = 0

    for entry in root.findall("atom:entry", ns):
        if len(items) >= ctx.max_items:
            break
        entry_id = entry.findtext("atom:id", "", ns) or ""
        if "api/errors" in entry_id:
            continue
        title = clean_whitespace(entry.findtext("atom:title", "", ns))
        if not title or title.lower() == "error":
            continue
        published = (entry.findtext("atom:published", "", ns) or "")[:10]
        if published and days_back > 0 and published < cutoff_date:
            continue

        summary = clean_whitespace(entry.findtext("atom:summary", "", ns))
        arxiv_id = extract_arxiv_id(entry_id)

        pdf_url = ""
        abs_url = entry_id
        for link in entry.findall("atom:link", ns):
            href = link.attrib.get("href", "")
            if link.attrib.get("title") == "pdf" or "/pdf/" in href:
                pdf_url = href
            elif link.attrib.get("rel") == "alternate":
                abs_url = href

        if not pdf_url and arxiv_id:
            pdf_url = f"https://arxiv.org/pdf/{arxiv_id}.pdf"

        extracted_sections = ""
        if pdf_url and pdf_count < ctx.max_pdfs:
            time.sleep(0.5)
            extracted_sections = _extract_arxiv_pdf_sections(pdf_url, tmp_dir, ctx.session)
            pdf_count += 1

        items.append(
            {
                "source_type": SOURCE_NAME,
                "title": title,
                "url": abs_url,
                "pdf_url": pdf_url,
                "arxiv_id": arxiv_id,
                "published_at": published,
                "summary": summary[:1600],
                "extracted_text": extracted_sections,
                "points": 0,
            }
        )
    return items
