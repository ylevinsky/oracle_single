from __future__ import annotations

import email
import http.client
import ipaddress
import imaplib
import json
import os
import re
import socket
import ssl
import smtplib
import subprocess
import webbrowser
from html.parser import HTMLParser
from datetime import date, timedelta
from email import policy
from email.errors import MessageError
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import getaddresses
from typing import Any
from urllib.parse import unquote, urlsplit


_ACCOUNT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._@+-]{0,127}\Z")


def _perform_unsubscribe(target: str, one_click: bool, credentials: tuple[str, str]) -> dict[str, Any]:
    if target.casefold().startswith("mailto:"):
        address = unquote(target[7:].split("?", 1)[0]).strip()
        if not re.fullmatch(r"[^\s<>@]+@[^\s<>@]+", address):
            return {"success": False, "reason": "The unsubscribe mailto address is invalid"}
        message = EmailMessage()
        message["From"] = credentials[0]
        message["To"] = address
        message["Subject"] = "Unsubscribe"
        message.set_content("Please unsubscribe this address from this mailing list.")
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=20) as smtp:
            smtp.ehlo()
            smtp.starttls(context=ssl.create_default_context())
            smtp.ehlo()
            smtp.login(*credentials)
            smtp.send_message(message)
        return {"success": True, "method": "mailto"}
    parsed = urlsplit(target)
    if parsed.scheme.casefold() != "https" or not parsed.hostname or parsed.port not in (None, 443) or parsed.username or parsed.password:
        return {"success": False, "reason": "Only public HTTPS unsubscribe URLs on port 443 are supported"}
    host = parsed.hostname.encode("idna").decode("ascii")
    connection = http.client.HTTPSConnection(host, 443, timeout=20, context=ssl.create_default_context())
    try:
        connection.connect()
        peer = connection.sock.getpeername()[0] if connection.sock else ""
        address = ipaddress.ip_address(peer)
        if not address.is_global:
            return {"success": False, "reason": "The unsubscribe host resolved to a non-public address"}
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query
        if one_click:
            connection.request("POST", path, body="List-Unsubscribe=One-Click",
                               headers={"Content-Type": "application/x-www-form-urlencoded",
                                        "User-Agent": "oracle-single-gmail-unsubscribe/1.0"})
        else:
            connection.request("GET", path,
                               headers={"User-Agent": "oracle-single-gmail-unsubscribe/1.0"})
        response = connection.getresponse()
        response.read(4096)
        return {"success": 200 <= response.status < 400,
                "method": "https_post" if one_click else "https_get",
                "status": response.status, "host": host}
    finally:
        connection.close()


