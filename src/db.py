"""SQLite tabanlı tekilleştirme ve Çoklu Kaynak Sinyal Çarpanı (`state/seen.db`)."""

from __future__ import annotations

import datetime as dt
import math
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .utils import STATE_DIR, extract_arxiv_id, extract_doi, normalize_url, title_fingerprint


def relevance_score(item: dict[str, Any], today: dt.date | None = None) -> float:
    """Bir öğenin alaka puanını hesaplar (saf fonksiyon; eksik/bozuk alanlarda exception atmaz).

    Bileşenler:
    - ``multi_source_count >= 2`` ise ``+5 * (count - 1)``
    - ``is_inbox`` ise ``+6``
    - ``keyword_hits``: ``+1.5 * min(keyword_hits, 4)``
    - ``published_at`` (``YYYY-MM-DD...``): son 7 gün ``+2``, son 21 gün ``+1``; ayrıştırılamazsa ``0``
    - ``points``: ``+min(3, log10(points + 1))``
    - ``extracted_text`` varsa ``+0.5``
    """
    score = 0.0

    try:
        multi = int(item.get("multi_source_count") or 0)
    except (TypeError, ValueError):
        multi = 0
    if multi >= 2:
        score += 5.0 * (multi - 1)

    if item.get("is_inbox"):
        score += 6.0

    try:
        kw_hits = int(item.get("keyword_hits") or 0)
    except (TypeError, ValueError):
        kw_hits = 0
    score += 1.5 * min(max(kw_hits, 0), 4)

    published_at = item.get("published_at")
    if published_at:
        try:
            pub_date = dt.date.fromisoformat(str(published_at)[:10])
        except ValueError:
            pub_date = None
        if pub_date is not None:
            days = ((today or dt.date.today()) - pub_date).days
            if 0 <= days <= 7:
                score += 2.0
            elif 7 < days <= 21:
                score += 1.0

    try:
        points = float(item.get("points") or 0)
    except (TypeError, ValueError):
        points = 0.0
    if not math.isfinite(points) or points < 0:
        points = 0.0
    score += min(3.0, math.log10(points + 1.0))

    if item.get("extracted_text"):
        score += 0.5

    return score


def diversify(items: list[dict[str, Any]], per_source_quota: int = 5) -> list[dict[str, Any]]:
    """Öğeleri alaka puanına göre azalan sıralar ve kaynak çeşitliliğini koruyacak şekilde düzenler.

    - Inbox ve çoklu kaynak (``multi_source_count >= 2``) öğeleri kotaya takılmaz, her zaman en öne
      konur (kendi aralarında skor sırası korunur).
    - Diğer öğelerde her ``source_type`` için ilk ``per_source_quota`` öğe (skor sırasıyla) öne alınır;
      kotayı aşanlar en sona yine skor sırasıyla eklenir.
    - Girdi değiştirilmez (saf fonksiyon); toplam öğe sayısı korunur.
    """
    if per_source_quota < 0:
        per_source_quota = 0

    scored = sorted(items, key=relevance_score, reverse=True)

    exempt: list[dict[str, Any]] = []
    quota_front: list[dict[str, Any]] = []
    overflow: list[dict[str, Any]] = []
    counts: dict[str, int] = {}

    for item in scored:
        try:
            multi = int(item.get("multi_source_count") or 0)
        except (TypeError, ValueError):
            multi = 0
        if item.get("is_inbox") or multi >= 2:
            exempt.append(item)
            continue

        source = str(item.get("source_type") or "unknown")
        used = counts.get(source, 0)
        if used < per_source_quota:
            quota_front.append(item)
            counts[source] = used + 1
        else:
            overflow.append(item)

    return exempt + quota_front + overflow


