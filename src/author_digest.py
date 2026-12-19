"""Yazar makale özeti: OpenAlex eserlerini `agy` ile özetler, Obsidian notu ve Telegram kartı üretir.

`src/author_sources` veri katmanından gelen yazar ve eser sözlükleri 8'erli gruplar hâlinde
yerel Antigravity CLI'ye (`call_agy`) gönderilir; her grup için yapılandırılmış JSON istenir.
Son bir çağrı tüm tek satırlık özetlerden yazarın araştırma çizgisini çıkarır. Üretilen
`digest` sözlüğünden Obsidian notu (`write_author_note`) ve Telegram HTML kartı
(`render_author_telegram`) üretilir; gönderim `send_author_digest` ile yapılır.

Grounding kuralı: LLM'in döndürdüğü `papers[].link` ve `start_here` değerleri yalnızca verilen
eser linkleri arasında varsa kabul edilir; uydurma linkler atılır (http/https şeması ve sondaki
`/` farkı yok sayılır).
"""

from __future__ import annotations

import datetime as dt
import html
from pathlib import Path
from typing import Any

import requests

from .agy_client import AgyExecutionError, AgyQuotaError, call_agy
from .author_sources import fetch_author_works, get_author, pick_author, search_authors
from .publishers import _load_telegram_creds, _send_message_with_html_fallback, split_for_telegram
from .utils import BRAIN_DIR, LOGS_DIR, sanitize_filename, write_text

GROUP_SIZE = 8
ABSTRACT_MAX_CHARS = 1200
MAX_CHOICE_CANDIDATES = 5


def _normalize_link(link: Any) -> str:
    """Linki http/https şeması ve sondaki `/` farkını yok sayarak karşılaştırılabilir kılar."""
    if not isinstance(link, str):
        return ""
    text = link.strip().lower()
    if text.startswith("https://"):
        text = text[len("https://"):]
    elif text.startswith("http://"):
        text = text[len("http://"):]
    return text.rstrip("/")


def _work_link(work: dict[str, Any]) -> str:
    """Eserin gösterilecek linki: varsa ``doi_url``, yoksa ``landing_url``."""
    return (work.get("doi_url") or work.get("landing_url") or "").strip()


def _empty_summary() -> dict[str, str]:
    return {"one_line": "", "problem": "", "method": "", "finding": "", "limitation": "", "for_you": ""}


def _work_block(index: int, work: dict[str, Any]) -> str:
    link = _work_link(work)
    abstract = (work.get("abstract") or "").strip()[:ABSTRACT_MAX_CHARS]
    date = work.get("publication_date") or (str(work.get("year")) if work.get("year") else "")
    return "\n".join(
        [
            f"[{index}] Başlık: {work.get('title') or ''}",
            f"Tarih: {date}",
            f"Venue: {work.get('venue') or ''}",
            f"Link: {link}",
            f"Özet: {abstract or 'ÖZET YOK'}",
        ]
    )


def _group_prompt(reader_profile: str, start_index: int, group: list[dict[str, Any]]) -> str:
    lines = [
        "Sen titiz bir araştırma asistanısın. Aşağıdaki makaleleri verilen okuyucu profiline göre kısa özetleyeceksin.",
        "",
        "OKUYUCU PROFİLİ:",
        reader_profile or "(belirtilmemiş)",
        "",
        "KURALLAR:",
        "- YALNIZCA verilen bilgilere dayan; hiçbir şey uydurma.",
        "- 'link' alanına makale için verilen linki BİREBİR kopyala; asla yeni link uydurma.",
        "- Özeti olmayan makalede yalnızca başlık ve venue'den dikkatli yorum yap; one_line içinde "
        "'özet yok' diye belirt, method ve finding alanlarını BOŞ bırak.",
        "- one_line: en fazla 160 karakter, tek cümle, düz Türkçe; makalede NE yapıldığını söyle.",
        "- for_you: okuyucu için somut çıkarım, en fazla 160 karakter.",
        "- problem, method, finding, limitation: kısa tut; yalnızca özette geçen bilgiyi yaz.",
        "",
        "MAKALELER:",
    ]
    for i, work in enumerate(group, start=start_index):
        lines.append(_work_block(i, work))
        lines.append("")
    lines.append("Yanıtı YALNIZCA şu JSON şemasında ver (başka hiçbir metin yazma):")
    lines.append(
        '{"papers":[{"link":"<birebir link>","one_line":"...","problem":"...",'
        '"method":"...","finding":"...","limitation":"...","for_you":"..."}]}'
    )
    return "\n".join(lines)


