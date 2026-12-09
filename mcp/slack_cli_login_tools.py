from __future__ import annotations

import os
import re
import shutil
import subprocess
from typing import Any


_TICKET = re.compile(r"^[A-Za-z0-9_-]{8,512}$")
_CHALLENGE = re.compile(r"^[A-Za-z0-9_-]{3,256}$")
_WORKSPACE = re.compile(r"^[A-Za-z0-9_. -]{1,128}$")


def slack_cli_login(args: dict[str, Any]) -> dict[str, Any]:
    action = str(args.get("action") or "auth_list").casefold()
    if action not in {"auth_list", "start_ticket", "complete", "private-choice-4"}:
        raise ValueError("unsupported Slack CLI login action")
    if action == "private-choice-4":
        return {"available": False, "action": action,
                "reason": "This catalog variant has no local implementation mapping"}
    executable = shutil.which("slack")
    if not executable:
        return {"available": False, "action": action,
                "reason": "Slack CLI executable was not found on PATH"}
    hint = args.get("workspace_hint")
    contains = args.get("workspace_name_contains")
    for label, value in (("workspace_hint", hint), ("workspace_name_contains", contains)):
        if value is not None and (not isinstance(value, str) or not _WORKSPACE.fullmatch(value)):
            raise ValueError(f"{label} must be a simple workspace name or identifier")
    if action == "auth_list":
        command = [executable, "auth", "list", "--skip-update"]
        try:
            result = subprocess.run(command, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    timeout=30, shell=False, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {"available": False, "action": action,
                    "reason": f"Slack auth listing failed ({type(exc).__name__})"}
        output = result.stdout.decode("utf-8", errors="replace")
        lines = [line[:500] for line in output.splitlines()
                 if (not hint or hint.casefold() in line.casefold()) and
                    (not contains or contains.casefold() in line.casefold())]
        return {"available": result.returncode == 0, "action": action,
                "exit_code": result.returncode, "workspaces": lines[:200],
                "truncated": len(lines) > 200}

    if not args.get("confirm", False):
        return {"available": True, "action": action, "started": False,
                "confirm_required": True,
                "message": "Set confirm=true to start or complete Slack CLI authentication."}
    if action == "start_ticket":
        if os.name != "nt":
            return {"available": False, "action": action, "started": False,
                    "reason": "The interactive Slack CLI login terminal is supported on Windows only"}
        command = [executable, "auth", "login", "--skip-update"]
        try:
            process = subprocess.Popen(["cmd.exe", "/k", *command],
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL,
                                       creationflags=subprocess.CREATE_NEW_CONSOLE,
                                       close_fds=True, shell=False)
        except OSError as exc:
            return {"available": False, "action": action, "started": False,
                    "reason": f"Could not open Slack login terminal ({type(exc).__name__})"}
        return {"available": True, "action": action, "started": True,
                "pid": process.pid,
                "message": "Complete the authorization prompts in the new terminal. Credential output is not returned here."}

    ticket = args.get("ticket")
    challenge = args.get("challenge")
    if not isinstance(ticket, str) or not _TICKET.fullmatch(ticket):
        raise ValueError("ticket must be a Slack CLI ticket string")
    if not isinstance(challenge, str) or not _CHALLENGE.fullmatch(challenge):
        raise ValueError("challenge must be a Slack challenge code")
    command = [executable, "auth", "login", "--no-prompt", "--skip-update",
               "--ticket", ticket, "--challenge", challenge]
    try:
        result = subprocess.run(command, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                timeout=90, shell=False, check=False)
    except subprocess.TimeoutExpired:
        return {"available": False, "action": action, "completed": False,
                "reason": "Slack CLI authentication timed out"}
    except OSError as exc:
        return {"available": False, "action": action, "completed": False,
                "reason": f"Slack CLI authentication could not start ({type(exc).__name__})"}
    return {"available": True, "action": action,
            "completed": result.returncode == 0, "exit_code": result.returncode,
            "workspace_hint": hint,
            "message": "Slack CLI credential output was suppressed."}
