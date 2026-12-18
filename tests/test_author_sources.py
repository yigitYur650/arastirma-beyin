"""`src.author_sources` veri katmanı için birim testleri.

Ağa çıkılmaz: `requests.Session`/oturum nesneleri mock'lanır.
Çalıştırma: `.venv\\Scripts\\python.exe -m unittest tests.test_author_sources -v`
"""

from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import MagicMock, patch

import requests

from src.author_sources import (
    USER_AGENT,
    fetch_author_works,
    get_author,
    normalize_name,
    pick_author,
    search_authors,
)


class _FakeResp:
    def __init__(self, payload=None, status_code: int = 200, json_exc: Exception | None = None):
        self._payload = payload
        self.status_code = status_code
        self._json_exc = json_exc

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def json(self):
        if self._json_exc is not None:
            raise self._json_exc
        return self._payload


def _mock_session(payload=None, *, status_code: int = 200, side_effect=None, json_exc=None) -> MagicMock:
    session = MagicMock()
    session.headers = {}
    if side_effect is not None:
        session.get.side_effect = side_effect
    else:
        session.get.return_value = _FakeResp(payload, status_code=status_code, json_exc=json_exc)
    return session


class NormalizeNameTests(unittest.TestCase):
    def test_turkish_letters_and_case(self):
        self.assertEqual(normalize_name("Ayşe DEMİR"), "ayse demir")

    def test_dotted_capital_i_and_cedilla(self):
        self.assertEqual(normalize_name("İsmail Çağrı"), "ismail cagri")

    def test_punctuation_and_multiple_spaces(self):
        self.assertEqual(normalize_name("  Ali-    Veli,  Öztürk!  "), "ali veli ozturk")

    def test_other_diacritics_removed_via_nfkd(self):
        self.assertEqual(normalize_name("José  Müller"), "jose muller")

    def test_empty_input(self):
        self.assertEqual(normalize_name(""), "")


class SearchAuthorsTests(unittest.TestCase):
    def _payload(self):
        return {
            "results": [
                {
                    "id": "https://openalex.org/A1234567890",
                    "display_name": "Ayşe Demir",
                    "works_count": 42,
                    "cited_by_count": 310,
                    "last_known_institutions": [
                        {"display_name": "Örnek Üniversitesi"},
                        {"display_name": "İstanbul Teknik Üniversitesi"},
                    ],
                    "orcid": "https://orcid.org/0000-0002-1234-5678",
                    "x_concepts": [
                        {"display_name": "Computer Science"},
                        {"display_name": "Artificial Intelligence"},
                        {"display_name": "Optimization"},
                        {"display_name": "Fourth Concept"},
                    ],
                },
                {
                    "id": "https://openalex.org/A999",
                    "display_name": "Mehmet Demir",
                    "works_count": 3,
                    "cited_by_count": 5,
                    "last_known_institutions": None,
                    "orcid": None,
                    "topics": [
                        {"display_name": "Topic A"},
                        {"display_name": "Topic B"},
                    ],
                },
            ]
        }

    def test_maps_response_fields(self):
        session = _mock_session(self._payload())
        out = search_authors("Ayşe Demir", session=session, limit=5)

        self.assertEqual(len(out), 2)
        first = out[0]
        self.assertEqual(first["id"], "A1234567890")
        self.assertEqual(first["name"], "Ayşe Demir")
        self.assertEqual(first["works_count"], 42)
        self.assertEqual(first["cited_by_count"], 310)
        self.assertEqual(
            first["institutions"],
            ["Örnek Üniversitesi", "İstanbul Teknik Üniversitesi"],
        )
        self.assertEqual(first["orcid"], "https://orcid.org/0000-0002-1234-5678")
        self.assertTrue(first["name_match"])
        self.assertEqual(
            first["top_concepts"],
            ["Computer Science", "Artificial Intelligence", "Optimization"],
        )

        second = out[1]
        self.assertEqual(second["id"], "A999")
        self.assertEqual(second["institutions"], [])
        self.assertEqual(second["orcid"], "")
        self.assertFalse(second["name_match"])
        self.assertEqual(second["top_concepts"], ["Topic A", "Topic B"])

        args, kwargs = session.get.call_args
        self.assertEqual(args[0], "https://api.openalex.org/authors")
        self.assertEqual(kwargs["params"], {"search": "Ayşe Demir", "per-page": 5})

    def test_default_session_sets_user_agent_without_email(self):
        with patch("src.author_sources.requests.Session") as session_cls:
            fake = MagicMock()
            fake.get.return_value = _FakeResp({"results": []})
            session_cls.return_value = fake

            out = search_authors("Ali Veli")

        self.assertEqual(out, [])
        fake.headers.__setitem__.assert_called_with("User-Agent", USER_AGENT)
        self.assertEqual(USER_AGENT, "second-brain-author-digest/1.0")
        self.assertNotIn("@", USER_AGENT)
        fake.close.assert_called_once()

    def test_http_error_returns_empty_and_warns(self):
        session = _mock_session({"results": []}, status_code=500)
        buf = io.StringIO()
        with redirect_stdout(buf):
            out = search_authors("Ali Veli", session=session)
        self.assertEqual(out, [])
        self.assertIn("[WARN]", buf.getvalue())

    def test_timeout_returns_empty_and_warns(self):
        session = _mock_session(side_effect=requests.Timeout("zaman aşımı"))
        buf = io.StringIO()
        with redirect_stdout(buf):
            out = search_authors("Ali Veli", session=session)
        self.assertEqual(out, [])
        self.assertIn("[WARN]", buf.getvalue())

    def test_unexpected_json_shape_does_not_raise(self):
        for payload in ([], {"results": "bozuk"}, {"results": [None, 5, {"display_name": None}]}):
            session = _mock_session(payload)
            with redirect_stdout(io.StringIO()):
                out = search_authors("Ali Veli", session=session)
            self.assertEqual(out, [])

    def test_bad_json_returns_empty(self):
        session = _mock_session(json_exc=ValueError("json yok"))
        with redirect_stdout(io.StringIO()):
            out = search_authors("Ali Veli", session=session)
        self.assertEqual(out, [])