def _overview_prompt(
    author: dict[str, Any],
    one_lines: list[tuple[str, str]],
    reader_profile: str,
) -> str:
    name = author.get("name") or ""
    inst = ", ".join(author.get("institutions") or [])
    concepts = ", ".join(author.get("top_concepts") or [])
    lines = [
        "Bir akademisyenin makale özetlerinden araştırma çizgisini çıkar.",
        "",
        "OKUYUCU PROFİLİ:",
        reader_profile or "(belirtilmemiş)",
        "",
        f"YAZAR: {name}",
        f"Kurum: {inst or '—'}",
        f"Eser sayısı: {author.get('works_count', 0)}",
        f"Atıf: {author.get('cited_by_count', 0)}",
        f"Alanlar: {concepts or '—'}",
        "",
        "MAKALE ÖZETLERİ (link: one_line):",
    ]
    for link, one_line in one_lines:
        lines.append(f"- {link}: {one_line}")
    lines.extend(
        [
            "",
            "KURALLAR:",
            "- overview: yazarın araştırma çizgisini 3-4 cümleyle anlat.",
            "- themes: yazarın tekrar eden 2-5 araştırma teması.",
            "- start_here: en önce okunması gereken 3 eserin link'ini BİREBİR kopyala (yalnızca yukarıdaki linklerden seç).",
            "- for_you: okuyucu için 1-2 cümle somut çıkarım.",
            "Yanıtı YALNIZCA şu JSON şemasında ver:",
            '{"overview":"...","themes":["...","..."],"start_here":["<link>","<link>","<link>"],"for_you":"..."}',
        ]
    )
    return "\n".join(lines)


def _paper_sort_key(paper: dict[str, Any]) -> tuple:
    year = paper.get("year") or 0
    date = paper.get("publication_date") or ""
    return (year, date)


def summarize_works(author: dict[str, Any], works: list[dict[str, Any]], global_cfg: dict[str, Any]) -> dict[str, Any]:
    """Eserleri 8'erli gruplar hâlinde özetler, ardından tek bir son çağrıyla araştırma çizgisini çıkarır.

    ``AgyQuotaError`` yukarı fırlatılır; tek bir grubun JSON/çalıştırma hatası tüm işi düşürmez,
    o gruptaki eserler ``özetlenemedi`` olarak işaretlenir. LLM'den gelen linkler verilen eser
    linkleriyle eşleşmezse atılır.
    """
    reader_profile = str(global_cfg.get("reader_profile") or "")
    model = global_cfg.get("agy_model") or ""
    effort = global_cfg.get("agy_effort") or "medium"
    timeout = int(global_cfg.get("agy_timeout_seconds") or 180)

    works = [w for w in (works or []) if isinstance(w, dict)]
    summaries: dict[int, dict[str, str]] = {id(w): _empty_summary() for w in works}

    valid_links: set[str] = set()
    link_to_work: dict[str, dict[str, Any]] = {}
    for work in works:
        link = _work_link(work)
        if link:
            norm = _normalize_link(link)
            valid_links.add(norm)
            link_to_work.setdefault(norm, work)

    for start in range(0, len(works), GROUP_SIZE):
        group = works[start : start + GROUP_SIZE]
        prompt = _group_prompt(reader_profile, start + 1, group)
        try:
            result = call_agy(
                prompt=prompt,
                expect_json=True,
                timeout=timeout,
                model=model,
                effort=effort,
            )
        except AgyQuotaError:
            raise
        except AgyExecutionError:
            result = None

        papers = result.get("papers") if isinstance(result, dict) else None
        if not isinstance(papers, list):
            for work in group:
                summaries[id(work)]["one_line"] = "özetlenemedi"
            continue

        for paper in papers:
            if not isinstance(paper, dict):
                continue
            norm = _normalize_link(paper.get("link"))
            if not norm or norm not in valid_links:
                continue  # grounding: verilen eser linkleri dışındaki link atılır
            work = link_to_work.get(norm)
            if work is None:
                continue
            s = summaries[id(work)]
            s["one_line"] = str(paper.get("one_line") or "").strip()
            s["problem"] = str(paper.get("problem") or "").strip()
            s["method"] = str(paper.get("method") or "").strip()
            s["finding"] = str(paper.get("finding") or "").strip()
            s["limitation"] = str(paper.get("limitation") or "").strip()
            s["for_you"] = str(paper.get("for_you") or "").strip()

    one_lines = [(_work_link(work), summaries[id(work)].get("one_line") or "") for work in works]

    overview = ""
    themes: list[str] = []
    start_here: list[str] = []
    for_you = ""
    try:
        final = call_agy(
            prompt=_overview_prompt(author, one_lines, reader_profile),
            expect_json=True,
            timeout=timeout,
            model=model,
            effort=effort,
        )
    except AgyQuotaError:
        raise
    except AgyExecutionError:
        final = None

    if isinstance(final, dict):
        overview = str(final.get("overview") or "").strip()
        raw_themes = final.get("themes")
        if isinstance(raw_themes, list):
            themes = [str(t).strip() for t in raw_themes if isinstance(t, str) and str(t).strip()]
        raw_start = final.get("start_here")
        if isinstance(raw_start, list):
            for link in raw_start:
                if not isinstance(link, str):
                    continue
                norm = _normalize_link(link)
                if not norm or norm not in valid_links:
                    continue
                if link not in start_here:
                    start_here.append(link)
        for_you = str(final.get("for_you") or "").strip()

    papers = [{**work, **summaries[id(work)]} for work in works]
    papers.sort(key=_paper_sort_key, reverse=True)

    return {
        "author": author,
        "overview": overview,
        "themes": themes,
        "start_here": start_here,
        "for_you": for_you,
        "papers": papers,
    }


