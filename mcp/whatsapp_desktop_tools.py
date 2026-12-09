from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
from typing import Any


def whatsapp_desktop_post(args: dict[str, Any]) -> dict[str, Any]:
    text = args.get("text")
    chat = str(args.get("chat") or "").strip()
    if not isinstance(text, str) or not text.strip() or len(text) > 40000 or "\x00" in text:
        raise ValueError("text must contain 1 to 40000 characters and no NUL bytes")
    if not chat or len(chat) > 256 or any(ord(ch) < 32 for ch in chat):
        raise ValueError("chat must be a non-empty identifier of at most 256 characters")
    dry_run = bool(args.get("dry_run", False))
    payload = {"text": text, "chat": chat, "replace_draft": bool(args.get("replace_draft", False)),
               "dry_run": dry_run, "use_cloud_api": False}
    result = {"available": True, "sent": False, "dry_run": dry_run,
              "chat": chat, "text_length": len(text)}
    if dry_run:
        return {**result, "preview": text}
    variable = "POSTGRES_COMMON_WHATSAPP_DESKTOP_POST_COMMAND"
    configured = os.environ.get(variable, "").strip()
    if not configured:
        return {**result, "available": False,
                "reason": f"Set {variable} to the configured WhatsApp desktop bridge"}
    try:
        command = json.loads(configured)
    except json.JSONDecodeError:
        command = shlex.split(configured, posix=os.name != "nt")
    if not isinstance(command, list) or not command or any(not isinstance(part, str) or not part for part in command):
        raise ValueError(f"{variable} must be a command string or JSON string array")

    def invoke(action: str) -> tuple[dict[str, Any] | None, str | None]:
        request = {**payload, "action": action}
        try:
            completed = subprocess.run([*command, "--json-stdin"], input=json.dumps(request).encode("utf-8"),
                                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                       timeout=120, shell=False, check=False)
        except subprocess.TimeoutExpired:
            return None, "WhatsApp desktop bridge timed out"
        except OSError as exc:
            return None, f"WhatsApp desktop bridge could not start ({type(exc).__name__})"
        if completed.returncode != 0:
            return None, "WhatsApp desktop bridge failed; output was suppressed"
        if len(completed.stdout) > 256 * 1024:
            return None, "WhatsApp desktop bridge response exceeded the size limit"
        try:
            response = json.loads(completed.stdout.decode("utf-8"))
        except (UnicodeError, ValueError):
            return None, "WhatsApp desktop bridge returned invalid JSON"
        return (response, None) if isinstance(response, dict) else (None, "WhatsApp desktop bridge returned an unexpected response")

    session, error = invoke("inspect")
    if error:
        return {**result, "available": False, "reason": error, "output_suppressed": True}
    if session.get("logged_in") is not True:
        return {**result, "available": False, "reason": "WhatsApp desktop has no verified active user session",
                "output_suppressed": True}
    sent_response, error = invoke("send")
    if error:
        return {**result, "available": False, "reason": error, "output_suppressed": True}
    sent = sent_response.get("sent") is True
    return {**result, "available": bool(sent_response.get("available", True)),
            "sent": sent, "message_id": str(sent_response.get("message_id") or "")[:128] or None,
            "output_suppressed": True,
            "reason": None if sent else "WhatsApp desktop bridge did not confirm that the message was sent"}