class _PlainText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.casefold() in {"script", "style", "head"}:
            self.hidden += 1
        elif not self.hidden and tag.casefold() in {"br", "p", "div", "li", "tr"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag.casefold() in {"script", "style", "head"} and self.hidden:
            self.hidden -= 1
        elif not self.hidden and tag.casefold() in {"p", "div", "li", "tr"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.parts.append(data)


def _message_body(message: email.message.EmailMessage) -> tuple[str, str | None]:
    plain_parts: list[str] = []
    html_parts: list[str] = []
    parts = message.walk() if message.is_multipart() else [message]
    for part in parts:
        if part.is_multipart() or part.get_content_disposition() == "attachment":
            continue
        content_type = part.get_content_type().casefold()
        if content_type not in {"text/plain", "text/html"}:
            continue
        try:
            content = part.get_content()
        except (LookupError, UnicodeError, MessageError):
            payload = part.get_payload(decode=True) or b""
            charset = part.get_content_charset() or "utf-8"
            try:
                content = payload.decode(charset, errors="replace")
            except LookupError:
                content = payload.decode("utf-8", errors="replace")
        if not isinstance(content, str):
            continue
        if content_type == "text/plain":
            plain_parts.append(content)
        else:
            html_parts.append(content)
    if plain_parts:
        return "\n\n".join(plain_parts), None
    if html_parts:
        parser = _PlainText()
        parser.feed("\n".join(html_parts))
        return "".join(parser.parts), "html_converted"
    return "", None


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


def gmail_imap_read(args: dict[str, Any]) -> dict[str, Any]:
    account = str(args.get("account") or "default").strip()
    uid = str(args.get("uid") or "").strip()
    mailbox = str(args.get("mailbox") or "INBOX").strip()
    if not _ACCOUNT.fullmatch(account):
        raise ValueError("account contains unsupported characters")
    if not re.fullmatch(r"[0-9]{1,20}", uid):
        raise ValueError("uid must contain 1 to 20 decimal digits")
    if not mailbox or len(mailbox) > 256 or any(ch in mailbox for ch in ("\x00", "\r", "\n")):
        raise ValueError("mailbox must contain 1 to 256 characters and no control line breaks")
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
            return {"available": False, "account": account, "uid": uid,
                    "reason": "Gmail could not select the requested mailbox"}
        status, fetched = client.uid("FETCH", uid, "(BODY.PEEK[]<0.262144>)")
        if status != "OK" or not fetched:
            return {"available": False, "account": account, "uid": uid,
                    "reason": "Gmail could not read the requested message"}
        raw = next((item[1] for item in fetched
                    if isinstance(item, tuple) and len(item) > 1 and isinstance(item[1], bytes)), b"")
        if not raw:
            return {"available": False, "account": account, "uid": uid,
                    "reason": "Gmail returned no message content"}
        truncated = len(raw) >= 262144
        try:
            message = BytesParser(policy=policy.default).parsebytes(raw, headersonly=False)
        except (ValueError, MessageError):
            return {"available": False, "account": account, "uid": uid,
                    "reason": "Gmail returned invalid message content"}
        body, conversion = _message_body(message)
        body = re.sub(r"\r\n?", "\n", body)
        body_truncated = len(body) > 20000
        result = {"available": True, "account": account, "mailbox": mailbox, "uid": uid,
                  "from": str(message.get("From") or "")[:1000],
                  "to": str(message.get("To") or "")[:1000],
                  "cc": str(message.get("Cc") or "")[:1000],
                  "subject": str(message.get("Subject") or "")[:1000],
                  "date": str(message.get("Date") or "")[:256],
                  "message_id": str(message.get("Message-ID") or "")[:512],
                  "body": body[:20000], "truncated": truncated or body_truncated}
        if conversion:
            result["body_conversion"] = conversion
        return result
    except imaplib.IMAP4.error:
        return {"available": False, "account": account, "uid": uid,
                "reason": "Gmail IMAP authentication or request failed; response details suppressed"}
    except (OSError, TimeoutError, ValueError):
        return {"available": False, "account": account, "uid": uid,
                "reason": "Gmail IMAP connection or response failed"}
    finally:
        if client is not None:
            try:
                client.logout()
            except (imaplib.IMAP4.error, OSError):
                pass


def gmail_imap_delete_marketing(args: dict[str, Any]) -> dict[str, Any]:
    account = str(args.get("account") or "default").strip()
    if not _ACCOUNT.fullmatch(account):
        raise ValueError("account contains unsupported characters")
    query = str(args.get("query") or "category:promotions").strip()
    if not query or len(query) > 2048 or any(ch in query for ch in ("\x00", "\r", "\n")):
        raise ValueError("query must contain 1 to 2048 characters and no control line breaks")
    confirm = bool(args.get("confirm", False))
    permanent = bool(args.get("permanent", False))
    credentials = _credentials(account)
    if credentials is None:
        return {"available": False, "account": account,
                "reason": "Configure this account with GMAIL_IMAP_ACCOUNTS_JSON or GMAIL_IMAP_USER and GMAIL_IMAP_APP_PASSWORD"}
    client: imaplib.IMAP4_SSL | None = None
    try:
        client = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=25)
        client.login(*credentials)
        status, _ = client.select("INBOX", readonly=not confirm)
        if status != "OK":
            return {"available": False, "account": account, "reason": "Gmail could not select INBOX"}
        escaped = query.replace("\\", "\\\\").replace('"', '\\"')
        status, data = client.uid("SEARCH", None, "X-GM-RAW", f'"{escaped}"')
        if status != "OK" or not data or not isinstance(data[0], bytes):
            return {"available": False, "account": account, "reason": "Gmail IMAP search failed"}
        uids = data[0].split()
        if not confirm:
            return {"available": True, "account": account, "mailbox": "INBOX", "query": query,
                    "matched_count": len(uids), "preview_uids": [value.decode("ascii", errors="replace") for value in uids[:100]],
                    "truncated": len(uids) > 100, "changed": False,
                    "permanent": permanent,
                    "message": "Preview only; set confirm=true to permanently delete matches" if permanent
                    else "Preview only; set confirm=true to move matching messages to Trash"}
        if len(uids) > 500:
            return {"available": False, "account": account, "mailbox": "INBOX", "query": query,
                    "matched_count": len(uids), "changed": False,
                    "reason": "More than 500 messages matched; narrow the query before deleting"}
        if not uids:
            return {"available": True, "account": account, "mailbox": "INBOX", "query": query,
                    "matched_count": 0, "changed": False}
        uid_set = b",".join(uids).decode("ascii")
        if permanent:
            status, _ = client.uid("STORE", uid_set, "+FLAGS.SILENT", "(\\Deleted)")
            if status != "OK":
                return {"available": False, "account": account, "matched_count": len(uids),
                        "changed": False, "reason": "Gmail could not mark messages for deletion"}
            status, _ = client.expunge()
            if status != "OK":
                return {"available": False, "account": account, "matched_count": len(uids),
                        "changed": False, "reason": "Gmail could not expunge permanently deleted messages"}
            action = "permanently_deleted"
        else:
            status, _ = client.uid("STORE", uid_set, "+X-GM-LABELS.SILENT", "(\\Trash)")
            if status != "OK":
                return {"available": False, "account": account, "matched_count": len(uids),
                        "changed": False, "reason": "Gmail could not move messages to Trash"}
            action = "moved_to_trash"
        return {"available": True, "account": account, "mailbox": "INBOX", "query": query,
                "matched_count": len(uids), "changed_count": len(uids), "changed": True,
                "action": action, "permanent": permanent}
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


def gmail_imap_delete_old_mail(args: dict[str, Any]) -> dict[str, Any]:
    account = str(args.get("account") or "default").strip()
    if not _ACCOUNT.fullmatch(account):
        raise ValueError("account contains unsupported characters")
    senders = args.get("senders")
    if not isinstance(senders, list) or not 1 <= len(senders) <= 50:
        raise ValueError("senders must contain 1 to 50 email addresses or domains")
    selected_senders: list[str] = []
    for raw in senders:
        if not isinstance(raw, str) or not raw.strip() or len(raw) > 254:
            raise ValueError("senders must contain non-empty email addresses or domains")
        sender = raw.strip().casefold()
        if not re.fullmatch(r"(?:[a-z0-9][a-z0-9._%+-]{0,63}@)?[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?", sender):
            raise ValueError("senders may contain only email addresses or domain names")
        if sender not in selected_senders:
            selected_senders.append(sender)
    age = str(args.get("older_than") or "").strip().casefold()
    cutoff: date | None = None
    duration = re.fullmatch(r"([1-9][0-9]{0,3})([dwmy])", age)
    absolute = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", age)
    if duration:
        amount = int(duration.group(1))
        unit = duration.group(2)
        days = amount * {"d": 1, "w": 7, "m": 30, "y": 365}[unit]
        if days > 36500:
            raise ValueError("older_than may not exceed 100 years")
        cutoff = date.today() - timedelta(days=days)
    elif absolute:
        try:
            cutoff = date(int(absolute.group(1)), int(absolute.group(2)), int(absolute.group(3)))
        except ValueError:
            raise ValueError("older_than must be a valid date or age such as 30d, 12w, 6m, or 2y") from None
        if cutoff >= date.today():
            raise ValueError("older_than date must be in the past")
    else:
        raise ValueError("older_than must be a date (YYYY-MM-DD) or age such as 30d, 12w, 6m, or 2y")
    query = f"from:{{{' '.join(selected_senders)}}} before:{cutoff:%Y/%m/%d}"
    confirm = bool(args.get("confirm", False))
    permanent = bool(args.get("permanent", False))
    credentials = _credentials(account)
    if credentials is None:
        return {"available": False, "account": account,
                "reason": "Configure this account with GMAIL_IMAP_ACCOUNTS_JSON or GMAIL_IMAP_USER and GMAIL_IMAP_APP_PASSWORD"}
    client: imaplib.IMAP4_SSL | None = None
    try:
        client = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=25)
        client.login(*credentials)
        status, _ = client.select("INBOX", readonly=not confirm)
        if status != "OK":
            return {"available": False, "account": account, "reason": "Gmail could not select INBOX"}
        escaped = query.replace("\\", "\\\\").replace('"', '\\"')
        status, data = client.uid("SEARCH", None, "X-GM-RAW", f'"{escaped}"')
        if status != "OK" or not data or not isinstance(data[0], bytes):
            return {"available": False, "account": account, "reason": "Gmail IMAP search failed"}
        uids = data[0].split()
        if not confirm:
            return {"available": True, "account": account, "mailbox": "INBOX", "query": query,
                    "matched_count": len(uids), "preview_uids": [value.decode("ascii", errors="replace") for value in uids[:100]],
                    "truncated": len(uids) > 100, "changed": False,
                    "permanent": permanent,
                    "message": "Preview only; set confirm=true to permanently delete matches" if permanent
                    else "Preview only; set confirm=true to move matching messages to Trash"}
        if len(uids) > 500:
            return {"available": False, "account": account, "mailbox": "INBOX", "query": query,
                    "matched_count": len(uids), "changed": False,
                    "reason": "More than 500 messages matched; narrow the sender list or age"}
        if not uids:
            return {"available": True, "account": account, "mailbox": "INBOX", "query": query,
                    "matched_count": 0, "changed": False}
        uid_set = b",".join(uids).decode("ascii")
        if permanent:
            status, _ = client.uid("STORE", uid_set, "+FLAGS.SILENT", "(\\Deleted)")
            if status != "OK":
                return {"available": False, "account": account, "matched_count": len(uids),
                        "changed": False, "reason": "Gmail could not mark messages for deletion"}
            status, _ = client.expunge()
            if status != "OK":
                return {"available": False, "account": account, "matched_count": len(uids),
                        "changed": False, "reason": "Gmail could not expunge permanently deleted messages"}
            action = "permanently_deleted"
        else:
            status, _ = client.uid("STORE", uid_set, "+X-GM-LABELS.SILENT", "(\\Trash)")
            if status != "OK":
                return {"available": False, "account": account, "matched_count": len(uids),
                        "changed": False, "reason": "Gmail could not move messages to Trash"}
            action = "moved_to_trash"
        return {"available": True, "account": account, "mailbox": "INBOX", "query": query,
                "matched_count": len(uids), "changed_count": len(uids), "changed": True,
                "action": action, "permanent": permanent}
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


