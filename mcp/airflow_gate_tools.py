from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any


_INTERNET_RE = re.compile(
    r"(?i)internet|network|connectivity|egress|dns|socket\.create_connection|"
    r"urlopen|requests\.(?:get|head)|httpx\.(?:get|head)|ping\s+-|internet[_ -]?gate"
)
_POSTGRES_RE = re.compile(
    r"(?i)postgres(?:ql)?|pg_isready|psycopg|asyncpg|postgres[_ -]?(?:health|check|gate)|"
    r"sqlalchemy\.create_engine"
)
_RETRY_RE = re.compile(
    r"(?im)^\s*(retries|retry_delay|retry_exponential_backoff|max_retry_delay)\s*=\s*([^,#\r\n]+)"
)
_TASK_RE = re.compile(r"(?m)^\s*(?:task_id|dag_id)\s*=\s*['\"]([A-Za-z0-9_.-]{1,120})['\"]")
_SAFE_SUFFIXES = {".py", ".yaml", ".yml"}
_MAX_FILES = 600
_MAX_FILE_BYTES = 1_000_000


def _candidate_dag_roots() -> list[Path]:
    home = Path.home()
    roots: list[Path] = []
    airflow_home = os.environ.get("AIRFLOW_HOME", "").strip()
    if airflow_home:
        roots.append(Path(airflow_home).expanduser() / "dags")
    roots.extend((home / "airflow314" / "dags", home / "airflow" / "dags"))
    local_appdata = os.environ.get("LOCALAPPDATA", "").strip()
    if local_appdata:
        roots.extend((Path(local_appdata) / "Airflow" / "dags",
                      Path(local_appdata) / "Airflow" / "desktop-compose" / "dags",
                      Path(local_appdata) / "airflow-desktop-compose" / "dags"))
    unique: list[Path] = []
    seen: set[str] = set()
    for root in roots:
        key = os.path.normcase(str(root.resolve(strict=False)))
        if key not in seen:
            seen.add(key)
            unique.append(root)
    return unique


def _retry_settings(text: str) -> dict[str, Any]:
    settings: dict[str, Any] = {}
    for name, raw in _RETRY_RE.findall(text):
        value = raw.strip().strip("'\"")
        if re.fullmatch(r"\d+", value):
            settings[name] = min(int(value), 1_000_000)
        elif value.casefold() in {"true", "false"}:
            settings[name] = value.casefold() == "true"
        elif name in {"retry_delay", "max_retry_delay"}:
            # Keep only safe Airflow duration syntax, never arbitrary source text.
            if re.fullmatch(r"timedelta\([^\r\n]{1,100}\)|['\"]PT[0-9HMS]+['\"]", value, re.I):
                settings[name] = value[:120]
            else:
                settings[name] = "configured"
        else:
            settings[name] = "configured"
    return settings


def _inspect(kind: str) -> dict[str, Any]:
    matcher = _INTERNET_RE if kind == "internet" else _POSTGRES_RE
    matches: list[dict[str, Any]] = []
    scanned = 0
    seen_files: set[str] = set()
    roots = _candidate_dag_roots()
    for root in roots:
        if not root.is_dir():
            continue
        try:
            files = root.rglob("*")
            for path in files:
                if scanned >= _MAX_FILES:
                    break
                if not path.is_file() or path.suffix.casefold() not in _SAFE_SUFFIXES:
                    continue
                key = os.path.normcase(str(path.resolve(strict=False)))
                if key in seen_files:
                    continue
                seen_files.add(key)
                try:
                    if path.stat().st_size > _MAX_FILE_BYTES:
                        continue
                    text = path.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                scanned += 1
                signals = sorted({match.group(0).casefold() for match in matcher.finditer(text)})
                if not signals:
                    continue
                task_ids = list(dict.fromkeys(_TASK_RE.findall(text)))[:30]
                matches.append({
                    "workflow": path.relative_to(root).as_posix()[:240],
                    "workflow_id": path.stem[:120],
                    "task_ids": task_ids,
                    "signals": signals[:30],
                    "retry_settings": _retry_settings(text),
                })
        except OSError:
            continue
        if scanned >= _MAX_FILES:
            break
    return {
        "available": True,
        "gate_type": kind,
        "dag_roots_found": sum(root.is_dir() for root in roots),
        "files_scanned": scanned,
        "workflow_count": len(matches),
        "workflows": matches[:200],
        "truncated": scanned >= _MAX_FILES or len(matches) > 200,
        "note": "Static DAG-source findings; this does not assert current scheduler or network health.",
    }


def inspect_airflow_internet_gates(args: dict[str, Any]) -> dict[str, Any]:
    return _inspect("internet")


def inspect_airflow_postgres_gates(args: dict[str, Any]) -> dict[str, Any]:
    return _inspect("postgres")
