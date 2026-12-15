"""Kaynak eklentileri için ortak bağlam, HTTP oturumu ve metin yardımcıları."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import requests

USER_AGENT = "SecondBrainResearchMotor/0.1 (Windows; Python requests; polite academic/RSS fetcher)"
REQUEST_TIMEOUT = 25


@dataclass
class FetchContext:
    """Her kaynak eklentisine (`fetch(source_cfg, ctx)`) geçirilen çalışma bağlamı."""

    session: requests.Session
    max_items: int
    max_pdfs: int
    state_dir: Path
    data_raw_dir: Path
    module_id: str
    week: str
    dry_run: bool = False
    force: bool = False


def make_session() -> requests.Session:
    """Standart başlıklarla nazik bir `requests.Session` oluşturur."""
    sess = requests.Session()
    sess.headers.update(
        {
            "User-Agent": USER_AGENT,
            "Accept": "application/json, application/xml, text/html, application/rss+xml;q=0.9, */*;q=0.8",
        }
    )
    return sess


def clean_whitespace(text: str) -> str:
    """Fazla boşluk ve satır sonlarını temizler."""
    return re.sub(r"[ \t]+", " ", re.sub(r"\n{3,}", "\n\n", text or "")).strip()