def gmail_imap_empty_spam(args: dict[str, Any]) -> dict[str, Any]:
    account = str(args.get("account") or "default").strip()
    if not _ACCOUNT.fullmatch(account):
        raise ValueError("account contains unsupported characters")
    confirm = bool(args.get("confirm", False))
    credentials = _credentials(account)
    if credentials is None:
        return {"available": False, "account": account,
                "reason": "Configure this account with GMAIL_IMAP_ACCOUNTS_JSON or GMAIL_IMAP_USER and GMAIL_IMAP_APP_PASSWORD"}
    mailbox = "[Gmail]/Spam"
    client: imaplib.IMAP4_SSL | None = None
    try:
        client = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=25)
        client.login(*credentials)
        status, _ = client.select(mailbox, readonly=not confirm)
        if status != "OK":
            return {"available": False, "account": account,
                    "reason": "Gmail could not select the Spam mailbox"}
        status, data = client.uid("SEARCH", None, "ALL")
        if status != "OK" or not data or not isinstance(data[0], bytes):
            return {"available": False, "account": account,
                    "reason": "Gmail Spam mailbox search failed"}
        uids = data[0].split()
        if not confirm:
            return {"available": True, "account": account, "mailbox": mailbox,
                    "matched_count": len(uids),
                    "preview_uids": [value.decode("ascii", errors="replace") for value in uids[:100]],
                    "truncated": len(uids) > 100, "changed": False,
                    "message": "Preview only; set confirm=true to permanently delete Spam messages"}
        if len(uids) > 500:
            return {"available": False, "account": account, "mailbox": mailbox,
                    "matched_count": len(uids), "changed": False,
                    "reason": "More than 500 messages matched; use Gmail to review and empty Spam in smaller batches"}
        if not uids:
            return {"available": True, "account": account, "mailbox": mailbox,
                    "matched_count": 0, "changed": False}
        uid_set = b",".join(uids).decode("ascii")
        status, _ = client.uid("STORE", uid_set, "+FLAGS.SILENT", "(\\Deleted)")
        if status != "OK":
            return {"available": False, "account": account, "mailbox": mailbox,
                    "matched_count": len(uids), "changed": False,
                    "reason": "Gmail could not mark Spam messages for deletion"}
        status, _ = client.expunge()
        if status != "OK":
            return {"available": False, "account": account, "mailbox": mailbox,
                    "matched_count": len(uids), "changed": False,
                    "reason": "Gmail could not expunge Spam messages"}
        return {"available": True, "account": account, "mailbox": mailbox,
                "matched_count": len(uids), "changed_count": len(uids),
                "changed": True, "action": "permanently_deleted"}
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


