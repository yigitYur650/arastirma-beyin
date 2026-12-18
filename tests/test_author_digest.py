"""`src.author_digest` ve `src.run_authors` (kilit) için birim testleri.

Gerçek `agy` çağrısı ve ağ isteği YAPILMAZ: `call_agy`, `author_sources` fonksiyonları ve
Telegram gönderim katmanı mock'lanır. Kasa (`BRAIN_DIR`) ve log (`LOGS_DIR`) yolları geçici
klasörlere patch'lenir. `python -m unittest tests.test_author_digest -v` ile koşulur.
"""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from src.agy_client import AgyExecutionError, AgyQuotaError
from src.author_digest import (
    process_request,
    render_author_markdown,
    render_author_telegram,
    summarize_works,
)
from src.run_authors import LOCK_MAX_AGE_SECONDS, _acquire_lock, _release_lock


AUTHOR = {
    "id": "A123",
    "name": "Ayşe Demir",
    "works_count": 2,
    "cited_by_count": 10,
    "institutions": ["Örnek Üniversitesi"],
    "orcid": "https://orcid.org/0000-0002-1234-5678",
    "name_match": True,
    "top_concepts": ["Computer Science"],
}


def _work(openalex_id, title, year, *, doi_url="", landing_url="", abstract="", venue=""):
    return {
        "openalex_id": openalex_id,
        "title": title,
        "publication_date": f"{year}-01-01",
        "year": year,
        "type": "article",
        "venue": venue,
        "doi_url": doi_url,
        "landing_url": landing_url,
        "abstract": abstract,
        "is_oa": False,
        "oa_pdf_url": "",
        "cited_by_count": 0,
        "coauthors": [],
    }


WORKS = [
    _work("W1", "İlk Makale", 2026, doi_url="https://doi.org/10.1234/a", venue="Journal A", abstract="Özet metni bir."),
    _work("W2", "İkinci Makale", 2025, landing_url="https://openalex.org/W2", venue="Journal B", abstract=""),
]

GLOBAL_CFG = {
    "reader_profile": "Okuyucu: yazılım mimarı adayı.",
    "agy_model": "",
    "agy_effort": "medium",
    "agy_timeout_seconds": 180,
    "author_max_works": 20,
}


def _group(papers):
    return {"papers": papers}


class SummarizeWorksTests(unittest.TestCase):
    def test_grounding_drops_fabricated_links(self):
        group = _group(
            [
                {"link": "https://doi.org/10.1234/a", "one_line": "gerçek özet", "problem": "", "method": "", "finding": "", "limitation": "", "for_you": ""},
                {"link": "https://doi.org/10.9999/fake", "one_line": "sahte", "problem": "", "method": "", "finding": "", "limitation": "", "for_you": ""},
            ]
        )
        final = {
            "overview": "çizgi",
            "themes": ["tema1"],
            "start_here": ["https://doi.org/10.9999/fake", "https://doi.org/10.1234/a"],
            "for_you": "sana ne",
        }
        with patch("src.author_digest.call_agy", side_effect=[group, final]) as agy:
            digest = summarize_works(AUTHOR, WORKS, GLOBAL_CFG)

        self.assertEqual(agy.call_count, 2)
        papers = digest["papers"]
        # Tarih azalan sırada: W1 (2026) önce, W2 (2025) sonra.
        self.assertEqual([p["openalex_id"] for p in papers], ["W1", "W2"])
        self.assertEqual(papers[0]["one_line"], "gerçek özet")
        # Uydurma link eşleşmedi; W2'ye özet atanmadı.
        self.assertEqual(papers[1]["one_line"], "")
        # start_here içindeki uydurma link atıldı.
        self.assertEqual(digest["start_here"], ["https://doi.org/10.1234/a"])

    def test_group_json_error_does_not_drop_other_groups(self):
        works = [_work(f"W{i}", f"Makale {i}", 2026 - i, doi_url=f"https://doi.org/10.1234/{i}") for i in range(9)]
        group2 = _group(
            [
                {"link": "https://doi.org/10.1234/8", "one_line": "son özet", "problem": "", "method": "", "finding": "", "limitation": "", "for_you": ""}
            ]
        )
        final = {"overview": "çizgi", "themes": [], "start_here": [], "for_you": ""}
        with patch("src.author_digest.call_agy", side_effect=[AgyExecutionError("json yok"), group2, final]) as agy:
            digest = summarize_works(AUTHOR, works, GLOBAL_CFG)

        self.assertEqual(agy.call_count, 3)
        by_id = {p["openalex_id"]: p for p in digest["papers"]}
        for i in range(8):
            self.assertEqual(by_id[f"W{i}"]["one_line"], "özetlenemedi")
        self.assertEqual(by_id["W8"]["one_line"], "son özet")

    def test_quota_propagates(self):
        with patch("src.author_digest.call_agy", side_effect=AgyQuotaError("kota")):
            with self.assertRaises(AgyQuotaError):
                summarize_works(AUTHOR, WORKS, GLOBAL_CFG)


