"""OpenAlex üzerinden yazar arama, seçme ve yazarın makalelerini çekme veri katmanı.

Telegram'dan gelen bir akademisyen adıyla OpenAlex'te yazar adayı aranır,
`pick_author` ile güvenli/tek anlamlı seçim yapılır ve seçilen yazarın son
makaleleri özetleme modülüne hazır sözlükler hâlinde döndürülür.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

import requests

from .utils import extract_doi

BASE_URL = "https://api.openalex.org"
USER_AGENT = "second-brain-author-digest/1.0"
REQUEST_TIMEOUT = 25
ABSTRACT_MAX_LEN = 2000
MAX_CONCEPTS = 3
MAX_COAUTHORS = 6

_TR_MAP = str.maketrans(
    {
        "ı": "i",
        "İ": "i",
        "ş": "s",
        "Ş": "s",
        "ğ": "g",
        "Ğ": "g",
        "ü": "u",
        "Ü": "u",
        "ö": "o",
        "Ö": "o",
        "ç": "c",
        "Ç": "c",
    }
)


def normalize_name(name: str) -> str:
    """Adı karşılaştırmaya uygun ASCII küçük harfli biçime çevirir."""
    if not isinstance(name, str):
        name = "" if name is None else str(name)
    text = name.translate(_TR_MAP)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.lower()
    text = re.sub(r"[^a-z0-9\s]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _to_int(value: Any) -> int:
    try:
        if value is None or isinstance(value, bool):
            return 0
        return int(value)
    except (TypeError, ValueError):
        return 0


def _short_id(raw_id: Any) -> str:
    """OpenAlex kimliğini kısa biçime indirir (URL ise son parçayı alır)."""
    if not isinstance(raw_id, str):
        return ""
    text = raw_id.strip().rstrip("/")
    if not text:
        return ""
    return text.rsplit("/", 1)[-1]


def _clean_text(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return re.sub(r"\s+", " ", value).strip()


def _reconstruct_abstract(inv_index: Any, max_len: int = ABSTRACT_MAX_LEN) -> str:
    """OpenAlex `abstract_inverted_index` yapısını kelime sırasına göre metne çevirir.

    `src/sources/openalex.py` içindeki yardımcı 1600 karakterde kesiyor; burada
    özet modülü için 2000 karakter sınırı gerektiğinden ayrı uygulanır.
    """
    if not isinstance(inv_index, dict):
        return ""
    positions: list[tuple[int, str]] = []
    for word, idx_list in inv_index.items():
        if not isinstance(word, str) or not isinstance(idx_list, list):
            continue
        for pos in idx_list:
            if isinstance(pos, int) and not isinstance(pos, bool):
                positions.append((pos, word))
    positions.sort(key=lambda pair: pair[0])
    return " ".join(word for _, word in positions)[:max_len]


def _extract_concepts(raw: dict[str, Any]) -> list[str]:
    for field in ("x_concepts", "topics"):
        entries = _as_list(raw.get(field))
        names: list[str] = []
        for entry in entries:
            if isinstance(entry, dict):
                label = _clean_text(entry.get("display_name") or entry.get("name"))
            elif isinstance(entry, str):
                label = _clean_text(entry)
            else:
                label = ""
            if label and label not in names:
                names.append(label)
            if len(names) >= MAX_CONCEPTS:
                break
        if names:
            return names
    return []


def _extract_institutions(raw: dict[str, Any]) -> list[str]:
    names: list[str] = []
    for entry in _as_list(raw.get("last_known_institutions")):
        label = ""
        if isinstance(entry, dict):
            label = _clean_text(entry.get("display_name") or entry.get("name"))
        elif isinstance(entry, str):
            label = _clean_text(entry)
        if label and label not in names:
            names.append(label)
    if not names:
        single = raw.get("last_known_institution")
        if isinstance(single, dict):
            label = _clean_text(single.get("display_name") or single.get("name"))
            if label:
                names.append(label)
    return names


def _map_author(raw: Any, query_name: str | None = None) -> dict[str, Any] | None:
    """OpenAlex yazar nesnesini aday sözlüğüne çevirir; bozuksa None."""
    if not isinstance(raw, dict):
        return None
    name = _clean_text(raw.get("display_name") or raw.get("name"))
    if not name:
        return None
    orcid = raw.get("orcid")
    orcid_str = orcid.strip() if isinstance(orcid, str) else ""
    if query_name is None:
        name_match = True
    else:
        name_match = normalize_name(name) == normalize_name(query_name)
    return {
        "id": _short_id(raw.get("id")),
        "name": name,
        "works_count": _to_int(raw.get("works_count")),
        "cited_by_count": _to_int(raw.get("cited_by_count")),
        "institutions": _extract_institutions(raw),
        "orcid": orcid_str,
        "name_match": name_match,
        "top_concepts": _extract_concepts(raw),
    }


def _fetch_json(session: Any, url: str, params: dict[str, Any], label: str) -> Any:
    """GET isteği yapar; hata/timeout durumunda uyarı basıp None döndürür."""
    own_session = session is None
    sess = session
    if own_session:
        try:
            sess = requests.Session()
            sess.headers["User-Agent"] = USER_AGENT
        except Exception as exc:  # pragma: no cover - savunma amaçlı
            print(f"[WARN] OpenAlex {label} oturumu kurulamadı: {exc}")
            return None
    try:
        resp = sess.get(url, params=params, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        return resp.json()
    except Exception as exc:
        print(f"[WARN] OpenAlex {label} hatası: {exc}")
        return None
    finally:
        if own_session and sess is not None:
            try:
                sess.close()
            except Exception:
                pass


def _clamp_limit(limit: Any, default: int = 5) -> int:
    try:
        value = int(limit)
    except (TypeError, ValueError):
        value = default
    return max(1, min(value, 200))


def search_authors(name: str, session: Any = None, limit: int = 5) -> list[dict[str, Any]]:
    """OpenAlex'te ad soyad ile yazar arar ve aday sözlüklerini döndürür."""
    query = name.strip() if isinstance(name, str) else ""
    if not query:
        return []
    data = _fetch_json(
        session,
        f"{BASE_URL}/authors",
        {"search": query, "per-page": _clamp_limit(limit)},
        "yazar arama",
    )
    if not isinstance(data, dict):
        return []
    candidates: list[dict[str, Any]] = []
    for raw in _as_list(data.get("results")):
        mapped = _map_author(raw, query)
        if mapped is not None:
            candidates.append(mapped)
    return candidates


