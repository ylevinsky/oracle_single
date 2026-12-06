from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path
from typing import Any

from github_cli_tools import _gh, _repo


_THREAD_ID = re.compile(r"^[A-Za-z0-9_+/=-]{8,512}$")


def _target(repo_value: str, pull_value: Any) -> tuple[str, str, str, str, int]:
    repo = _repo(str(repo_value).strip())
    parts = repo.split("/")
    if len(parts) == 3:
        host, owner, name = parts
    else:
        host, owner, name = "github.com", parts[0], parts[1]
    number = int(pull_value)
    if number < 1:
        raise ValueError("pull_number must be positive")
    return repo, host, owner, name, number


def _graphql(host: str, query: str, **variables: Any) -> tuple[dict[str, Any] | None, str | None]:
    command = ["api", "graphql", "--hostname", host, "-f", f"query={query}"]
    for key, value in variables.items():
        command.extend(["-F", f"{key}={value}"])
    code, output = _gh(command, timeout=120)
    if code:
        return None, output
    try:
        payload = json.loads(output)
    except (ValueError, TypeError):
        return None, "GitHub GraphQL returned invalid JSON"
    if payload.get("errors"):
        messages = [str(item.get("message", "GraphQL request failed")) for item in payload["errors"][:5]]
        return None, "; ".join(messages)[:1000]
    data = payload.get("data")
    if not isinstance(data, dict):
        return None, "GitHub GraphQL response has no data object"
    return data, None


def list_review_threads(args: dict[str, Any]) -> dict[str, Any]:
    repo, host, owner, name, number = _target(args["repo"], args["pull_number"])
    query = """query($owner:String!,$name:String!,$number:Int!){
      repository(owner:$owner,name:$name){nameWithOwner pullRequest(number:$number){
        number url title state
        reviewThreads(first:100){totalCount pageInfo{hasNextPage} nodes{
          id isResolved isOutdated path line originalLine
          comments(first:100){totalCount pageInfo{hasNextPage} nodes{
            author{login} body createdAt url
          }}
        }}
        reviews(first:100){totalCount pageInfo{hasNextPage} nodes{
          author{login} state submittedAt body url
        }}
      }}
    }"""
    data, error = _graphql(host, query, owner=owner, name=name, number=number)
    if error:
        return {"available": False, "repo": repo, "pull_number": number, "reason": error}
    repository = data.get("repository") or {}
    pull = repository.get("pullRequest")
    if not pull:
        return {"available": False, "repo": repo, "pull_number": number, "reason": "Pull request was not found"}
    thread_data = pull.get("reviewThreads") or {}
    review_data = pull.get("reviews") or {}
    preview_chars = max(0, min(int(args.get("comment_preview_chars", 500)), 2000))
    author_filter = str(args.get("review_author_contains") or "").strip().casefold()
    omit_comments = bool(args.get("omit_comments", False))
    threads = []
    for item in thread_data.get("nodes") or []:
        comments = item.get("comments") or {}
        comment_nodes = comments.get("nodes") or []
        if author_filter and not any(author_filter in str((c.get("author") or {}).get("login") or "").casefold()
                                     for c in comment_nodes):
            continue
        if args.get("unresolved_only", False) and item.get("isResolved"):
            continue
        row = {key: item.get(key) for key in ("id", "isResolved", "isOutdated", "path", "line", "originalLine")}
        row["comment_count"] = comments.get("totalCount", len(comment_nodes))
        row["comments_truncated"] = bool((comments.get("pageInfo") or {}).get("hasNextPage"))
        if not omit_comments:
            row["comments"] = [{"author": (comment.get("author") or {}).get("login"),
                                "body": str(comment.get("body") or "")[:preview_chars],
                                "createdAt": comment.get("createdAt"), "url": comment.get("url")}
                               for comment in comment_nodes]
        threads.append(row)
    reviews = []
    if args.get("include_reviews", True):
        for review in review_data.get("nodes") or []:
            reviews.append({"author": (review.get("author") or {}).get("login"),
                            "state": review.get("state"), "submittedAt": review.get("submittedAt"),
                            "body": str(review.get("body") or "")[:preview_chars], "url": review.get("url")})
    include_threads = bool(args.get("include_threads", True))
    return {"available": True, "repo": repository.get("nameWithOwner") or repo,
            "pull_number": number, "url": pull.get("url"), "title": pull.get("title"), "state": pull.get("state"),
            "threads": threads if include_threads else [], "thread_count": thread_data.get("totalCount", len(threads)),
            "reviews": reviews, "review_count": review_data.get("totalCount", len(reviews)),
            "truncated": bool((thread_data.get("pageInfo") or {}).get("hasNextPage")
                              or (review_data.get("pageInfo") or {}).get("hasNextPage"))}


