"""Modül içi Map / Canlı Web Araması / Reduce ve Modüller Arası Çapraz Sentez (`agy -p`)."""

from __future__ import annotations

import datetime as dt
import json
import re
from typing import Any

from .agy_client import call_agy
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

    prompt = (
        "Sen bir 2. Beyin bilgi mimarısın. Aşağıdaki modül için haftalık rapor, 4 haftalık tez hafızası, "
        "Obsidian grafik köprü kavramları ve NotebookLM + Obsidian uyumlu Ana Bilgi güncellemesi üret.\n\n"
        f"Hafta: {week} ({date_label})\n"
        f"Modül: {module_name} (`{module_id}`)\n"
        f"Analiz Merceği:\n{module_cfg.get('synthesis_lens', '')}\n\n"
        f"1) Map Sinyalleri:\n{json.dumps(map_result, ensure_ascii=False)[:5200]}\n\n"
        f"2) Canlı Web Bulguları:\n{json.dumps(web_result, ensure_ascii=False)[:2600]}\n\n"
        f"3) Kullanıcı Inbox Notları:\n{json.dumps(inbox_items, ensure_ascii=False)[:2000]}\n\n"
        f"4) Mevcut Ana Bilgi:\n{existing_living[:6500]}\n\n"
        f"5) Mevcut theses.json:\n{json.dumps(compact_theses, ensure_ascii=False)[:2400]}\n\n"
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
        "institutional_papers": map_result.get("institutional_papers") or [],
        "weekly_excerpt": weekly_md[:3200],
    }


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

    per_mod_excerpt = max(650, min(2200, 11000 // max(1, len(module_outputs))))
    modules_digest = json.dumps(
        [
            {
                "module_id": m["module_id"],
                "module_name": m["module_name"],
                "living_wikilink": f"[[{wikilink_stem(m.get('living_rel', m['module_id'] + '/living-knowledge'))}|{m['module_name']} - Ana Bilgi]]",
                "key_concepts": m.get("key_concepts", []),
                "weekly_highlights": m.get("weekly_highlights", []),
                "institutional_papers": m.get("institutional_papers", []),
                "weekly_excerpt": m.get("weekly_excerpt", "")[:per_mod_excerpt],
            }
            for m in module_outputs
        ],
        ensure_ascii=False,
    )

    github_url = str(global_cfg.get("github_repo_url") or "").strip() or "(git remote yapılandırılmadı)"
    drive_url = str(global_cfg.get("drive_folder_url") or "").strip() or "(rclone Drive linki yapılandırılmadı)"

    bridge_rule = (
        "- Çapraz fırsatlar en az iki modülün sinyallerini birleştirmeli (ör. teknik kırılma + B2B SaaS iş modeli / dikey ağrı noktası).\n"
        if len(module_outputs) >= 2
        else "- Şu anda tek aktif modül bulunduğu için bu modüldeki farklı tema ve bulgulardan en güçlü 3 stratejik fırsat çıkarılmalı.\n"
    )

    prompt = (
        "Sen tüm araştırma modüllerini yukarıdan gören Baş Strateji Mimarı'sın. "
        "Aşağıdaki modül özetlerini çapraz okuyarak modüller arası fırsat köprüleri, haftanın en güçlü 3 fırsatını, "
        "`.edu.tr` kurumsal erişimle indirilecek kritik makale listesini ve 60 saniyelik Telegram kokpit kartını üret.\n\n"
        f"Hafta: {week} ({date_label})\n"
        f"GitHub Linki: {github_url}\n"
        f"Drive/NotebookLM Linki: {drive_url}\n\n"
        f"Modül Çıktıları:\n{modules_digest[:15500]}\n\n"
        "Kurallar:\n"
        + bridge_rule
        + "- `cross_brief_markdown`: YAML frontmatter, düz `##`/`###` başlıklar, her modülün `living_wikilink` bağlantısı ve `(YYYY-MM-DD, URL)` kanıtları içersin.\n"
        "- `key_concepts`: Bu haftanın çapraz fırsatlarını özetleyen 3–5 ortak Türkçe kavram adı döndür.\n"
        "- `telegram_card`: Telegram düz/Markdown mesajı olarak 60 saniyede okunabilir netlikte olsun: modül başına 1-2 vurucu sinyal + Haftanın 3 Çapraz Fırsatı + `.edu.tr` DOI listesi + GitHub/Drive linki (toplam ~2500 karakter altında).\n"
        "- Yanıt dili Türkçe, çıktı SADECE geçerli JSON olsun:\n"
        "{\n"
        '  "cross_brief_markdown": "---\\nweek: ' + week + '\\n---\\n\\n## ...",\n'
        '  "key_concepts": ["Kavram 1", "Kavram 2", "Kavram 3"],\n'
        '  "top_3_opportunities": [\n'
        '    {"title": "...", "bridges": ["modul-a", "modul-b"], "summary": "...", "evidence_url": "..."}\n'
        "  ],\n"
        '  "institutional_reading_list": [\n'
        '    {"title": "...", "doi_url": "https://doi.org/...", "module_id": "...", "reason": "..."}\n'
        "  ],\n"
        '  "telegram_card": "..."\n'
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

    raw_concepts = result.get("key_concepts") if isinstance(result.get("key_concepts"), list) else []
    concepts = update_concept_hubs(raw_concepts, brief_rel, f"{date_label} - Haftalık Çapraz Fırsatlar", week)

    brief_md = str(result.get("cross_brief_markdown") or "").strip()
    if not brief_md:
        brief_md = f"---\nweek: {week}\n---\n\n## {date_label} Çapraz Sentez\n\nÖzet oluşturulamadı.\n"
    if concepts and "[[_kavramlar/" not in brief_md:
        links_md = " · ".join(f"[[_kavramlar/{c}|{c}]]" for c in concepts)
        brief_md = brief_md.rstrip() + f"\n\n## İlgili Kavramlar\n\n{links_md}\n"
    write_text(brief_path, brief_md + "\n")

    return {
        "week": week,
        "cross_brief_path": str(brief_path),
        "cross_brief_rel": brief_rel,
        "key_concepts": concepts,
        "top_3_opportunities": result.get("top_3_opportunities") or [],
        "institutional_reading_list": result.get("institutional_reading_list") or [],
        "telegram_card": str(result.get("telegram_card") or "").strip(),
    }
