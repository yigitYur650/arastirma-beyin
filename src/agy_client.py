"""Yerel Antigravity CLI (`agy -p --output-format json`) istemcisi.

Ücretli LLM API anahtarı kullanmaz. Tüm LLM sentez, sınıflandırma ve
canlı web arama çağrıları yerel `agy` ikilisi üzerinden yürütülür.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

QUOTA_KEYWORDS = (
    "quota",
    "rate limit",
    "limit exceeded",
    "exhausted",
    "too many requests",
    "resource_exhausted",
    "429",
)


class AgyQuotaError(RuntimeError):
    """`agy` kullanım kotası veya hız sınırı dolduğunda fırlatılır (çıkış kodu 3)."""


class AgyExecutionError(RuntimeError):
    """`agy` çalıştırılamadığında veya geçersiz çıktı ürettiğinde fırlatılır."""


def find_agy_executable() -> str:
    """Sistemdeki `agy` yürütülebilir dosyasının yolunu bulur."""
    found = shutil.which("agy")
    if found:
        return found
    candidates = [
        Path.home() / ".gemini" / "bin" / "agy.exe",
        Path.home() / ".gemini" / "antigravity" / "bin" / "agy.exe",
        Path.home() / "AppData" / "Local" / "Programs" / "Antigravity" / "bin" / "agy.exe",
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    raise AgyExecutionError(
        "`agy` komutu PATH üzerinde veya ~/.gemini/bin altında bulunamadı. "
        "Antigravity CLI kurulumunu ve `agy login` oturumunu kontrol edin."
    )


def _utf8_env() -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def check_agy_session() -> tuple[bool, str]:
    """`agy usage` ile oturumun açık ve kotanın erişilebilir olduğunu doğrular."""
    agy_exe = find_agy_executable()
    try:
        proc = subprocess.run(
            [agy_exe, "usage"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            env=_utf8_env(),
        )
    except Exception as exc:
        return False, f"agy usage çalıştırılamadı: {exc}"

    output = (proc.stdout or "") + "\n" + (proc.stderr or "")
    if proc.returncode == 3 or any(k in output.lower() for k in ("not logged in", "login required", "unauthenticated")):
        return False, output.strip()
    if proc.returncode != 0:
        return False, f"agy usage çıkış kodu {proc.returncode}: {output.strip()}"
    return True, output.strip()


def _truncate_prompt(prompt: str, max_chars: int) -> str:
    """Windows komut satırı sınırına takılmamak için uzun promptları güvenli kırpar."""
    if len(prompt) <= max_chars:
        return prompt
    marker = "\n\n[NOT: Girdi Windows komut satırı sınırı nedeniyle güvenli uzunluğa kırpıldı.]\n"
    keep = max(1000, max_chars - len(marker))
    head = int(keep * 0.78)
    tail = keep - head
    return prompt[:head] + marker + prompt[-tail:]


def _extract_json_payload(raw_text: str) -> Any:
    """LLM metninden JSON nesnesi veya dizisi çıkarır."""
    text = (raw_text or "").strip()
    if not text:
        raise ValueError("Boş yanıt")

    # 1. Doğrudan JSON dene
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # 2. Markdown kod bloğu içindeki JSON'u dene
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE)
    if fence_match:
        fenced = fence_match.group(1).strip()
        try:
            return json.loads(fenced)
        except json.JSONDecodeError:
            text = fenced

    # 3. En dıştaki { ... } veya [ ... ] bloğunu yakala
    first_obj = text.find("{")
    first_arr = text.find("[")
    candidates: list[tuple[int, str, str]] = []
    if first_obj != -1:
        candidates.append((first_obj, "{", "}"))
    if first_arr != -1:
        candidates.append((first_arr, "[", "]"))
    candidates.sort(key=lambda item: item[0])

    for start_idx, open_ch, close_ch in candidates:
        end_idx = text.rfind(close_ch)
        if end_idx > start_idx:
            snippet = text[start_idx : end_idx + 1]
            try:
                return json.loads(snippet)
            except json.JSONDecodeError:
                pass

    raise ValueError(f"Yanıt geçerli JSON biçiminde değil: {text[:300]}...")


def _is_quota_failure(returncode: int, combined_text: str) -> bool:
    if returncode == 3:
        return True
    lower = combined_text.lower()
    return any(kw in lower for kw in QUOTA_KEYWORDS)


def _run_agy_raw(
    prompt: str,
    enable_web_search: bool = False,
    timeout: int = 180,
    model: str = "",
    effort: str = "medium",
    max_prompt_chars: int = 22000,
) -> str:
    agy_exe = find_agy_executable()
    safe_prompt = _truncate_prompt(prompt, max_prompt_chars)

    # ÖNEMLİ: Tüm bayraklar `-p` bayrağından ÖNCE gelmelidir; `-p` hemen sonrasını prompt olarak alır.
    cmd: list[str] = [
        agy_exe,
        "--output-format",
        "json",
        "--disable-slash-commands",
        "--print-timeout",
        f"{timeout}s",
    ]
    if enable_web_search:
        cmd.extend(["--mode", "auto"])
    if model:
        cmd.extend(["--model", model])
    if effort:
        cmd.extend(["--effort", effort])
    cmd.extend(["-p", safe_prompt])

    try:
        proc = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout + 30,
            env=_utf8_env(),
        )
    except subprocess.TimeoutExpired as exc:
        raise AgyExecutionError(f"`agy -p` {timeout}s içinde yanıt vermedi (zaman aşımı).") from exc
    except OSError as exc:
        raise AgyExecutionError(f"`agy -p` başlatılamadı: {exc}") from exc

    stdout = (proc.stdout or "").strip()
    stderr = (proc.stderr or "").strip()
    combined = f"{stdout}\n{stderr}"

    if _is_quota_failure(proc.returncode, combined):
        raise AgyQuotaError(
            f"Antigravity CLI kota/hız sınırı hatası (exit={proc.returncode}): {combined[:500]}"
        )

    if proc.returncode != 0:
        raise AgyExecutionError(
            f"`agy -p` hata kodu {proc.returncode} ile sonlandı: {combined[:600]}"
        )

    if not stdout:
        raise AgyExecutionError(f"`agy -p` boş çıktı döndürdü. stderr={stderr[:300]}")

    # Dış CLI JSON zarfını ayrıştır: {"status": "SUCCESS", "response": "...", ...}
    try:
        envelope = json.loads(stdout)
    except json.JSONDecodeError:
        # Bazen CLI log satırları stdout'a karışabilir; son JSON satırını dene
        lines = [ln.strip() for ln in stdout.splitlines() if ln.strip()]
        envelope = None
        for ln in reversed(lines):
            if ln.startswith("{"):
                try:
                    envelope = json.loads(ln)
                    break
                except json.JSONDecodeError:
                    continue
        if envelope is None:
            raise AgyExecutionError(f"`agy` JSON zarfı ayrıştırılamadı: {stdout[:400]}")

    if isinstance(envelope, dict):
        status = str(envelope.get("status", "")).upper()
        if status and status not in ("SUCCESS", "OK"):
            msg = str(envelope.get("error") or envelope.get("response") or envelope)
            if _is_quota_failure(proc.returncode, msg):
                raise AgyQuotaError(f"Antigravity CLI kota/durum hatası: {msg[:400]}")
            raise AgyExecutionError(f"`agy` başarısız durum döndürdü ({status}): {msg[:400]}")
        response_text = envelope.get("response")
        if isinstance(response_text, str):
            return response_text.strip()
        return json.dumps(envelope, ensure_ascii=False)

    return stdout


def call_agy(
    prompt: str,
    expect_json: bool = False,
    enable_web_search: bool = False,
    timeout: int = 180,
    model: str = "",
    effort: str = "medium",
    max_prompt_chars: int = 22000,
) -> Any:
    """`agy -p` çağrısı yapar; `expect_json=True` ise ayrıştırılmış Python verisi döndürür."""
    response_text = _run_agy_raw(
        prompt=prompt,
        enable_web_search=enable_web_search,
        timeout=timeout,
        model=model,
        effort=effort,
        max_prompt_chars=max_prompt_chars,
    )
    if not expect_json:
        return response_text

    try:
        return _extract_json_payload(response_text)
    except ValueError:
        # Tek seferlik sıkı JSON onarım çağrısı
        repair_prompt = (
            "Aşağıdaki içeriği HİÇBİR ek açıklama, markdown kod bloğu veya ön söz olmadan "
            "yalnızca geçerli, ayrıştırılabilir tek bir JSON nesnesine/dizisine dönüştür:\n\n"
            + response_text[:16000]
        )
        repaired = _run_agy_raw(
            prompt=repair_prompt,
            enable_web_search=False,
            timeout=min(timeout, 90),
            model=model,
            effort="low",
            max_prompt_chars=max_prompt_chars,
        )
        try:
            return _extract_json_payload(repaired)
        except ValueError as exc:
            raise AgyExecutionError(
                f"`agy` JSON çıktısı üretmedi: {exc}\nHam yanıt özeti: {response_text[:400]}"
            ) from exc