class PickAuthorTests(unittest.TestCase):
    @staticmethod
    def _c(name: str, works: int, match: bool) -> dict:
        return {"id": f"A{works}", "name": name, "works_count": works, "name_match": match}

    def test_empty_candidates(self):
        self.assertEqual(pick_author([], "Ali Veli"), (None, False))

    def test_single_name_match_selected(self):
        cand = self._c("Ali Veli", 10, True)
        other = self._c("Ali Veliyev", 500, False)
        selected, ambiguous = pick_author([other, cand], "Ali Veli")
        self.assertIs(selected, cand)
        self.assertFalse(ambiguous)

    def test_multiple_matches_with_threefold_dominance(self):
        top = self._c("Ali Veli", 30, True)
        second = self._c("Ali Veli", 10, True)
        selected, ambiguous = pick_author([second, top], "Ali Veli")
        self.assertIs(selected, top)
        self.assertFalse(ambiguous)

    def test_multiple_matches_without_threefold_dominance_is_ambiguous(self):
        top = self._c("Ali Veli", 29, True)
        second = self._c("Ali Veli", 10, True)
        self.assertEqual(pick_author([top, second], "Ali Veli"), (None, True))

    def test_exactly_threefold_is_selected(self):
        top = self._c("Ali Veli", 30, True)
        second = self._c("Ali Veli", 10, True)
        selected, ambiguous = pick_author([top, second], "Ali Veli")
        self.assertIs(selected, top)
        self.assertFalse(ambiguous)

    def test_no_name_match_is_ambiguous(self):
        cands = [self._c("Ali Veli", 100, False), self._c("Veli Ali", 50, False)]
        self.assertEqual(pick_author(cands, "Ali Veli"), (None, True))


class GetAuthorTests(unittest.TestCase):
    def test_accepts_short_id_and_full_url(self):
        payload = {
            "id": "https://openalex.org/A1234567890",
            "display_name": "Ayşe Demir",
            "works_count": 42,
            "cited_by_count": 310,
            "last_known_institutions": [{"display_name": "Örnek Üniversitesi"}],
            "orcid": "https://orcid.org/0000-0002-1234-5678",
            "x_concepts": [{"display_name": "Computer Science"}],
        }
        for author_id in ("A1234567890", "https://openalex.org/A1234567890"):
            session = _mock_session(payload)
            out = get_author(author_id, session=session)
            self.assertIsNotNone(out)
            self.assertEqual(out["id"], "A1234567890")
            self.assertTrue(out["name_match"])
            self.assertEqual(session.get.call_args[0][0], "https://api.openalex.org/authors/A1234567890")

    def test_error_returns_none(self):
        session = _mock_session(side_effect=requests.ConnectionError("ağ yok"))
        with redirect_stdout(io.StringIO()):
            self.assertIsNone(get_author("A1", session=session))