def gmail_imap_prune_sender(args: dict[str, Any]) -> dict[str, Any]:
    account = str(args.get("account") or "default").strip()
    if not _ACCOUNT.fullmatch(account):
        raise ValueError("account contains unsupported characters")
    raw_senders = args.get("senders")
    if not isinstance(raw_senders, list) or not 1 <= len(raw_senders) <= 20:
        raise ValueError("senders must contain 1 to 20 email addresses or domains")
    senders: list[str] = []
    for raw in raw_senders:
        if not isinstance(raw, str) or not raw.strip() or len(raw) > 254:
            raise ValueError("senders must contain non-empty email addresses or domains")
        sender = raw.strip().casefold()
        if not re.fullmatch(r"(?:[a-z0-9][a-z0-9._%+-]{0,63}@)?[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?", sender):
            raise ValueError("senders may contain only email addresses or domain names")
        if sender not in senders:
            senders.append(sender)
    keep = args.get("keep", 0)
    if isinstance(keep, bool) or not isinstance(keep, int) or not 0 <= keep <= 10000:
        raise ValueError("keep must be an integer from 0 to 10000")
    confirm = bool(args.get("confirm", False))
    credentials = _credentials(account)
    if credentials is None:
        return {"available": False, "account": account,
                "reason": "Configure this account with GMAIL_IMAP_ACCOUNTS_JSON or GMAIL_IMAP_USER and GMAIL_IMAP_APP_PASSWORD"}
    client: imaplib.IMAP4_SSL | None = None
    try:
        client = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=25)
        client.login(*credentials)
        status, _ = client.select("INBOX", readonly=not confirm)
        if status != "OK":
            return {"available": False, "account": account, "reason": "Gmail could not select INBOX"}
        candidates: set[bytes] = set()
        counts: dict[str, int] = {}
        for sender in senders:
            query = f"from:{sender}"
            escaped = query.replace("\\", "\\\\").replace('"', '\\"')
            status, data = client.uid("SEARCH", None, "X-GM-RAW", f'"{escaped}"')
            if status != "OK" or not data or not isinstance(data[0], bytes):
                return {"available": False, "account": account,
                        "reason": "Gmail IMAP sender search failed"}
            uids = sorted(set(data[0].split()), key=lambda value: int(value), reverse=True)
            counts[sender] = len(uids)
            candidates.update(uids[keep:])
        uids = sorted(candidates, key=lambda value: int(value))
        if not confirm:
            return {"available": True, "account": account, "mailbox": "INBOX",
                    "senders": counts, "keep_per_sender": keep,
                    "matched_count": len(uids),
                    "preview_uids": [value.decode("ascii", errors="replace") for value in uids[:100]],
                    "truncated": len(uids) > 100, "changed": False,
                    "message": "Preview only; set confirm=true to move matches to Trash"}
        if len(uids) > 500:
            return {"available": False, "account": account, "mailbox": "INBOX",
                    "senders": counts, "keep_per_sender": keep,
                    "matched_count": len(uids), "changed": False,
                    "reason": "More than 500 messages matched; narrow the sender list or increase keep"}
        if not uids:
            return {"available": True, "account": account, "mailbox": "INBOX",
                    "senders": counts, "keep_per_sender": keep,
                    "matched_count": 0, "changed": False}
        uid_set = b",".join(uids).decode("ascii")
        status, _ = client.uid("STORE", uid_set, "+X-GM-LABELS.SILENT", "(\\Trash)")
        if status != "OK":
            return {"available": False, "account": account, "matched_count": len(uids),
                    "changed": False, "reason": "Gmail could not move messages to Trash"}
        return {"available": True, "account": account, "mailbox": "INBOX",
                "senders": counts, "keep_per_sender": keep,
                "matched_count": len(uids), "changed_count": len(uids),
                "changed": True, "action": "moved_to_trash"}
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


