from __future__ import annotations

import os
import plistlib
import re
import shutil
import subprocess
import sys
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


def restart_launchd_service(args: dict[str, Any]) -> dict[str, Any]:
    label = str(args.get("label") or "").strip()
    if not _SAFE_LABEL_RE.fullmatch(label):
        raise ValueError("label must be a registered LaunchAgent label")
    start_only = bool(args.get("start_only", False))
    stop = bool(args.get("stop", False))
    if start_only and stop:
        raise ValueError("start_only and stop cannot both be true")
    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    if sys.platform != "darwin":
        return {"available": False, "label": label,
                "reason": "LaunchAgent control is supported on macOS only"}
    launchctl = shutil.which("launchctl")
    if not launchctl:
        return {"available": False, "label": label, "reason": "launchctl was not found"}
    target = f"gui/{os.getuid()}/{label}"
    if stop:
        command = [launchctl, "kill", "SIGTERM", target]
        action = "stop"
    elif start_only:
        command = [launchctl, "kickstart", target]
        action = "start"
    else:
        command = [launchctl, "kickstart", "-k", target]
        action = "restart"
    if dry_run:
        return {"available": True, "label": label, "action": action, "target": target,
                "dry_run": True, "changed": False,
                "command": ["launchctl", *command[1:]]}
    if not confirm:
        return {"available": True, "label": label, "action": action, "target": target,
                "dry_run": False, "changed": False, "confirmation_required": True}
    try:
        result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, timeout=30, shell=False, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"available": False, "label": label, "action": action, "target": target,
                "changed": False, "reason": f"launchctl operation failed ({type(exc).__name__})"}
    return {"available": result.returncode == 0, "label": label, "action": action,
            "target": target, "dry_run": False, "changed": result.returncode == 0,
            "reason": None if result.returncode == 0 else "launchctl operation failed; output suppressed"}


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


def install_local_postgres_watchdog(args: dict[str, Any]) -> dict[str, Any]:
    """Install a user LaunchAgent that records bounded pg_isready status only."""
    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    if not hasattr(os, "uname") or os.uname().sysname != "Darwin":
        return {"available": False, "installed": False, "reason": "Local watchdog installation requires macOS launchd"}
    launchctl = shutil.which("launchctl")
    pg_isready = shutil.which("pg_isready")
    if not launchctl or not pg_isready:
        return {"available": False, "installed": False,
                "reason": "Both launchctl and pg_isready must be available"}
    home = Path.home()
    app_dir = home / "Library" / "Application Support" / "oracle-single"
    agents_dir = home / "Library" / "LaunchAgents"
    script_path = app_dir / "postgres-watchdog.py"
    plist_path = agents_dir / "com.oracle-single.postgres-watchdog.plist"
    plan = {"available": True, "installed": False, "dry_run": dry_run,
            "confirmation_required": True, "confirm": confirm,
            "interval_seconds": 60, "probe": Path(pg_isready).name,
            "script": "[USER_HOME]/Library/Application Support/oracle-single/postgres-watchdog.py",
            "launch_agent": "[USER_HOME]/Library/LaunchAgents/com.oracle-single.postgres-watchdog.plist"}
    if dry_run or not confirm:
        plan["reason"] = "Set dry_run=false and confirm=true to install the user LaunchAgent"
        return plan
    if script_path.exists() or plist_path.exists():
        plan["reason"] = "An installation file already exists; refusing to overwrite it"
        return plan
    uid = os.getuid()
    log_path = app_dir / "postgres-watchdog.log"
    monitor_source = (
        "from datetime import datetime, timezone\n"
        "from pathlib import Path\n"
        "import subprocess\n"
        f"probe = {pg_isready!r}\n"
        f"log_path = Path({str(log_path)!r})\n"
        "try:\n"
        "    result = subprocess.run([probe], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, "
        "stderr=subprocess.DEVNULL, timeout=15, shell=False, check=False)\n"
        "    state = 'ready' if result.returncode == 0 else f'not-ready ({result.returncode})'\n"
        "except Exception as exc:\n"
        "    state = f'probe-error ({type(exc).__name__})'\n"
        "with log_path.open('a', encoding='utf-8') as stream:\n"
        "    stream.write(f'{datetime.now(timezone.utc).isoformat()} {state}\\n')\n"
    )
    label = "com.oracle-single.postgres-watchdog"
    agent = {
        "Label": label,
        "ProgramArguments": [sys.executable, str(script_path)],
        "RunAtLoad": True,
        "StartInterval": 60,
        "StandardOutPath": str(app_dir / "launchd.out.log"),
        "StandardErrorPath": str(app_dir / "launchd.err.log"),
    }
    created: list[Path] = []
    try:
        app_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        agents_dir.mkdir(parents=True, exist_ok=True)
        script_path.write_text(monitor_source, encoding="utf-8")
        os.chmod(script_path, 0o600)
        created.append(script_path)
        with plist_path.open("wb") as stream:
            plistlib.dump(agent, stream, sort_keys=True)
        os.chmod(plist_path, 0o600)
        created.append(plist_path)
    except OSError as exc:
        for path in created:
            try:
                path.unlink()
            except OSError:
                pass
        plan["reason"] = f"Could not write watchdog files ({type(exc).__name__})"
        return plan
    try:
        result = subprocess.run([launchctl, "bootstrap", f"gui/{uid}", str(plist_path)],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, timeout=20, shell=False, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        plan.update(installed=True, files_written=True,
                    reason=f"Files were written, but launchd bootstrap was unavailable ({type(exc).__name__})")
        return plan
    plan.update(installed=result.returncode == 0, files_written=True,
                loaded=result.returncode == 0)
    if result.returncode != 0:
        plan["reason"] = "Files were written, but launchd did not accept the bootstrap request"
    return plan
