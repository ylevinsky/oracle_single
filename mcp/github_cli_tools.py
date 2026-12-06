from __future__ import annotations

import json
import re
import shutil
import subprocess
import os
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit


_REPO = re.compile(r"^(?:[A-Za-z0-9.-]+/)?[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_PR_PATH = re.compile(r"^/([^/]+)/([^/]+)/pull/(\d+)(?:/.*)?/?$")
_RUN_PATH = re.compile(r"^/([^/]+)/([^/]+)/actions/runs/(\d+)(?:/jobs/(\d+))?/?$")
_BRANCH = re.compile(r"^[A-Za-z0-9_./-]{1,250}$")
_DB_PATH = re.compile(r"(?i)(?:^|/)(?:db|database|databases|migrations?|schema|alembic|prisma|drizzle|flyway|liquibase)(?:/|$)|\.(?:sql|ddl)$")


def _gh(args: list[str], timeout: int = 90) -> tuple[int, str]:
    executable = shutil.which("gh")
    if not executable:
        return -1, "GitHub CLI was not found"
    try:
        result = subprocess.run([executable, *args], shell=False, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=timeout, check=False,
                                env={**os.environ, "GH_PAGER": "cat", "NO_COLOR": "1"})
    except (OSError, subprocess.TimeoutExpired) as exc:
        return -1, type(exc).__name__
    if result.returncode:
        return result.returncode, "GitHub CLI request failed; output suppressed"
    from database_registry_tools import _redact
    from postgres_mcp import _sanitize_error

    return 0, _redact(_sanitize_error(result.stdout))


def _repo(value: str) -> str:
    if not _REPO.fullmatch(value):
        raise ValueError("repo must be OWNER/REPO or HOST/OWNER/REPO")
    return value


def _normalize_repo(value: str) -> str:
    parts=value.split("/")
    if len(parts)==3 and parts[0].casefold()=="github.com":
        return "/".join(parts[1:])
    return value if len(parts)==3 else f"github.com/{value}"


def _url_parts(value: str, pattern: re.Pattern[str]) -> tuple[str, tuple[str, ...]]:
    parsed = urlsplit(value)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.query or parsed.fragment):
        raise ValueError("URL must be a credential-free HTTPS GitHub pull request or Actions URL")
    match = pattern.fullmatch(parsed.path)
    if not match:
        raise ValueError("URL path does not match the required GitHub resource")
    host = parsed.hostname.lower()
    owner, name, *rest = match.groups()
    repo = f"{owner}/{name}" if host == "github.com" else f"{host}/{owner}/{name}"
    return repo, tuple(rest)


def get_pull_request_diff(args: dict[str, Any]) -> dict[str, Any]:
    url = str(args.get("url") or "").strip()
    repo_text = str(args.get("repo") or "").strip()
    number = args.get("pull_number")
    if not url and not repo_text:
        raise ValueError("provide url or repo")
    url_repo = None
    url_number = None
    if url:
        url_repo, values = _url_parts(url, _PR_PATH)
        url_number = int(values[0])
        if number is not None and int(number) != url_number:
            raise ValueError("pull_number does not match the URL")
    repo = _repo(repo_text) if repo_text else url_repo
    if url_repo and repo:
        normalized_repo = _normalize_repo(repo)
        if normalized_repo.casefold() != url_repo.casefold():
            raise ValueError("repo does not match the URL")
    identifier = url if url else str(int(number)) if number is not None else ""
    if not identifier:
        raise ValueError("pull_number is required when url is not provided")
    max_chars = max(1000, min(int(args.get("max_chars", 80000)), 200000))
    command = ["pr", "diff", identifier, "--color", "never"]
    if repo:
        command.extend(["--repo", repo])
    code, output = _gh(command, timeout=120)
    if code:
        return {"available": False, "exit_code": code, "reason": output}
    return {"available": True, "repo": repo, "pull_number": url_number or number,
            "diff": output[:max_chars], "truncated": len(output) > max_chars,
            "characters_returned": min(len(output), max_chars)}


