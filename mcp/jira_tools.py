from __future__ import annotations

import base64
import json
import os
import re
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen
from typing import Any


_ISSUE_KEY = re.compile(r"[A-Za-z][A-Za-z0-9_]*-[0-9]+\Z")


def comment_jira_issue(args: dict[str, Any]) -> dict[str, Any]:
    issue_key = str(args.get("issue_key", "")).strip()
    body = str(args.get("body", ""))
    if not _ISSUE_KEY.fullmatch(issue_key):
        return {"error": "issue_key must be a Jira project key followed by a number"}
    if not body.strip() or len(body) > 32000:
        return {"error": "body must contain 1 to 32000 characters"}

    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    if dry_run or not confirm:
        return {
            "issue_key": issue_key,
            "dry_run": True,
            "would_add_comment": True,
            "body_length": len(body),
            "confirmation_required": "Set dry_run=false and confirm=true to add the comment.",
        }

    base_url = os.environ.get("JIRA_BASE_URL", "").strip().rstrip("/")
    email = str(args.get("jira_email") or os.environ.get("JIRA_EMAIL", "")).strip()
    token = os.environ.get("JIRA_API_TOKEN", "")
    parsed = urlsplit(base_url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        return {"error": "JIRA_BASE_URL must be an HTTPS Jira base URL without credentials, query, or fragment"}
    if not email or not token:
        return {"error": "JIRA_EMAIL (or jira_email) and JIRA_API_TOKEN must be configured"}

    url = f"{base_url}/rest/api/3/issue/{quote(issue_key, safe='')}/comment"
    payload = {
        "body": {
            "type": "doc",
            "version": 1,
            "content": [{"type": "paragraph", "content": [{"type": "text", "text": body}]}],
        }
    }
    authorization = base64.b64encode(f"{email}:{token}".encode("utf-8")).decode("ascii")
    request = Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Basic {authorization}", "Accept": "application/json", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=20) as response:
            result = json.loads(response.read(128 * 1024).decode("utf-8"))
    except HTTPError as exc:
        return {"error": f"Jira rejected the comment request (HTTP {exc.code})", "issue_key": issue_key}
    except (URLError, TimeoutError, OSError):
        return {"error": "Could not reach Jira or the request timed out", "issue_key": issue_key}
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {"error": "Jira returned an unreadable response", "issue_key": issue_key}

    comment_id = result.get("id") if isinstance(result, dict) else None
    return {"issue_key": issue_key, "comment_added": True, "comment_id": str(comment_id) if comment_id is not None else None}


def link_azure_support_case_to_jira(args: dict[str, Any]) -> dict[str, Any]:
    issue_key = str(args.get("jira_issue_key") or "").strip()
    ticket_id = str(args.get("support_ticket_id") or "").strip()
    if not _ISSUE_KEY.fullmatch(issue_key):
        raise ValueError("jira_issue_key must be a Jira project key followed by a number")
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", ticket_id):
        raise ValueError("support_ticket_id contains unsupported characters")
    fields = (("Title", "title"), ("Subscription", "subscription"),
              ("Ticket", "ticket_name"), ("Resource", "resource"))
    lines = [f"Azure Support ticket: {ticket_id}"]
    for label, key in fields:
        value = str(args.get(key) or "").strip()
        if len(value) > 512 or any(ord(char) < 32 and char not in "\t" for char in value):
            raise ValueError(f"{key} must be at most 512 printable characters")
        if value:
            lines.append(f"{label}: {value}")
    body = "\n".join(lines)
    dry_run = bool(args.get("dry_run", True))
    if dry_run:
        return {"issue_key": issue_key, "support_ticket_id": ticket_id,
                "dry_run": True, "comment_added": False, "preview": body,
                "message": "Preview only; pass dry_run=false and confirm=true to add this Jira comment."}
    if not args.get("confirm", False):
        raise ValueError("confirm=true is required when dry_run=false")
    result = comment_jira_issue({"issue_key": issue_key, "body": body,
                                 "jira_email": args.get("jira_email"),
                                 "dry_run": False, "confirm": True})
    return {"support_ticket_id": ticket_id, **result}
