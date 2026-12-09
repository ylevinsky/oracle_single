from __future__ import annotations

import json
import re
import shutil
import subprocess
import os
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit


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


def request_pr_approvals(args: dict[str, Any]) -> dict[str, Any]:
    """Post a Slack digest of open pull requests that still need approval."""
    import datetime

    raw_repos = args.get("repos")
    if raw_repos is None:
        raw_repos = [item.strip() for item in os.environ.get("POSTGRES_COMMON_REVIEW_REPOS", "").split(",")
                     if item.strip()]
    if not isinstance(raw_repos, list) or not 1 <= len(raw_repos) <= 20:
        return {"available": False, "reason": "Provide repos or configure POSTGRES_COMMON_REVIEW_REPOS"}
    repos = list(dict.fromkeys(_repo(str(item).strip()) for item in raw_repos))
    limit = args.get("limit", 100)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 1000:
        raise ValueError("limit must be an integer from 1 through 1000")
    since = None
    logical_date = args.get("logical_date")
    if logical_date is not None:
        if not isinstance(logical_date, str):
            raise ValueError("logical_date must be an ISO date")
        try:
            since = datetime.date.fromisoformat(logical_date)
        except ValueError:
            raise ValueError("logical_date must be an ISO date") from None
    channel = str(args.get("channel") or os.environ.get("SLACK_DEFAULT_CHANNEL", "")).strip()
    if not channel:
        return {"available": False, "reason": "Provide channel or configure SLACK_DEFAULT_CHANNEL"}

    requests = []
    errors = []
    for repo in repos:
        code, output = _gh(["pr", "list", "--repo", repo, "--state", "open",
                            "--json", "number,title,url,reviewDecision,updatedAt,reviewRequests",
                            "--limit", str(limit)])
        if code:
            errors.append({"repo": repo, "reason": output[:300]})
            continue
        try:
            pull_requests = json.loads(output)
        except ValueError:
            errors.append({"repo": repo, "reason": "GitHub returned invalid pull request JSON"})
            continue
        if not isinstance(pull_requests, list):
            errors.append({"repo": repo, "reason": "GitHub returned an unexpected pull request list"})
            continue
        for pr in pull_requests:
            if not isinstance(pr, dict) or str(pr.get("reviewDecision") or "").upper() == "APPROVED":
                continue
            updated = str(pr.get("updatedAt") or "")
            if since:
                try:
                    if datetime.date.fromisoformat(updated[:10]) < since:
                        continue
                except ValueError:
                    continue
            url = str(pr.get("url") or "")
            parsed = urlsplit(url)
            if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
                continue
            review_requests = pr.get("reviewRequests")
            requests.append({"repo": repo, "number": pr.get("number"),
                             "title": str(pr.get("title") or "")[:250], "url": url,
                             "review_decision": pr.get("reviewDecision") or "REVIEW_REQUIRED",
                             "review_requests": [str(item.get("login") or item.get("name") or "")
                                                 for item in review_requests if isinstance(item, dict)]
                             if isinstance(review_requests, list) else []})
    requests = requests[:limit]
    if errors and not requests:
        return {"available": False, "requests": [], "errors": errors}
    if not requests:
        return {"available": not errors, "sent": False, "request_count": 0,
                "errors": errors, "message": "No open pull requests require approval for the selected date."}
    lines = ["Review requested for these open pull requests:"]
    for pr in requests:
        reviewers = ", ".join(pr["review_requests"])
        suffix = f" (requested: {reviewers})" if reviewers else ""
        lines.append(f"• <{pr['url']}|{pr['repo']}#{pr['number']}> — {pr['title']}{suffix}")
    from slack_tools import slack_bot_send_message

    dry_run = bool(args.get("dry_run", False))
    slack = slack_bot_send_message({"channel": channel, "text": "\n".join(lines), "dry_run": dry_run})
    return {"available": bool(slack.get("available", False)), "sent": bool(slack.get("sent", False)),
            "dry_run": dry_run, "channel": channel, "request_count": len(requests),
            "requests": requests, "errors": errors, "slack": slack}