def _thread_context(host: str, repo: str, owner: str, name: str, number: int, thread_id: str) -> tuple[bool, str | None]:
    query = """query($id:ID!){node(id:$id){... on PullRequestReviewThread{
      isResolved pullRequest{number repository{nameWithOwner}}
    }}}"""
    data, error = _graphql(host, query, id=thread_id)
    if error:
        return False, error
    thread = data.get("node")
    pull = (thread or {}).get("pullRequest") or {}
    actual_repo = (pull.get("repository") or {}).get("nameWithOwner", "")
    if not thread or not pull:
        return False, "Review thread was not found"
    if int(pull.get("number", -1)) != number or actual_repo.casefold() != f"{owner}/{name}".casefold():
        return False, "Review thread does not belong to the requested pull request"
    if thread.get("isResolved"):
        return False, "Review thread is already resolved"
    return True, None


def _reply(host: str, thread_id: str, body: str) -> tuple[dict[str, Any] | None, str | None]:
    query = """mutation($threadId:ID!,$body:String!){
      addPullRequestReviewThreadReply(input:{pullRequestReviewThreadId:$threadId,body:$body}){
        comment{id url createdAt}
      }
    }"""
    with tempfile.TemporaryDirectory(prefix="postgres_common_review_reply_") as directory:
        body_file = Path(directory) / "reply.md"
        body_file.write_text(body, encoding="utf-8", newline="")
        command = ["api", "graphql", "--hostname", host, "-f", f"query={query}", "-F", f"threadId={thread_id}",
                   "-F", f"body=@{body_file}"]
        code, output = _gh(command, timeout=120)
    if code:
        return None, output
    try:
        payload = json.loads(output)
    except (ValueError, TypeError):
        return None, "GitHub GraphQL returned invalid JSON after posting the reply"
    if payload.get("errors"):
        return None, "; ".join(str(item.get("message", "GraphQL request failed")) for item in payload["errors"][:5])[:1000]
    comment = ((payload.get("data") or {}).get("addPullRequestReviewThreadReply") or {}).get("comment")
    return (comment, None) if comment else (None, "GitHub did not return the posted review reply")


def _resolve(host: str, thread_id: str) -> tuple[bool, str | None]:
    query = """mutation($threadId:ID!){resolveReviewThread(input:{threadId:$threadId}){
      thread{id isResolved}
    }}"""
    data, error = _graphql(host, query, threadId=thread_id)
    if error:
        return False, error
    thread = ((data.get("resolveReviewThread") or {}).get("thread") or {})
    return bool(thread.get("isResolved")), None if thread.get("isResolved") else "GitHub did not resolve the review thread"


def reply_to_review_thread(args: dict[str, Any]) -> dict[str, Any]:
    repo, host, owner, name, number = _target(args["repo"], args["pull_number"])
    thread_id = str(args["thread_id"]).strip()
    body = str(args["body"])
    if not _THREAD_ID.fullmatch(thread_id):
        raise ValueError("thread_id must be a valid GraphQL node identifier")
    if not body.strip() or len(body) > 60000 or "\0" in body:
        raise ValueError("body must be non-empty, at most 60000 characters, and contain no NUL bytes")
    valid, error = _thread_context(host, repo, owner, name, number, thread_id)
    if not valid:
        return {"available": False, "replied": False, "resolved": False,
                "repo": repo, "pull_number": number, "reason": error}
    comment, error = _reply(host, thread_id, body)
    if error:
        return {"available": False, "replied": False,
                "repo": repo, "pull_number": number, "reason": error}
    return {"available": True, "replied": True, "resolved": False,
            "repo": repo, "pull_number": number, "thread_id": thread_id,
            "comment_url": (comment or {}).get("url")}


def resolve_review_thread(args: dict[str, Any]) -> dict[str, Any]:
    repo, host, owner, name, number = _target(args["repo"], args["pull_number"])
    thread_id = str(args["thread_id"]).strip()
    reply = str(args["reply"])
    if not _THREAD_ID.fullmatch(thread_id):
        raise ValueError("thread_id must be a valid GraphQL node identifier")
    if not reply.strip() or len(reply) > 60000 or "\0" in reply:
        raise ValueError("reply must be non-empty, at most 60000 characters, and contain no NUL bytes")
    valid, error = _thread_context(host, repo, owner, name, number, thread_id)
    if not valid:
        return {"available": False, "replied": False, "resolved": False, "repo": repo,
                "pull_number": number, "reason": error}
    comment, error = _reply(host, thread_id, reply)
    if error:
        return {"available": False, "replied": False, "resolved": False, "repo": repo,
                "pull_number": number, "reason": error}
    resolved, error = _resolve(host, thread_id)
    return {"available": not bool(error), "replied": True, "resolved": resolved, "repo": repo,
            "pull_number": number, "thread_id": thread_id, "comment_url": (comment or {}).get("url"),
            "resolution_error": error}