def gmail_imap_restore_to_label(args: dict[str, Any]) -> dict[str, Any]:
    account = str(args.get("account") or "default").strip()
    if not _ACCOUNT.fullmatch(account):
        raise ValueError("account contains unsupported characters")
    sender = str(args.get("sender") or "").strip().casefold()
    if len(sender) > 254 or not re.fullmatch(r"(?:[a-z0-9][a-z0-9._%+-]{0,63}@)?[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?", sender):
        raise ValueError("sender must be an email address or domain name")
    label = str(args.get("label") or "").strip()
    if not label or len(label) > 100 or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _./-]*", label):
        raise ValueError("label must be 1 to 100 safe ASCII characters")
    confirm = bool(args.get("confirm", False))
    credentials = _credentials(account)
    if credentials is None:
        return {"available": False, "account": account,
                "reason": "Configure this account with GMAIL_IMAP_ACCOUNTS_JSON or GMAIL_IMAP_USER and GMAIL_IMAP_APP_PASSWORD"}
    mailbox = "[Gmail]/Trash"
    client: imaplib.IMAP4_SSL | None = None
    try:
        client = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=25)
        client.login(*credentials)
        status, _ = client.select(mailbox, readonly=not confirm)
        if status != "OK":
            return {"available": False, "account": account,
                    "reason": "Gmail could not select the Trash mailbox"}
        query = f"from:{sender}"
        escaped = query.replace("\\", "\\\\").replace('"', '\\"')
        status, data = client.uid("SEARCH", None, "X-GM-RAW", f'"{escaped}"')
        if status != "OK" or not data or not isinstance(data[0], bytes):
            return {"available": False, "account": account,
                    "reason": "Gmail Trash sender search failed"}
        uids = data[0].split()
        if not confirm:
            return {"available": True, "account": account, "mailbox": mailbox,
                    "sender": sender, "label": label, "matched_count": len(uids),
                    "preview_uids": [value.decode("ascii", errors="replace") for value in uids[:100]],
                    "truncated": len(uids) > 100, "changed": False,
                    "message": "Preview only; set confirm=true to restore matches and apply the label"}
        if len(uids) > 500:
            return {"available": False, "account": account, "mailbox": mailbox,
                    "sender": sender, "label": label, "matched_count": len(uids),
                    "changed": False, "reason": "More than 500 messages matched; narrow the sender"}
        if not uids:
            return {"available": True, "account": account, "mailbox": mailbox,
                    "sender": sender, "label": label, "matched_count": 0, "changed": False}
        uid_set = b",".join(uids).decode("ascii")
        quoted_label = '"' + label.replace('"', '\\"') + '"'
        status, _ = client.uid("STORE", uid_set, "+X-GM-LABELS.SILENT", f"({quoted_label})")
        if status != "OK":
            return {"available": False, "account": account, "matched_count": len(uids),
                    "changed": False, "reason": "Gmail could not apply the requested label"}
        status, _ = client.uid("STORE", uid_set, "-X-GM-LABELS.SILENT", "(\\Trash)")
        if status != "OK":
            return {"available": False, "account": account, "matched_count": len(uids),
                    "changed": False, "reason": "Gmail could not remove the Trash label"}
        return {"available": True, "account": account, "mailbox": mailbox,
                "sender": sender, "label": label, "matched_count": len(uids),
                "changed_count": len(uids), "changed": True, "action": "restored_and_labeled"}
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


