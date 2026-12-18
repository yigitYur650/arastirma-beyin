"""PR ve yerel doğrulama betiği (`scripts/validate_repo.py`).

Hem Windows'ta hem de Ubuntu GitHub Actions CI ortamında çalışır:
- Tüm `src/` ve `scripts/` Python dosyalarını sözdizimi yönünden derler (bytecode bırakmadan).
- `src/sources/` eklentilerinin sözleşmeye (`SOURCE_NAME`, `def fetch(...)`) uyduğunu doğrular.
- `modules/*.yaml` ve `modules/community/*.yaml` dosyalarının şemasını ve kaynak adlarını doğrular.
- Yasaklı dosyaları (`.env`, `state/seen.db`, `data/raw/*.json`, `logs/*.log`) ve açık sır/token sızıntılarını tarar.
"""

from __future__ import annotations

import ast
import py_compile
import re
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
REQUIRED_MODULE_KEYS = {
    "id",
    "name",
    "enabled",
    "cadence",
    "max_web_queries",
    "focus_keywords",
    "sources",
    "synthesis_lens",
}

SECRET_PATTERNS = [
    ("Telegram Bot Token", re.compile(r"\b\d{8,12}:[A-Za-z0-9_-]{30,}\b")),
    ("OpenAI/Anthropic Key", re.compile(r"\bsk-(?:ant-)?[A-Za-z0-9_-]{20,}\b")),
    ("Google API Key", re.compile(r"\bAIza[A-Za-z0-9_-]{30,}\b")),
]

FORBIDDEN_PATHS = [
    ".env",
    "state/seen.db",
    "state/seen_dryrun.db",
    "state/last_run_week.txt",
    "state/module_last_run.json",
    "state/author_queue.json",
    "state/telegram_offset.txt",
    "state/author_run.lock",
]


def _validate_python_syntax(errors: list[str]) -> None:
    py_files = (
        list((ROOT / "src").rglob("*.py"))
        + list((ROOT / "scripts").glob("*.py"))
        + (list((ROOT / "tests").glob("*.py")) if (ROOT / "tests").exists() else [])
    )
    with tempfile.TemporaryDirectory() as tmpdir:
        for path in py_files:
            rel = path.relative_to(ROOT)
            try:
                out_pyc = Path(tmpdir) / (path.stem + ".pyc")
                py_compile.compile(str(path), cfile=str(out_pyc), doraise=True)
            except py_compile.PyCompileError as exc:
                errors.append(f"[PY_COMPILE] {rel}: {exc}")


def _discover_source_plugins_ast(errors: list[str]) -> set[str]:
    sources_dir = ROOT / "src" / "sources"
    discovered: set[str] = set()
    if not sources_dir.exists():
        errors.append("[SOURCES] src/sources/ klasörü bulunamadı.")
        return discovered

    for path in sorted(sources_dir.glob("*.py")):
        if path.name == "base.py" or path.name.startswith("_"):
            continue
        rel = path.relative_to(ROOT)
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except SyntaxError as exc:
            errors.append(f"[SOURCE_SYNTAX] {rel}: {exc}")
            continue

        source_name = path.stem
        has_fetch = False
        for node in tree.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "SOURCE_NAME":
                        if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                            source_name = node.value.value.strip()
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                if node.target.id == "SOURCE_NAME" and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                    source_name = node.value.value.strip()
            elif isinstance(node, ast.FunctionDef) and node.name == "fetch":
                if len(node.args.args) >= 2:
                    has_fetch = True
                else:
                    errors.append(f"[SOURCE_API] {rel}: `fetch(source_cfg, ctx)` en az 2 parametre almalıdır.")

        if not has_fetch:
            errors.append(f"[SOURCE_API] {rel}: `def fetch(source_cfg, ctx)` tanımlı değil.")
            continue

        if not source_name or not re.fullmatch(r"[a-z0-9_]+", source_name):
            errors.append(f"[SOURCE_NAME] {rel}: Geçersiz SOURCE_NAME '{source_name}'.")
            continue

        discovered.add(source_name)
    return discovered