def get_github_actions_job_log(args: dict[str, Any]) -> dict[str, Any]:
    url = str(args.get("url") or "").strip()
    repo_text = str(args.get("repo") or "").strip()
    job_id = args.get("job_id")
    run_id = None
    url_repo = None
    if url:
        url_repo, values = _url_parts(url, _RUN_PATH)
        run_id = values[0]
        if values[1]:
            if job_id is not None and str(job_id) != values[1]:
                raise ValueError("job_id does not match the URL")
            job_id = int(values[1])
    repo = _repo(repo_text) if repo_text else url_repo
    if url_repo and repo:
        normalized_repo = _normalize_repo(repo)
        if normalized_repo.casefold() != url_repo.casefold():
            raise ValueError("repo does not match the URL")
    if job_id is None:
        raise ValueError("job_id is required, either directly or in the URL")
    job_id = int(job_id)
    if job_id < 1:
        raise ValueError("job_id must be positive")
    if not repo and not run_id:
        raise ValueError("provide repo or a URL containing the repository and run ID")
    tail_lines = max(1, min(int(args.get("tail_lines", 200)), 2000))
    grep = str(args.get("grep") or "")
    if len(grep) > 512 or any(ord(char) < 32 for char in grep):
        raise ValueError("grep must be at most 512 printable characters")
    command = ["run", "view"]
    if run_id:
        command.append(run_id)
    command.extend(["--job", str(job_id), "--log"])
    if repo:
        command.extend(["--repo", repo])
    code, output = _gh(command, timeout=180)
    if code:
        return {"available": False, "exit_code": code, "reason": output,
                "repo": repo, "job_id": job_id}
    lines = output.splitlines()
    if grep:
        lines = [line for line in lines if grep.casefold() in line.casefold()]
    truncated = len(lines) > tail_lines
    lines = lines[-tail_lines:]
    logs = "\n".join(lines)
    if len(logs) > 200000:
        logs = logs[-200000:]
        truncated = True
    return {"available": True, "repo": repo, "run_id": run_id, "job_id": job_id,
            "grep": grep or None, "line_count": len(lines), "truncated": truncated, "logs": logs}


def _branch(value: str, name: str) -> str:
    if (not _BRANCH.fullmatch(value) or value.startswith("-") or value.endswith(("/", ".", ".lock"))
            or ".." in value or "//" in value or "@{" in value):
        raise ValueError(f"{name} must be a valid branch name")
    return value


def create_pull_request(args: dict[str, Any]) -> dict[str, Any]:
    repo = _repo(str(args["repo"]).strip())
    head = _branch(str(args["head"]).strip(), "head")
    base = _branch(str(args.get("base") or "").strip(), "base")
    title = str(args["title"]).strip()
    body = str(args.get("body") or "")
    if not title or len(title) > 256 or any(ord(char) < 32 for char in title):
        raise ValueError("title must be 1 to 256 printable characters")
    if len(body) > 30000 or "\0" in body:
        raise ValueError("body must be at most 30000 characters and contain no NUL bytes")
    command = ["pr", "create", "--repo", repo, "--head", head, "--base", base, "--title", title]
    if not args.get("confirm", False):
        return {"available": True, "changed": False, "confirm_required": True,
                "repo": repo, "head": head, "base": base, "title": title,
                "note": "The head branch must already be pushed; this operation does not push branches."}
    with tempfile.TemporaryDirectory(prefix="postgres_common_pr_") as directory:
        body_file = Path(directory) / "body.md"
        body_file.write_text(body, encoding="utf-8", newline="")
        code, output = _gh([*command, "--body-file", str(body_file)], timeout=120)
    if code:
        return {"available": False, "changed": False, "exit_code": code, "reason": output, "repo": repo}
    match = re.search(r"https://[^/\s]+/[^/\s]+/[^/\s]+/pull/\d+", output)
    return {"available": True, "changed": True, "repo": repo, "head": head, "base": base,
            "url": match.group(0) if match else None, "result": output[:1000] if not match else None}


def direct_squash_merge_pr(args: dict[str, Any]) -> dict[str, Any]:
    repo = _repo(str(args["repo"]).strip())
    pull_number = int(args["pull_number"])
    if pull_number < 1:
        raise ValueError("pull_number must be positive")
    command = ["pr", "merge", str(pull_number), "--repo", repo, "--squash", "--delete-branch"]
    if not args.get("confirm", False):
        return {"available": True, "changed": False, "confirm_required": True,
                "repo": repo, "pull_number": pull_number, "merge_method": "squash",
                "delete_remote_branch": True}
    code, output = _gh(command, timeout=180)
    if code:
        return {"available": False, "changed": False, "exit_code": code, "reason": output,
                "repo": repo, "pull_number": pull_number}
    return {"available": True, "changed": True, "repo": repo, "pull_number": pull_number,
            "merge_method": "squash", "delete_remote_branch": True, "result": output[:1000] or "accepted"}