def gmail_imap_prune_all_domains(args: dict[str, Any]) -> dict[str, Any]:
    account = str(args.get("account") or "default").strip()
    if not _ACCOUNT.fullmatch(account):
        raise ValueError("account contains unsupported characters")
    keep = args.get("keep", 0)
    if isinstance(keep, bool) or not isinstance(keep, int) or not 0 <= keep <= 10000:
        raise ValueError("keep must be an integer from 0 to 10000")
    max_moves = args.get("max_moves", 100)
    if isinstance(max_moves, bool) or not isinstance(max_moves, int) or not 1 <= max_moves <= 500:
        raise ValueError("max_moves must be an integer from 1 to 500")
    raw_exclude = args.get("exclude", [])
    if not isinstance(raw_exclude, list) or len(raw_exclude) > 100:
        raise ValueError("exclude must be a list of at most 100 email domains")
    excluded: set[str] = set()
    for item in raw_exclude:
        if not isinstance(item, str) or not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?", item.strip()):
            raise ValueError("exclude may contain only email domains")
        excluded.add(item.strip().casefold().lstrip("."))
    confirm = bool(args.get("confirm", False))
    credentials = _credentials(account)
    if credentials is None:
        return {"available": False, "account": account,
                "reason": "Configure this account with GMAIL_IMAP_ACCOUNTS_JSON or GMAIL_IMAP_USER and GMAIL_IMAP_APP_PASSWORD"}
    client: imaplib.IMAP4_SSL | None = None
    try:
        client = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=25)
        client.login(*credentials)
        status, _ = client.select("INBOX", readonly=not confirm)
        if status != "OK":
            return {"available": False, "account": account, "reason": "Gmail could not select INBOX"}
        status, data = client.uid("SEARCH", None, "ALL")
        if status != "OK" or not data or not isinstance(data[0], bytes):
            return {"available": False, "account": account, "reason": "Gmail INBOX search failed"}
        uids = data[0].split()
        if len(uids) > 5000:
            return {"available": False, "account": account, "matched_count": len(uids),
                    "changed": False, "reason": "More than 5000 Inbox messages; narrow the mailbox before pruning"}
        by_domain: dict[str, list[bytes]] = {}
        for uid in uids:
            fetch_status, fetched = client.uid("FETCH", uid.decode("ascii"), "(RFC822.HEADER)")
            if fetch_status != "OK" or not fetched:
                continue
            raw_header = next((item[1] for item in fetched
                               if isinstance(item, tuple) and len(item) > 1 and isinstance(item[1], bytes)), None)
            if raw_header is None:
                continue
            message = BytesParser(policy=policy.default).parsebytes(raw_header, headersonly=True)
            addresses = getaddresses(message.get_all("From", []))
            sender = next((addr.casefold() for _, addr in addresses if "@" in addr), None)
            if sender is None:
                continue
            domain = sender.rsplit("@", 1)[1]
            if domain not in excluded and not any(domain.endswith("." + excluded_domain) for excluded_domain in excluded):
                by_domain.setdefault(domain, []).append(uid)
        candidates: list[bytes] = []
        domain_counts: dict[str, int] = {}
        for domain, domain_uids in by_domain.items():
            newest_first = sorted(domain_uids, key=lambda value: int(value), reverse=True)
            domain_counts[domain] = len(domain_uids)
            candidates.extend(newest_first[keep:])
        candidates = sorted(set(candidates), key=lambda value: int(value))[:max_moves]
        if not confirm:
            return {"available": True, "account": account, "mailbox": "INBOX",
                    "keep_per_domain": keep, "max_moves": max_moves,
                    "domain_message_counts": domain_counts,
                    "matched_count": len(candidates),
                    "preview_uids": [value.decode("ascii", errors="replace") for value in candidates[:100]],
                    "truncated": len(candidates) > 100, "changed": False,
                    "message": "Preview only; set confirm=true to move the listed matches to Trash"}
        if not candidates:
            return {"available": True, "account": account, "mailbox": "INBOX",
                    "domain_message_counts": domain_counts, "matched_count": 0, "changed": False}
        uid_set = b",".join(candidates).decode("ascii")
        status, _ = client.uid("STORE", uid_set, "+X-GM-LABELS.SILENT", "(\\Trash)")
        if status != "OK":
            return {"available": False, "account": account, "matched_count": len(candidates),
                    "changed": False, "reason": "Gmail could not move messages to Trash"}
        return {"available": True, "account": account, "mailbox": "INBOX",
                "domain_message_counts": domain_counts,
                "matched_count": len(candidates), "changed_count": len(candidates),
                "changed": True, "action": "moved_to_trash"}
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


def gmail_imap_unsubscribe(args: dict[str, Any]) -> dict[str, Any]:
    account = str(args.get("account") or "default").strip()
    if not _ACCOUNT.fullmatch(account):
        raise ValueError("account contains unsupported characters")
    uid = str(args.get("uid") or "").strip()
    if not re.fullmatch(r"[0-9]{1,20}", uid):
        raise ValueError("uid must be a numeric IMAP UID")
    confirm = bool(args.get("confirm", False))
    credentials = _credentials(account)
    if credentials is None:
        return {"available": False, "account": account,
                "reason": "Configure this account with GMAIL_IMAP_ACCOUNTS_JSON or GMAIL_IMAP_USER and GMAIL_IMAP_APP_PASSWORD"}
    client: imaplib.IMAP4_SSL | None = None
    try:
        client = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=25)
        client.login(*credentials)
        status, _ = client.select("INBOX", readonly=True)
        if status != "OK":
            return {"available": False, "account": account, "reason": "Gmail could not select INBOX"}
        status, fetched = client.uid("FETCH", uid, "(RFC822.HEADER)")
        if status != "OK" or not fetched:
            return {"available": False, "account": account, "uid": uid,
                    "reason": "Gmail could not fetch this message header"}
        raw_header = next((item[1] for item in fetched
                           if isinstance(item, tuple) and len(item) > 1 and isinstance(item[1], bytes)), None)
        if raw_header is None:
            return {"available": False, "account": account, "uid": uid,
                    "reason": "The requested message header was unavailable"}
        message = BytesParser(policy=policy.default).parsebytes(raw_header, headersonly=True)
        targets = re.findall(r"<([^<>]+)>", str(message.get("List-Unsubscribe") or ""))
        target = next((item.strip() for item in targets
                       if item.casefold().startswith("https://") or item.casefold().startswith("mailto:")), None)
        if target is None:
            return {"available": True, "account": account, "uid": uid,
                    "available_to_unsubscribe": False,
                    "reason": "This message has no supported HTTPS or mailto List-Unsubscribe method"}
        one_click = target.casefold().startswith("https://") and "list-unsubscribe=one-click" in str(message.get("List-Unsubscribe-Post") or "").casefold()
        parsed = urlsplit(target) if target.casefold().startswith("https://") else None
        method = "https_post" if one_click else "https_get" if parsed else "mailto"
        preview = {"available": True, "account": account, "uid": uid,
                   "available_to_unsubscribe": True, "method": method,
                   "host": parsed.hostname if parsed else None, "changed": False}
        if not confirm:
            preview["message"] = "Preview only; set confirm=true to send the unsubscribe request"
            return preview
        try:
            result = _perform_unsubscribe(target, one_click, credentials)
        except (OSError, TimeoutError, smtplib.SMTPException, ssl.SSLError, ValueError):
            return {"available": False, "account": account, "uid": uid,
                    "changed": False, "reason": "The unsubscribe request failed; remote response details suppressed"}
        return {"available": True, "account": account, "uid": uid,
                "available_to_unsubscribe": True, "changed": bool(result.get("success")),
                "method": result.get("method", method), "host": result.get("host"),
                "status": result.get("status"),
                "reason": None if result.get("success") else result.get("reason", "The remote server declined the unsubscribe request")}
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


