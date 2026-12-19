"""Deterministik Telegram haftalık kart renderer'ı.

LLM'den gelen ``cross_result`` sözlüğünü Telegram ``parse_mode=HTML`` metnine çevirir.
Kart metnini artık LLM yazmaz; yapı sabittir ve yalnızca veri doldurulur.

Dayanıklılık sözleşmesi: her alan eksik, ``None``, yanlış tipte veya boş olabilir.
``render_card`` hiçbir koşulda exception fırlatmaz.
"""

from __future__ import annotations

import html as _html

from .utils import format_week_tr

MAX_FIELD = 280          # metin alanı üst sınırı (kesilince sonuna "…")
MAX_CARD = 3800          # kartın toplam karakter üst sınırı
MAX_SIGNALS_PER_MODULE = 2
MAX_OPPORTUNITIES = 3
MAX_ARTICLES = 3

_HTTP_PREFIXES = ("http://", "https://")
_LINK_LABELS = {"github": "GitHub", "drive": "Drive"}

_FALLBACK = "Bu hafta karta girecek doğrulanmış sinyal çıkmadı."


def _text(value) -> str:
    """Metin alanını güvenli hale getirir: tip kontrolü, kırpma, HTML kaçırma (quote yok)."""
    if not isinstance(value, str):
        return ""
    text = value.strip()
    if len(text) > MAX_FIELD:
        text = text[:MAX_FIELD] + "…"
    return _html.escape(text, quote=False)


def _href(value) -> str:
    """URL'yi güvenli hale getirir: http(s) dışı boş; geçerliyse tırnak dahil kaçırılır."""
    if not isinstance(value, str):
        return ""
    url = value.strip()
    if not url.lower().startswith(_HTTP_PREFIXES):
        return ""
    return _html.escape(url, quote=True)


def _module_key(module_id) -> str:
    """module_id'yi güvenli bir dize anahtarına çevirir."""
    if isinstance(module_id, str):
        return module_id.strip()
    if module_id is None:
        return ""
    return str(module_id).strip()


def _resolve_name(module_id, module_names: dict) -> str:
    mid = _module_key(module_id)
    return module_names.get(mid, mid)


def _signal_lines(raw, module_names: dict) -> list[str]:
    if not isinstance(raw, list):
        return []
    lines: list[str] = []
    seen: dict[str, int] = {}
    for i, item in enumerate(raw):
        if not isinstance(item, dict):
            continue
        text = _text(item.get("text"))
        if not text:
            continue
        key = _module_key(item.get("module_id")) or f"\u0000{i}"
        if seen.get(key, 0) >= MAX_SIGNALS_PER_MODULE:
            continue
        seen[key] = seen.get(key, 0) + 1

        name = _text(_resolve_name(item.get("module_id"), module_names))
        line = f"• <b>{name}</b>: {text}" if name else f"• {text}"
        url = _href(item.get("url"))
        if url:
            line += f' — <a href="{url}">kaynak</a>'
        lines.append(line)
    return lines


def _opportunity_lines(raw) -> list[str]:
    if not isinstance(raw, list):
        return []
    lines: list[str] = []
    count = 0
    for item in raw:
        if not isinstance(item, dict):
            continue
        title = _text(item.get("title"))
        what = _text(item.get("what"))
        for_you = _text(item.get("for_you"))
        evidence = _href(item.get("evidence_url"))
        if not (title or what or for_you or evidence):
            continue
        if count >= MAX_OPPORTUNITIES:
            break
        count += 1
        lines.append(f"{count}. <b>{title}</b>" if title else f"{count}.")
        if what:
            lines.append(f"   Ne: {what}")
        if for_you:
            lines.append(f"   Senin için: {for_you}")
        if evidence:
            lines.append(f'   <a href="{evidence}">kanıt</a>')
    return lines


def _article_lines(raw) -> list[str]:
    if not isinstance(raw, list):
        return []
    lines: list[str] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        title = _text(item.get("title"))
        url = _href(item.get("doi_url"))
        if not title or not url:
            continue
        if len(lines) >= MAX_ARTICLES:
            break
        lines.append(f'• <a href="{url}">{title}</a>')
    return lines


def _link_lines(link_map: dict) -> list[str]:
    if not isinstance(link_map, dict):
        return []
    lines: list[str] = []
    for key in ("github", "drive"):
        url = _href(link_map.get(key))
        if not url:
            continue
        lines.append(f'• <a href="{url}">{_LINK_LABELS[key]}</a>')
    return lines


def render_card(
    cross_result: dict,
    module_names: dict[str, str],
    week: str,
    links: dict[str, str] | None = None,
) -> str:
    """``cross_result`` sözlüğünü Telegram HTML kart metnine çevirir; asla exception atmaz."""
    cross = cross_result if isinstance(cross_result, dict) else {}
    names = module_names if isinstance(module_names, dict) else {}
    link_map = links if isinstance(links, dict) else {}

    week_str = week if isinstance(week, str) else (str(week) if week is not None else "")
    header = f"🧭 <b>Haftalık Beyin · {_text(format_week_tr(week_str))}</b>"

    signal_lines = _signal_lines(cross.get("module_signals"), names)
    opp_lines = _opportunity_lines(cross.get("top_3_opportunities"))
    article_lines = _article_lines(cross.get("institutional_reading_list"))
    link_lines = _link_lines(link_map)

    def assemble(sigs, opps, arts, lnks) -> str:
        parts = [header]
        if sigs:
            parts.append("\n".join(["📡 <b>Bu hafta ne oldu</b>", *sigs]))
        if opps:
            parts.append("\n".join(["🚀 <b>3 fırsat</b>", *opps]))
        if arts:
            parts.append("\n".join(["🎓 <b>Okunacak makaleler (.edu.tr)</b>", *arts]))
        if not sigs and not opps and not arts:
            parts.append(_FALLBACK)
        if lnks:
            parts.append("\n".join(["🔗 GitHub · Drive", *lnks]))
        return "\n\n".join(parts)

    text = assemble(signal_lines, opp_lines, article_lines, link_lines)

    if len(text) > MAX_CARD:
        arts = list(article_lines)
        sigs = list(signal_lines)
        # Önce makaleleri, sonra modül sinyallerini sondan eksilt.
        while arts and len(text) > MAX_CARD:
            arts.pop()
            text = assemble(sigs, opp_lines, arts, link_lines)
        while sigs and len(text) > MAX_CARD:
            sigs.pop()
            text = assemble(sigs, opp_lines, arts, link_lines)

    return text