class FetchAuthorWorksTests(unittest.TestCase):
    def _payload(self):
        return {
            "results": [
                {
                    "id": "https://openalex.org/W1",
                    "display_name": "First Paper",
                    "publication_date": "2026-05-01",
                    "publication_year": 2026,
                    "type": "article",
                    "primary_location": {
                        "source": {"display_name": "Journal of Tests"},
                        "landing_page_url": "https://example.org/landing",
                    },
                    "doi": "https://doi.org/10.1234/ABC.1",
                    "abstract_inverted_index": {
                        "Hello": [0],
                        "world": [1],
                        "again": [2],
                    },
                    "open_access": {"is_oa": True, "oa_url": "https://example.org/oa.pdf"},
                    "best_oa_location": {"pdf_url": "https://example.org/best.pdf"},
                    "cited_by_count": 7,
                    "authorships": [
                        {"author": {"id": "https://openalex.org/A1234567890", "display_name": "Ayşe Demir"}},
                        {"author": {"id": "https://openalex.org/A2", "display_name": "Ayşe Yılmaz"}},
                        {"author": {"id": "https://openalex.org/A3", "display_name": "John Doe"}},
                    ],
                },
                {
                    # Aynı DOI: tekilleştirilmeli
                    "id": "https://openalex.org/W2",
                    "display_name": "First Paper Duplicate",
                    "doi": "10.1234/abc.1",
                },
                {
                    # Başlıksız: atlanmalı
                    "id": "https://openalex.org/W3",
                    "display_name": "   ",
                    "doi": "10.1234/no-title",
                },
                {
                    # DOI yok, openalex URL'sine düşmeli
                    "id": "https://openalex.org/W4",
                    "title": "No DOI Paper",
                    "publication_date": "2025-01-15T00:00:00",
                    "authorships": [],
                },
                {
                    # DOI yok ama landing_page_url var: o kullanılmalı
                    "id": "https://openalex.org/W5",
                    "display_name": "Landing Paper",
                    "primary_location": {"landing_page_url": "https://journal.example/paper5"},
                },
            ]
        }

    def test_maps_abstract_doi_dedupe_title_and_landing(self):
        session = _mock_session(self._payload())
        works = fetch_author_works("A1234567890", session=session, limit=25)

        self.assertEqual([w["openalex_id"] for w in works], ["W1", "W4", "W5"])

        first = works[0]
        self.assertEqual(first["title"], "First Paper")
        self.assertEqual(first["publication_date"], "2026-05-01")
        self.assertEqual(first["year"], 2026)
        self.assertEqual(first["type"], "article")
        self.assertEqual(first["venue"], "Journal of Tests")
        self.assertEqual(first["doi_url"], "https://doi.org/10.1234/abc.1")
        self.assertEqual(first["landing_url"], "https://doi.org/10.1234/abc.1")
        self.assertEqual(first["abstract"], "Hello world again")
        self.assertTrue(first["is_oa"])
        self.assertEqual(first["oa_pdf_url"], "https://example.org/best.pdf")
        self.assertEqual(first["cited_by_count"], 7)
        self.assertEqual(first["coauthors"], ["Ayşe Yılmaz", "John Doe"])

        no_doi = works[1]
        self.assertEqual(no_doi["title"], "No DOI Paper")
        self.assertEqual(no_doi["doi_url"], "")
        self.assertEqual(no_doi["landing_url"], "https://openalex.org/W4")
        self.assertEqual(no_doi["publication_date"], "2025-01-15")
        self.assertEqual(no_doi["year"], 2025)
        self.assertEqual(no_doi["abstract"], "")

        landing = works[2]
        self.assertEqual(landing["doi_url"], "")
        self.assertEqual(landing["landing_url"], "https://journal.example/paper5")

        args, kwargs = session.get.call_args
        self.assertEqual(args[0], "https://api.openalex.org/works")
        self.assertEqual(
            kwargs["params"],
            {
                "filter": "author.id:A1234567890",
                "sort": "publication_date:desc",
                "per-page": 25,
            },
        )

    def test_accepts_full_url_and_limits_abstract_to_2000(self):
        long_index = {"kelime": list(range(600))}
        payload = {
            "results": [
                {
                    "id": "https://openalex.org/W9",
                    "display_name": "Long Abstract",
                    "abstract_inverted_index": long_index,
                }
            ]
        }
        session = _mock_session(payload)
        works = fetch_author_works("https://openalex.org/A1234567890", session=session)
        self.assertEqual(len(works), 1)
        self.assertEqual(len(works[0]["abstract"]), 2000)
        self.assertEqual(session.get.call_args[1]["params"]["filter"], "author.id:A1234567890")

    def test_coauthors_limited_to_six_and_deduped(self):
        authorships = [
            {"author": {"id": "https://openalex.org/A1", "display_name": "Self Author"}}
        ]
        for i in range(8):
            authorships.append({"author": {"id": f"https://openalex.org/B{i}", "display_name": f"Coauthor {i}"}})
        authorships.append({"author": {"id": "https://openalex.org/C0", "display_name": "Coauthor 0"}})
        payload = {
            "results": [
                {
                    "id": "https://openalex.org/W10",
                    "display_name": "Many Authors",
                    "authorships": authorships,
                }
            ]
        }
        session = _mock_session(payload)
        works = fetch_author_works("A1", session=session)
        self.assertEqual(
            works[0]["coauthors"],
            [f"Coauthor {i}" for i in range(6)],
        )

    def test_error_and_bad_shape_return_empty(self):
        session = _mock_session(side_effect=requests.Timeout("timeout"))
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(fetch_author_works("A1", session=session), [])
        self.assertIn("[WARN]", buf.getvalue())

        session2 = _mock_session({"results": "bozuk"})
        self.assertEqual(fetch_author_works("A1", session=session2), [])

        session3 = _mock_session(["beklenmeyen"])
        self.assertEqual(fetch_author_works("A1", session=session3), [])

        session4 = _mock_session({"results": [None, "x", {"id": "W1", "title": None}]})
        self.assertEqual(fetch_author_works("A1", session=session4), [])


if __name__ == "__main__":
    unittest.main()
