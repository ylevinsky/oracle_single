from __future__ import annotations

import hashlib
import time
from typing import Any, Callable


def run_confluence_rag_sync(args: dict[str, Any], connect: Callable[[], Any],
                            tenant: str, ingest: Callable[[dict[str, Any]], dict[str, Any]]) -> dict[str, Any]:
    root_id = str(args.get("root_page_id") or "").strip()
    if not root_id.isdecimal() or len(root_id) > 32:
        raise ValueError("root_page_id must contain 1 to 32 decimal digits")
    timeout = args.get("timeout_s", 3600)
    if isinstance(timeout, bool) or not isinstance(timeout, int) or not 1 <= timeout <= 7200:
        raise ValueError("timeout_s must be an integer from 1 through 7200")
    dry_run = bool(args.get("dry_run", False))
    full = bool(args.get("full", False))
    deadline = time.monotonic() + timeout

    from confluence_tools import confluence_read_page

    queue = [root_id]
    seen: set[str] = set()
    pages: list[dict[str, Any]] = []
    crawl_errors: list[dict[str, str]] = []
    while queue and len(seen) < 2000:
        if time.monotonic() >= deadline:
            return {"available": False, "timed_out": True, "root_page_id": root_id,
                    "pages_found": len(pages), "errors": crawl_errors[-50:]}
        page_id = queue.pop(0)
        if page_id in seen:
            continue
        seen.add(page_id)
        summary = confluence_read_page({"page_id": page_id, "include_body": False,
                                        "include_children": True, "max_chars": 1})
        if not summary.get("available"):
            crawl_errors.append({"page_id": page_id, "reason": str(summary.get("reason") or "page read failed")[:300]})
            continue
        children = summary.get("children") if isinstance(summary.get("children"), list) else []
        queue.extend(str(row["id"]) for row in children
                     if isinstance(row, dict) and str(row.get("id", "")).isdecimal()
                     and str(row["id"]) not in seen)
        pages.append({"page_id": page_id, "title": str(summary.get("title") or "")[:500],
                      "version": summary.get("version"), "url": summary.get("url")})
        if summary.get("children_truncated"):
            crawl_errors.append({"page_id": page_id,
                                 "reason": "child listing was truncated at the Confluence API page limit"})
    if queue:
        crawl_errors.append({"page_id": root_id, "reason": "page traversal reached the 2000-page safety limit"})
    if dry_run:
        result = {"available": not crawl_errors, "dry_run": True, "root_page_id": root_id,
                  "pages_found": len(pages), "pages": pages[:200],
                  "pages_truncated": len(pages) > 200, "errors": crawl_errors[-50:]}
        return result

    ingested = 0
    unchanged = 0
    errors = list(crawl_errors)
    for page in pages:
        if time.monotonic() >= deadline:
            return {"available": False, "timed_out": True, "root_page_id": root_id,
                    "pages_found": len(pages), "ingested": ingested,
                    "unchanged": unchanged, "errors": errors[-100:]}
        page_id = page["page_id"]
        detail = confluence_read_page({"page_id": page_id, "include_body": True,
                                       "include_children": False, "max_chars": 100000})
        if not detail.get("available"):
            errors.append({"page_id": page_id, "reason": str(detail.get("reason") or "page content read failed")[:300]})
            continue
        body = str(detail.get("body") or "").strip()
        if not body:
            errors.append({"page_id": page_id, "reason": "page has no indexable body text"})
            continue
        digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
        source = f"confluence:{page_id}"
        with connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT id, metadata->>'content_sha256' FROM public.documents "
                           "WHERE tenant_id=%s::uuid AND source=%s AND status='active'",
                           (tenant, source))
            existing = cursor.fetchall()
        if not full and any(row[1] == digest for row in existing):
            unchanged += 1
            continue
        metadata = {"confluence_page_id": page_id, "confluence_version": detail.get("version"),
                    "content_sha256": digest, "url": detail.get("url"),
                    "root_page_id": root_id}
        try:
            ingest({"source": source, "title": detail.get("title"), "content": body,
                    "metadata": metadata, "tenant_id": tenant})
            old_ids = [row[0] for row in existing]
            if old_ids:
                with connect() as connection, connection.cursor() as cursor:
                    cursor.execute("UPDATE public.documents SET status='archived' "
                                   "WHERE tenant_id=%s::uuid AND id=ANY(%s::uuid[]) AND status='active'",
                                   (tenant, old_ids))
            ingested += 1
        except Exception as exc:
            errors.append({"page_id": page_id, "reason": type(exc).__name__})
    return {"available": not errors, "dry_run": False, "root_page_id": root_id,
            "pages_found": len(pages), "ingested": ingested, "unchanged": unchanged,
            "errors": errors[-100:], "errors_truncated": len(errors) > 100}
