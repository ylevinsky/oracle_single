from __future__ import annotations

import os
import shutil
import subprocess
from typing import Any


def open_slack_cli_login_terminal(args: dict[str, Any]) -> dict[str, Any]:
    dry_run = bool(args.get("dry_run", False))
    confirm = bool(args.get("confirm", False))
    executable = shutil.which("slack")
    if not executable:
        return {"available": False, "opened": False, "reason": "Slack CLI executable was not found on PATH"}
    if os.name != "nt":
        return {"available": False, "opened": False,
                "reason": "Interactive terminal launch is supported on Windows only"}

    if dry_run:
        return {"available": True, "opened": False, "dry_run": True,
                "command": [executable, "auth", "login"]}
    if not confirm:
        return {"available": True, "opened": False, "dry_run": False,
                "confirmation_required": True,
                "message": "Set confirm=true to open an interactive Slack CLI login terminal"}
    try:
        process = subprocess.Popen(["cmd.exe", "/k", executable, "auth", "login"],
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL,
                                   creationflags=subprocess.CREATE_NEW_CONSOLE, close_fds=True)
    except OSError as exc:
        return {"available": False, "opened": False,
                "reason": f"Could not open Slack CLI terminal ({type(exc).__name__})"}
    return {"available": True, "opened": True, "pid": process.pid,
            "command": [executable, "auth", "login"]}
