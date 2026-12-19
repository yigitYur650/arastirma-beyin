"""Telegram gelen kutusu: komut ayrıştırma, ``getUpdates`` polling ve yazar istek kuyruğu.

Bot şimdiye kadar tek yönlüydü (yalnızca gönderim). Bu modül, kullanıcının bota
gönderdiği ``/yazar`` komutlarını ``getUpdates`` ile çekip kalıcı bir JSON kuyruğuna
yazar. Telegram'ı sürekli dinleyen arka plan süreci (``listen_authors.py``) uzun
polling ile bu modülü kullanır; yalnızca tek bir okuyucu olmalıdır (aksi halde Telegram
409 Conflict döner). Telegram bekleyen güncellemeleri yalnızca ~24 saat saklar.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import uuid
from pathlib import Path
from typing import Any

import requests

from .utils import STATE_DIR

# Varsayılan durum yolları.
QUEUE_PATH = STATE_DIR / "author_queue.json"
OFFSET_PATH = STATE_DIR / "telegram_offset.txt"

_HTTP_TIMEOUT_SECONDS = 30
_LISTEN_EXTRA_TIMEOUT_SECONDS = 15


class TelegramConflictError(RuntimeError):
    """``getUpdates`` 409 Conflict döndüğünde (başka bir okuyucu aynı botu dinliyor) fırlatılır."""

# Türkçe harf -> ASCII dönüşüm tablosu (normalizasyonda küçük harfe indirmeden önce uygulanır,
# böylece "İ" -> "i" dönüşümü Unicode'un iki kod noktalı alt biçimine takılmaz).
_TR_MAP = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")

_AUTHOR_RE = re.compile(r"^/yazar(?:@\S+)?\s+(.+)$", re.IGNORECASE)
_AUTHOR_LABEL_RE = re.compile(r"^yazar\s*:\s*(.+)$", re.IGNORECASE)


def _collapse_whitespace(value: str | None) -> str:
    """Boşlukları (sekmeler dahil) tek boşluğa indirip baş/son boşlukları temizler."""
    return re.sub(r"\s+", " ", (value or "").strip())


def _extract_openalex_id(value: str | None) -> str:
    """``A1234567890`` ya da ``https://openalex.org/A...`` biçiminden OpenAlex id çıkarır.

    Bulunamazsa boş string döner. Dönen id her zaman büyük ``A`` önekiyle normalleştirilir.
    """
    v = (value or "").strip()
    if not v:
        return ""
    if re.fullmatch(r"A\d+", v, re.IGNORECASE):
        return "A" + v[1:]
    match = re.fullmatch(r"(?:https?://)?(?:www\.)?openalex\.org/(?:authors/)?(A\d+)/?", v, re.IGNORECASE)
    if match:
        return "A" + match.group(1)[1:]
    return ""


def parse_command(text: str) -> dict | None:
    """Desteklenen Telegram komutlarını bir sözlüğe çevirir; tanınmayan girdide ``None``.

    Desteklenen biçimler:
      - ``/yazar <ad>``
      - ``/yazar A1234567890`` (OpenAlex id; ``https://openalex.org/A...`` de kabul)
      - ``/yazar@BotAdi <ad>``
      - ``yazar: <ad>`` (büyük/küçük harf duyarsız)
      - ``/yardim`` ve ``/help``
      - ``/kuyruk``
      - ``/durum``
    """
    if not isinstance(text, str):
        return None
    stripped = text.strip()
    if not stripped:
        return None

    low = stripped.lower()
    if re.fullmatch(r"/yardim(?:@\S+)?", low) or re.fullmatch(r"/help(?:@\S+)?", low):
        return {"cmd": "help"}
    if re.fullmatch(r"/kuyruk(?:@\S+)?", low):
        return {"cmd": "queue"}
    if re.fullmatch(r"/durum(?:@\S+)?", low):
        return {"cmd": "status"}

    match = _AUTHOR_RE.match(stripped) or _AUTHOR_LABEL_RE.match(stripped)
    if not match:
        return None

    arg = _collapse_whitespace(match.group(1))
    author_id = _extract_openalex_id(arg)
    if author_id:
        return {"cmd": "author", "name": "", "author_id": author_id}
    if not 3 <= len(arg) <= 120:
        return None
    return {"cmd": "author", "name": arg, "author_id": ""}


def _read_offset(path: Path) -> int:
    """Kayıtlı son ``update_id`` değerini okur; yoksa ya da bozuksa 0 döner."""
    if not path.exists():
        return 0
    try:
        return int(path.read_text(encoding="utf-8").strip() or "0")
    except (OSError, ValueError):
        return 0


def _write_offset(path: Path, value: int) -> None:
    """En yüksek ``update_id`` değerini offset dosyasına yazar (klasörü oluşturur)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(value), encoding="utf-8")


