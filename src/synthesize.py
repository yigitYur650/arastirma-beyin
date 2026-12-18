"""Modül içi Map / Canlı Web Araması / Reduce ve Modüller Arası Çapraz Sentez (`agy -p`)."""

from __future__ import annotations

import copy
import datetime as dt
import json
import re
from typing import Any

from .agy_client import call_agy
from .telegram_card import render_card
from .utils import (
    BRAIN_DIR,
    CONCEPTS_DIR,
    CROSS_SYNTHESIS_DIR,
    changelog_filename,
    count_words,
    cross_brief_filename,
    ensure_module_brain_dirs,
    format_week_tr,
    living_knowledge_filename,
    load_json,
    read_text,
    sanitize_filename,
    save_json,
    weekly_report_filename,
    wikilink_stem,
    write_text,
)


def _format_items_for_prompt(items: list[dict[str, Any]], max_items: int = 18) -> str:
    lines: list[str] = []
    for idx, item in enumerate(items[:max_items], start=1):
        badges = " ".join(
            b for b in (item.get("signal_badge", ""), item.get("access_badge", "")) if b
        ).strip()
        src = item.get("source_type", "unknown")
        if item.get("multi_source_count", 1) >= 2:
            src = "+".join(item.get("multi_source_sources") or [src])
        pub = item.get("published_at") or "tarihsiz"
        url = item.get("doi_url") or item.get("url") or ""
        summary = str(item.get("summary") or "")[:450].replace("\n", " ")
        extracted = str(item.get("extracted_text") or "")[:650].replace("\n", " ")

        block = f"{idx}. {badges} [{src}] {item.get('title', '')} ({pub}, {url})".strip()
        if summary:
            block += f"\n   Özet: {summary}"
        if extracted:
            block += f"\n   PDF Kesiti (Limitations/Conclusion): {extracted}"
        lines.append(block)
    return "\n".join(lines)


def _compact_list(items: list[dict[str, Any]], max_items: int, max_field_chars: int) -> list[dict[str, Any]]:
    """Listeyi ``max_items``'e indirger; her dict'in string alanlarını ``max_field_chars``'ta keser.

    Amaç: ``json.dumps(...)[:N]`` gibi JSON'u ortadan bölen karakter kesmelerinin yerine
    önce veriyi küçültüp sonra bütün JSON üretmek. Böylece JSON hiçbir zaman ortadan bölünmez.
    """
    compacted: list[dict[str, Any]] = []
    for item in items[:max_items]:
        if isinstance(item, dict):
            entry: dict[str, Any] = {}
            for key, value in item.items():
                if isinstance(value, str) and len(value) > max_field_chars:
                    value = value[:max_field_chars]
                entry[key] = value
            compacted.append(entry)
        else:
            compacted.append(item)
    return compacted


def _collect_module_allowed_urls(map_result: dict[str, Any], web_result: dict[str, Any]) -> list[str]:
    """Bir modülün kanıt URL kümesini toplar: top_signals url + institutional_papers doi + web findings url."""
    urls: list[str] = []
    seen: set[str] = set()
    sources = [
        ("url", map_result.get("top_signals") if isinstance(map_result, dict) else None),
        ("doi_url", map_result.get("institutional_papers") if isinstance(map_result, dict) else None),
        ("url", web_result.get("findings") if isinstance(web_result, dict) else None),
    ]
    for key, items in sources:
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            url = str(item.get(key) or "").strip()
            if url and url not in seen:
                seen.add(url)
                urls.append(url)
    return urls


