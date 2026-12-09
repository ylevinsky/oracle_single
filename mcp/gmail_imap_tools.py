from __future__ import annotations

import email
import imaplib
import json
import os
import re
from email import policy
from email.parser import BytesParser
from typing import Any


_ACCOUNT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._@+-]{0,127}\Z")


def _credentials(account: str) -> tuple[str, str] | None:
    raw = os.environ.get("GMAIL_IMAP_ACCOUNTS_JSON", "").strip()
    if raw:
        try:
            configured = json.loads(raw)
        except (TypeError, ValueError):
            raise ValueError("GMAIL_IMAP_ACCOUNTS_JSON must be a JSON object") from None
        if not isinstance(configured, dict):
            raise ValueError("GMAIL_IMAP_ACCOUNTS_JSON must be a JSON object")
        row = configured.get(account)
        if isinstance(row, dict):
            user = str(row.get("user") or row.get("email") or "").strip()
            password = str(row.get("app_password") or row.get("password") or "").strip()
            if user and password:
                return user, password
    suffix = re.sub(r"[^A-Za-z0-9]", "_", account).strip("_").upper()
    user = os.environ.get(f"GMAIL_IMAP_{suffix}_USER", "").strip() if suffix else ""
    password = os.environ.get(f"GMAIL_IMAP_{suffix}_APP_PASSWORD", "").strip() if suffix else ""
    if not user and account.casefold() in {"default", "primary"}:
        user = os.environ.get("GMAIL_IMAP_USER", "").strip()
        password = os.environ.get("GMAIL_IMAP_APP_PASSWORD", "").strip()
    return (user, password) if user and password else None


def gmail_imap_accounts(_: dict[str, Any]) -> dict[str, Any]:
    accounts: dict[str, str] = {}
    raw = os.environ.get("GMAIL_IMAP_ACCOUNTS_JSON", "").strip()
    if raw:
        try:
            configured = json.loads(raw)
        except (TypeError, ValueError):
            return {"available": False, "accounts": [],
                    "reason": "GMAIL_IMAP_ACCOUNTS_JSON is not valid JSON"}
        if not isinstance(configured, dict):
            return {"available": False, "accounts": [],
                    "reason": "GMAIL_IMAP_ACCOUNTS_JSON must be a JSON object"}
        for account, row in configured.items():
            if not isinstance(account, str) or not _ACCOUNT.fullmatch(account) or not isinstance(row, dict):
                continue
            email_address = str(row.get("user") or row.get("email") or "").strip()
            has_password = bool(str(row.get("app_password") or row.get("password") or "").strip())
            if email_address and has_password:
                accounts[account] = email_address[:254]
    for key, email_address in os.environ.items():
        match = re.fullmatch(r"GMAIL_IMAP_([A-Z0-9_]+)_USER", key)
        if not match:
            continue
        account = match.group(1).lower().replace("_", "-")
        suffix = match.group(1)
        password = os.environ.get(f"GMAIL_IMAP_{suffix}_APP_PASSWORD", "").strip()
        if _ACCOUNT.fullmatch(account) and email_address.strip() and password:
            accounts.setdefault(account, email_address.strip()[:254])
    default_user = os.environ.get("GMAIL_IMAP_USER", "").strip()
    if default_user and os.environ.get("GMAIL_IMAP_APP_PASSWORD", "").strip():
        accounts.setdefault("default", default_user[:254])
    rows = [{"account": key, "email": value} for key, value in sorted(accounts.items(), key=lambda item: item[0].casefold())]
    return {"available": True, "count": len(rows), "accounts": rows,
            "note": "Passwords and other credential values are never returned"}


def gmail_imap_search(args: dict[str, Any]) -> dict[str, Any]:
    account = str(args.get("account") or "default").strip()
    if not _ACCOUNT.fullmatch(account):
        raise ValueError("account contains unsupported characters")
    query = args.get("query")
    if not isinstance(query, str) or not query.strip() or len(query) > 2048 or any(
            ch in query for ch in ("\x00", "\r", "\n")):
        raise ValueError("query must contain 1 to 2048 characters and no control line breaks")
    mailbox = str(args.get("mailbox") or "INBOX").strip()
    if not mailbox or len(mailbox) > 256 or any(ch in mailbox for ch in ("\x00", "\r", "\n")):
        raise ValueError("mailbox must contain 1 to 256 characters and no control line breaks")
    limit = args.get("limit", 50)
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 200:
        raise ValueError("limit must be an integer from 1 to 200")
    credentials = _credentials(account)
    if credentials is None:
        return {"available": False, "account": account,
                "reason": "Configure this account with GMAIL_IMAP_ACCOUNTS_JSON or GMAIL_IMAP_USER and GMAIL_IMAP_APP_PASSWORD"}

    client: imaplib.IMAP4_SSL | None = None
    try:
        client = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=25)
        client.login(*credentials)
        status, _ = client.select(mailbox, readonly=True)
        if status != "OK":
            return {"available": False, "account": account,
                    "reason": "Gmail could not select the requested mailbox"}
        escaped = query.strip().replace("\\", "\\\\").replace('"', '\\"')
        status, data = client.uid("SEARCH", None, "X-GM-RAW", f'"{escaped}"')
        if status != "OK" or not data or not isinstance(data[0], bytes):
            return {"available": False, "account": account,
                    "reason": "Gmail IMAP search failed"}
        uids = data[0].split()
        selected = list(reversed(uids[-limit:]))
        messages: list[dict[str, Any]] = []
        for uid in selected:
            fetch_status, fetched = client.uid("FETCH", uid, "(RFC822.HEADER)")
            if fetch_status != "OK" or not fetched:
                continue
            raw_header = next((item[1] for item in fetched
                               if isinstance(item, tuple) and len(item) > 1 and isinstance(item[1], bytes)), b"")
            if not raw_header:
                continue
            try:
                message = BytesParser(policy=policy.default).parsebytes(raw_header, headersonly=True)
            except (ValueError, email.errors.MessageError):
                continue
            messages.append({"uid": uid.decode("ascii", errors="replace"),
                             "from": str(message.get("From") or "")[:1000],
                             "to": str(message.get("To") or "")[:1000],
                             "subject": str(message.get("Subject") or "")[:1000],
                             "date": str(message.get("Date") or "")[:256],
                             "message_id": str(message.get("Message-ID") or "")[:512]})
        return {"available": True, "account": account, "mailbox": mailbox,
                "query": query.strip(), "matched_count": len(uids), "returned_count": len(messages),
                "truncated": len(uids) > limit, "messages": messages}
    except imaplib.IMAP4.error:
        return {"available": False, "account": account,
                "reason": "Gmail IMAP authentication or request failed; response details suppressed"}
    except (OSError, TimeoutError, ValueError):
        return {"available": False, "account": account,
                "reason": "Gmail IMAP connection or response failed"}
    finally:
        if client is not None:
            try:
                client.logout()
            except (imaplib.IMAP4.error, OSError):
                pass
