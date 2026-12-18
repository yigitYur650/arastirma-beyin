"""`src.synthesize` için birim testleri.

Ağa istek atılmaz: `src.synthesize.call_agy` mock'lanır; `brain/` klasörüne yazılmaz
(`CROSS_SYNTHESIS_DIR` ve `CONCEPTS_DIR` geçici klasöre patch'lenir).
`python -m unittest discover -s tests -v` ile koşulur.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.synthesize import (
    ABBREVIATIONS,
    _compact_list,
    _fit_sentence,
    ground_cross_result,
    run_cross_synthesis,
)


class CompactListTests(unittest.TestCase):
    def test_truncates_string_fields_and_limits_items(self):
        items = [
            {"title": "a" * 50, "count": 5},
            {"title": "b" * 50, "tags": ["x", "y"]},
            {"title": "c" * 50},
        ]
        out = _compact_list(items, max_items=2, max_field_chars=10)
        self.assertEqual(len(out), 2)
        self.assertEqual(out[0]["title"], "a" * 10)
        self.assertEqual(out[0]["count"], 5)
        self.assertEqual(out[1]["title"], "b" * 10)
        self.assertEqual(out[1]["tags"], ["x", "y"])

    def test_short_strings_unchanged(self):
        out = _compact_list([{"title": "kısa"}], max_items=5, max_field_chars=300)
        self.assertEqual(out[0]["title"], "kısa")

    def test_empty_list(self):
        self.assertEqual(_compact_list([], max_items=3, max_field_chars=10), [])

    def test_non_dict_items_passed_through(self):
        out = _compact_list([{"a": "x"}, 42], max_items=5, max_field_chars=10)
        self.assertEqual(out, [{"a": "x"}, 42])


class GroundCrossResultTests(unittest.TestCase):
    def test_allowed_url_kept(self):
        result = {"module_signals": [{"module_id": "m", "text": "t", "url": "https://example.com/a"}]}
        out, dropped = ground_cross_result(result, {"https://example.com/a"})
        self.assertEqual(out["module_signals"][0]["url"], "https://example.com/a")
        self.assertEqual(dropped, 0)

    def test_disallowed_url_cleared(self):
        result = {"module_signals": [{"module_id": "m", "text": "t", "url": "https://evil.com/x"}]}
        out, dropped = ground_cross_result(result, {"https://example.com/a"})
        self.assertEqual(out["module_signals"][0]["url"], "")
        self.assertEqual(dropped, 1)

    def test_trailing_slash_and_scheme_normalized(self):
        result = {
            "module_signals": [{"module_id": "m", "text": "t", "url": "http://example.com/a"}],
            "top_3_opportunities": [{"title": "t", "evidence_url": "https://example.com/b/"}],
        }
        allowed = {"https://example.com/a/", "http://example.com/b"}
        out, dropped = ground_cross_result(result, allowed)
        self.assertEqual(out["module_signals"][0]["url"], "http://example.com/a")
        self.assertEqual(out["top_3_opportunities"][0]["evidence_url"], "https://example.com/b/")
        self.assertEqual(dropped, 0)

    def test_invalid_doi_article_dropped(self):
        result = {
            "institutional_reading_list": [
                {"title": "İyi", "doi_url": "https://doi.org/10.1000/ok", "module_id": "m"},
                {"title": "Kötü", "doi_url": "https://doi.org/10.1000/fake", "module_id": "m"},
            ]
        }
        out, dropped = ground_cross_result(result, {"https://doi.org/10.1000/ok"})
        self.assertEqual(len(out["institutional_reading_list"]), 1)
        self.assertEqual(out["institutional_reading_list"][0]["title"], "İyi")
        self.assertEqual(dropped, 1)

    def test_empty_doi_article_dropped(self):
        result = {
            "institutional_reading_list": [
                {"title": "Boş doi", "doi_url": "", "module_id": "m"},
            ]
        }
        out, dropped = ground_cross_result(result, set())
        self.assertEqual(out["institutional_reading_list"], [])
        self.assertEqual(dropped, 1)

    def test_pure_does_not_mutate_input(self):
        result = {"module_signals": [{"module_id": "m", "text": "t", "url": "https://evil.com/x"}]}
        ground_cross_result(result, {"https://example.com/a"})
        self.assertEqual(result["module_signals"][0]["url"], "https://evil.com/x")


class FitSentenceTests(unittest.TestCase):
    def test_short_text_returned_unchanged(self):
        text = "Kısa bir cümle."
        self.assertEqual(_fit_sentence(text, 50), text)

    def test_within_limit_unchanged(self):
        text = "Tam sınır."
        self.assertEqual(_fit_sentence(text, len(text)), text)

    def test_two_sentences_cuts_at_first_sentence_end(self):
        text = "Birinci cümle bitti. İkinci cümle bu sınırın dışında kalıyor."
        self.assertEqual(_fit_sentence(text, 40), "Birinci cümle bitti.")

    def test_multiple_sentences_takes_last_fitting_sentence_end(self):
        text = "Bir. İki. Üçüncü cümle burada çok uzun devam ediyor."
        self.assertEqual(_fit_sentence(text, 15), "Bir. İki.")

    def test_question_and_exclamation_endings(self):
        text = "Hazır mısın? Evet! Bu kısım kesilmeli."
        self.assertEqual(_fit_sentence(text, 20), "Hazır mısın? Evet!")

    def test_no_sentence_end_cuts_at_word_boundary_with_ellipsis(self):
        text = "kelime " * 30
        out = _fit_sentence(text.strip(), 20)
        self.assertTrue(out.endswith("…"))
        self.assertLessEqual(len(out), 20)
        self.assertNotIn("  ", out)
        self.assertTrue(out[:-1].endswith("kelime"))

    def test_sentence_end_outside_limit_cuts_at_word_boundary(self):
        text = "Bu uzun bir cümle ve noktası çok sonra geliyor."
        out = _fit_sentence(text, 20)
        self.assertTrue(out.endswith("…"))
        self.assertLessEqual(len(out), 20)
        self.assertEqual(out, "Bu uzun bir cümle…")

    def test_empty_text(self):
        self.assertEqual(_fit_sentence("", 10), "")

    def test_abbreviations_are_not_sentence_ends(self):
        for abbr in ABBREVIATIONS:
            with self.subTest(abbr=abbr):
                first = f"Başlangıç {abbr} devam eden cümle burada bitiyor."
                text = f"{first} Sonraki cümle bu sınırın dışında kalıyor."
                self.assertEqual(_fit_sentence(text, len(first) + 5), first)

    def test_abbreviation_matching_is_case_insensitive(self):
        first = "Bu bir ÖR. örnek cümlesi."
        text = f"{first} Sonraki cümle bu sınırın dışında kalıyor."
        self.assertEqual(_fit_sentence(text, len(first) + 5), first)

        first = "Kontrolü DR. Ahmet yaptı."
        text = f"{first} Sonraki cümle bu sınırın dışında kalıyor."
        self.assertEqual(_fit_sentence(text, len(first) + 5), first)

    def test_initials_are_not_sentence_ends(self):
        first = "M. Ulaş bugün toplantıya geldi."
        text = f"{first} İkinci cümle bu sınırın dışında kalıyor."
        self.assertEqual(_fit_sentence(text, len(first) + 5), first)

        first = "M. A. Yılmaz raporu imzaladı."
        text = f"{first} İkinci cümle bu sınırın dışında kalıyor."
        self.assertEqual(_fit_sentence(text, len(first) + 5), first)

    def test_decimal_number_is_not_sentence_end(self):
        first = "Pi 3.14 olarak bilinir."
        text = f"{first} İkinci cümle bu sınırın dışında kalıyor."
        self.assertEqual(_fit_sentence(text, len(first) + 5), first)

        # Kesme sınırı tam ondalık noktadan sonra gelirse ("3.") cümle sonu sayılmamalı.
        text = "Değer 3.5 arttı ve cümle devam ediyor."
        limit = text.index("3.") + 2
        out = _fit_sentence(text, limit)
        self.assertTrue(out.endswith("…"))
        self.assertLessEqual(len(out), limit)
        self.assertNotIn("3.", out)

    def test_abbreviation_at_limit_boundary_not_sentence_end(self):
        text = "Birinci cümle bitti. Dr. Ahmet geldi ve devam etti."
        limit = text.index("Dr.") + len("Dr.")
        self.assertEqual(_fit_sentence(text, limit), "Birinci cümle bitti.")


class RunCrossSynthesisTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp_path = Path(self._tmp.name)
        self._cross_patch = patch("src.synthesize.CROSS_SYNTHESIS_DIR", tmp_path / "_cross_synthesis")
        self._concepts_patch = patch("src.synthesize.CONCEPTS_DIR", tmp_path / "_kavramlar")
        self._cross_patch.start()
        self._concepts_patch.start()
        self.addCleanup(self._cross_patch.stop)
        self.addCleanup(self._concepts_patch.stop)

    def _module_outputs(self):
        return [
            {
                "module_id": "m1",
                "module_name": "Modül Bir",
                "living_rel": "m1/Modül Bir - Ana Bilgi.md",
                "key_concepts": ["K1"],
                "weekly_highlights": ["vurucu sinyal"],
                "institutional_papers": [],
                "top_signals": [
                    {"title": "Sinyal", "url": "https://example.com/ok", "why_it_matters": "önemli"},
                ],
                "allowed_urls": [
                    "https://example.com/ok",
                    "https://example.com/ev",
                    "https://doi.org/10.1000/ok",
                ],
            },
            {
                "module_id": "m2",
                "module_name": "Modül İki",
                "living_rel": "m2/Modül İki - Ana Bilgi.md",
                "key_concepts": ["K2"],
                "weekly_highlights": [],
                "institutional_papers": [],
                "top_signals": [],
                "allowed_urls": [],
            },
        ]

    def test_generates_html_card_without_fabricated_urls(self):
        fake = {
            "cross_brief_markdown": "---\nweek: 2026-W50\n---\n\n## Özet",
            "key_concepts": ["Test Kavramı"],
            "module_signals": [
                {"module_id": "m1", "text": "Somut sinyal", "url": "https://example.com/ok"},
                {"module_id": "m1", "text": "Uydurma kaynaklı sinyal", "url": "https://uydurma-kaynak.com/fake"},
            ],
            "top_3_opportunities": [
                {
                    "title": "Fırsat",
                    "what": "Ne olduğu",
                    "for_you": "Bu hafta şu somut adımı at.",
                    "bridges": ["m1", "m2"],
                    "evidence_url": "https://example.com/ev",
                }
            ],
            "institutional_reading_list": [
                {
                    "title": "Geçerli Makale",
                    "doi_url": "https://doi.org/10.1000/ok",
                    "module_id": "m1",
                    "reason": "neden",
                },
                {
                    "title": "Uydurma Makale",
                    "doi_url": "https://uydurma-kaynak.com/doi",
                    "module_id": "m1",
                    "reason": "kötü",
                },
            ],
        }
        global_cfg = {
            "reader_profile": "Test okuyucu profili.",
            "github_repo_url": "",
            "drive_folder_url": "",
        }

        with patch("src.synthesize.call_agy", return_value=fake):
            result = run_cross_synthesis(self._module_outputs(), "2026-W50", global_cfg)

        card = result["telegram_card"]
        # Kart HTML olarak üretildi.
        self.assertIn("<b>", card)
        self.assertIn("🧭", card)
        # Uydurma URL karta girmedi (grounding temizledi).
        self.assertNotIn("uydurma-kaynak.com", card)
        # Yer tutucu metin prompt'a/karta hiç girmiyor.
        self.assertNotIn("(git remote", card)

        # Grounding sonucun yapılandırılmış alanlarına da yansıdı.
        signals = result["module_signals"]
        self.assertEqual(signals[0]["url"], "https://example.com/ok")
        self.assertEqual(signals[1]["url"], "")
        self.assertEqual(len(result["institutional_reading_list"]), 1)
        self.assertEqual(result["institutional_reading_list"][0]["title"], "Geçerli Makale")

        # DASHBOARD uyumluluğu: summary yoksa what'tan türetilir.
        self.assertEqual(result["top_3_opportunities"][0]["summary"], "Ne olduğu")

    def test_placeholder_links_never_sent_to_prompt(self):
        fake = {
            "cross_brief_markdown": "---\nweek: 2026-W50\n---\n\n## Özet",
            "key_concepts": [],
            "module_signals": [],
            "top_3_opportunities": [],
            "institutional_reading_list": [],
        }
        global_cfg = {"reader_profile": "P", "github_repo_url": "", "drive_folder_url": ""}
        with patch("src.synthesize.call_agy", return_value=fake) as call:
            run_cross_synthesis(self._module_outputs(), "2026-W50", global_cfg)
            prompt = call.call_args.kwargs["prompt"]
        self.assertNotIn("(git remote", prompt)
        self.assertNotIn("(rclone Drive", prompt)


if __name__ == "__main__":
    unittest.main()
