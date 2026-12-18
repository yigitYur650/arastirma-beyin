"""`src.db` içindeki alaka sıralaması (`relevance_score`) ve kaynak çeşitliliği (`diversify`) için birim testleri.

Ağa istek atılmaz ve dosya sistemine yazılmaz: yalnızca saf fonksiyonlar test edilir.
`python -m unittest discover -s tests -v` ile koşulur.
"""

from __future__ import annotations

import datetime as dt
import unittest

from src.db import diversify, relevance_score


def _mk(source: str, **kw: object) -> dict:
    item = {"source_type": source}
    item.update(kw)
    return item


class RelevanceScoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.today = dt.date(2026, 12, 18)

    def test_multi_source_boost(self):
        self.assertAlmostEqual(relevance_score({"multi_source_count": 3}, self.today), 10.0)
        self.assertAlmostEqual(relevance_score({"multi_source_count": 1}, self.today), 0.0)
        self.assertAlmostEqual(relevance_score({}, self.today), 0.0)

    def test_inbox_bonus(self):
        self.assertAlmostEqual(relevance_score({"is_inbox": True}, self.today), 6.0)
        self.assertAlmostEqual(relevance_score({"is_inbox": False}, self.today), 0.0)

    def test_keyword_hits_capped_at_four(self):
        self.assertAlmostEqual(relevance_score({"keyword_hits": 5}, self.today), 6.0)
        self.assertAlmostEqual(relevance_score({"keyword_hits": 4}, self.today), 6.0)
        self.assertAlmostEqual(relevance_score({"keyword_hits": 2}, self.today), 3.0)

    def test_recency_bonus(self):
        # 4 gün önce -> +2
        self.assertAlmostEqual(relevance_score({"published_at": "2026-12-14"}, self.today), 2.0)
        # 17 gün önce -> +1
        self.assertAlmostEqual(relevance_score({"published_at": "2026-12-01"}, self.today), 1.0)
        # eski -> 0
        self.assertAlmostEqual(relevance_score({"published_at": "2025-01-01"}, self.today), 0.0)
        # sınır: tam 7 gün -> +2
        self.assertAlmostEqual(relevance_score({"published_at": "2026-12-11"}, self.today), 2.0)
        # sınır: tam 21 gün -> +1
        self.assertAlmostEqual(relevance_score({"published_at": "2026-11-27"}, self.today), 1.0)
        # 22 gün -> 0
        self.assertAlmostEqual(relevance_score({"published_at": "2026-11-26"}, self.today), 0.0)
        # gelecek tarih -> ödüllendirilmez
        self.assertAlmostEqual(relevance_score({"published_at": "2026-12-20"}, self.today), 0.0)

    def test_points_log_scaled(self):
        self.assertAlmostEqual(relevance_score({"points": 99}, self.today), 2.0)  # log10(100)
        self.assertAlmostEqual(relevance_score({"points": 9999}, self.today), 3.0)  # tavan
        self.assertAlmostEqual(relevance_score({"points": 0}, self.today), 0.0)

    def test_extracted_text_bonus(self):
        self.assertAlmostEqual(relevance_score({"extracted_text": "kesit"}, self.today), 0.5)
        self.assertAlmostEqual(relevance_score({"extracted_text": ""}, self.today), 0.0)

    def test_combined_score(self):
        item = {
            "multi_source_count": 2,
            "is_inbox": True,
            "keyword_hits": 4,
            "points": 99,
            "published_at": "2026-12-14",
            "extracted_text": "y",
        }
        expected = 5.0 + 6.0 + 6.0 + 2.0 + 2.0 + 0.5
        self.assertAlmostEqual(relevance_score(item, self.today), expected)

    def test_broken_fields_do_not_raise(self):
        bad = {
            "multi_source_count": "abc",
            "keyword_hits": None,
            "points": "NaN",
            "published_at": "tarih-degil",
        }
        self.assertEqual(relevance_score(bad, self.today), 0.0)
        self.assertEqual(relevance_score({"published_at": 12345}, self.today), 0.0)
        self.assertEqual(relevance_score({"published_at": "2026-13-45"}, self.today), 0.0)
        self.assertEqual(relevance_score({"points": float("nan")}, self.today), 0.0)
        self.assertEqual(relevance_score({}, self.today), 0.0)


class DiversifyTests(unittest.TestCase):
    def test_quota_arxiv_hn(self):
        items = [_mk("arxiv", keyword_hits=4) for _ in range(10)]
        items += [_mk("hn", keyword_hits=0) for _ in range(3)]
        result = diversify(items)  # per_source_quota = 5

        self.assertEqual(len(result), 13)
        first8 = result[:8]
        self.assertEqual(sum(1 for i in first8 if i["source_type"] == "hn"), 3)
        self.assertEqual(sum(1 for i in first8 if i["source_type"] == "arxiv"), 5)
        self.assertTrue(all(i["source_type"] == "arxiv" for i in result[8:]))

    def test_inbox_priority(self):
        inbox = _mk("hn", is_inbox=True)  # skor 6.0
        strong = _mk("arxiv", keyword_hits=4, points=9999)  # skor 9.0
        result = diversify([strong, inbox])
        self.assertIs(result[0], inbox)
        self.assertIs(result[1], strong)

    def test_multi_source_exempt_from_quota(self):
        items = [_mk("arxiv", keyword_hits=4) for _ in range(6)]
        boosted = _mk("arxiv", multi_source_count=2)  # skor 5.0, kotadan muaf
        result = diversify(items + [boosted], per_source_quota=3)

        self.assertEqual(len(result), 7)
        self.assertIs(result[0], boosted)
        # kalan 6 arxiv: 3 öne (kota), 3 sona (aşım)
        self.assertEqual(sum(1 for i in result[1:4] if i["source_type"] == "arxiv"), 3)

    def test_score_order_preserved_within_source(self):
        items = [
            _mk("arxiv", keyword_hits=1),  # 1.5
            _mk("arxiv", keyword_hits=3),  # 4.5
            _mk("arxiv", keyword_hits=2),  # 3.0
        ]
        result = diversify(items, per_source_quota=5)
        self.assertEqual([i["keyword_hits"] for i in result], [3, 2, 1])

    def test_item_count_preserved(self):
        items = [_mk("a", points=i) for i in range(7)]
        self.assertEqual(len(diversify(items)), 7)

    def test_empty_list(self):
        self.assertEqual(diversify([]), [])

    def test_does_not_mutate_input(self):
        items = [_mk("arxiv", keyword_hits=1), _mk("hn", keyword_hits=4)]
        snapshot = [dict(i) for i in items]
        diversify(items)
        self.assertEqual(items, snapshot)
        self.assertNotIn("relevance_score", items[0])


if __name__ == "__main__":
    unittest.main()