def _unix_to_iso(timestamp: Any) -> str:
    """Unix saniye damgasını ISO 8601 (UTC) metne çevirir."""
    if isinstance(timestamp, (int, float)):
        return dt.datetime.fromtimestamp(timestamp, tz=dt.timezone.utc).isoformat()
    return ""


def fetch_commands(
    token: str,
    chat_id: str,
    offset_path: Path,
    session: Any = None,
    timeout: int = 0,
) -> list[dict]:
    """Telegram ``getUpdates`` ile bekleyen mesajları çekip tanınan komutları döndürür.

    Yalnızca ``message.chat.id == chat_id`` (string karşılaştırma) olan mesajlar işlenir;
    diğerleri yok sayılır ama offset yine ilerletilir. En yüksek ``update_id`` ``offset_path``
    dosyasına yazılır. Ağ/JSON hatasında ``[]`` döner, offset değişmez ve token/URL içermeyen
    bir uyarı basılır.

    ``timeout`` Telegram tarafındaki uzun polling (long polling) süresidir (saniye);
    HTTP isteğinin kendi zaman aşımı bundan 15 sn fazladır. Yanıt HTTP 409 ise (aynı bot
    için başka bir ``getUpdates`` isteği var) ``TelegramConflictError`` fırlatılır.
    """
    saved = _read_offset(offset_path)
    offset = saved + 1

    if session is None:
        session = requests.Session()

    poll_timeout = max(0, int(timeout))
    # timeout=0 (eski davranış) 30 sn HTTP zaman aşımını korur; uzun polling'de timeout + 15 sn.
    if poll_timeout == 0:
        http_timeout = _HTTP_TIMEOUT_SECONDS
    else:
        http_timeout = poll_timeout + _LISTEN_EXTRA_TIMEOUT_SECONDS

    url = f"https://api.telegram.org/bot{token}/getUpdates"
    params = {
        "offset": offset,
        "timeout": poll_timeout,
        "allowed_updates": json.dumps(["message"]),
    }

    # Dikkat: hata mesajlarına asla `exc`/`resp.text` gömülmez; requests istisnaları URL'i
    # (dolayısıyla token'ı) içerebilir.
    try:
        resp = session.get(url, params=params, timeout=http_timeout)
    except Exception as exc:
        print(f"  [WARN] Telegram getUpdates isteği başarısız: {type(exc).__name__}")
        return []

    if getattr(resp, "status_code", None) == 409:
        raise TelegramConflictError(
            "Telegram getUpdates 409 Conflict: aynı bot için başka bir okuyucu çalışıyor."
        )

    if not getattr(resp, "ok", False):
        print(f"  [WARN] Telegram getUpdates yanıtı hatalı: HTTP {getattr(resp, 'status_code', '?')}")
        return []

    try:
        data = resp.json()
    except (ValueError, AttributeError):
        print("  [WARN] Telegram getUpdates yanıtı JSON olarak çözümlenemedi.")
        return []

    if not isinstance(data, dict) or not data.get("ok"):
        print("  [WARN] Telegram getUpdates yanıtı beklenmeyen biçimde.")
        return []

    updates = data.get("result") or []
    if not isinstance(updates, list):
        updates = []

    commands: list[dict] = []
    max_update_id: int | None = None

    for update in updates:
        if not isinstance(update, dict):
            continue
        update_id = update.get("update_id")
        if isinstance(update_id, int):
            max_update_id = update_id if max_update_id is None else max(max_update_id, update_id)

        message = update.get("message")
        if not isinstance(message, dict):
            continue
        chat = message.get("chat")
        if not isinstance(chat, dict):
            continue
        if str(chat.get("id")) != str(chat_id):
            continue  # Yabancı chat: işleme ama offset zaten yukarıda ilerletildi.

        cmd = parse_command(message.get("text"))
        if cmd is None:
            continue
        cmd["update_id"] = update_id
        cmd["message_id"] = message.get("message_id")
        cmd["date"] = _unix_to_iso(message.get("date"))
        commands.append(cmd)

    if max_update_id is not None:
        _write_offset(offset_path, max_update_id)

    return commands


def load_queue(path: Path) -> list[dict]:
    """Kuyruğu UTF-8 JSON olarak okur; yoksa ya da bozuksa boş liste döner."""
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return []
    return data if isinstance(data, list) else []