def map_module_signals(
    module_cfg: dict[str, Any],
    raw_items: list[dict[str, Any]],
    inbox_items: list[dict[str, Any]],
    global_cfg: dict[str, Any],
) -> dict[str, Any]:
    """Map aşaması: Ham kaynakları ve inbox notlarını yapılandırılmış JSON sinyallerine indirger."""
    combined = list(inbox_items) + list(raw_items)
    if not combined:
        return {
            "top_signals": [],
            "key_themes": module_cfg.get("focus_keywords", [])[:3],
            "institutional_papers": [],
            "inbox_connections": [],
            "note": "Bu hafta yeni ham sinyal bulunamadı.",
        }

    formatted = _format_items_for_prompt(combined, max_items=18)
    prompt = (
        "Sen kıdemli bir teknoloji stratejisti ve Ar-Ge istihbarat analistisin. "
        "Aşağıdaki modülün bu haftaki ham sinyallerini ve kullanıcı inbox notlarını yapılandırılmış JSON'a indirge.\n\n"
        f"Modül ID: {module_cfg['id']}\n"
        f"Modül Adı: {module_cfg.get('name', module_cfg['id'])}\n"
        f"Analiz Merceği:\n{module_cfg.get('synthesis_lens', '')}\n\n"
        "Kurallar:\n"
        "- `[🔥 ÇOKLU KAYNAK SİNYALİ (Nx)]` ve `[📥 KULLANICI INBOX NOTU]` öğelerine en yüksek önceliği ver.\n"
        "- `[Kurumsal Erişim / .edu.tr DOI]` etiketli kapalı/ücretli ama önemli makaleleri `institutional_papers` listesine mutlaka al.\n"
        "- ArXiv PDF'lerinden kesilen Limitations/Conclusion bulgularını ürün/araştırma fırsatı çıkarımında kullan.\n"
        "- Çıktı dili Türkçe olsun. Sadece geçerli JSON döndür.\n\n"
        f"Ham Girdiler:\n{formatted}\n\n"
        "İstenen JSON Şeması:\n"
        "{\n"
        '  "top_signals": [\n'
        '    {"title": "...", "signal_type": "multi_source|inbox|academic|market", "date": "YYYY-MM-DD", "url": "...", "why_it_matters": "...", "limitations_or_gap": "..."}\n'
        "  ],\n"
        '  "key_themes": ["tema 1", "tema 2", "tema 3"],\n'
        '  "institutional_papers": [\n'
        '    {"title": "...", "doi_url": "https://doi.org/...", "date": "YYYY-MM-DD", "why_read": "..."}\n'
        "  ],\n"
        '  "inbox_connections": ["kullanıcı notu ile dış sinyaller arasındaki bağlantı"]\n'
        "}"
    )

    result = call_agy(
        prompt=prompt,
        expect_json=True,
        enable_web_search=False,
        timeout=int(global_cfg.get("agy_timeout_seconds", 180)),
        model=str(global_cfg.get("agy_model", "")),
        effort=str(global_cfg.get("agy_effort", "medium")),
    )
    return result if isinstance(result, dict) else {"raw": result}


def run_module_web_search(
    module_cfg: dict[str, Any],
    map_result: dict[str, Any],
    watchlist_items: list[dict[str, str]],
    query_budget: int,
    global_cfg: dict[str, Any],
) -> dict[str, Any]:
    """Canlı Web Araması (`agy -p --mode auto`): Son 7 günün güncel sinyallerini ve watchlist'i doğrular."""
    if query_budget <= 0:
        return {"queries_executed": 0, "findings": []}

    module_id = module_cfg["id"]
    relevant_watch = [
        w for w in watchlist_items if w.get("module_id") in (module_id, "all")
    ]
    watch_text = "\n".join(f"- {w['topic']} ({w.get('note', '')})" for w in relevant_watch) or "- (Özel watchlist yok)"
    themes = map_result.get("key_themes") or module_cfg.get("focus_keywords", [])[:3]
    today_str = dt.date.today().isoformat()

    prompt = (
        f"Bugünün tarihi: {today_str}. Son 7 gün içinde yaşanan gelişmeleri doğrulamak için "
        f"EN FAZLA {query_budget} adet canlı web araması yap.\n\n"
        f"Modül: {module_cfg.get('name', module_id)} (`{module_id}`)\n"
        f"Öne Çıkan Haftalık Temalar: {json.dumps(themes, ensure_ascii=False)}\n"
        f"Öncelikli Takip Listesi (Watchlist):\n{watch_text}\n\n"
        "Kurallar:\n"
        "- Dosya oluşturma veya düzenleme yapma; yalnızca web araması yap ve doğrulanmış URL + tarih içeren güncel bulguları döndür.\n"
        "- Doğrulayamadığın hiçbir tarih veya URL uydurma.\n"
        "- Çıktı dili Türkçe olsun ve SADECE şu JSON şemasını döndür:\n"
        "{\n"
        '  "queries_executed": 2,\n'
        '  "findings": [\n'
        '    {"topic": "...", "summary": "...", "date": "YYYY-MM-DD", "url": "https://...", "watchlist_match": true}\n'
        "  ]\n"
        "}"
    )

    result = call_agy(
        prompt=prompt,
        expect_json=True,
        enable_web_search=True,
        timeout=int(global_cfg.get("agy_timeout_seconds", 180)),
        model=str(global_cfg.get("agy_model", "")),
        effort=str(global_cfg.get("agy_effort", "medium")),
    )
    if isinstance(result, dict):
        return result
    return {"queries_executed": query_budget, "findings": []}