class RenderTests(unittest.TestCase):
    def _digest(self):
        paper = {
            "openalex_id": "W1",
            "title": "A & B <Test>",
            "year": 2026,
            "venue": "Journal & Co",
            "doi_url": "https://doi.org/10.1234/x?q=1&a=2",
            "landing_url": "",
            "type": "article",
            "cited_by_count": 0,
            "abstract": "",
            "one_line": "",
            "problem": "",
            "method": "",
            "finding": "Sonuç <önemli>",
            "limitation": "",
            "for_you": "Sana & fayda",
        }
        return {
            "author": {
                "id": "A1",
                "name": "Ali <Veli> & Co",
                "works_count": 1,
                "cited_by_count": 0,
                "institutions": ["Üniversite & Enstitü"],
                "orcid": "",
                "top_concepts": [],
            },
            "overview": "Genel & çizgi",
            "themes": ["tema & a"],
            "start_here": [],
            "for_you": "Genel <sana ne>",
            "papers": [paper],
        }

    def test_markdown_does_not_crash_on_empty_fields(self):
        md = render_author_markdown(self._digest())
        self.assertIn("# Ali <Veli> & Co", md)
        self.assertIn("type: author-digest", md)
        self.assertIn("## Eserler", md)
        self.assertIn("### 2026 · A & B <Test>", md)
        # Boş alanlar atlandığı için başlık üretilmedi.
        self.assertNotIn("**Özet:**", md)

    def test_telegram_escapes_html(self):
        tg = render_author_telegram(self._digest())
        self.assertIn("Ali &lt;Veli&gt; &amp; Co", tg)
        self.assertIn("A &amp; B &lt;Test&gt;", tg)
        self.assertIn("Sonuç &lt;önemli&gt;", tg)
        self.assertNotIn("<Test>", tg)
        self.assertNotIn("<önemli>", tg)
        # href içinde & kaçırılır.
        self.assertIn('href="https://doi.org/10.1234/x?q=1&amp;a=2"', tg)

    def test_render_with_all_empty_does_not_crash(self):
        digest = {
            "author": {"name": "X", "institutions": [], "works_count": 0, "cited_by_count": 0, "orcid": ""},
            "overview": "",
            "themes": [],
            "start_here": [],
            "for_you": "",
            "papers": [{"title": "Başlıksız", "year": None, "doi_url": "", "landing_url": ""}],
        }
        self.assertIsInstance(render_author_markdown(digest), str)
        self.assertIsInstance(render_author_telegram(digest), str)


class ProcessRequestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.brain = Path(self.tmp.name) / "brain"
        self.logs = Path(self.tmp.name) / "logs"

    def test_not_found(self):
        item = {"name": "Olmayan Kişi", "author_id": ""}
        with patch("src.author_digest.search_authors", return_value=[]):
            status, message = process_request(item, GLOBAL_CFG)
        self.assertEqual(status, "not_found")
        self.assertIn("bulunamadı", message)

    def test_waiting_choice_lists_up_to_5_candidates(self):
        item = {"name": "Ali Veli", "author_id": ""}
        candidates = [
            {"id": f"A{i}", "name": f"Ali Veli {i}", "works_count": 10 - i, "institutions": ["Üni"], "name_match": True}
            for i in range(7)
        ]
        with patch("src.author_digest.search_authors", return_value=candidates), patch(
            "src.author_digest.pick_author", return_value=(None, True)
        ):
            status, message = process_request(item, GLOBAL_CFG)
        self.assertEqual(status, "waiting_choice")
        self.assertIn("/yazar A0", message)
        self.assertIn("eser", message)
        self.assertEqual(message.count("/yazar A"), 5)
        self.assertNotIn("/yazar A5", message)

    def test_done_writes_note_and_sends(self):
        item = {"name": "", "author_id": "A123"}
        group = _group(
            [
                {"link": "https://doi.org/10.1234/a", "one_line": "özet", "problem": "", "method": "", "finding": "", "limitation": "", "for_you": ""}
            ]
        )
        final = {"overview": "çizgi", "themes": ["tema"], "start_here": ["https://doi.org/10.1234/a"], "for_you": "sana ne"}
        with patch("src.author_digest.BRAIN_DIR", self.brain), patch("src.author_digest.LOGS_DIR", self.logs), patch(
            "src.author_digest.get_author", return_value=AUTHOR
        ), patch("src.author_digest.fetch_author_works", return_value=WORKS), patch(
            "src.author_digest.call_agy", side_effect=[group, final]
        ), patch("src.author_digest.send_author_digest", return_value=True) as send:
            status, message = process_request(item, GLOBAL_CFG)

        self.assertEqual(status, "done")
        self.assertIn("hazır", message)
        note = self.brain / "yazarlar" / "Ayşe Demir.md"
        self.assertTrue(note.is_file())
        self.assertIn("# Ayşe Demir", note.read_text(encoding="utf-8"))
        send.assert_called_once()

    def test_dry_run_writes_html_and_skips_telegram(self):
        item = {"name": "", "author_id": "A123"}
        group = _group([])
        final = {"overview": "çizgi", "themes": [], "start_here": [], "for_you": ""}
        with patch("src.author_digest.BRAIN_DIR", self.brain), patch("src.author_digest.LOGS_DIR", self.logs), patch(
            "src.author_digest.get_author", return_value=AUTHOR
        ), patch("src.author_digest.fetch_author_works", return_value=WORKS), patch(
            "src.author_digest.call_agy", side_effect=[group, final]
        ), patch("src.author_digest.send_author_digest") as send:
            status, message = process_request(item, GLOBAL_CFG, dry_run=True)

        self.assertEqual(status, "done")
        html_file = self.logs / "dryrun_author_Ayşe Demir.html"
        self.assertTrue(html_file.is_file())
        send.assert_not_called()


class LockTests(unittest.TestCase):
    def test_acquire_creates_lock_and_blocks_fresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            lock = Path(tmp) / "author_run.lock"
            self.assertTrue(_acquire_lock(lock))
            self.assertTrue(lock.exists())
            self.assertFalse(_acquire_lock(lock))  # taze kilit eşzamanlı çalıştırmayı engeller

    def test_release_removes_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            lock = Path(tmp) / "author_run.lock"
            self.assertTrue(_acquire_lock(lock))
            _release_lock(lock)
            self.assertFalse(lock.exists())

    def test_stale_lock_is_reacquired(self):
        with tempfile.TemporaryDirectory() as tmp:
            lock = Path(tmp) / "author_run.lock"
            lock.write_text("x", encoding="utf-8")
            old = time.time() - (LOCK_MAX_AGE_SECONDS + 60)
            os.utime(lock, (old, old))
            self.assertTrue(_acquire_lock(lock))
            _release_lock(lock)


if __name__ == "__main__":
    unittest.main()
