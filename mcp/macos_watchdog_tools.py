from __future__ import annotations

import os
import plistlib
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any


_HOME = str(Path.home())
_SECRET_RE = re.compile(r"(?i)(password|token|secret|api[_-]?key)(\s*[:=]\s*)\S+")
_SAFE_LABEL_RE = re.compile(r"[A-Za-z0-9._-]{1,160}\Z")


def _scrub(value: Any) -> Any:
    if isinstance(value, str):
        text = value.replace(_HOME, "[USER_HOME]")
        return _SECRET_RE.sub(r"\1\2[REDACTED]", text)[:1200]
    if isinstance(value, list):
        return [_scrub(item) for item in value[:80]]
    if isinstance(value, dict):
        return {str(key)[:100]: _scrub(item) for key, item in list(value.items())[:80]}
    return value


def _launchctl_state(launchctl: str, uid: int, label: str) -> dict[str, Any]:
    if not _SAFE_LABEL_RE.fullmatch(label):
        return {"loaded": False, "reason": "LaunchAgent label contains unsupported characters"}
    try:
        result = subprocess.run(
            [launchctl, "print", f"gui/{uid}/{label}"], stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10,
            shell=False, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"loaded": False, "reason": f"launchctl query unavailable ({type(exc).__name__})"}
    if result.returncode != 0:
        return {"loaded": False, "reason": "LaunchAgent is not loaded or launchctl denied the query"}
    raw = result.stdout.decode("utf-8", errors="replace")[:100_000]
    fields: dict[str, Any] = {"loaded": True}
    patterns = {
        "state": r"(?m)^\s*state\s*=\s*(.+?)\s*$",
        "runs": r"(?m)^\s*runs\s*=\s*(\d+)\s*$",
        "last_exit_code": r"(?m)^\s*last exit code\s*=\s*(-?\d+)\s*$",
        "pid": r"(?m)^\s*pid\s*=\s*(\d+)\s*$",
    }
    for name, pattern in patterns.items():
        match = re.search(pattern, raw)
        if match:
            fields[name] = int(match.group(1)) if name in {"runs", "last_exit_code", "pid"} else match.group(1)[:100]
    return fields


def inspect_local_postgres_watchdog(args: dict[str, Any]) -> dict[str, Any]:
    """Read PostgreSQL watchdog LaunchAgents and their launchd state on macOS."""
    if not hasattr(os, "uname") or os.uname().sysname != "Darwin":
        return {"available": False, "watchdogs": [], "reason": "Local watchdog inspection requires macOS launchd"}
    launchctl = shutil.which("launchctl")
    if not launchctl:
        return {"available": False, "watchdogs": [], "reason": "launchctl was not found"}
    home = Path.home()
    directories = (home / "Library" / "LaunchAgents", Path("/Library/LaunchAgents"))
    candidates: list[tuple[Path, dict[str, Any]]] = []
    for directory in directories:
        try:
            entries = list(directory.glob("*.plist"))[:1000]
        except OSError:
            continue
        for path in entries:
            try:
                if path.stat().st_size > 1_000_000:
                    continue
                with path.open("rb") as stream:
                    value = plistlib.load(stream)
            except (OSError, plistlib.InvalidFileException, ValueError):
                continue
            if not isinstance(value, dict):
                continue
            program = " ".join(str(item) for item in value.get("ProgramArguments", [])[:30])
            program += " " + str(value.get("Program", ""))
            label = str(value.get("Label") or path.stem)
            searchable = f"{path.name} {label} {program}".casefold()
            if "postgres" not in searchable or "watchdog" not in searchable:
                continue
            candidates.append((path, value))
    uid = os.getuid()
    watchdogs = []
    for path, value in candidates[:50]:
        label = str(value.get("Label") or path.stem)
        interval = value.get("StartInterval")
        args_list = value.get("ProgramArguments", [])
        row = {
            "label": label[:160],
            "plist": "[USER_HOME]/Library/LaunchAgents/" + path.name if str(path).startswith(_HOME) else "/Library/LaunchAgents/" + path.name,
            "loaded": _launchctl_state(launchctl, uid, label),
            "start_interval_seconds": interval if isinstance(interval, int) and 0 <= interval <= 31_536_000 else None,
            "run_at_load": bool(value.get("RunAtLoad", False)),
            "program": Path(str(value.get("Program") or (args_list[0] if args_list else ""))).name or None,
            "arguments": _scrub([str(item) for item in args_list[:30]]) if isinstance(args_list, list) else [],
            "working_directory": _scrub(str(value.get("WorkingDirectory"))) if value.get("WorkingDirectory") else None,
            "standard_out_path": Path(str(value.get("StandardOutPath"))).name if value.get("StandardOutPath") else None,
            "standard_error_path": Path(str(value.get("StandardErrorPath"))).name if value.get("StandardErrorPath") else None,
        }
        watchdogs.append(row)
    return {"available": True, "watchdog_count": len(watchdogs), "watchdogs": watchdogs,
            "truncated": len(candidates) > 50}