def _truncate_markdown_by_words(text: str, max_words: int) -> str:
    """Satır sonlarını, frontmatter'ı ve Markdown başlıklarını koruyarak kelime sınırına indirger."""
    matches = list(re.finditer(r"\S+", text or ""))
    if len(matches) <= max_words:
        return text
    cutoff = matches[max_words - 1].end()
    return text[:cutoff].rstrip() + "\n\n<!-- Kelime tavanı nedeniyle kısaltıldı -->\n"


def _enforce_living_word_limit(
    living_md: str,
    max_words: int,
    module_name: str,
    global_cfg: dict[str, Any],
) -> str:
    """`living-knowledge.md` dosyasının kelime tavanını (varsayılan 1.800) aşmamasını sağlar."""
    if count_words(living_md) <= max_words:
        return living_md

    prompt = (
        f"Aşağıdaki `{module_name}` Ana Bilgi dokümanını bilgi yoğunluğunu, `[[...]]` wikilinklerini "
        f"ve kanıt linklerini `(YYYY-MM-DD, URL)` koruyarak SIKI BİÇİMDE en fazla {max_words - 120} kelimeye sıkıştır. "
        "Düz `##` ve `###` başlıklar kullan, ek açıklama yazma, yalnızca sıkıştırılmış Markdown metnini döndür:\n\n"
        + living_md[:20500]
    )
    try:
        compressed = call_agy(
            prompt=prompt,
            expect_json=False,
            enable_web_search=False,
            timeout=int(global_cfg.get("agy_timeout_seconds", 180)),
            model=str(global_cfg.get("agy_model", "")),
            effort="low",
        )
        if isinstance(compressed, str) and count_words(compressed) <= max_words:
            return compressed.strip()
    except Exception:
        pass

    return _truncate_markdown_by_words(living_md, max_words)


def update_concept_hubs(
    concepts: list[str],
    target_wikilink: str,
    target_label: str,
    week: str,
) -> list[str]:
    """Ortak stratejik kavram düğümleri (`brain/_kavramlar/<Kavram>.md`) oluşturur/günceller."""
    CONCEPTS_DIR.mkdir(parents=True, exist_ok=True)
    clean_names: list[str] = []
    date_label = format_week_tr(week)

    for raw in concepts:
        name = sanitize_filename(str(raw), max_len=48)
        if not name or name == "Not":
            continue
        clean_names.append(name)
        hub_path = CONCEPTS_DIR / f"{name}.md"
        if not hub_path.exists():
            initial = (
                f"---\ntype: concept\ntags: [kavram-koprusu]\n---\n\n"
                f"# {name}\n\n"
                "Farklı araştırma modüllerini ortak tema üzerinden bağlayan stratejik kavram düğümü.\n\n"
                "## Bağlı Raporlar ve Ana Bilgiler\n\n"
            )
            write_text(hub_path, initial)
        content = read_text(hub_path)
        entry_link = f"[[{wikilink_stem(target_wikilink)}|{target_label}]]"
        if wikilink_stem(target_wikilink) not in content:
            write_text(hub_path, content.rstrip() + f"\n- {entry_link} ({date_label})\n")

    return clean_names