def list_open_authored_prs(args: dict[str, Any]) -> dict[str, Any]:
    """List open PRs authored by the authenticated gh user, optionally by review state."""
    approved_only = bool(args.get("approved_only", False))
    not_approved_only = bool(args.get("not_approved_only", False))
    if approved_only and not_approved_only:
        raise ValueError("approved_only and not_approved_only cannot both be true")
    limit = max(1, min(int(args.get("limit", 100)), 500))
    repos = args.get("repos") or []
    owner = str(args.get("owner") or "").strip()
    if repos and owner:
        raise ValueError("provide repos or owner, not both")
    if repos:
        selected = sorted({_repo(str(value).strip()) for value in repos})
    elif owner:
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", owner):
            raise ValueError("owner must be a GitHub login or organization name")
        code, output = _gh(["repo", "list", owner, "--json", "nameWithOwner", "--limit", "100"])
        if code:
            return {"available": False, "exit_code": code, "reason": output, "owner": owner}
        try:
            selected = [str(row["nameWithOwner"]) for row in json.loads(output)]
        except (ValueError, TypeError, KeyError):
            return {"available": False, "reason": "GitHub CLI returned invalid repository JSON", "owner": owner}
    else:
        selected = [""]

    fields = "number,title,url,author,baseRefName,headRefName,reviewDecision,isDraft,updatedAt"
    results = []
    failures = []
    per_repo = max(1, min(limit, 100))
    for repo in selected[:100]:
        command = ["pr", "list", "--state", "open", "--author", "@me", "--limit", str(per_repo), "--json", fields]
        if repo:
            command.extend(["--repo", _repo(repo)])
        code, output = _gh(command)
        if code:
            failures.append({"repo": repo or None, "exit_code": code, "reason": output})
            continue
        try:
            rows = json.loads(output)
            if not isinstance(rows, list):
                raise ValueError
        except (ValueError, TypeError):
            failures.append({"repo": repo or None, "reason": "GitHub CLI returned invalid pull request JSON"})
            continue
        for row in rows:
            decision = str(row.get("reviewDecision") or "REVIEW_REQUIRED").upper()
            if approved_only and decision != "APPROVED":
                continue
            if not_approved_only and decision == "APPROVED":
                continue
            row["repo"] = repo or (row.get("url", "").split("/")[3] + "/" + row.get("url", "").split("/")[4]
                                   if len(row.get("url", "").split("/")) > 4 else None)
            results.append(row)
            if len(results) >= limit:
                break
        if len(results) >= limit:
            break
    return {"available": not failures or bool(results), "owner": owner or None,
            "repositories_checked": len(selected[:100]), "count": len(results), "pull_requests": results,
            "errors": failures, "truncated": len(results) >= limit or len(selected) > 100}


def post_pr_comment(args: dict[str, Any]) -> dict[str, Any]:
    repo = _repo(str(args["repo"]).strip())
    pull_number = int(args["pull_number"])
    body = str(args["body"])
    if pull_number < 1:
        raise ValueError("pull_number must be positive")
    if not body.strip() or len(body) > 60000 or "\0" in body:
        raise ValueError("body must be non-empty, at most 60000 characters, and contain no NUL bytes")
    with tempfile.TemporaryDirectory(prefix="postgres_common_pr_comment_") as directory:
        body_file = Path(directory) / "comment.md"
        body_file.write_text(body, encoding="utf-8", newline="")
        code, output = _gh(["pr", "comment", str(pull_number), "--repo", repo, "--body-file", str(body_file)], timeout=120)
    if code:
        return {"available": False, "posted": False, "exit_code": code, "reason": output,
                "repo": repo, "pull_number": pull_number}
    return {"available": True, "posted": True, "repo": repo, "pull_number": pull_number,
            "result": output[:1000] or "comment posted"}


def enable_pr_squash_auto_merge(args: dict[str, Any]) -> dict[str, Any]:
    repo = _repo(str(args["repo"]).strip())
    pull_number = int(args["pull_number"])
    if pull_number < 1:
        raise ValueError("pull_number must be positive")
    if not args.get("confirm", False):
        return {"available": True, "changed": False, "confirm_required": True,
                "repo": repo, "pull_number": pull_number, "merge_method": "squash"}
    code, output = _gh(["pr", "merge", str(pull_number), "--repo", repo, "--squash", "--auto"], timeout=180)
    if code:
        return {"available": False, "changed": False, "exit_code": code, "reason": output,
                "repo": repo, "pull_number": pull_number}
    return {"available": True, "changed": True, "repo": repo, "pull_number": pull_number,
            "merge_method": "squash", "auto_merge_requested": True,
            "result": output[:1000] or "GitHub accepted the auto-merge request"}