def delete_merged_pr_branch(args: dict[str,Any]) -> dict[str,Any]:
    repo=_repo(str(args.get("repo") or "").strip())
    number=args.get("pr_number")
    if not isinstance(number,int) or isinstance(number,bool) or number<1:
        raise ValueError("pr_number must be a positive integer")
    authors=args.get("authors") or []
    if not isinstance(authors,list) or len(authors)>100 or any(
            not isinstance(item,str) or not re.fullmatch(r"[A-Za-z0-9-]{1,39}",item) for item in authors):
        raise ValueError("authors must contain GitHub login names")
    details_code,details_text=_gh(["pr","view",str(number),"--repo",repo,
        "--json","state,mergedAt,headRefName,headRefOid,headRepository,headRepositoryOwner,baseRefName,author"])
    if details_code:
        return {"available":False,"repo":repo,"pr_number":number,"reason":details_text}
    try: details=json.loads(details_text)
    except ValueError: return {"available":False,"repo":repo,"pr_number":number,"reason":"GitHub returned invalid pull request JSON"}
    if not isinstance(details,dict):
        return {"available":False,"repo":repo,"pr_number":number,"reason":"GitHub returned an unexpected pull request"}
    state=str(details.get("state") or "").upper()
    if state!="MERGED" or not details.get("mergedAt"):
        return {"available":False,"repo":repo,"pr_number":number,"reason":"pull request is not merged"}
    branch=str(details.get("headRefName") or "")
    head_sha=str(details.get("headRefOid") or "")
    head_repo=details.get("headRepository")
    if not isinstance(head_repo,dict) or not head_repo.get("nameWithOwner"):
        return {"available":True,"repo":repo,"pr_number":number,"branch":branch,
                "deleted":False,"reason":"source branch repository is already unavailable"}
    source_repo=_repo(str(head_repo["nameWithOwner"]))
    if not re.fullmatch(_BRANCH,branch) or branch.startswith("-") or ".." in branch or "//" in branch:
        raise ValueError("GitHub returned an invalid source branch name")
    author_obj=details.get("author") if isinstance(details.get("author"),dict) else {}
    author=str(author_obj.get("login") or "")
    if authors and author.casefold() not in {item.casefold() for item in authors}:
        return {"available":False,"repo":repo,"pr_number":number,"branch":branch,
                "reason":"pull request author is not in the allowed authors list"}
    parts=repo.split("/")
    host=parts[0] if len(parts)==3 else "github.com"
    base_ref=str(details.get("baseRefName") or "")
    head_owner=details.get("headRepositoryOwner") if isinstance(details.get("headRepositoryOwner"),dict) else {}
    compare_head=str(head_owner.get("login") or "")+":"+branch
    compare_path=(f"repos/{'/'.join(parts[-2:])}/compare/"
                  f"{quote(base_ref,safe='')}...{quote(compare_head,safe=':')}")
    compare_args=["api"]
    if host!="github.com": compare_args.extend(["--hostname",host])
    compare_args.append(compare_path)
    compare_code,compare_text=_gh(compare_args)
    if compare_code:
        return {"available":False,"repo":repo,"pr_number":number,"branch":branch,"reason":compare_text}
    try: comparison=json.loads(compare_text)
    except ValueError: return {"available":False,"repo":repo,"pr_number":number,"branch":branch,
                               "reason":"GitHub returned invalid comparison JSON"}
    ahead=int(comparison.get("ahead_by",0)) if isinstance(comparison,dict) else 0
    behind=int(comparison.get("behind_by",0)) if isinstance(comparison,dict) else 0
    divergent=ahead>0
    result={"available":True,"repo":repo,"source_repo":source_repo,"pr_number":number,"branch":branch,
            "author":author,"head_sha":head_sha,"merged":True,"ahead_by":ahead,"behind_by":behind,
            "divergent":divergent,"would_delete":not divergent or bool(args.get("allow_divergent",False)),
            "deleted":False,"dry_run":bool(args.get("dry_run",True))}
    if divergent and not args.get("allow_divergent",False):
        result["reason"]="source branch has commits not contained in the target branch"
        return result
    if bool(args.get("dry_run",True)) or not bool(args.get("confirm",False)):
        result["confirm_required"]=not bool(args.get("confirm",False))
        return result
    current_code,current_text=_gh(["pr","view",str(number),"--repo",repo,
        "--json","state,mergedAt,headRefName,headRefOid,headRepository"])
    if current_code:
        result.update({"available":False,"reason":"could not recheck source branch identity before deletion"})
        return result
    try: current=json.loads(current_text)
    except ValueError:
        result.update({"available":False,"reason":"could not recheck source branch identity before deletion"})
        return result
    current_repo=current.get("headRepository") if isinstance(current,dict) else {}
    if (not isinstance(current,dict) or str(current.get("state") or "").upper()!="MERGED"
            or current.get("headRefName")!=branch or current.get("headRefOid")!=head_sha
            or not isinstance(current_repo,dict) or current_repo.get("nameWithOwner")!=head_repo.get("nameWithOwner")):
        result.update({"available":False,"reason":"pull request or source branch identity changed; deletion canceled"})
        return result
    delete_path=f"repos/{'/'.join(source_repo.split('/')[-2:])}/git/refs/heads/{quote(branch,safe='')}"
    delete_args=["api","--method","DELETE"]
    if host!="github.com": delete_args.extend(["--hostname",host])
    delete_args.append(delete_path)
    deleted_code,deleted_text=_gh(delete_args)
    if deleted_code:
        result.update({"available":False,"reason":deleted_text or "GitHub branch deletion failed"})
        return result
    result.update({"deleted":True,"would_delete":True,"dry_run":False})
    return result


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