def reduce_module(
    module_cfg: dict[str, Any],
    map_result: dict[str, Any],
    web_result: dict[str, Any],
    inbox_items: list[dict[str, Any]],
    week: str,
    global_cfg: dict[str, Any],
) -> dict[str, Any]:
    """Reduce & Katmanlı Hafıza: okunaklı Türkçe isimli raporlar, kavram köprüleri ve theses.json üretir."""
    module_id = module_cfg["id"]
    module_name = str(module_cfg.get("name") or module_id)
    mod_dir = ensure_module_brain_dirs(module_id)
    max_words = int(global_cfg.get("living_knowledge_max_words", 1800))
    window_weeks = int(global_cfg.get("theses_window_weeks", 4))

    living_name = living_knowledge_filename(module_cfg)
    changelog_name = changelog_filename(module_cfg)
    weekly_name = weekly_report_filename(module_cfg, week)
    date_label = format_week_tr(week)

    living_path = mod_dir / living_name
    legacy_living_path = mod_dir / "living-knowledge.md"
    changelog_path = mod_dir / changelog_name
    legacy_changelog_path = mod_dir / "changelog.md"
    theses_path = mod_dir / "theses.json"
    weekly_path = mod_dir / "weekly" / weekly_name

    living_rel = f"{module_id}/{living_name}"
    weekly_rel = f"{module_id}/weekly/{weekly_name}"
    changelog_rel = f"{module_id}/{changelog_name}"
    weekly_link = f"[[{wikilink_stem(weekly_rel)}|{date_label} - {module_name}]]"

    prev_living_src = living_path if living_path.exists() else legacy_living_path
    existing_living = read_text(prev_living_src)[:9000] if prev_living_src.exists() else "(Henüz yok — ilk kurulum)"
    existing_theses = load_json(theses_path, default={"window_weeks": window_weeks, "theses": []})
    compact_theses = {
        "window_weeks": existing_theses.get("window_weeks", window_weeks) if isinstance(existing_theses, dict) else window_weeks,
        "theses": (existing_theses.get("theses", []) if isinstance(existing_theses, dict) else [])[:10],
    }

    map_dict = map_result if isinstance(map_result, dict) else {}
    web_dict = web_result if isinstance(web_result, dict) else {}

    # Önce veriyi küçült, sonra bütün JSON üret — `json.dumps(...)[:N]` JSON'u ortadan bölmesin.
    map_compact = {
        "top_signals": _compact_list(map_dict.get("top_signals") or [], max_items=12, max_field_chars=600),
        "key_themes": (map_dict.get("key_themes") or [])[:5],
        "institutional_papers": _compact_list(map_dict.get("institutional_papers") or [], max_items=8, max_field_chars=400),
        "inbox_connections": (map_dict.get("inbox_connections") or [])[:6],
        "note": str(map_dict.get("note") or "")[:500],
    }
    web_compact = {
        "queries_executed": web_dict.get("queries_executed", 0),
        "findings": _compact_list(web_dict.get("findings") or [], max_items=12, max_field_chars=400),
    }
    inbox_compact = _compact_list(inbox_items or [], max_items=12, max_field_chars=400)
    theses_compact = {
        "window_weeks": compact_theses.get("window_weeks", window_weeks),
        "theses": _compact_list(compact_theses.get("theses") or [], max_items=10, max_field_chars=300),
    }

    prompt = (
        "Sen bir 2. Beyin bilgi mimarısın. Aşağıdaki modül için haftalık rapor, 4 haftalık tez hafızası, "
        "Obsidian grafik köprü kavramları ve NotebookLM + Obsidian uyumlu Ana Bilgi güncellemesi üret.\n\n"
        f"Hafta: {week} ({date_label})\n"
        f"Modül: {module_name} (`{module_id}`)\n"
        f"Analiz Merceği:\n{module_cfg.get('synthesis_lens', '')}\n\n"
        f"1) Map Sinyalleri:\n{json.dumps(map_compact, ensure_ascii=False)}\n\n"
        f"2) Canlı Web Bulguları:\n{json.dumps(web_compact, ensure_ascii=False)}\n\n"
        f"3) Kullanıcı Inbox Notları:\n{json.dumps(inbox_compact, ensure_ascii=False)}\n\n"
        f"4) Mevcut Ana Bilgi:\n{existing_living[:6500]}\n\n"
        f"5) Mevcut theses.json:\n{json.dumps(theses_compact, ensure_ascii=False)}\n\n"
        "Zorunlu Kurallar:\n"
        "- `weekly_markdown`: YAML frontmatter (`module`, `week`, `generated_at`, `tags`) içersin; yalnızca düz `##` ve `###` başlıkları kullansın; HER iddianın sonunda `(YYYY-MM-DD, URL)` kanıtı bulunsun; varsa inbox notlarıyla dış sinyalleri çapraz sentezleyen bölüm ve `.edu.tr` DOI okuma listesi içersin.\n"
        f"- `living_knowledge_markdown`: En fazla {max_words} kelime olsun (tavanı kesinlikle aşma!). NotebookLM ve Obsidian için temiz düz `##` / `###` yapısında güncel tezleri ve kanıtları özetlesin; haftalık rapor bağlantısı olarak `{weekly_link}` wikilink'ini ekle.\n"
        "- `key_concepts`: Modülün bu haftaki bulgularını diğer modüllerle bağlayabilecek 3–5 kısa Türkçe stratejik kavram adı döndür (ör. `Deterministik Doğrulama`, `MCP Güvenlik`, `Sonuç Odaklı Fiyatlama`).\n"
        "- `changelog_entry`: Eski Ana Bilgi içinden güncelliğini yitirip çıkarılan veya değişen tezlerin kısa tarihli özeti (ilk çalışmaysa boş string `\"\"` bırak).\n"
        f"- `updated_theses`: Son {window_weeks} haftayı izleyen tez listesi; her tezde `id`, `thesis`, `momentum` (`rising|steady|fading`), `weeks_seen` (sayı), `last_seen_week` (`{week}`), `evidence_urls` olsun.\n"
        "- Yanıt dili Türkçe, çıktı SADECE aşağıdaki geçerli JSON nesnesi olsun:\n"
        "{\n"
        '  "weekly_markdown": "---\\nmodule: ...\\n---\\n\\n## ...",\n'
        '  "living_knowledge_markdown": "---\\nmodule: ...\\n---\\n\\n## ...",\n'
        '  "key_concepts": ["Kavram 1", "Kavram 2", "Kavram 3"],\n'
        '  "changelog_entry": "...",\n'
        '  "updated_theses": {"window_weeks": 4, "theses": [{"id": "...", "thesis": "...", "momentum": "rising", "weeks_seen": 1, "last_seen_week": "' + week + '", "evidence_urls": ["..."]}]},\n'
        '  "weekly_highlights": ["Telegram kokpit kartı için en vurucu 1-2 cümlelik sinyal"]\n'
        "}"
    )

    result = call_agy(
        prompt=prompt,
        expect_json=True,
        enable_web_search=False,
        timeout=int(global_cfg.get("agy_timeout_seconds", 180)),
        model=str(global_cfg.get("agy_model", "")),
        effort=str(global_cfg.get("agy_effort", "medium")),
    )
    if not isinstance(result, dict):
        raise ValueError(f"`reduce_module` beklenmeyen çıktı döndürdü: {type(result)}")

    raw_concepts = result.get("key_concepts") if isinstance(result.get("key_concepts"), list) else []
    concepts = update_concept_hubs(raw_concepts, living_rel, f"{module_name} - Ana Bilgi", week)
    update_concept_hubs(concepts, weekly_rel, f"{date_label} - {module_name}", week)

    concept_section = ""
    if concepts:
        links_md = " · ".join(f"[[_kavramlar/{c}|{c}]]" for c in concepts)
        concept_section = f"\n\n## İlgili Kavramlar\n\n{links_md}\n"

    weekly_md = str(result.get("weekly_markdown") or "").strip()
    if not weekly_md:
        weekly_md = f"---\nmodule: {module_id}\nweek: {week}\n---\n\n## Haftalık Özet\n\nVeri üretilemedi.\n"
    if concept_section and "[[_kavramlar/" not in weekly_md:
        weekly_md = weekly_md.rstrip() + concept_section
    write_text(weekly_path, weekly_md + "\n")

    living_md = str(result.get("living_knowledge_markdown") or "").strip()
    if not living_md:
        living_md = weekly_md
    if concept_section and "[[_kavramlar/" not in living_md:
        living_md = living_md.rstrip() + concept_section
    living_md = _enforce_living_word_limit(living_md, max_words, module_name, global_cfg)
    write_text(living_path, living_md + "\n")

    changelog_entry = str(result.get("changelog_entry") or "").strip()
    if not changelog_path.exists():
        if legacy_changelog_path.exists():
            write_text(changelog_path, read_text(legacy_changelog_path))
        else:
            write_text(
                changelog_path,
                f"# {module_name} — Arşiv Günlüğü\n\n"
                "Ana Bilgi belgesinden güncelliğini yitirip çıkarılan tez ve detayların arşivi.\n\n",
            )
    if changelog_entry:
        prev_log = read_text(changelog_path)
        write_text(changelog_path, prev_log.rstrip() + f"\n\n## {date_label} ({week})\n\n{changelog_entry}\n")

    updated_theses = result.get("updated_theses")
    if isinstance(updated_theses, list):
        updated_theses = {"window_weeks": window_weeks, "theses": updated_theses}
    elif not isinstance(updated_theses, dict):
        updated_theses = existing_theses
    save_json(theses_path, updated_theses)

    top_signals = [
        {
            "title": str(sig.get("title") or "")[:300],
            "url": str(sig.get("url") or "")[:300],
            "why_it_matters": str(sig.get("why_it_matters") or "")[:300],
        }
        for sig in (map_dict.get("top_signals") or [])[:6]
        if isinstance(sig, dict)
    ]
    allowed_urls = _collect_module_allowed_urls(map_dict, web_dict)

    return {
        "module_id": module_id,
        "module_name": module_name,
        "weekly_path": str(weekly_path),
        "living_path": str(living_path),
        "weekly_rel": weekly_rel,
        "living_rel": living_rel,
        "changelog_rel": changelog_rel,
        "key_concepts": concepts,
        "living_word_count": count_words(living_md),
        "weekly_highlights": result.get("weekly_highlights") or [],
        "institutional_papers": map_dict.get("institutional_papers") or [],
        "top_signals": top_signals,
        "allowed_urls": allowed_urls,
        "weekly_excerpt": weekly_md[:3200],
    }


