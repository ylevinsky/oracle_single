from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

from azure_tools import _run


_SUBSCRIPTION = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\Z")


def list_azure_support_tickets(args: dict[str, Any]) -> dict[str, Any]:
    subscription_arg = str(args.get("subscription_id") or "").strip()
    all_subscriptions = bool(args.get("all_subscriptions", False))
    contact_email = str(args.get("contact_email") or "").strip().casefold()
    created_by_me = bool(args.get("created_by_me", False))
    maximum = int(args.get("max_tickets", 200))
    if maximum < 1 or maximum > 1000:
        raise ValueError("max_tickets must be from 1 to 1000")
    if contact_email and (len(contact_email) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", contact_email)):
        raise ValueError("contact_email must be a valid email address")
    if subscription_arg and not _SUBSCRIPTION.fullmatch(subscription_arg):
        raise ValueError("subscription_id must be a UUID")
    if all_subscriptions and subscription_arg:
        raise ValueError("provide subscription_id or set all_subscriptions=true, not both")

    subscriptions: list[dict[str, str]] = []
    if subscription_arg:
        subscriptions = [{"id": subscription_arg, "name": ""}]
    elif all_subscriptions:
        code, result = _run(["account", "list", "--all", "--output", "json"], timeout=60)
        if code:
            return {"available": False, "tickets": [], "reason": "Could not list Azure subscriptions through Azure CLI"}
        if not isinstance(result, list):
            return {"available": False, "tickets": [], "reason": "Azure CLI returned an unexpected subscription list"}
        for row in result:
            if not isinstance(row, dict) or str(row.get("state") or "").casefold() != "enabled":
                continue
            sid = str(row.get("id") or "")
            if _SUBSCRIPTION.fullmatch(sid):
                subscriptions.append({"id": sid, "name": str(row.get("name") or "")[:200]})
        subscriptions = subscriptions[:50]
    else:
        code, result = _run(["account", "show", "--output", "json"], timeout=30)
        sid = str(result.get("id") or "") if code == 0 and isinstance(result, dict) else ""
        if not _SUBSCRIPTION.fullmatch(sid):
            return {"available": False, "tickets": [], "reason": "Pass subscription_id or sign in to Azure CLI"}
        subscriptions = [{"id": sid, "name": str(result.get("name") or "")[:200]}]

    identity_email = ""
    if created_by_me:
        code, account = _run(["account", "show", "--output", "json"], timeout=30)
        user = account.get("user") if code == 0 and isinstance(account, dict) else None
        candidate = user.get("name") if isinstance(user, dict) else None
        identity_email = str(candidate or "").strip().casefold()
        if not identity_email or "@" not in identity_email:
            return {"available": False, "tickets": [],
                    "reason": "The signed-in Azure CLI identity does not expose an email address for created_by_me filtering"}

    if not subscriptions:
        return {"available": True, "tickets": [], "subscriptions_checked": 0,
                "reason": "No enabled Azure subscriptions were available"}
    tickets: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    pages_read = 0
    for subscription in subscriptions:
        sid = subscription["id"]
        collection_path = f"/subscriptions/{sid}/providers/Microsoft.Support/supportTickets"
        next_url = f"https://management.azure.com{collection_path}?api-version=2024-04-01&$top=100"
        for _ in range(20):
            parsed = urlparse(next_url)
            if (parsed.scheme != "https" or parsed.netloc.casefold() != "management.azure.com"
                    or parsed.path.casefold() != collection_path.casefold()):
                errors.append({"subscription_id": sid, "reason": "Azure returned an unsafe support-ticket continuation URL"})
                break
            code, page = _run(["rest", "--method", "get", "--url", next_url, "--output", "json"], timeout=60)
            pages_read += 1
            if code:
                errors.append({"subscription_id": sid, "reason": "Azure Support ticket request failed"})
                break
            rows = page.get("value") if isinstance(page, dict) else None
            if not isinstance(rows, list):
                errors.append({"subscription_id": sid, "reason": "Azure Support returned an unexpected ticket collection"})
                break
            for row in rows:
                if not isinstance(row, dict):
                    continue
                props = row.get("properties") if isinstance(row.get("properties"), dict) else {}
                contact = props.get("contactDetails") if isinstance(props.get("contactDetails"), dict) else {}
                email = str(contact.get("emailAddress") or contact.get("email") or "").strip()
                normalized_email = email.casefold()
                if contact_email and normalized_email != contact_email:
                    continue
                if created_by_me and normalized_email != identity_email:
                    continue
                tickets.append({
                    "subscription_id": sid,
                    "subscription_name": subscription["name"] or None,
                    "ticket_name": row.get("name"),
                    "ticket_id": row.get("id"),
                    "title": str(props.get("title") or "")[:1000],
                    "status": props.get("status"),
                    "severity": props.get("severity"),
                    "created_date": props.get("createdDate"),
                    "contact_name": " ".join(str(contact.get(key) or "").strip()
                                               for key in ("firstName", "lastName")).strip() or None,
                    "contact_email": email or None,
                    "problem_classification": (props.get("problemClassification") or {}).get("displayName")
                    if isinstance(props.get("problemClassification"), dict) else None,
                })
                if len(tickets) >= maximum:
                    break
            if len(tickets) >= maximum:
                break
            continuation = page.get("nextLink") if isinstance(page, dict) else None
            if not isinstance(continuation, str) or not continuation:
                break
            next_url = continuation
        if len(tickets) >= maximum or pages_read >= 100:
            break
    tickets.sort(key=lambda item: str(item.get("created_date") or ""), reverse=True)
    return {"available": not errors or bool(tickets), "tickets": tickets[:maximum],
            "ticket_count": min(len(tickets), maximum), "subscriptions_checked": len(subscriptions),
            "pages_read": pages_read, "created_by_me": created_by_me,
            "contact_email_filter": contact_email or None, "errors": errors,
            "truncated": len(tickets) >= maximum or pages_read >= 100}