def list_approved_unmerged_or_unapplied_prs(args: dict[str, Any]) -> dict[str, Any]:
    """Find approved pull requests that remain open or lack deployment evidence."""
    from datetime import date, timedelta

    try:
        days = int(args.get("days", 14))
        limit = int(args.get("limit", 50))
    except (TypeError, ValueError):
        raise ValueError("days and limit must be integers") from None
    if isinstance(args.get("days", 14), bool) or not 1 <= days <= 3650:
        raise ValueError("days must be between 1 and 3650")
    if isinstance(args.get("limit", 50), bool) or not 1 <= limit <= 500:
        raise ValueError("limit must be between 1 and 500")
    repos = args.get("repos") or []
    if not isinstance(repos, list) or len(repos) > 100:
        raise ValueError("repos must be a list containing at most 100 repositories")
    selected = sorted({_repo(str(value).strip()) for value in repos}) if repos else []
    if not selected:
        code, output = _gh(["repo", "list", "--json", "nameWithOwner", "--limit", "100"])
        if code:
            return {"available": False, "exit_code": code, "reason": output}
        try:
            listed = json.loads(output)
            selected = [str(row["nameWithOwner"]) for row in listed if row.get("nameWithOwner")]
        except (ValueError, TypeError, KeyError, AttributeError):
            return {"available": False, "reason": "GitHub CLI returned invalid repository JSON"}

    cutoff = (date.today() - timedelta(days=days)).isoformat()
    fields = "number,title,url,author,baseRefName,headRefName,reviewDecision,isDraft,state,mergedAt,updatedAt"
    pending = []
    failures = []
    truncated = len(selected) > 100
    for repo in selected[:100]:
        code, output = _gh(["pr", "list", "--repo", repo, "--state", "all", "--search",
                            f"review:approved updated:>={cutoff}", "--limit", str(min(limit, 100)),
                            "--json", fields])
        if code:
            failures.append({"repo": repo, "exit_code": code, "reason": output})
            continue
        try:
            rows = json.loads(output)
            if not isinstance(rows, list):
                raise ValueError
        except (ValueError, TypeError):
            failures.append({"repo": repo, "reason": "GitHub CLI returned invalid pull request JSON"})
            continue
        for row in rows:
            if str(row.get("reviewDecision") or "").upper() != "APPROVED":
                continue
            merged = bool(row.get("mergedAt")) or str(row.get("state") or "").upper() == "MERGED"
            row["repo"] = repo
            row["deployment_status"] = "unverified" if merged else "not_merged"
            pending.append(row)
            if len(pending) >= limit:
                truncated = True
                break
        if len(pending) >= limit:
            break
    return {"available": not failures or bool(pending), "since": cutoff,
            "repositories_checked": len(selected[:100]), "count": len(pending),
            "pull_requests": pending, "errors": failures, "truncated": truncated}