def render_author_markdown(digest: dict[str, Any]) -> str:
    """Özeti Obsidian notu biçiminde döndürür (boş alanlarda çökmez)."""
    author = digest.get("author") or {}
    name = author.get("name") or "Yazar"
    openalex_id = author.get("id") or ""
    orcid = author.get("orcid") or ""
    institutions = author.get("institutions") or []
    works_count = author.get("works_count", 0)
    cited = author.get("cited_by_count", 0)
    updated = dt.date.today().isoformat()

    lines: list[str] = [
        "---",
        "type: author-digest",
        f"openalex_id: {openalex_id}",
        (f'orcid: "{orcid}"' if orcid else 'orcid: ""'),
        f"updated: {updated}",
        "tags: [yazar]",
        "---",
        "",
        f"# {name}",
        "",
    ]
    if institutions:
        lines.append(f"- **Kurum:** {', '.join(institutions)}")
    lines.append(f"- **Eser sayısı:** {works_count}")
    lines.append(f"- **Atıf:** {cited}")

    lines += ["", "## Araştırma çizgisi", ""]
    if digest.get("overview"):
        lines.append(str(digest["overview"]).strip())

    lines += ["", "## Temalar", ""]
    for theme in digest.get("themes") or []:
        lines.append(f"- {theme}")

    lines += ["", "## Önce bunları oku", ""]
    for link in digest.get("start_here") or []:
        lines.append(f"- {link}")

    lines += ["", "## Eserler", ""]
    for paper in digest.get("papers") or []:
        year = paper.get("year") or "—"
        title = paper.get("title") or "Başlıksız"
        lines.append(f"### {year} · {title}")
        venue = paper.get("venue")
        if venue:
            lines.append(f"- **Venue:** {venue}")
        link = _work_link(paper)
        if link:
            lines.append(f"- **Link:** {link}")
        if paper.get("type"):
            lines.append(f"- **Tür:** {paper['type']}")
        if paper.get("cited_by_count"):
            lines.append(f"- **Atıf:** {paper['cited_by_count']}")
        for label, key in (
            ("Özet", "one_line"),
            ("Problem", "problem"),
            ("Yöntem", "method"),
            ("Bulgu", "finding"),
            ("Sınırlılık", "limitation"),
            ("Senin için", "for_you"),
        ):
            value = str(paper.get(key) or "").strip()
            if value:
                lines.append(f"- **{label}:** {value}")
        lines.append("")

    lines += ["## Senin için", ""]
    if digest.get("for_you"):
        lines.append(str(digest["for_you"]).strip())

    return "\n".join(lines).rstrip() + "\n"


def render_author_telegram(digest: dict[str, Any]) -> str:
    """Özeti Telegram HTML biçiminde döndürür; tüm metin alanları ``html.escape`` ile kaçırılır."""
    e = html.escape
    author = digest.get("author") or {}
    name = author.get("name") or "Yazar"
    institutions = ", ".join(author.get("institutions") or [])

    lines: list[str] = []
    header = f"👤 <b>{e(name)}</b>"
    if institutions:
        header += f" · {e(institutions)}"
    lines.append(header)
    lines.append("")

    if digest.get("overview"):
        lines.append(e(str(digest["overview"]).strip()))
        lines.append("")

    themes = digest.get("themes") or []
    if themes:
        lines.append("🧭 Temalar: " + e(" · ".join(str(t) for t in themes)))
        lines.append("")

    lines.append("📚 Eserler")
    lines.append("")
    for paper in digest.get("papers") or []:
        year = paper.get("year") or "—"
        title = paper.get("title") or "Başlıksız"
        link = _work_link(paper)
        head = f"• <b>{e(str(year))} · {e(title)}</b>"
        if link:
            head += f' — <a href="{e(link, quote=True)}">{e(link)}</a>'
        lines.append(head)
        one_line = str(paper.get("one_line") or "").strip()
        if one_line:
            lines.append("  " + e(one_line))
        finding = str(paper.get("finding") or "").strip()
        if finding:
            lines.append("  Bulgu: " + e(finding))
        for_you = str(paper.get("for_you") or "").strip()
        if for_you:
            lines.append("  Senin için: " + e(for_you))
        lines.append("")

    if digest.get("for_you"):
        lines.append("🎯 Senin için: " + e(str(digest["for_you"]).strip()))

    return "\n".join(lines).rstrip() + "\n"