def save_queue(path: Path, queue: list[dict]) -> None:
    """Kuyruğu UTF-8 JSON olarak atomik yazar (önce ``.tmp``, sonra ``os.replace``)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(path.name + ".tmp")
    tmp_path.write_text(
        json.dumps(queue, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(tmp_path, path)


def _normalize_name(value: str | None) -> str:
    """Adı karşılaştırma için normalleştirir: Türkçe harf -> ASCII + küçük harf."""
    collapsed = _collapse_whitespace(value)
    return collapsed.translate(_TR_MAP).lower()


WAITING_CHOICE_TTL = dt.timedelta(days=7)


def _parse_requested_at(value: Any) -> dt.datetime | None:
    """ISO 8601 ``requested_at`` değerini UTC farkındalıklı datetime'a çevirir; bozuksa ``None``."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def _normalize_now(now: dt.datetime | None) -> dt.datetime:
    """``now`` verilmediyse şimdiki zamanı, verildiyse UTC farkındalıklı halini döndürür."""
    if now is None:
        return dt.datetime.now(dt.timezone.utc)
    if now.tzinfo is None:
        return now.replace(tzinfo=dt.timezone.utc)
    return now.astimezone(dt.timezone.utc)


def enqueue(queue: list[dict], cmd: dict, now: dt.datetime | None = None) -> tuple[list[dict], bool]:
    """Yazar komutunu kuyruğa ekler; aynı ad/id zaten beklemedeyse eklemez.

    Dönen ikili: (güncellenmiş kuyruk, yeni öğe eklendi mi). "pending" ya da
    "waiting_choice" durumundaki aynı normalize edilmiş ad ya da aynı ``author_id``
    öğe varsa ekleme yapılmaz. ``waiting_choice`` öğeleri yalnızca 7 gün boyunca
    tekilleştirmeyi engeller; daha eski olanlar ``expired`` yapılır. ``author_id``
    ile yeni bir istek eklendiğinde (kullanıcı listeden seçti) en son
    ``waiting_choice`` öğesi ``resolved`` işaretlenir.
    """
    now_utc = _normalize_now(now)
    name = (cmd.get("name") or "").strip()
    author_id = (cmd.get("author_id") or "").strip()
    name_key = _normalize_name(name)
    author_key = author_id.upper()

    for item in queue:
        if item.get("status") != "waiting_choice":
            continue
        requested = _parse_requested_at(item.get("requested_at"))
        if requested is not None and now_utc - requested > WAITING_CHOICE_TTL:
            item["status"] = "expired"

    for item in queue:
        if item.get("status") not in ("pending", "waiting_choice"):
            continue
        if author_key and (item.get("author_id") or "").strip().upper() == author_key:
            return queue, False
        if name_key and _normalize_name(item.get("name") or "") == name_key:
            return queue, False

    queue.append(
        {
            "id": uuid.uuid4().hex[:8],
            "name": name,
            "author_id": author_id,
            "status": "pending",
            "requested_at": now_utc.isoformat(),
            "attempts": 0,
            "last_error": "",
        }
    )

    if author_key:
        latest: dict | None = None
        latest_at: dt.datetime | None = None
        for item in queue:
            if item.get("status") != "waiting_choice":
                continue
            requested = _parse_requested_at(item.get("requested_at"))
            sort_key = requested or dt.datetime.min.replace(tzinfo=dt.timezone.utc)
            if latest is None or sort_key >= (latest_at or sort_key):
                latest = item
                latest_at = sort_key
        if latest is not None:
            latest["status"] = "resolved"

    return queue, True


def pending_items(queue: list[dict]) -> list[dict]:
    """Kuyruktaki ``status == "pending"`` öğeleri döndürür."""
    return [item for item in queue if item.get("status") == "pending"]


def update_item(queue: list[dict], item_id: str, **fields: Any) -> list[dict]:
    """``id`` ile eşleşen öğeyi verilen alanlarla günceller ve kuyruğu döndürür."""
    for item in queue:
        if item.get("id") == item_id:
            item.update(fields)
            break
    return queue


def help_text() -> str:
    """Kısa kullanım kılavuzunu Telegram HTML biçiminde döndürür."""
    return (
        "<b>Yazar isteği gönderme</b>\n"
        "<code>/yazar &lt;ad&gt;</code> — örn. <code>/yazar Ayşe Demir</code>\n"
        "<code>/yazar &lt;OpenAlex id&gt;</code> — örn. <code>/yazar A1234567890</code>\n"
        "<code>/kuyruk</code> — bekleyen istekleri göster\n"
        "<code>/durum</code> — dinleyici ve kuyruk durumunu göster\n"
        "\n"
        "Bilgisayar açıkken birkaç saniye içinde işlenir; "
        "24 saatten uzun kapalı kalırsa istek kaybolabilir."
    )
