from __future__ import annotations

import os
import re
import shutil
import subprocess
from typing import Any


_BUNDLE = re.compile(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+){1,15}\Z")
_PANES = {
    "accessibility": "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility",
    "app_data": "x-apple.systempreferences:com.apple.preference.general",
    "automation": "x-apple.systempreferences:com.apple.preference.security?Privacy_Automation",
    "files_and_folders": "x-apple.systempreferences:com.apple.preference.security?Privacy_FilesAndFolders",
    "full_disk_access": "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles",
    "privacy": "x-apple.systempreferences:com.apple.preference.security",
    "screen_recording": "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture",
}


def _run(command: list[str], label: str, timeout: int = 30) -> None:
    try:
        result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, timeout=timeout, shell=False, check=False)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"macOS {label} timed out") from None
    except OSError as exc:
        raise RuntimeError(f"macOS {label} could not be started ({type(exc).__name__})") from None
    if result.returncode != 0:
        raise RuntimeError(f"macOS {label} failed; command diagnostics were suppressed")


def _applescript_string(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"').replace("\r", " ").replace("\n", " ") + '"'


def open_macos_app(args: dict[str, Any]) -> dict[str, Any]:
    name = str(args.get("name") or "").strip()
    bundle = str(args.get("bundle") or "").strip()
    pane = str(args.get("settings_pane") or "").strip()
    if name and bundle:
        raise ValueError("provide name or bundle, not both")
    if pane and (name or bundle):
        raise ValueError("settings_pane cannot be combined with an app name or bundle")
    if pane and args.get("relaunch", False):
        raise ValueError("relaunch applies only to applications, not System Settings panes")
    if not pane and not name and not bundle:
        raise ValueError("provide name, bundle, or settings_pane")
    if bundle and not _BUNDLE.fullmatch(bundle):
        raise ValueError("bundle must be a reverse-DNS application identifier")
    if name and (len(name) > 200 or any(ord(ch) < 32 for ch in name)):
        raise ValueError("name is invalid or too long")
    if pane and pane not in _PANES:
        raise ValueError("settings_pane is not supported")
    target = _PANES[pane] if pane else (f"bundle:{bundle}" if bundle else f"name:{name}")
    relaunch = bool(args.get("relaunch", False))
    if args.get("dry_run", False):
        return {"available": True, "opened": False, "dry_run": True,
                "target": target, "relaunch": relaunch,
                "message": "Preview only; no application was opened."}
    if os.name != "posix" or not __import__("sys").platform == "darwin":
        return {"available": False, "opened": False, "dry_run": False,
                "target": target, "reason": "This tool is available only on macOS."}
    opener = shutil.which("open")
    if not opener:
        return {"available": False, "opened": False, "dry_run": False,
                "target": target, "reason": "macOS open command was not found."}
    if pane:
        command = [opener, _PANES[pane]]
    elif bundle:
        command = [opener, "-b", bundle]
    else:
        command = [opener, "-a", name]
    if relaunch and not pane:
        osascript = shutil.which("osascript")
        if not osascript:
            return {"available": False, "opened": False, "dry_run": False,
                    "target": target, "reason": "osascript was not found; relaunch requires a graceful app quit."}
        app_ref = f"application id {_applescript_string(bundle)}" if bundle else f"application {_applescript_string(name)}"
        _run([osascript, "-e", f"tell {app_ref} to quit"], "application quit", timeout=20)
    _run(command, "application launch")
    return {"available": True, "opened": True, "dry_run": False,
            "target": target, "relaunch": relaunch}