class SeenDatabase:
    """Önceki haftalardan görülen öğeleri tekilleştirir ve aynı haftada birden fazla kaynakta
    görülen öğeleri `[🔥 ÇOKLU KAYNAK SİNYALİ (Nx)]` olarak yükseltir.
    """

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or (STATE_DIR / "seen.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS seen_items (
                    canonical_key TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    url TEXT,
                    doi TEXT,
                    arxiv_id TEXT,
                    title_fp TEXT,
                    first_seen_week TEXT NOT NULL,
                    last_seen_week TEXT NOT NULL,
                    module_id TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_seen_doi ON seen_items(doi);
                CREATE INDEX IF NOT EXISTS idx_seen_arxiv ON seen_items(arxiv_id);
                CREATE INDEX IF NOT EXISTS idx_seen_title_fp ON seen_items(title_fp);

                CREATE TABLE IF NOT EXISTS weekly_hits (
                    week TEXT NOT NULL,
                    canonical_key TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    title TEXT,
                    url TEXT,
                    module_id TEXT NOT NULL,
                    PRIMARY KEY (week, canonical_key, source_type)
                );
                CREATE INDEX IF NOT EXISTS idx_weekly_hits_week ON weekly_hits(week, canonical_key);
                """
            )

    @staticmethod
    def enrich_identifiers(item: dict[str, Any]) -> dict[str, Any]:
        """Öğenin DOI, ArXiv ID, normalize URL ve başlık parmak izini çıkarır."""
        url = str(item.get("url") or "")
        ext_url = str(item.get("external_url") or "")
        summary = str(item.get("summary") or "")
        title = str(item.get("title") or "")

        doi = str(item.get("doi") or "").lower().strip()
        if not doi:
            doi = extract_doi(url) or extract_doi(ext_url) or extract_doi(summary)

        arxiv_id = str(item.get("arxiv_id") or "").strip()
        if not arxiv_id:
            arxiv_id = extract_arxiv_id(url) or extract_arxiv_id(ext_url) or extract_arxiv_id(summary)

        norm_url = normalize_url(ext_url or url)
        t_fp = title_fingerprint(title)

        if doi:
            canonical_key = f"doi:{doi}"
        elif arxiv_id:
            canonical_key = f"arxiv:{arxiv_id}"
        elif norm_url:
            canonical_key = f"url:{norm_url}"
        elif t_fp:
            canonical_key = f"title:{t_fp}"
        else:
            canonical_key = f"raw:{hash(title)}"

        enriched = dict(item)
        enriched["doi"] = doi
        enriched["arxiv_id"] = arxiv_id
        enriched["normalized_url"] = norm_url
        enriched["title_fp"] = t_fp
        enriched["canonical_key"] = canonical_key
        return enriched

    def _resolve_existing_key(self, conn: sqlite3.Connection, item: dict[str, Any]) -> str:
        """Aynı çalışma farklı ID ile (ör. ArXiv vs HN URL veya başlık) daha önce geldiyse aynı anahtara bağlar."""
        ck = item["canonical_key"]
        row = conn.execute("SELECT canonical_key FROM seen_items WHERE canonical_key = ?", (ck,)).fetchone()
        if row:
            return row["canonical_key"]

        if item.get("doi"):
            row = conn.execute("SELECT canonical_key FROM seen_items WHERE doi = ?", (item["doi"],)).fetchone()
            if row:
                return row["canonical_key"]

        if item.get("arxiv_id"):
            row = conn.execute(
                "SELECT canonical_key FROM seen_items WHERE arxiv_id = ?", (item["arxiv_id"],)
            ).fetchone()
            if row:
                return row["canonical_key"]

        if item.get("title_fp") and len(item["title_fp"]) >= 8:
            row = conn.execute(
                "SELECT canonical_key FROM seen_items WHERE title_fp = ?", (item["title_fp"],)
            ).fetchone()
            if row:
                return row["canonical_key"]

        return ck

    def deduplicate_and_boost(
        self,
        items: list[dict[str, Any]],
        module_id: str,
        week: str,
        force: bool = False,
    ) -> tuple[list[dict[str, Any]], dict[str, int]]:
        """Öğeleri tekilleştirir, geçmiş haftalarda görülenleri eler ve çoklu kaynak sinyallerini yükseltir."""
        kept_by_key: dict[str, dict[str, Any]] = {}
        skipped_previous_week = 0

        with self._connect() as conn:
            for raw in items:
                item = self.enrich_identifiers(raw)
                resolved_key = self._resolve_existing_key(conn, item)
                item["canonical_key"] = resolved_key

                existing = conn.execute(
                    "SELECT first_seen_week FROM seen_items WHERE canonical_key = ?",
                    (resolved_key,),
                ).fetchone()

                if existing and existing["first_seen_week"] < week and not force:
                    skipped_previous_week += 1
                    conn.execute(
                        "UPDATE seen_items SET last_seen_week = ? WHERE canonical_key = ?",
                        (week, resolved_key),
                    )
                    continue

                if not existing:
                    conn.execute(
                        """
                        INSERT INTO seen_items
                        (canonical_key, title, url, doi, arxiv_id, title_fp, first_seen_week, last_seen_week, module_id)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            resolved_key,
                            item.get("title", "")[:500],
                            item.get("url", ""),
                            item.get("doi", ""),
                            item.get("arxiv_id", ""),
                            item.get("title_fp", ""),
                            week,
                            week,
                            module_id,
                        ),
                    )
                else:
                    conn.execute(
                        "UPDATE seen_items SET last_seen_week = ? WHERE canonical_key = ?",
                        (week, resolved_key),
                    )

                source_type = str(item.get("source_type") or "unknown")
                conn.execute(
                    """
                    INSERT OR IGNORE INTO weekly_hits
                    (week, canonical_key, source_type, title, url, module_id)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        week,
                        resolved_key,
                        source_type,
                        item.get("title", "")[:500],
                        item.get("url", ""),
                        module_id,
                    ),
                )

                if resolved_key not in kept_by_key:
                    kept_by_key[resolved_key] = item
                else:
                    # Zengin metni/PDF kesimini, uzun özeti, puanı ve kurumsal erişim etiketini koru
                    prev = kept_by_key[resolved_key]
                    if len(str(item.get("extracted_text", ""))) > len(str(prev.get("extracted_text", ""))):
                        prev["extracted_text"] = item["extracted_text"]
                    if len(str(item.get("summary", ""))) > len(str(prev.get("summary", ""))):
                        prev["summary"] = item["summary"]
                    if int(item.get("keyword_hits", 0)) > int(prev.get("keyword_hits", 0)):
                        prev["keyword_hits"] = item["keyword_hits"]
                    if item.get("institutional_access") and not prev.get("institutional_access"):
                        prev["institutional_access"] = True
                        prev["access_badge"] = item.get("access_badge", "[Kurumsal Erişim / .edu.tr DOI]")
                        prev["doi_url"] = item.get("doi_url") or prev.get("doi_url", "")
                    if item.get("points", 0) > prev.get("points", 0):
                        prev["points"] = item["points"]

            # Aynı hafta içindeki tüm kaynak isabetlerini sorgula (çapraz kaynak dahil)
            boosted_count = 0
            final_items: list[dict[str, Any]] = []
            for key, item in kept_by_key.items():
                rows = conn.execute(
                    "SELECT DISTINCT source_type FROM weekly_hits WHERE week = ? AND canonical_key = ?",
                    (week, key),
                ).fetchall()
                sources = sorted({r["source_type"] for r in rows})
                item["multi_source_sources"] = sources
                item["multi_source_count"] = len(sources)
                if len(sources) >= 2:
                    item["signal_badge"] = f"[🔥 ÇOKLU KAYNAK SİNYALİ ({len(sources)}x)]"
                    boosted_count += 1
                else:
                    item.setdefault("signal_badge", "")
                final_items.append(item)

        final_items = diversify(final_items)
        for item in final_items:
            item["relevance_score"] = round(relevance_score(item), 2)

        stats = {
            "raw_input": len(items),
            "kept_unique": len(final_items),
            "skipped_previous_week": skipped_previous_week,
            "multi_source_boosted": boosted_count,
        }
        return final_items, stats