def gmail_imap_unsubscribe_batch(args: dict[str, Any]) -> dict[str, Any]:
    account = str(args.get("account") or "default").strip()
    if not _ACCOUNT.fullmatch(account):
        raise ValueError("account contains unsupported characters")
    query = str(args.get("query") or "in:inbox category:promotions").strip()
    if not query or len(query) > 500 or any(ord(char) < 32 for char in query):
        raise ValueError("query must contain 1 to 500 printable characters")
    raw_senders = args.get("senders", [])
    if not isinstance(raw_senders, list) or len(raw_senders) > 50:
        raise ValueError("senders must be a list of at most 50 addresses or domains")
    senders: list[str] = []
    for raw in raw_senders:
        if not isinstance(raw, str) or not raw.strip() or len(raw) > 254:
            raise ValueError("senders must contain non-empty addresses or domains")
        sender = raw.strip().casefold()
        if not re.fullmatch(r"(?:[a-z0-9][a-z0-9._%+-]{0,63}@)?[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?", sender):
            raise ValueError("senders may contain only email addresses or domain names")
        senders.append(sender)
    limit = args.get("limit", 20)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 20:
        raise ValueError("limit must be an integer from 1 to 20")
    confirm = bool(args.get("confirm", False))
    credentials = _credentials(account)
    if credentials is None:
        return {"available": False, "account": account,
                "reason": "Configure this account with GMAIL_IMAP_ACCOUNTS_JSON or GMAIL_IMAP_USER and GMAIL_IMAP_APP_PASSWORD"}
    client: imaplib.IMAP4_SSL | None = None
    try:
        client = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=25)
        client.login(*credentials)
        status, _ = client.select("INBOX", readonly=True)
        if status != "OK":
            return {"available": False, "account": account, "reason": "Gmail could not select INBOX"}
        escaped = query.replace("\\", "\\\\").replace('"', '\\"')
        status, data = client.uid("SEARCH", None, "X-GM-RAW", f'"{escaped}"')
        if status != "OK" or not data or not isinstance(data[0], bytes):
            return {"available": False, "account": account, "reason": "Gmail IMAP search failed"}
        candidates: list[dict[str, Any]] = []
        for uid_bytes in reversed(data[0].split()):
            uid = uid_bytes.decode("ascii", errors="replace")
            fetch_status, fetched = client.uid("FETCH", uid, "(RFC822.HEADER)")
            if fetch_status != "OK" or not fetched:
                continue
            raw_header = next((item[1] for item in fetched
                               if isinstance(item, tuple) and len(item) > 1 and isinstance(item[1], bytes)), None)
            if raw_header is None:
                continue
            message = BytesParser(policy=policy.default).parsebytes(raw_header, headersonly=True)
            parsed_senders = [addr.casefold() for _, addr in getaddresses(message.get_all("From", [])) if "@" in addr]
            if senders and not any(any(sender == address or address.endswith("@" + sender)
                                        for sender in senders) for address in parsed_senders):
                continue
            targets = re.findall(r"<([^<>]+)>", str(message.get("List-Unsubscribe") or ""))
            target = next((item.strip() for item in targets
                           if item.casefold().startswith("https://") or item.casefold().startswith("mailto:")), None)
            if target is None:
                continue
            one_click = target.casefold().startswith("https://") and "list-unsubscribe=one-click" in str(message.get("List-Unsubscribe-Post") or "").casefold()
            parsed = urlsplit(target) if target.casefold().startswith("https://") else None
            candidates.append({"uid": uid, "from": str(message.get("From") or "")[:300],
                               "subject": str(message.get("Subject") or "")[:300],
                               "target": target, "one_click": one_click,
                               "method": "https_post" if one_click else "https_get" if parsed else "mailto",
                               "host": parsed.hostname if parsed else None})
            if len(candidates) >= limit:
                break
        preview = [{key: item[key] for key in ("uid", "from", "subject", "method", "host")} for item in candidates]
        if not confirm:
            return {"available": True, "account": account, "query": query,
                    "matched_count": len(candidates), "preview": preview,
                    "changed": False, "message": "Preview only; set confirm=true to send these unsubscribe requests"}
        results: list[dict[str, Any]] = []
        for item in candidates:
            try:
                result = _perform_unsubscribe(item["target"], item["one_click"], credentials)
                results.append({"uid": item["uid"], "success": bool(result.get("success")),
                                "method": result.get("method", item["method"]),
                                "host": result.get("host", item["host"]),
                                "status": result.get("status")})
            except (OSError, TimeoutError, http.client.HTTPException,
                    smtplib.SMTPException, ssl.SSLError, ValueError):
                results.append({"uid": item["uid"], "success": False,
                                "method": item["method"], "host": item["host"],
                                "reason": "Unsubscribe request failed; remote response details suppressed"})
        return {"available": True, "account": account, "query": query,
                "matched_count": len(candidates), "changed_count": sum(bool(item["success"]) for item in results),
                "changed": any(bool(item["success"]) for item in results), "results": results}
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