def list_open_prs_not_by_me(args: dict[str, Any]) -> dict[str, Any]:
    limit = max(1, min(int(args.get("limit", 50)), 500))
    repos = args.get("repos") or []
    owner = str(args.get("owner") or "").strip()
    if repos and owner:
        raise ValueError("provide repos or owner, not both")
    if repos:
        selected = sorted({_repo(str(value).strip()) for value in repos})
    elif owner:
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", owner):
            raise ValueError("owner must be a GitHub login or organization name")
        code, output = _gh(["repo", "list", owner, "--json", "nameWithOwner", "--limit", "100"])
        if code:
            return {"available": False, "exit_code": code, "reason": output, "owner": owner}
        try:
            selected = [str(row["nameWithOwner"]) for row in json.loads(output)]
        except (ValueError, TypeError, KeyError):
            return {"available": False, "reason": "GitHub CLI returned invalid repository JSON", "owner": owner}
    else:
        selected = [""]

    hosts = {item.split("/")[0] if len(item.split("/")) == 3 else "github.com" for item in selected}
    logins: dict[str, str] = {}
    for host in hosts:
        user_command = ["api", "user"]
        if host != "github.com":
            user_command.extend(["--hostname", host])
        user_command.extend(["--jq", ".login"])
        code, output = _gh(user_command)
        if code or not output.strip():
            return {"available": False, "exit_code": code, "reason": output or "Could not determine authenticated GitHub user",
                    "host": host}
        logins[host] = output.strip().casefold()

    include_drafts = bool(args.get("include_drafts", True))
    reviewer_only = bool(args.get("requested_reviewer_only", False))
    exclude_approved_by_me = bool(args.get("exclude_already_approved_by_me", True))
    exclude_approved = bool(args.get("exclude_already_approved", True))
    db_only = bool(args.get("db_only", False))
    fields = "number,title,url,author,isDraft,reviewDecision,latestReviews,files,headRefName,baseRefName,updatedAt"
    results: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    per_repo = max(1, min(limit, 100))
    for repo in selected[:100]:
        repo_parts = repo.split("/")
        host = repo_parts[0] if len(repo_parts) == 3 else "github.com"
        command = ["pr", "list", "--state", "open", "--limit", str(per_repo), "--json", fields]
        if repo:
            command.extend(["--repo", repo])
        if reviewer_only:
            command.extend(["--search", "review-requested:@me"])
        code, output = _gh(command)
        if code:
            errors.append({"repo": repo or None, "exit_code": code, "reason": output})
            continue
        try:
            rows = json.loads(output)
            if not isinstance(rows, list):
                raise ValueError
        except (ValueError, TypeError):
            errors.append({"repo": repo or None, "reason": "GitHub CLI returned invalid pull request JSON"})
            continue
        for row in rows:
            author = (row.get("author") or {}).get("login")
            if not author or str(author).casefold() == logins[host]:
                continue
            if not include_drafts and row.get("isDraft"):
                continue
            latest_reviews = row.get("latestReviews") or []
            if exclude_approved_by_me and any(
                str((review.get("author") or {}).get("login", "")).casefold() == logins[host]
                and str(review.get("state", "")).upper() == "APPROVED" for review in latest_reviews
            ):
                continue
            decision = str(row.get("reviewDecision") or "REVIEW_REQUIRED").upper()
            if exclude_approved and decision == "APPROVED":
                continue
            changed_files = row.get("files") or []
            file_paths = [str(item.get("path", "")) if isinstance(item, dict) else str(item)
                          for item in changed_files]
            if db_only and (not file_paths or not all(_DB_PATH.search(path.replace("\\", "/")) for path in file_paths)):
                continue
            row_repo = repo or (row.get("url", "").split("/")[3] + "/" + row.get("url", "").split("/")[4]
                                if len(row.get("url", "").split("/")) > 4 else None)
            results.append({"repo": row_repo, "number": row.get("number"), "title": row.get("title"),
                            "url": row.get("url"), "author": author, "isDraft": row.get("isDraft"),
                            "reviewDecision": row.get("reviewDecision"), "headRefName": row.get("headRefName"),
                            "baseRefName": row.get("baseRefName"), "updatedAt": row.get("updatedAt"),
                            "database_only_basis": "all changed paths match database naming or SQL extensions" if db_only else None})
            if len(results) >= limit:
                break
        if len(results) >= limit:
            break
    results.sort(key=lambda item: str(item.get("updatedAt") or ""), reverse=True)
    return {"available": not errors or bool(results), "owner": owner or None,
            "repositories_checked": len(selected[:100]), "count": len(results), "pull_requests": results,
            "errors": errors, "truncated": len(results) >= limit or len(selected) > 100}
