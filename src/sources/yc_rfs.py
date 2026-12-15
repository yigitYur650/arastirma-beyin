"""Y Combinator Requests for Startups (SHA-256 değişiklik takibi)."""

from __future__ import annotations

import datetime as dt
import hashlib
from typing import Any

from bs4 import BeautifulSoup

from ..utils import read_text, write_text
from .base import REQUEST_TIMEOUT, FetchContext, clean_whitespace

SOURCE_NAME = "yc_rfs"
DESCRIPTION = "Y Combinator RFS (SHA-256 diff takibi)"
BYPASS_KEYWORD_FILTER = True


def fetch(source_cfg: dict[str, Any], ctx: FetchContext) -> list[dict[str, Any]]:
    """Y Combinator RFS sayfasını SHA-256 hash farkıyla izler."""
    if not source_cfg.get("enabled"):
        return []
    url = "https://www.ycombinator.com/rfs"
    try:
        resp = ctx.session.get(url, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        main = soup.find("main") or soup.body or soup
        clean_text = clean_whitespace(main.get_text("\n", strip=True))
    except Exception as exc:
        print(f"  [WARN] YC RFS hatası: {exc}")
        return []

    digest = hashlib.sha256(clean_text.encode("utf-8")).hexdigest()
    hash_file = ctx.state_dir / f"yc_rfs_hash_{ctx.module_id}.txt"
    prev_digest = read_text(hash_file).strip() if hash_file.exists() else ""

    if prev_digest == digest and not (ctx.force or ctx.dry_run):
        return []

    if not ctx.dry_run:
        write_text(hash_file, digest + "\n")
    status_note = "İlk referans kaydı" if not prev_digest else "İçerik değişikliği algılandı (SHA-256 diff)"
    return [
        {
            "source_type": SOURCE_NAME,
            "title": f"Y Combinator Requests for Startups (RFS) — {status_note}",
            "url": url,
            "published_at": dt.date.today().isoformat(),
            "summary": clean_text[:2000],
            "points": 100,
        }
    ]