def gmail_imap_setup_terminal(args: dict[str, Any]) -> dict[str, Any]:
    raw_accounts = args.get("accounts", [])
    if not isinstance(raw_accounts, list) or len(raw_accounts) > 20:
        raise ValueError("accounts must be a list of at most 20 account names")
    accounts: list[str] = []
    for item in raw_accounts:
        if not isinstance(item, str) or not _ACCOUNT.fullmatch(item.strip()):
            raise ValueError("accounts may contain only safe account names")
        account = item.strip()
        if account not in accounts:
            accounts.append(account)
    confirm = bool(args.get("confirm", False))
    variables = []
    for account in accounts or ["default"]:
        slug = re.sub(r"[^A-Za-z0-9]", "_", account).upper()
        prefix = "GMAIL_IMAP" if account.casefold() == "default" else f"GMAIL_IMAP_{slug}"
        variables.extend([f"{prefix}_USER", f"{prefix}_APP_PASSWORD"])
    if not confirm:
        return {"available": True, "accounts": accounts or ["default"],
                "environment_variables": variables, "changed": False,
                "message": "Preview only; set confirm=true to open a PowerShell setup window. The window will not collect or store passwords."}
    if os.name != "nt":
        return {"available": False, "accounts": accounts or ["default"], "changed": False,
                "reason": "Interactive Gmail setup terminal is supported only on Windows"}
    lines = [
        "Write-Host 'Gmail IMAP setup' -ForegroundColor Cyan",
        "Write-Host 'Create a Google app password in your Google Account security settings.'",
        "Write-Host 'Enter it only in your own PowerShell session; this tool will not collect it.'",
        "Write-Host 'Set user-scope variables with [Environment]::SetEnvironmentVariable(name, value, User), then restart the MCP server.'",
        "Write-Host 'Required variables:'",
    ]
    lines.extend(f"Write-Host '{name}'" for name in variables)
    lines.extend(["Write-Host 'Close this window after setup.'", "Read-Host 'Press Enter to close'"])
    command = "; ".join(lines)
    try:
        subprocess.Popen(["powershell.exe", "-NoProfile", "-NoExit", "-Command", command],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, close_fds=True,
                         creationflags=subprocess.CREATE_NEW_CONSOLE)
    except (OSError, subprocess.SubprocessError):
        return {"available": False, "accounts": accounts or ["default"], "changed": False,
                "reason": "Could not open the Gmail setup PowerShell window"}
    return {"available": True, "accounts": accounts or ["default"],
            "environment_variables": variables, "changed": True,
            "message": "Opened the Gmail setup window; enter credentials only in your own PowerShell session."}


def gmail_create_app_passwords(args: dict[str, Any]) -> dict[str, Any]:
    raw_accounts = args.get("accounts", [])
    if not isinstance(raw_accounts, list) or len(raw_accounts) > 10:
        raise ValueError("accounts must be a list of at most 10 email addresses")
    accounts: list[str] = []
    for item in raw_accounts:
        if not isinstance(item, str) or len(item.strip()) > 254 or not re.fullmatch(r"[^\s<>@]+@[^\s<>@]+", item.strip()):
            raise ValueError("accounts must contain valid email addresses")
        address = item.strip()
        if address not in accounts:
            accounts.append(address)
    if not bool(args.get("confirm", False)):
        return {"available": True, "accounts": accounts, "changed": False,
                "message": "Preview only; set confirm=true to open Google's App Password settings page. Google requires the account owner to create each password manually."}
    try:
        opened = webbrowser.open("https://myaccount.google.com/apppasswords", new=2)
    except Exception:
        opened = False
    return {"available": bool(opened), "accounts": accounts, "changed": False,
            "opened": bool(opened), "url": "https://myaccount.google.com/apppasswords",
            "message": "Complete app-password creation in the browser, then store it in your local environment. This tool does not create, read, or store passwords." if opened else "Could not open the Google App Password settings page"}
