"""`src.telegram_card` deterministik kart renderer'ı için birim testleri.

Ağa istek atılmaz; yalnızca saf metin dönüşümü sınanır.
`python -m unittest tests.test_telegram_card -v` ile koşulur.
"""

from __future__ import annotations

import unittest

from src.telegram_card import render_card
from src.utils import format_week_tr

WEEK = "2026-W50"


class FullDataTests(unittest.TestCase):
    def test_full_card_renders_all_sections(self):
        cross = {
            "module_signals": [
                {"module_id": "modul-a", "text": "İlk sinyal metni", "url": "https://example.com/a"},
                {"module_id": "modul-a", "text": "İkinci sinyal", "url": "https://example.com/b"},
                {"module_id": "modul-a", "text": "Üçüncü sinyal (atlanır)", "url": "https://example.com/c"},
                {"module_id": "bilinmeyen-id", "text": "Adsız modül sinyali"},
            ],
            "top_3_opportunities": [
                {
                    "title": "Fırsat 1",
                    "what": "Ne olduğu",
                    "for_you": "Sana faydası",
                    "bridges": ["modul-a"],
                    "evidence_url": "https://example.com/ev1",
                }
            ],
            "institutional_reading_list": [
                {
                    "title": "Makale 1",
                    "doi_url": "https://doi.org/10.1000/xyz",
                    "module_id": "modul-a",
                    "reason": "neden",
                }
            ],
        }
        names = {"modul-a": "Modül A", "modul-b": "Modül B"}
        result = render_card(
            cross,
            names,
            WEEK,
            {"github": "https://github.com/x", "drive": "https://drive.google.com/x"},
        )

        self.assertIn(f"🧭 <b>Haftalık Beyin · {format_week_tr(WEEK)}</b>", result)
        self.assertIn("📡 <b>Bu hafta ne oldu</b>", result)
        self.assertIn(
            '• <b>Modül A</b>: İlk sinyal metni — <a href="https://example.com/a">kaynak</a>',
            result,
        )
        self.assertIn("<b>Modül A</b>: İkinci sinyal", result)
        # modül başına en çok 2 sinyal
        self.assertNotIn("Üçüncü sinyal", result)
        # module_names'te olmayan id → id'nin kendisi
        self.assertIn("<b>bilinmeyen-id</b>: Adsız modül sinyali", result)

        self.assertIn("🚀 <b>3 fırsat</b>", result)
        self.assertIn("1. <b>Fırsat 1</b>", result)
        self.assertIn("   Ne: Ne olduğu", result)
        self.assertIn("   Senin için: Sana faydası", result)
        self.assertIn('<a href="https://example.com/ev1">kanıt</a>', result)

        self.assertIn("🎓 <b>Okunacak makaleler (.edu.tr)</b>", result)
        self.assertIn('<a href="https://doi.org/10.1000/xyz">Makale 1</a>', result)

        self.assertIn("🔗 GitHub · Drive", result)
        self.assertIn('<a href="https://github.com/x">GitHub</a>', result)
        self.assertIn('<a href="https://drive.google.com/x">Drive</a>', result)

    def test_signal_without_url_has_no_link(self):
        cross = {"module_signals": [{"module_id": "m", "text": "metin"}]}
        result = render_card(cross, {"m": "Mod"}, WEEK)
        self.assertIn("<b>Mod</b>: metin", result)
        self.assertNotIn("kaynak", result)

    def test_opportunity_skips_empty_lines(self):
        cross = {
            "top_3_opportunities": [
                {"title": "T", "what": "", "for_you": "", "evidence_url": ""},
            ]
        }
        result = render_card(cross, {}, WEEK)
        self.assertIn("1. <b>T</b>", result)
        self.assertNotIn("Ne:", result)
        self.assertNotIn("Senin için:", result)
        self.assertNotIn("kanıt", result)

    def test_max_three_opportunities_and_articles(self):
        cross = {
            "top_3_opportunities": [
                {"title": f"F{i}", "what": "w"} for i in range(5)
            ],
            "institutional_reading_list": [
                {"title": f"M{i}", "doi_url": f"https://doi.org/10.1000/{i}"}
                for i in range(5)
            ],
        }
        result = render_card(cross, {}, WEEK)
        self.assertIn("3. <b>F2</b>", result)
        self.assertNotIn("F3", result)
        self.assertIn("M2", result)
        self.assertNotIn("M3", result)