def _normalize_ground_url(url: str) -> str:
    """URL'yi karşılaştırma için normalize eder: http/https farkını ve sondaki '/' işaretini kaldırır."""
    raw = str(url or "").strip()
    if not raw:
        return ""
    lowered = raw.lower()
    if lowered.startswith("http://"):
        lowered = lowered[len("http://"):]
    elif lowered.startswith("https://"):
        lowered = lowered[len("https://"):]
    return lowered.rstrip("/")


def ground_cross_result(result: dict[str, Any], allowed_urls: set[str]) -> tuple[dict[str, Any], int]:
    """Çapraz sentez çıktısındaki URL'leri izinli küme ile doğrular; geçersizleri temizler.

    - ``module_signals[].url`` ve ``top_3_opportunities[].evidence_url`` izinli değilse ``""`` yapılır.
    - ``institutional_reading_list`` içinde ``doi_url``'si izinli olmayan öğeler atılır.
    - Girdi değiştirilmez (saf fonksiyon). Dönen ikinci değer, temizlenen URL sayısıdır.
    """
    if not isinstance(result, dict):
        return result, 0

    allowed: set[str] = {n for u in allowed_urls if (n := _normalize_ground_url(u))}
    new_result = copy.deepcopy(result)
    dropped = 0

    def _allowed(url: Any) -> bool:
        return _normalize_ground_url(url) in allowed

    signals = new_result.get("module_signals")
    if isinstance(signals, list):
        for signal in signals:
            if isinstance(signal, dict):
                url = signal.get("url")
                if url and not _allowed(url):
                    signal["url"] = ""
                    dropped += 1

    opportunities = new_result.get("top_3_opportunities")
    if isinstance(opportunities, list):
        for opp in opportunities:
            if isinstance(opp, dict):
                url = opp.get("evidence_url")
                if url and not _allowed(url):
                    opp["evidence_url"] = ""
                    dropped += 1

    reading_list = new_result.get("institutional_reading_list")
    if isinstance(reading_list, list):
        kept: list[dict[str, Any]] = []
        for item in reading_list:
            if isinstance(item, dict):
                if not _allowed(item.get("doi_url")):
                    dropped += 1
                    continue
                kept.append(item)
            else:
                kept.append(item)
        new_result["institutional_reading_list"] = kept

    return new_result, dropped