def write_author_note(digest: dict[str, Any]) -> Path:
    """Özeti ``BRAIN_DIR/yazarlar/<ad>.md`` dosyasına yazar ve yolu döndürür (üzerine yazar)."""
    author = digest.get("author") or {}
    name = author.get("name") or "Yazar"
    path = BRAIN_DIR / "yazarlar" / f"{sanitize_filename(name)}.md"
    write_text(path, render_author_markdown(digest))
    return path


def send_author_digest(text_html: str, note_path: Path) -> bool:
    """Telegram HTML kartını parçalara bölüp gönderir, ardından notu ``sendDocument`` ile ekler.

    Kimlik bilgisi yoksa ``False`` döner.
    """
    token, chat_id = _load_telegram_creds()
    if not token or not chat_id:
        print("  [INFO] Telegram kimlik bilgisi yok; yazar özeti gönderilmedi.")
        return False

    for part in split_for_telegram(text_html or ""):
        if not _send_message_with_html_fallback(token, chat_id, part):
            return False

    note_file = Path(note_path) if note_path else None
    if note_file and note_file.is_file():
        try:
            with note_file.open("rb") as fh:
                doc_resp = requests.post(
                    f"https://api.telegram.org/bot{token}/sendDocument",
                    data={"chat_id": chat_id, "caption": "Yazar özeti (Obsidian notu)"},
                    files={"document": (note_file.name, fh, "text/markdown")},
                    timeout=35,
                )
        except Exception as exc:  # noqa: BLE001
            print(f"  [WARN] Telegram sendDocument hatası: {exc}")
            return False
        if not doc_resp.ok:
            print(f"  [WARN] Telegram sendDocument hatası: {doc_resp.status_code} {doc_resp.text}")

    return True


def _candidate_message(name: str, candidates: list[dict[str, Any]]) -> str:
    ranked = sorted(
        [c for c in candidates if isinstance(c, dict)],
        key=lambda c: (not bool(c.get("name_match")), -int(c.get("works_count") or 0)),
    )[:MAX_CHOICE_CANDIDATES]
    if not ranked:
        return f"'{name}' için OpenAlex'te eşleşen yazar bulunamadı."
    lines = [f"'{name}' için birden çok aday var. Hangisini istediğini seç:"]
    for c in ranked:
        inst = ", ".join(c.get("institutions") or []) or "—"
        lines.append(f"{c.get('name')} — {inst} — {c.get('works_count', 0)} eser — /yazar {c.get('id')}")
    return "\n".join(lines)


def process_request(item: dict[str, Any], global_cfg: dict[str, Any], dry_run: bool = False) -> tuple[str, str]:
    """Tek bir kuyruk öğesini işler; ``(yeni_durum, kullanıcı_mesajı)`` döndürür.

    Durumlar: ``not_found`` (bulunamadı), ``waiting_choice`` (adaylar arasında seçim gerekir),
    ``done`` (özet üretildi ve not yazıldı; Telegram gönderimi/dry-run dosyası tamamlandı).
    """
    author_id = str(item.get("author_id") or "").strip()
    name = str(item.get("name") or "").strip()

    if author_id:
        author = get_author(author_id)
        if author is None:
            return "not_found", f"'{author_id}' kimliği için OpenAlex'te yazar bulunamadı."
    else:
        candidates = search_authors(name)
        chosen, ambiguous = pick_author(candidates, name)
        if chosen is None:
            if ambiguous:
                return "waiting_choice", _candidate_message(name, candidates)
            return "not_found", f"'{name}' için OpenAlex'te eşleşen yazar bulunamadı."
        author = chosen

    author_name = author.get("name") or name or author_id
    limit = int(global_cfg.get("author_max_works") or 20)
    works = fetch_author_works(author["id"], limit=limit)
    digest = summarize_works(author, works, global_cfg)
    note_path = write_author_note(digest)
    text_html = render_author_telegram(digest)

    if dry_run:
        slug = sanitize_filename(author_name)
        html_path = LOGS_DIR / f"dryrun_author_{slug}.html"
        write_text(html_path, text_html)
        return "done", f"✅ {author_name} özeti hazır (dry-run: {html_path.name})"

    if send_author_digest(text_html, note_path):
        return "done", f"✅ {author_name} özeti hazır ve gönderildi."
    return "done", f"✅ {author_name} özeti hazır (Telegram gönderilemedi)."