class EmptyAndNoneTests(unittest.TestCase):
    def test_empty_dict_gives_header_and_fallback_only(self):
        result = render_card({}, {}, WEEK)
        self.assertIn("Haftalık Beyin", result)
        self.assertIn("Bu hafta karta girecek doğrulanmış sinyal çıkmadı.", result)
        self.assertNotIn("📡", result)
        self.assertNotIn("🚀", result)
        self.assertNotIn("🎓", result)
        self.assertNotIn("🔗", result)

    def test_none_and_wrong_type_fields_do_not_crash(self):
        cross = {
            "module_signals": None,
            "top_3_opportunities": [
                {"title": None, "what": None, "for_you": None, "evidence_url": None}
            ],
            "institutional_reading_list": [
                {"title": "sadece başlık", "doi_url": None}
            ],
        }
        result = render_card(cross, None, WEEK, None)
        self.assertIn("Haftalık Beyin", result)
        self.assertNotIn("📡", result)
        self.assertNotIn("🚀", result)
        self.assertNotIn("🎓", result)
        self.assertIn("Bu hafta karta girecek doğrulanmış sinyal çıkmadı.", result)

    def test_non_dict_inputs_do_not_crash(self):
        self.assertIn("Haftalık Beyin", render_card(None, None, WEEK, None))
        self.assertIn("Haftalık Beyin", render_card([], "not-a-dict", WEEK, []))
        self.assertIn(
            "Haftalık Beyin",
            render_card(
                {"module_signals": "not-a-list", "top_3_opportunities": 5},
                {},
                None,
                {},
            ),
        )

    def test_invalid_week_falls_back_to_raw_week(self):
        result = render_card({}, {}, "bogus")
        self.assertIn("Haftalık Beyin · bogus", result)


class EscapingTests(unittest.TestCase):
    def test_html_special_chars_escaped(self):
        cross = {
            "module_signals": [
                {
                    "module_id": "m",
                    "text": '<script>alert(1)</script> & <b>bold</b>',
                    "url": "https://x.com/a?b=1&c=2",
                }
            ]
        }
        names = {"m": "Mod <ü>"}
        result = render_card(cross, names, WEEK)
        self.assertNotIn("<script>", result)
        self.assertIn("&lt;script&gt;", result)
        self.assertIn("&amp;", result)
        self.assertIn("&lt;b&gt;bold&lt;/b&gt;", result)
        self.assertIn("Mod &lt;ü&gt;", result)
        self.assertIn('href="https://x.com/a?b=1&amp;c=2"', result)

    def test_javascript_url_not_linked(self):
        cross = {
            "module_signals": [
                {"module_id": "m", "text": "metin", "url": "javascript:alert(1)"},
            ],
            "top_3_opportunities": [
                {
                    "title": "t",
                    "what": "w",
                    "for_you": "f",
                    "evidence_url": "javascript:alert(2)",
                }
            ],
            "institutional_reading_list": [
                {"title": "makale", "doi_url": "javascript:alert(3)"},
            ],
        }
        result = render_card(cross, {"m": "Mod"}, WEEK)
        self.assertNotIn("javascript", result)
        self.assertNotIn("kaynak", result)
        self.assertNotIn("kanıt", result)
        self.assertNotIn("🎓", result)


class LinksSectionTests(unittest.TestCase):
    def test_no_links_section_when_links_empty_or_invalid(self):
        cross = {"module_signals": [{"module_id": "m", "text": "metin"}]}
        for links in (None, {}, {"github": "", "drive": "ftp://x"}, {"github": "  "}):
            result = render_card(cross, {"m": "Mod"}, WEEK, links)
            self.assertNotIn("🔗", result)

    def test_links_section_renders_only_valid_keys(self):
        cross = {"module_signals": [{"module_id": "m", "text": "metin"}]}
        result = render_card(
            cross,
            {"m": "Mod"},
            WEEK,
            {"github": "https://github.com/x", "drive": "", "other": "https://x"},
        )
        self.assertIn("🔗 GitHub · Drive", result)
        self.assertIn('<a href="https://github.com/x">GitHub</a>', result)
        self.assertNotIn("Drive</a>", result)
        self.assertNotIn("https://x", result)


class SizeLimitTests(unittest.TestCase):
    def test_card_trimmed_to_3800_from_end(self):
        names: dict[str, str] = {}
        signals = []
        for i in range(40):
            mid = f"mod-{i}"
            names[mid] = f"Mod {i}"
            signals.append({"module_id": mid, "text": f"sinyal-{i} " + "x" * 300})
        cross = {"module_signals": signals}
        result = render_card(cross, names, WEEK)
        self.assertLessEqual(len(result), 3800)
        self.assertIn("sinyal-0", result)
        self.assertNotIn("sinyal-39", result)

    def test_articles_trimmed_before_signals(self):
        names: dict[str, str] = {}
        signals = []
        for i in range(15):
            mid = f"mod-{i}"
            names[mid] = f"Mod {i}"
            signals.append({"module_id": mid, "text": f"sinyal-{i} " + "x" * 200})
        articles = [
            {"title": f"Makale {i} " + "y" * 300, "doi_url": f"https://doi.org/10.1000/{i}"}
            for i in range(10)
        ]
        cross = {
            "module_signals": signals,
            "institutional_reading_list": articles,
        }
        result = render_card(cross, names, WEEK)
        self.assertLessEqual(len(result), 3800)
        # makaleler önce eksiltildiği için hiçbiri kalmamış olmalı
        self.assertNotIn("🎓", result)
        # sinyaller (en azından ilki) hâlâ duruyor
        self.assertIn("sinyal-0", result)


if __name__ == "__main__":
    unittest.main()