# Noktası cümle sonu sayılmaması gereken Türkçe/İngilizce kısaltmalar (küçük harf, nokta dahil).
ABBREVIATIONS = frozenset(
    {
        "ör.",
        "vb.",
        "vs.",
        "dr.",
        "prof.",
        "doç.",
        "bkz.",
        "yy.",
        "no.",
        "st.",
        "e.g.",
        "i.e.",
        "vd.",
    }
)


def _is_sentence_end(text: str, punct_index: int) -> bool:
    """``text[punct_index]`` cümle sonu noktalaması mı; kısaltma, baş harf ve ondalık sayıyı dışlar."""
    ch = text[punct_index]
    if ch in "!?":
        return True
    if ch != ".":
        return False

    # Ondalık sayı: "3.5" — nokta iki rakamın arasında.
    if (
        0 < punct_index < len(text) - 1
        and text[punct_index - 1].isdigit()
        and text[punct_index + 1].isdigit()
    ):
        return False

    # Noktadan geriye doğru boşluğa kadar olan kelime parçası (öndeki tırnak/parantez atılır).
    start = punct_index
    while start > 0 and not text[start - 1].isspace():
        start -= 1
    token = text[start : punct_index + 1].lstrip("(\"'“[«‘`")

    # Baş harf: "M. Ulaş" — tek harf + nokta.
    if len(token) == 2 and token[0].isalpha() and token[1] == ".":
        return False

    # Türkçe büyük İ.lower() birleşik nokta üretir; karşılaştırma için onu at.
    if token.lower().replace("\u0307", "") in ABBREVIATIONS:
        return False

    return True


def _fit_sentence(text: str, limit: int) -> str:
    """Metni ``limit`` karaktere cümle sınırında sığdırır; cümle sonu yoksa kelime sınırında ``…`` ile keser."""
    if not isinstance(text, str) or len(text) <= limit:
        return text

    prefix = text[:limit]
    last_end = 0
    for match in re.finditer(r"[.!?](?=\s)", text):
        punct_index = match.start()
        end = punct_index + 1
        if end > limit:
            break
        if _is_sentence_end(text, punct_index):
            last_end = end
    stripped_prefix = prefix.rstrip()
    if stripped_prefix and stripped_prefix[-1] in ".!?":
        punct_index = len(stripped_prefix) - 1
        if _is_sentence_end(text, punct_index) and len(stripped_prefix) > last_end:
            last_end = len(stripped_prefix)
    if last_end > 0:
        return text[:last_end]

    # Limit içinde hiç cümle sonu yok: son tam kelime sınırında kesip "…" ekle.
    room = max(limit - 1, 0)
    head = text[:room]
    if " " in head:
        head = head[: head.rfind(" ")]
    return head.rstrip() + "…"


