from __future__ import annotations

import json
import os
import re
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