def list_merged_undeployed_prs(args: dict[str, Any]) -> dict[str, Any]:
    """List recent merged PRs whose merge commits are absent from a deployed ref."""
    from datetime import date, timedelta

    repo = _repo(str(args.get("repo") or "").strip())
    deployed_ref = str(args.get("deployed_ref") or "").strip()
    if not _BRANCH.fullmatch(deployed_ref):
        raise ValueError("deployed_ref must be a branch, tag, or commit reference")
    try:
        days = int(args.get("days", 14))
        limit = int(args.get("limit", 100))
    except (TypeError, ValueError):
        raise ValueError("days and limit must be integers") from None
    if isinstance(args.get("days", 14), bool) or not 1 <= days <= 3650:
        raise ValueError("days must be between 1 and 3650")
    if isinstance(args.get("limit", 100), bool) or not 1 <= limit <= 500:
        raise ValueError("limit must be between 1 and 500")
    if repo.count("/") != 1:
        raise ValueError("repo must be OWNER/REPO for deployed-ref comparison")

    cutoff = (date.today() - timedelta(days=days)).isoformat()
    fields = "number,title,url,mergedAt,baseRefName,headRefName,mergeCommit"
    code, output = _gh(["pr", "list", "--repo", repo, "--state", "merged",
                        "--search", f"merged:>={cutoff}", "--limit", str(limit), "--json", fields])
    if code:
        return {"available": False, "repo": repo, "deployed_ref": deployed_ref,
                "exit_code": code, "reason": output}
    try:
        pulls = json.loads(output)
        if not isinstance(pulls, list):
            raise ValueError
    except (ValueError, TypeError):
        return {"available": False, "repo": repo, "deployed_ref": deployed_ref,
                "reason": "GitHub CLI returned invalid pull request JSON"}

    undeployed = []
    failures = []
    for pull in pulls:
        merge_commit = pull.get("mergeCommit") or {}
        oid = str(merge_commit.get("oid") or "")
        if not re.fullmatch(r"[0-9a-fA-F]{40,64}", oid):
            failures.append({"number": pull.get("number"), "reason": "merge commit is missing or invalid"})
            continue
        compare_path = f"repos/{repo}/compare/{oid}...{deployed_ref}"
        compare_code, compare_output = _gh(["api", compare_path, "--jq", ".status"])
        if compare_code:
            failures.append({"number": pull.get("number"), "merge_commit": oid, "reason": compare_output})
            continue
        status = compare_output.strip().lower()
        if status not in {"ahead", "identical", "behind", "diverged"}:
            failures.append({"number": pull.get("number"), "merge_commit": oid,
                             "reason": "GitHub returned an unknown deployed-ref comparison"})
            continue
        if status in {"behind", "diverged"}:
            undeployed.append({"number": pull.get("number"), "title": pull.get("title"),
                               "url": pull.get("url"), "merged_at": pull.get("mergedAt"),
                               "base_ref": pull.get("baseRefName"), "head_ref": pull.get("headRefName"),
                               "merge_commit": oid, "deployed_ref_status": status})
    return {"available": True, "repo": repo, "deployed_ref": deployed_ref,
            "since": cutoff, "scanned": len(pulls), "undeployed_count": len(undeployed),
            "undeployed": undeployed, "failures": failures}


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


def approve_other_authors_prs(args: dict[str, Any]) -> dict[str, Any]:
    """Select eligible open PRs and approve them only after explicit confirmation."""
    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    comment = str(args.get("comment") or "")
    if len(comment) > 60000 or "\0" in comment:
        raise ValueError("comment must be at most 60000 characters and contain no NUL bytes")
    candidates = list_open_prs_not_by_me({
        "owner": args.get("owner"), "repos": args.get("repos"),
        "limit": args.get("limit", 50),
        "requested_reviewer_only": args.get("requested_reviewer_only", False),
        "exclude_already_approved_by_me": args.get("exclude_already_approved_by_me", True),
        "exclude_already_approved": args.get("exclude_already_approved", True),
        "db_only": args.get("db_only", True), "include_drafts": False,
    })
    pull_requests = candidates.get("pull_requests", [])
    result = {**candidates, "dry_run": dry_run, "confirmed": confirm,
              "approved": [], "approval_results": []}
    if candidates.get("errors"):
        result["partial_scan"] = True
        result["confirmation_required"] = "Resolve repository scan errors and rerun before submitting approvals."
        return result
    if dry_run or not confirm:
        result["confirmation_required"] = "Set dry_run=false and confirm=true to submit approvals."
        return result
    for pull in pull_requests:
        repo, number = pull.get("repo"), pull.get("number")
        if not isinstance(repo, str) or not isinstance(number, int) or isinstance(number, bool) or number < 1:
            result["approval_results"].append({"repo": repo, "number": number, "approved": False,
                                                "reason": "GitHub returned an invalid pull request identity"})
            continue
        command = ["pr", "review", str(number), "--repo", _repo(repo), "--approve"]
        if comment.strip():
            command.extend(["--body", comment])
        code, output = _gh(command, timeout=120)
        row = {"repo": repo, "number": number, "approved": code == 0,
               "result": output[:1000] if code == 0 else None,
               "reason": output if code else None}
        result["approval_results"].append(row)
        if code == 0:
            result["approved"].append({"repo": repo, "number": number})
    return result