def run_cross_synthesis(
    module_outputs: list[dict[str, Any]],
    week: str,
    global_cfg: dict[str, Any],
) -> dict[str, Any]:
    """Tüm aktif modüllerin bulgularını okuyup modüller arası fırsat köprüleri ve Telegram kartı üretir."""
    CROSS_SYNTHESIS_DIR.mkdir(parents=True, exist_ok=True)
    brief_name = cross_brief_filename(week)
    brief_path = CROSS_SYNTHESIS_DIR / brief_name
    brief_rel = f"_cross_synthesis/{brief_name}"
    date_label = format_week_tr(week)

    modules_digest = json.dumps(
        [
            {
                "module_id": m["module_id"],
                "module_name": m["module_name"],
                "living_wikilink": f"[[{wikilink_stem(m.get('living_rel', m['module_id'] + '/living-knowledge'))}|{m['module_name']} - Ana Bilgi]]",
                "key_concepts": (m.get("key_concepts") or [])[:5],
                "weekly_highlights": [str(h)[:400] for h in (m.get("weekly_highlights") or [])[:4]],
                "institutional_papers": _compact_list(m.get("institutional_papers") or [], max_items=6, max_field_chars=400),
                "top_signals": _compact_list(m.get("top_signals") or [], max_items=6, max_field_chars=400),
                "weekly_excerpt": str(m.get("weekly_excerpt") or "")[:1200],
            }
            for m in module_outputs
        ],
        ensure_ascii=False,
    )

    github_url = str(global_cfg.get("github_repo_url") or "").strip()
    drive_url = str(global_cfg.get("drive_folder_url") or "").strip()
    reader_profile = str(global_cfg.get("reader_profile") or "").strip()

    link_lines: list[str] = []
    if github_url:
        link_lines.append(f"GitHub Linki: {github_url}")
    if drive_url:
        link_lines.append(f"Drive/NotebookLM Linki: {drive_url}")
    links_text = "\n".join(link_lines)

    bridge_rule = (
        "- Çapraz fırsatlar en az iki modülün sinyallerini birleştirmeli (ör. teknik kırılma + B2B SaaS iş modeli / dikey ağrı noktası).\n"
        if len(module_outputs) >= 2
        else "- Şu anda tek aktif modül bulunduğu için bu modüldeki farklı tema ve bulgulardan en güçlü 3 stratejik fırsat çıkarılmalı.\n"
    )

    prompt = (
        "Sen tüm araştırma modüllerini yukarıdan gören Baş Strateji Mimarı'sın. "
        "Aşağıdaki modül özetlerini çapraz okuyarak modüller arası fırsat köprüleri, haftanın en güçlü 3 fırsatını ve "
        "`.edu.tr` kurumsal erişimle indirilecek kritik makale listesini üret.\n\n"
        f"Hafta: {week} ({date_label})\n"
        f"Okuyucu Profili:\n{reader_profile}\n\n"
        + (f"{links_text}\n\n" if links_text else "")
        + f"Modül Çıktıları:\n{modules_digest}\n\n"
        "Kurallar:\n"
        + bridge_rule
        + "- Düz, sade Türkçe yaz; jargonu ancak kısa açıklamayla birlikte kullan.\n"
        "- Her cümle somut bir olay veya bulgu anlatsın; genel geçer laflar ve kaynağa dayanmayan genellemeler yazma.\n"
        "- Yalnızca yukarıdaki top_signals / institutional_papers içinde verilen URL'leri kullan; URL uydurma.\n"
        "- Bir bulguyu kaynağının konusundan başka bir alana genelleme (ör. devre şeması benchmark'ını 'yazılım ekonomisi' bulgusu yapma).\n"
        "- `cross_brief_markdown`: YAML frontmatter, düz `##`/`###` başlıklar, her modülün `living_wikilink` bağlantısı ve `(YYYY-MM-DD, URL)` kanıtları içersin.\n"
        "- `key_concepts`: Bu haftanın çapraz fırsatlarını özetleyen 3–5 ortak Türkçe kavram adı döndür.\n"
        "- `module_signals`: Modül başına en çok 2, somut bir olay/bulgu anlatan kısa sinyal; `url` yalnızca izinli kaynaklardan olsun.\n"
        "- UZUNLUK SINIRLARI (kesinlikle aşma): `module_signals[].text` en çok 160 karakter ve tek cümle; `top_3_opportunities[].title` en çok 60 karakter; `what` en çok 180 karakter ve tek cümle; `for_you` en çok 160 karakter ve tek cümle.\n"
        "- `top_3_opportunities`: Her fırsatta `for_you`, okuyucunun bu hafta yapabileceği TEK somut adım olsun; `evidence_url` yalnızca izinli kaynaklardan olsun.\n"
        "- Yanıt dili Türkçe, çıktı SADECE geçerli JSON olsun:\n"
        "{\n"
        '  "cross_brief_markdown": "---\\nweek: ' + week + '\\n---\\n\\n## ...",\n'
        '  "key_concepts": ["Kavram 1", "Kavram 2", "Kavram 3"],\n'
        '  "module_signals": [\n'
        '    {"module_id": "...", "text": "... (≤160 karakter, tek cümle)", "url": "..."}\n'
        "  ],\n"
        '  "top_3_opportunities": [\n'
        '    {"title": "... (≤60 karakter)", "what": "... (≤180 karakter, tek cümle)", "for_you": "... (≤160 karakter, tek cümle)", "bridges": ["modul-a", "modul-b"], "evidence_url": "..."}\n'
        "  ],\n"
        '  "institutional_reading_list": [\n'
        '    {"title": "...", "doi_url": "https://doi.org/...", "module_id": "...", "reason": "..."}\n'
        "  ]\n"
        "}"
    )

    result = call_agy(
        prompt=prompt,
        expect_json=True,
        enable_web_search=False,
        timeout=int(global_cfg.get("agy_timeout_seconds", 180)),
        model=str(global_cfg.get("agy_model", "")),
        effort=str(global_cfg.get("agy_effort", "medium")),
    )
    if not isinstance(result, dict):
        raise ValueError("Çapraz sentez geçerli JSON döndürmedi.")

    # Tüm modüllerin izinli URL'lerini birleştirip çıktıyı bu kümeye göre temizle (URL uydurmayı engelle).
    allowed_urls: set[str] = set()
    for m in module_outputs:
        for u in m.get("allowed_urls") or []:
            if u:
                allowed_urls.add(str(u))

    grounded, dropped = ground_cross_result(result, allowed_urls)
    if dropped:
        print(f"  [GROUND] {dropped} URL izinli kaynak kümesinde olmadığı için temizlendi.")

    # LLM uzunluk sınırlarını aştıysa cümle/kelime sınırında kırp (kart okunabilir kalsın).
    for signal in grounded.get("module_signals") or []:
        if isinstance(signal, dict) and isinstance(signal.get("text"), str):
            signal["text"] = _fit_sentence(signal["text"], 160)
    for opp in grounded.get("top_3_opportunities") or []:
        if isinstance(opp, dict):
            if isinstance(opp.get("title"), str):
                opp["title"] = _fit_sentence(opp["title"], 60)
            if isinstance(opp.get("what"), str):
                opp["what"] = _fit_sentence(opp["what"], 180)
            if isinstance(opp.get("for_you"), str):
                opp["for_you"] = _fit_sentence(opp["for_you"], 160)

    opportunities = grounded.get("top_3_opportunities") or []
    for opp in opportunities:
        if isinstance(opp, dict) and not opp.get("summary"):
            opp["summary"] = opp.get("what") or ""

    raw_concepts = grounded.get("key_concepts") if isinstance(grounded.get("key_concepts"), list) else []
    concepts = update_concept_hubs(raw_concepts, brief_rel, f"{date_label} - Haftalık Çapraz Fırsatlar", week)

    brief_md = str(grounded.get("cross_brief_markdown") or "").strip()
    if not brief_md:
        brief_md = f"---\nweek: {week}\n---\n\n## {date_label} Çapraz Sentez\n\nÖzet oluşturulamadı.\n"
    if concepts and "[[_kavramlar/" not in brief_md:
        links_md = " · ".join(f"[[_kavramlar/{c}|{c}]]" for c in concepts)
        brief_md = brief_md.rstrip() + f"\n\n## İlgili Kavramlar\n\n{links_md}\n"
    write_text(brief_path, brief_md + "\n")

    module_names = {m["module_id"]: m["module_name"] for m in module_outputs}
    telegram_card = render_card(
        grounded,
        module_names,
        week,
        links={"github": github_url, "drive": drive_url},
    )

    return {
        "week": week,
        "cross_brief_path": str(brief_path),
        "cross_brief_rel": brief_rel,
        "key_concepts": concepts,
        "module_signals": grounded.get("module_signals") or [],
        "top_3_opportunities": opportunities,
        "institutional_reading_list": grounded.get("institutional_reading_list") or [],
        "telegram_card": telegram_card,
    }