def pick_author(candidates: list[dict[str, Any]], name: str) -> tuple[dict[str, Any] | None, bool]:
    """Adaylar arasından güvenle seçim yapar; `(seçilen, belirsiz_mi)` döndürür."""
    if not isinstance(candidates, list) or not candidates:
        return None, False
    matches = [c for c in candidates if isinstance(c, dict) and c.get("name_match") is True]
    if not matches:
        return None, True
    if len(matches) == 1:
        return matches[0], False
    ranked = sorted(matches, key=lambda c: _to_int(c.get("works_count")), reverse=True)
    top, second = ranked[0], ranked[1]
    top_works = _to_int(top.get("works_count"))
    second_works = _to_int(second.get("works_count"))
    if top_works > 0 and top_works >= 3 * second_works:
        return top, False
    return None, True


def get_author(author_id: str, session: Any = None) -> dict[str, Any] | None:
    """Kimlikle (kısa id ya da tam URL) tek yazarı getirir."""
    short = _short_id(author_id)
    if not short:
        print("[WARN] OpenAlex yazar getirme: geçersiz yazar kimliği")
        return None
    data = _fetch_json(
        session,
        f"{BASE_URL}/authors/{short}",
        {},
        "yazar getirme",
    )
    if not isinstance(data, dict):
        return None
    return _map_author(data, None)


def _first_dict(*values: Any) -> dict[str, Any]:
    for value in values:
        if isinstance(value, dict):
            return value
    return {}


