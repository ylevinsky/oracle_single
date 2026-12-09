from __future__ import annotations

import os
import re
import shutil
import subprocess
from typing import Any


_ACCOUNT = re.compile(r"[A-Za-z0-9._@+-]{1,128}\Z")


def open_gcloud_login_terminal(args: dict[str, Any]) -> dict[str, Any]:
    account = str(args.get("account") or "").strip()
    if account and not _ACCOUNT.fullmatch(account):
        raise ValueError("account contains unsupported characters")
    executable = shutil.which("gcloud")
    if not executable:
        return {"available": False, "opened": False, "reason": "Google Cloud CLI was not found on PATH"}
    command = [executable, "auth", "login", *([account] if account else [])]
    if bool(args.get("dry_run", False)):
        return {"available": True, "opened": False, "dry_run": True,
                "command": ["gcloud", *command[1:]]}
    if os.name != "nt":
        return {"available": False, "opened": False,
                "reason": "Interactive login terminal launch is supported on Windows only"}
    terminal_command = subprocess.list2cmdline(command)
    try:
        process = subprocess.Popen([os.environ.get("COMSPEC", "cmd.exe"), "/d", "/s", "/k",
                                    terminal_command], stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   creationflags=subprocess.CREATE_NEW_CONSOLE, close_fds=True)
    except OSError as exc:
        return {"available": False, "opened": False,
                "reason": f"Could not open Google Cloud login terminal ({type(exc).__name__})"}
    return {"available": True, "opened": True, "pid": process.pid,
            "account": account or None, "command": ["gcloud", *command[1:]],
            "message": "Terminal opened; authentication must be completed there"}