def _validate_module_yaml(path: Path, known_sources: set[str], is_community: bool, errors: list[str]) -> None:
    rel = path.relative_to(ROOT)
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception as exc:
        errors.append(f"[YAML_PARSE] {rel}: {exc}")
        return

    if not isinstance(data, dict):
        errors.append(f"[YAML_TYPE] {rel}: Kök öğe YAML sözlüğü (mapping) olmalıdır.")
        return

    missing = REQUIRED_MODULE_KEYS - set(data.keys())
    if missing:
        errors.append(f"[YAML_KEYS] {rel}: Eksik zorunlu alanlar: {sorted(missing)}")

    mod_id = str(data.get("id") or "").strip()
    if mod_id != path.stem:
        errors.append(f"[YAML_ID] {rel}: `id` ('{mod_id}') dosya adıyla ('{path.stem}') birebir aynı olmalıdır.")
    if not ID_RE.fullmatch(mod_id):
        errors.append(f"[YAML_ID] {rel}: `id` yalnızca küçük harf ASCII kebab-case olabilir: '{mod_id}'.")

    enabled = data.get("enabled")
    if not isinstance(enabled, bool):
        errors.append(f"[YAML_ENABLED] {rel}: `enabled` boolean (true/false) olmalıdır.")
    elif is_community and enabled is not False:
        errors.append(f"[YAML_COMMUNITY] {rel}: Topluluk katalog modülleri `enabled: false` olmalıdır.")

    cadence = str(data.get("cadence") or "").strip()
    if cadence not in ("weekly", "biweekly"):
        errors.append(f"[YAML_CADENCE] {rel}: `cadence` yalnızca 'weekly' veya 'biweekly' olabilir ('{cadence}').")

    mwq = data.get("max_web_queries")
    if isinstance(mwq, bool) or not isinstance(mwq, int) or not (1 <= mwq <= 12):
        errors.append(f"[YAML_WEB] {rel}: `max_web_queries` 1-12 arası tamsayı olmalıdır.")

    fk = data.get("focus_keywords")
    if not isinstance(fk, list) or not fk or not all(isinstance(x, str) and x.strip() for x in fk):
        errors.append(f"[YAML_KEYWORDS] {rel}: `focus_keywords` boş olmayan string listesi olmalıdır.")

    ek = data.get("exclude_keywords")
    if ek is not None and (not isinstance(ek, list) or not all(isinstance(x, str) for x in ek)):
        errors.append(f"[YAML_KEYWORDS] {rel}: `exclude_keywords` string listesi olmalıdır.")

    lens = data.get("synthesis_lens")
    if not isinstance(lens, str) or not lens.strip():
        errors.append(f"[YAML_LENS] {rel}: `synthesis_lens` boş olmayan metin olmalıdır.")

    sources = data.get("sources")
    if not isinstance(sources, dict):
        errors.append(f"[YAML_SOURCES] {rel}: `sources` sözlük olmalıdır.")
    else:
        for src_name, cfg in sources.items():
            if isinstance(cfg, dict) and cfg.get("enabled") and src_name not in known_sources:
                errors.append(
                    f"[YAML_SOURCE_UNKNOWN] {rel}: Etkin kaynak '{src_name}' için `src/sources/{src_name}.py` bulunamadı."
                )


def _scan_secrets_and_forbidden(errors: list[str]) -> None:
    for rel_str in FORBIDDEN_PATHS:
        if (ROOT / rel_str).exists():
            errors.append(f"[FORBIDDEN_FILE] Takip edilmemesi gereken dosya bulundu: {rel_str}")

    for p in ROOT.glob(".env.*"):
        if p.name != ".env.example":
            errors.append(f"[FORBIDDEN_FILE] Ortam sırrı dosyası repoda bulunmamalıdır: {p.name}")

    for folder, pattern in (
        ("data/raw", "*.json"),
        ("logs", "*.log"),
        ("state", "run_*.json"),
        ("state", "yc_rfs_hash*.txt"),
    ):
        d = ROOT / folder
        if d.exists():
            for p in d.glob(pattern):
                errors.append(f"[FORBIDDEN_FILE] Çalışma artığı repoda bulunmamalıdır: {p.relative_to(ROOT)}")

    text_exts = {".py", ".yaml", ".yml", ".md", ".ps1", ".txt", ".example", ".svg", ""}
    skip_dirs = {".git", ".venv", "venv", "__pycache__"}
    for path in ROOT.rglob("*"):
        if not path.is_file() or any(part in skip_dirs for part in path.parts):
            continue
        if path.suffix.lower() not in text_exts:
            continue
        try:
            content = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        rel = path.relative_to(ROOT)
        for label, rx in SECRET_PATTERNS:
            if rx.search(content):
                errors.append(f"[SECRET_LEAK] {rel}: Olası {label} eşleşmesi tespit edildi.")


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    errors: list[str] = []
    _validate_python_syntax(errors)
    known_sources = _discover_source_plugins_ast(errors)

    module_entries: list[tuple[Path, bool]] = []
    for folder, is_comm in ((ROOT / "modules", False), (ROOT / "modules" / "community", True)):
        if folder.exists():
            for p in sorted(folder.glob("*.yaml")):
                if not p.name.startswith("_"):
                    module_entries.append((p, is_comm))

    for mf, is_comm in module_entries:
        _validate_module_yaml(mf, known_sources, is_comm, errors)

    _scan_secrets_and_forbidden(errors)

    if errors:
        print(f"[FAIL] {len(errors)} doğrulama hatası bulundu:")
        for err in errors:
            print("  -", err)
        return 1

    print(
        f"[OK] Doğrulama geçti | kaynaklar={len(known_sources)} | "
        f"modüller={len(module_entries)} | sır/artık=0"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