def _map_work(work: Any, author_short_id: str) -> dict[str, Any] | None:
    """OpenAlex çalışma nesnesini makale sözlüğüne çevirir; başlıksızsa None."""
    if not isinstance(work, dict):
        return None
    title = _clean_text(work.get("display_name") or work.get("title"))
    if not title:
        return None

    openalex_id = _short_id(work.get("id"))
    pub_date = ""
    raw_date = work.get("publication_date")
    if isinstance(raw_date, str):
        pub_date = raw_date.strip()[:10]

    raw_year = work.get("publication_year")
    year: int | None
    if raw_year is None and len(pub_date) >= 4 and pub_date[:4].isdigit():
        year = int(pub_date[:4])
    else:
        parsed_year = _to_int(raw_year)
        year = parsed_year if parsed_year > 0 else None

    primary_location = _first_dict(work.get("primary_location"))
    source = _first_dict(primary_location.get("source"))
    venue = _clean_text(source.get("display_name") or source.get("name"))

    raw_doi = work.get("doi")
    doi = extract_doi(raw_doi) if isinstance(raw_doi, str) else ""
    doi_url = f"https://doi.org/{doi}" if doi else ""

    landing_url = doi_url
    if not landing_url:
        landing = _clean_text(primary_location.get("landing_page_url"))
        landing_url = landing or (f"https://openalex.org/{openalex_id}" if openalex_id else "")

    abstract = _reconstruct_abstract(work.get("abstract_inverted_index"))

    open_access = _first_dict(work.get("open_access"))
    is_oa = bool(open_access.get("is_oa"))
    best_oa_location = _first_dict(work.get("best_oa_location"))
    oa_pdf_url = (
        _clean_text(best_oa_location.get("pdf_url"))
        or _clean_text(open_access.get("oa_url"))
        or _clean_text(primary_location.get("pdf_url"))
    )

    coauthors: list[str] = []
    seen_names: set[str] = set()
    for authorship in _as_list(work.get("authorships")):
        if not isinstance(authorship, dict):
            continue
        author = _first_dict(authorship.get("author"))
        author_name = _clean_text(author.get("display_name") or author.get("name"))
        if not author_name:
            continue
        if author_short_id and _short_id(author.get("id")) == author_short_id:
            continue
        key = normalize_name(author_name)
        if key in seen_names:
            continue
        seen_names.add(key)
        coauthors.append(author_name)
        if len(coauthors) >= MAX_COAUTHORS:
            break

    return {
        "openalex_id": openalex_id,
        "title": title,
        "publication_date": pub_date,
        "year": year,
        "type": _clean_text(work.get("type")),
        "venue": venue,
        "doi_url": doi_url,
        "landing_url": landing_url,
        "abstract": abstract,
        "is_oa": is_oa,
        "oa_pdf_url": oa_pdf_url,
        "cited_by_count": _to_int(work.get("cited_by_count")),
        "coauthors": coauthors,
    }


def fetch_author_works(author_id: str, session: Any = None, limit: int = 25) -> list[dict[str, Any]]:
    """Yazarın makalelerini yayın tarihine göre yeniden eskiye çeker."""
    short = _short_id(author_id)
    if not short:
        print("[WARN] OpenAlex makale getirme: geçersiz yazar kimliği")
        return []
    data = _fetch_json(
        session,
        f"{BASE_URL}/works",
        {
            "filter": f"author.id:{short}",
            "sort": "publication_date:desc",
            "per-page": _clamp_limit(limit, default=25),
        },
        "makale getirme",
    )
    if not isinstance(data, dict):
        return []
    works: list[dict[str, Any]] = []
    seen_dois: set[str] = set()
    for raw in _as_list(data.get("results")):
        mapped = _map_work(raw, short)
        if mapped is None:
            continue
        doi_key = mapped["doi_url"].lower()
        if doi_key:
            if doi_key in seen_dois:
                continue
            seen_dois.add(doi_key)
        works.append(mapped)
    return works[: _clamp_limit(limit, default=25)]
