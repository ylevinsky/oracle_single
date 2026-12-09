from __future__ import annotations

import json
import os
import re
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


_SLACK_API = "https://slack.com/api/"
_CHANNEL = re.compile(r"[#@]?[A-Za-z0-9._:-]{1,127}\Z")


def _safe_pr_url(value: Any, repo: str, number: int) -> str:
    url = str(value or "")
    parsed = urlsplit(url)
    parts = repo.split("/")
    host, owner, name = (parts if len(parts) == 3 else ("github.com", *parts))
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.hostname.casefold() != host.casefold()
            or parsed.path.rstrip("/").casefold() != f"/{owner}/{name}/pull/{number}".casefold()
            or parsed.query or parsed.fragment):
        raise ValueError("GitHub returned a pull request URL that does not match the selected repository")
    return url


def _slack_escape(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("@", "@\u200b")


def slack_bot_send_message(args: dict[str, Any]) -> dict[str, Any]:
    text = args.get("text")
    if not isinstance(text, str) or not text.strip() or len(text) > 40000 or "\x00" in text:
        raise ValueError("text must contain 1 to 40000 characters and no NUL bytes")
    channel = str(args.get("channel") or os.environ.get("SLACK_DEFAULT_CHANNEL", "")).strip()
    if not channel or not _CHANNEL.fullmatch(channel):
        raise ValueError("channel must be a Slack channel ID/name or SLACK_DEFAULT_CHANNEL must be configured")
    dry_run = bool(args.get("dry_run", False))
    result: dict[str, Any] = {"available": True, "sent": False, "dry_run": dry_run,
                              "channel": channel, "text_length": len(text)}
    if dry_run:
        result["preview"] = text
        return result
    token = os.environ.get("SLACK_BOT_TOKEN", "").strip()
    if not token:
        return {**result, "available": False, "reason": "Set SLACK_BOT_TOKEN to use Slack Web API"}

    def api(method: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = json.dumps(payload or {}).encode("utf-8") if payload is not None else None
        request = Request(
            _SLACK_API + method,
            data=data,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json",
                     "Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
        try:
            with urlopen(request, timeout=20) as response:
                raw = response.read(256 * 1024 + 1)
        except HTTPError as exc:
            raise RuntimeError(f"Slack API request failed (HTTP {exc.code})") from None
        except (URLError, TimeoutError, OSError) as exc:
            raise RuntimeError(f"Slack API request failed ({type(exc).__name__})") from None
        if len(raw) > 256 * 1024:
            raise RuntimeError("Slack API response exceeded the 256 KB limit")
        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeError, ValueError):
            raise RuntimeError("Slack API returned invalid JSON") from None
        if not isinstance(value, dict):
            raise RuntimeError("Slack API returned an unexpected response")
        return value

    try:
        if bool(args.get("verify_token", False)):
            auth = api("auth.test")
            if auth.get("ok") is not True:
                return {**result, "available": False, "reason": "Slack token verification failed"}
        response = api("chat.postMessage", {"channel": channel, "text": text,
                                            "link_names": False, "unfurl_links": False,
                                            "unfurl_media": False})
        if response.get("ok") is not True:
            error = response.get("error")
            safe_error = str(error)[:80] if isinstance(error, str) and re.fullmatch(r"[a-z_]{1,80}", error) else "unknown_error"
            return {**result, "available": False, "reason": f"Slack rejected the message ({safe_error})"}
        return {**result, "sent": True, "channel": str(response.get("channel") or channel),
                "timestamp": response.get("ts")}
    except RuntimeError as exc:
        return {**result, "available": False, "reason": str(exc)}


def announce_pr_approval(args: dict[str, Any]) -> dict[str, Any]:
    from github_cli_tools import _gh, _repo

    repo = _repo(str(args.get("repo") or "").strip())
    number = args.get("number")
    if not isinstance(number, int) or isinstance(number, bool) or number < 1:
        raise ValueError("number must be a positive pull request number")
    code, output = _gh(["pr", "view", str(number), "--repo", repo,
                        "--json", "number,title,url,reviewDecision,state"])
    if code:
        return {"available": False, "sent": False, "repo": repo, "number": number,
                "reason": "Could not retrieve pull request details through GitHub CLI"}
    try:
        pull = json.loads(output)
    except ValueError:
        return {"available": False, "sent": False, "repo": repo, "number": number,
                "reason": "GitHub CLI returned invalid pull request JSON"}
    if not isinstance(pull, dict) or str(pull.get("reviewDecision") or "").upper() != "APPROVED":
        return {"available": False, "sent": False, "repo": repo, "number": number,
                "reason": "Pull request does not have an approved review decision"}
    title = str(pull.get("title") or "").replace("\r", " ").replace("\n", " ").replace("@", "@\u200b")[:500]
    url = _safe_pr_url(pull.get("url"), repo, number)
    title = _slack_escape(title)
    message = f"Pull request approved: <{url}|{title}>" if title else f"Pull request approved: {url}"
    result = slack_bot_send_message({"text": message, "channel": args.get("channel"),
                                     "dry_run": args.get("dry_run", False)})
    return {**result, "repo": repo, "number": number, "pull_request_url": url,
            "review_decision": "APPROVED"}


def report_not_approved_prs_to_slack(args: dict[str, Any]) -> dict[str, Any]:
    from github_cli_tools import list_open_prs_not_by_me

    limit = max(1, min(int(args.get("limit", 100)), 100))
    scan = list_open_prs_not_by_me({
        "owner": args.get("owner"), "repos": args.get("repos"), "limit": limit,
        "include_drafts": bool(args.get("include_drafts", True)),
        "exclude_already_approved": True,
        "exclude_already_approved_by_me": False,
        "db_only": False,
    })
    prs = scan.get("pull_requests", [])
    result: dict[str, Any] = {"available": bool(scan.get("available")), "sent": False,
                              "dry_run": bool(args.get("dry_run", False)),
                              "count": len(prs), "errors": scan.get("errors", [])}
    if scan.get("errors"):
        result["reason"] = "Repository scan had errors; no partial Slack report was sent"
        return result
    if not prs and bool(args.get("skip_if_empty", False)):
        return {**result, "skipped": True, "reason": "No unapproved pull requests were found"}
    lines = [f"Open pull requests without an approval ({len(prs)}):"]
    for pull in prs:
        url = str(pull.get("url") or "")
        repo = str(pull.get("repo") or "")
        number = pull.get("number")
        if not isinstance(number, int) or isinstance(number, bool) or number < 1:
            return {**result, "reason": "GitHub returned an invalid pull request number; no report was sent"}
        url = _safe_pr_url(url, repo, number)
        title = str(pull.get("title") or "(untitled)").replace("\r", " ").replace("\n", " ")
        title = _slack_escape(title)[:300]
        author = _slack_escape(str(pull.get("author") or "unknown")[:100])
        label = f"<{url}|{title}>"
        lines.append(f"• {label} — {author}")
    message = "\n".join(lines)
    sent = slack_bot_send_message({"channel": args.get("channel"), "text": message,
                                   "dry_run": args.get("dry_run", False)})
    return {**sent, "count": len(prs), "repositories_checked": scan.get("repositories_checked"),
            "truncated": scan.get("truncated", False)}


def _family_token(identity: str) -> tuple[str, str] | None:
    if identity == "auto":
        if os.environ.get("SLACK_USER_TOKEN", "").strip():
            identity = "user"
        else:
            identity = "bot"
    variable = "SLACK_USER_TOKEN" if identity == "user" else "SLACK_BOT_TOKEN"
    token = os.environ.get(variable, "").strip()
    return (identity, token) if token else None


def _family_api(token: str, method: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    request = Request(_SLACK_API + method,
                      data=json.dumps(payload or {}).encode("utf-8") if payload is not None else None,
                      headers={"Authorization": f"Bearer {token}", "Accept": "application/json",
                               "Content-Type": "application/json; charset=utf-8"},
                      method="POST")
    try:
        with urlopen(request, timeout=20) as response:
            raw = response.read(256 * 1024 + 1)
    except HTTPError as exc:
        raise RuntimeError(f"Slack API request failed (HTTP {exc.code})") from None
    except (URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"Slack API request failed ({type(exc).__name__})") from None
    if len(raw) > 256 * 1024:
        raise RuntimeError("Slack API response exceeded the 256 KB limit")
    try:
        result = json.loads(raw.decode("utf-8"))
    except (UnicodeError, ValueError):
        raise RuntimeError("Slack API returned invalid JSON") from None
    if not isinstance(result, dict):
        raise RuntimeError("Slack API returned an unexpected response")
    return result


def slack_family_auth_check(args: dict[str, Any] | None = None) -> dict[str, Any]:
    identities: list[dict[str, Any]] = []
    for identity, variable in (("user", "SLACK_USER_TOKEN"), ("bot", "SLACK_BOT_TOKEN")):
        token = os.environ.get(variable, "").strip()
        if not token:
            identities.append({"identity": identity, "configured": False, "authenticated": False})
            continue
        try:
            response = _family_api(token, "auth.test")
        except RuntimeError:
            identities.append({"identity": identity, "configured": True, "authenticated": False,
                               "reason": "Slack auth check request failed"})
            continue
        if response.get("ok") is True:
            identities.append({"identity": identity, "configured": True, "authenticated": True,
                               "user_id": response.get("user_id"), "team_id": response.get("team_id"),
                               "team": response.get("team"), "user": response.get("user"),
                               "bot_id": response.get("bot_id")})
        else:
            identities.append({"identity": identity, "configured": True, "authenticated": False,
                               "reason": "Slack rejected the configured token"})
    return {"available": any(item["authenticated"] for item in identities), "identities": identities}


def slack_family_post(args: dict[str, Any]) -> dict[str, Any]:
    channel = str(args.get("channel") or "").strip()
    text = args.get("text")
    identity = str(args.get("identity") or "user").strip().casefold()
    dry_run = bool(args.get("dry_run", False))
    if not _CHANNEL.fullmatch(channel):
        raise ValueError("channel must be a Slack channel ID or name")
    if not isinstance(text, str) or not text.strip() or len(text) > 40000 or "\x00" in text:
        raise ValueError("text must contain 1 to 40000 characters and no NUL bytes")
    if identity not in {"user", "bot"}:
        raise ValueError("identity must be user or bot")
    result: dict[str, Any] = {"available": True, "identity": identity, "channel": channel,
                              "sent": False, "dry_run": dry_run, "text_length": len(text)}
    if dry_run:
        result["preview"] = text
        return result
    selected = _family_token(identity)
    if selected is None:
        variable = "SLACK_USER_TOKEN" if identity == "user" else "SLACK_BOT_TOKEN"
        return {**result, "available": False, "reason": f"Set {variable} to use Slack {identity} identity"}
    try:
        response = _family_api(selected[1], "chat.postMessage",
                               {"channel": channel, "text": text, "link_names": False,
                                "unfurl_links": False, "unfurl_media": False})
    except RuntimeError as exc:
        return {**result, "available": False, "reason": str(exc)}
    if response.get("ok") is not True:
        error = response.get("error")
        safe_error = str(error)[:80] if isinstance(error, str) and re.fullmatch(r"[a-z_]{1,80}", error) else "unknown_error"
        return {**result, "available": False, "reason": f"Slack rejected the message ({safe_error})"}
    return {**result, "sent": True, "channel": str(response.get("channel") or channel),
            "timestamp": response.get("ts")}


def slack_request_and_wait(args: dict[str, Any]) -> dict[str, Any]:
    """Post a Slack request, then poll channel history for a human reply."""
    text = args.get("text")
    if not isinstance(text, str) or not text.strip() or len(text) > 40000 or "\x00" in text:
        raise ValueError("text must contain 1 to 40000 characters and no NUL bytes")
    channel = str(args.get("channel") or os.environ.get("SLACK_DEFAULT_CHANNEL", "")).strip()
    if not channel or not _CHANNEL.fullmatch(channel):
        raise ValueError("channel must be a Slack channel ID/name or SLACK_DEFAULT_CHANNEL must be configured")
    kind = str(args.get("kind") or "implement").casefold()
    if kind not in {"implement", "approval"}:
        raise ValueError("kind must be implement or approval")
    timeout = args.get("timeout_seconds", 7200)
    interval = args.get("poll_interval_seconds", 5)
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0 <= timeout <= 86400:
        raise ValueError("timeout_seconds must be between 0 and 86400")
    if isinstance(interval, bool) or not isinstance(interval, (int, float)) or not 1 <= interval <= 300:
        raise ValueError("poll_interval_seconds must be between 1 and 300")
    if args.get("dry_run", False):
        return {"available": True, "sent": False, "dry_run": True,
                "channel": channel, "kind": kind, "preview": text,
                "message": "Dry run only; no Slack request was sent."}
    token = os.environ.get("SLACK_BOT_TOKEN", "").strip()
    if not token:
        return {"available": False, "sent": False,
                "reason": "Set SLACK_BOT_TOKEN to use Slack Web API"}

    def api(method: str, payload: dict[str, Any]) -> dict[str, Any]:
        request = Request(
            _SLACK_API + method,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json",
                     "Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
        try:
            with urlopen(request, timeout=20) as response:
                raw = response.read(256 * 1024 + 1)
        except HTTPError as exc:
            raise RuntimeError(f"Slack API request failed (HTTP {exc.code})") from None
        except (URLError, TimeoutError, OSError) as exc:
            raise RuntimeError(f"Slack API request failed ({type(exc).__name__})") from None
        if len(raw) > 256 * 1024:
            raise RuntimeError("Slack API response exceeded the 256 KB limit")
        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeError, ValueError):
            raise RuntimeError("Slack API returned invalid JSON") from None
        if not isinstance(value, dict):
            raise RuntimeError("Slack API returned an unexpected response")
        return value

    if kind == "approval":
        request_text = f"Approval requested: {text}"
    else:
        request_text = text
    try:
        posted = api("chat.postMessage", {"channel": channel, "text": request_text})
    except RuntimeError as exc:
        return {"available": False, "sent": False, "channel": channel, "reason": str(exc)}
    if posted.get("ok") is not True or not isinstance(posted.get("ts"), str):
        err = posted.get("error")
        safe_error = str(err)[:80] if isinstance(err, str) and re.fullmatch(r"[a-z_]{1,80}", err) else "unknown_error"
        return {"available": False, "sent": False, "channel": channel,
                "reason": f"Slack rejected the request ({safe_error})"}
    sent_at = posted["ts"]
    bot_user = str(posted.get("message", {}).get("user") or "") if isinstance(posted.get("message"), dict) else ""
    deadline = time.monotonic() + float(timeout)
    while time.monotonic() < deadline:
        try:
            history = api("conversations.history", {"channel": channel, "oldest": sent_at,
                                                      "inclusive": False, "limit": 100})
        except RuntimeError as exc:
            return {"available": False, "sent": True, "channel": channel,
                    "timestamp": sent_at, "reason": str(exc)}
        if history.get("ok") is not True:
            err = history.get("error")
            safe_error = str(err)[:80] if isinstance(err, str) and re.fullmatch(r"[a-z_]{1,80}", err) else "unknown_error"
            return {"available": False, "sent": True, "channel": channel,
                    "timestamp": sent_at, "reason": f"Slack history request failed ({safe_error})"}
        messages = history.get("messages")
        if isinstance(messages, list):
            replies = [item for item in messages if isinstance(item, dict)
                       and isinstance(item.get("user"), str)
                       and item.get("user") != bot_user and isinstance(item.get("text"), str)]
            if replies:
                answer = max(replies, key=lambda item: str(item.get("ts", "")))
                return {"available": True, "sent": True, "answered": True,
                        "channel": channel, "timestamp": sent_at,
                        "reply_timestamp": answer.get("ts"), "reply_user": answer.get("user"),
                        "reply": answer["text"][:10000]}
        remaining = deadline - time.monotonic()
        if remaining > 0:
            time.sleep(min(float(interval), remaining))
    return {"available": True, "sent": True, "answered": False, "timed_out": True,
            "channel": channel, "timestamp": sent_at,
            "message": "The request was sent; no human reply arrived before the wait timed out."}


def slack_family_read(args: dict[str, Any]) -> dict[str, Any]:
    channel = str(args.get("channel") or "").strip()
    identity = str(args.get("identity") or "auto").strip().casefold()
    limit = args.get("limit", 5)
    dry_run = bool(args.get("dry_run", False))
    if not _CHANNEL.fullmatch(channel):
        raise ValueError("channel must be a Slack channel ID or name")
    if identity not in {"auto", "user", "bot"}:
        raise ValueError("identity must be auto, user, or bot")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 1000:
        raise ValueError("limit must be an integer from 1 to 1000")
    selected = _family_token(identity)
    if selected is None:
        return {"available": False, "channel": channel,
                "reason": "Configure SLACK_USER_TOKEN or SLACK_BOT_TOKEN for the selected identity"}
    if dry_run:
        return {"available": True, "identity": selected[0], "channel": channel,
                "dry_run": True, "messages": [], "changed": False}
    try:
        response = _family_api(selected[1], "conversations.history",
                               {"channel": channel, "limit": limit, "inclusive": False})
    except RuntimeError as exc:
        return {"available": False, "identity": selected[0], "channel": channel, "reason": str(exc)}
    if response.get("ok") is not True:
        error = response.get("error")
        safe_error = str(error)[:80] if isinstance(error, str) and re.fullmatch(r"[a-z_]{1,80}", error) else "unknown_error"
        return {"available": False, "identity": selected[0], "channel": channel,
                "reason": f"Slack rejected the history request ({safe_error})"}
    messages = response.get("messages")
    if not isinstance(messages, list):
        return {"available": False, "identity": selected[0], "channel": channel,
                "reason": "Slack returned an invalid history response"}
    result_messages = [{"timestamp": item.get("ts"), "user": item.get("user"),
                        "text": str(item.get("text") or "")[:4000]}
                       for item in messages[:limit] if isinstance(item, dict)]
    return {"available": True, "identity": selected[0], "channel": channel,
            "messages": result_messages, "has_more": bool(response.get("has_more"))}


def bonsai_slack_last(args: dict[str, Any]) -> dict[str, Any]:
    """Read a bounded latest-message sample from the configured Slack identity."""
    channel = str(args.get("channel") or "").strip()
    if not _CHANNEL.fullmatch(channel):
        raise ValueError("channel must be a Slack channel ID or name")
    team = str(args.get("team") or "").strip()
    expect_name = str(args.get("expect_name") or "").strip()
    limit = args.get("limit", 1)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError("limit must be an integer from 1 to 100")
    if len(team) > 128 or len(expect_name) > 256:
        raise ValueError("team or expect_name exceeds its length limit")
    if bool(args.get("dry_run", False)):
        return {"available": True, "dry_run": True, "channel": channel,
                "team": team or None, "limit": limit, "messages": []}
    selected = _family_token("user") or _family_token("bot")
    if selected is None:
        return {"available": False, "channel": channel,
                "reason": "Configure SLACK_USER_TOKEN or SLACK_BOT_TOKEN for the active Slack workspace"}
    identity, token = selected
    try:
        auth = _family_api(token, "auth.test")
        if auth.get("ok") is not True:
            return {"available": False, "identity": identity, "channel": channel,
                    "reason": "Slack authentication check failed"}
        actual_team = str(auth.get("team_id") or auth.get("team") or "")
        if team and team.casefold() not in {actual_team.casefold(), str(auth.get("team") or "").casefold()}:
            return {"available": False, "identity": identity, "channel": channel,
                    "reason": "Active Slack identity does not match the requested team"}
        response = _family_api(token, "conversations.history", {"channel": channel, "limit": limit})
    except RuntimeError as exc:
        return {"available": False, "identity": identity, "channel": channel, "reason": str(exc)}
    if response.get("ok") is not True or not isinstance(response.get("messages"), list):
        error = response.get("error")
        safe_error = str(error)[:80] if isinstance(error, str) and re.fullmatch(r"[a-z_]{1,80}", error) else "unknown_error"
        return {"available": False, "identity": identity, "channel": channel,
                "reason": f"Slack history request failed ({safe_error})"}
    messages = []
    sender_cache: dict[str, str | None] = {}
    for item in response["messages"][:limit]:
        if not isinstance(item, dict):
            continue
        user_id = str(item.get("user") or "")
        sender = None
        if user_id and user_id not in sender_cache and len(sender_cache) < 20:
            try:
                profile = _family_api(token, "users.info", {"user": user_id})
            except RuntimeError:
                profile = {}
            user = profile.get("user") if isinstance(profile, dict) else None
            profile_data = user.get("profile") if isinstance(user, dict) else None
            sender = ((profile_data or {}).get("display_name") or (profile_data or {}).get("real_name")
                      or (user or {}).get("real_name") or (user or {}).get("name")) if isinstance(user, dict) else None
            sender_cache[user_id] = str(sender) if sender else None
        elif user_id:
            sender = sender_cache.get(user_id)
        text_value = str(item.get("text") or "")[:4000]
        messages.append({"timestamp": item.get("ts"), "user_id": user_id or None,
                         "sender": sender, "text": text_value})
    latest_sender = messages[0].get("sender") if messages else None
    return {"available": True, "identity": identity, "team": actual_team or None,
            "channel": channel, "messages": messages,
            "expected_name_matches": (not expect_name or str(latest_sender or "").casefold() == expect_name.casefold()),
            "has_more": bool(response.get("has_more"))}
