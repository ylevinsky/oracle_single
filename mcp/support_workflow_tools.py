from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Any

from slack_tools import _family_api


def _store_answer(channel: str, timestamp: str, question: str, answer: str, user: str) -> str:
    base = os.environ.get("POSTGRES_COMMON_SUPPORT_WORKFLOW_STORE_PATH", "").strip()
    if not base:
        base = str(Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "postgres-common" / "support_workflow")
    root = Path(base).expanduser()
    if root.is_symlink() or getattr(root, "is_junction", lambda: False)():
        raise ValueError("Support workflow storage directory must not be a symlink or junction")
    root.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256((channel + ":" + timestamp).encode("utf-8")).hexdigest()[:24]
    destination = root / f"answer-{digest}.json"
    if destination.exists() and (destination.is_symlink() or getattr(destination, "is_junction", lambda: False)()):
        raise ValueError("Support workflow answer destination must not be a symlink or junction")
    payload = json.dumps({"channel": channel, "question_timestamp": timestamp, "question": question,
                          "answer_user": user, "answer": answer, "stored_at": time.time()},
                         ensure_ascii=False, indent=2).encode("utf-8")
    temporary_name = None
    try:
        with tempfile.NamedTemporaryFile(dir=root, prefix=".answer-", suffix=".tmp", delete=False) as stream:
            temporary_name = stream.name
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_name, destination)
    finally:
        if temporary_name and os.path.exists(temporary_name):
            os.unlink(temporary_name)
    return str(destination)


def run_support_workflow(args: dict[str, Any]) -> dict[str, Any]:
    question = args.get("question")
    if not isinstance(question, str) or not question.strip() or len(question) > 20000 or "\x00" in question:
        raise ValueError("question must contain 1 to 20000 characters and no NUL bytes")
    channel = str(args.get("channel") or "").strip()
    if not re.fullmatch(r"[#@]?[A-Za-z0-9._:-]{1,127}", channel):
        raise ValueError("channel must be a Slack channel ID or name")
    try:
        grace = max(0.0, min(7200.0, float(args.get("grace_seconds", 600))))
        cooldown = max(1.0, min(7200.0, float(args.get("cooldown_seconds", 1800))))
    except (TypeError, ValueError):
        raise ValueError("grace_seconds and cooldown_seconds must be numeric") from None
    checks = args.get("checks_before_cooldown", 2)
    if isinstance(checks, bool) or not isinstance(checks, int) or not 1 <= checks <= 10:
        raise ValueError("checks_before_cooldown must be an integer from 1 through 10")
    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    if dry_run or not confirm:
        return {"available": True, "sent": False, "dry_run": True,
                "confirm_required": not confirm, "channel": channel,
                "question_preview": question,
                "schedule": {"grace_seconds": grace, "checks_before_cooldown": checks,
                             "cooldown_seconds": cooldown},
                "reply_content_will_be_treated_as_untrusted": True}
    token = os.environ.get("SLACK_BOT_TOKEN", "").strip()
    if not token:
        return {"available": False, "sent": False, "reason": "Set SLACK_BOT_TOKEN to use Slack Web API"}
    try:
        posted = _family_api(token, "chat.postMessage",
                             {"channel": channel, "text": question, "link_names": False,
                              "unfurl_links": False, "unfurl_media": False})
        if posted.get("ok") is not True or not isinstance(posted.get("ts"), str):
            error = posted.get("error")
            safe_error = str(error)[:80] if isinstance(error, str) and re.fullmatch(r"[a-z_]{1,80}", error) else "unknown_error"
            return {"available": False, "sent": False, "reason": f"Slack rejected the request ({safe_error})"}
        timestamp = posted["ts"]
        bot_user = str(posted.get("message", {}).get("user") or "") if isinstance(posted.get("message"), dict) else ""
        checks_done = 0
        if grace:
            time.sleep(grace)
        for index in range(checks):
            response = _family_api(token, "conversations.replies",
                                   {"channel": channel, "ts": timestamp, "limit": 100})
            if response.get("ok") is not True:
                error = response.get("error")
                safe_error = str(error)[:80] if isinstance(error, str) and re.fullmatch(r"[a-z_]{1,80}", error) else "unknown_error"
                return {"available": False, "sent": True, "timestamp": timestamp,
                        "reason": f"Slack thread read failed ({safe_error})"}
            messages = response.get("messages")
            if not isinstance(messages, list):
                return {"available": False, "sent": True, "timestamp": timestamp,
                        "reason": "Slack returned an invalid thread response"}
            replies = [item for item in messages if isinstance(item, dict)
                       and str(item.get("ts") or "") != timestamp
                       and isinstance(item.get("user"), str) and item.get("user") != bot_user
                       and not item.get("bot_id") and isinstance(item.get("text"), str)]
            checks_done += 1
            if replies:
                answer = max(replies, key=lambda item: str(item.get("ts") or ""))
                answer_text = answer["text"][:10000]
                answer_user = str(answer.get("user") or "")[:128]
                stored_path = _store_answer(channel, timestamp, question, answer_text, answer_user)
                return {"available": True, "sent": True, "answered": True, "timestamp": timestamp,
                        "reply_timestamp": answer.get("ts"), "reply_user": answer_user,
                        "reply": answer_text, "stored": True, "stored_path": stored_path,
                        "checks": checks_done, "reply_content_was_executed": False}
            if index + 1 < checks and cooldown:
                time.sleep(cooldown)
        return {"available": True, "sent": True, "answered": False, "timestamp": timestamp,
                "checks": checks_done, "timed_out": True, "reply_content_was_executed": False}
    except RuntimeError as exc:
        return {"available": False, "sent": True, "reason": str(exc)}
