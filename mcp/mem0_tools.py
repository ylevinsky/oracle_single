from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import urlsplit


_TIMEOUT_SECONDS = 30
_MAX_RESPONSE_BYTES = 2 * 1024 * 1024


def _endpoint(path: str) -> tuple[str, dict[str, str]]:
    base = (os.environ.get("MEM0_HOST") or os.environ.get("MEM0_BASE_URL") or "").strip().rstrip("/")
    if not base:
        raise ValueError("Set MEM0_HOST or MEM0_BASE_URL to configure the Mem0 OSS backend")
    parsed = urlsplit(base)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Mem0 base URL must be an HTTP(S) origin or base path without credentials, query, or fragment")
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    api_key = os.environ.get("MEM0_API_KEY")
    if api_key:
        headers["X-API-Key"] = api_key
    return base + path, headers


def _post(path: str, payload: dict[str, Any]) -> dict[str, Any]:
    url, headers = _endpoint(path)
    request = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS) as response:
            body = response.read(_MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Mem0 request failed with HTTP {exc.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"Mem0 request failed ({type(exc).__name__})") from None
    if len(body) > _MAX_RESPONSE_BYTES:
        raise RuntimeError("Mem0 response exceeded the 2 MiB limit")
    try:
        result = json.loads(body.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError):
        raise RuntimeError("Mem0 returned an invalid JSON response") from None
    if not isinstance(result, dict):
        raise RuntimeError("Mem0 response must be a JSON object")
    return result


def mem0_add(args: dict[str, Any]) -> dict[str, Any]:
    data = args["data"]
    messages = data if isinstance(data, list) else [{"role": "user", "content": data}]
    payload: dict[str, Any] = {"messages": messages, "infer": bool(args.get("infer", True))}
    for key in ("user_id", "app_id", "type"):
        if args.get(key) is not None:
            payload[key] = args[key]
    if args.get("metadata") is not None:
        payload["metadata"] = args["metadata"]
    return _post("/memories", payload)


def mem0_search(args: dict[str, Any]) -> dict[str, Any]:
    query = str(args.get("query") or args.get("question") or "").strip()
    queries = args.get("queries") or []
    if not isinstance(queries, list) or any(not isinstance(item, str) for item in queries):
        raise ValueError("queries must be an array of strings")
    terms = list(dict.fromkeys(item.strip() for item in ([*queries, query] if query else queries) if item.strip()))
    if not terms:
        raise ValueError("provide query, question, or at least one non-empty query")
    limit = max(1, min(int(args.get("limit", args.get("top_n", 10))), 1000))
    threshold = float(args.get("threshold", 0.3))
    if not 0 <= threshold <= 1:
        raise ValueError("threshold must be between 0 and 1")
    scope = {key: args[key] for key in ("user_id", "app_id") if args.get(key) is not None}
    if args.get("type") is not None:
        scope["type"] = args["type"]
    rows: dict[str, dict[str, Any]] = {}
    anonymous: list[dict[str, Any]] = []
    for term in terms:
        payload: dict[str, Any] = {"query": term, "limit": limit, "top_k": limit,
                                   "threshold": threshold, "rerank": bool(args.get("rerank", False))}
        payload.update(scope)
        response = _post("/search", payload)
        result_items = response.get("results", response.get("memories", []))
        if not isinstance(result_items, list):
            raise RuntimeError("Mem0 search response does not contain a results array")
        for item in result_items:
            if not isinstance(item, dict):
                continue
            memory_id = item.get("id")
            if memory_id is None:
                anonymous.append(item)
                continue
            key = str(memory_id)
            current = rows.get(key)
            if current is None or float(item.get("score", 0) or 0) > float(current.get("score", 0) or 0):
                rows[key] = item
    results = sorted([*rows.values(), *anonymous], key=lambda item: float(item.get("score", 0) or 0), reverse=True)[:limit]
    return {"results": results, "queries": terms, "count": len(results)}


def run(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name == "mem0_add":
        return mem0_add(args)
    if name == "mem0_search":
        return mem0_search(args)
    raise NotImplementedError(name)
