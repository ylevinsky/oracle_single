from __future__ import annotations

import json
import os
import re
import secrets
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


_PRESENTATION_ID = re.compile(r"[A-Za-z0-9_-]{10,256}\Z")


def _token() -> str:
    return next((os.environ[name].strip() for name in
                 ("GOOGLE_OAUTH_ACCESS_TOKEN", "GOOGLE_ACCESS_TOKEN")
                 if os.environ.get(name, "").strip()), "")


def _slides_api(method: str, url: str, token: str,
                payload: dict[str, Any] | None = None) -> dict[str, Any]:
    encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    request = Request(url, data=encoded,
                      headers={"Authorization": f"Bearer {token}",
                               "Accept": "application/json",
                               "Content-Type": "application/json",
                               "User-Agent": "postgres-common-mcp/1"}, method=method)
    try:
        with urlopen(request, timeout=30) as response:
            raw = response.read(5 * 1024 * 1024 + 1)
    except HTTPError as exc:
        return {"_error": f"Google Slides rejected the request (HTTP {exc.code})"}
    except (URLError, TimeoutError, OSError) as exc:
        return {"_error": f"Google Slides request failed ({type(exc).__name__})"}
    if len(raw) > 5 * 1024 * 1024:
        return {"_error": "Google Slides response exceeded 5 MiB"}
    try:
        result = json.loads(raw.decode("utf-8"))
    except (UnicodeError, ValueError):
        return {"_error": "Google Slides returned invalid JSON"}
    if not isinstance(result, dict):
        return {"_error": "Google Slides returned an unexpected response"}
    return result


def google_slides_get(args: dict[str, Any]) -> dict[str, Any]:
    presentation_id = args.get("presentation_id")
    if not isinstance(presentation_id, str) or not _PRESENTATION_ID.fullmatch(presentation_id):
        raise ValueError("presentation_id must be a valid Google Slides presentation ID")
    token = _token()
    if not token:
        return {"available": False, "presentation_id": presentation_id,
                "reason": "Set GOOGLE_OAUTH_ACCESS_TOKEN to read Google Slides"}
    url = "https://slides.googleapis.com/v1/presentations/" + quote(presentation_id, safe="")
    request = Request(url, headers={"Authorization": f"Bearer {token}",
                                    "Accept": "application/json",
                                    "User-Agent": "postgres-common-mcp/1"})
    try:
        with urlopen(request, timeout=30) as response:
            raw = response.read(5 * 1024 * 1024 + 1)
    except HTTPError as exc:
        return {"available": False, "presentation_id": presentation_id,
                "status_code": exc.code, "reason": "Google Slides rejected the read request"}
    except (URLError, TimeoutError, OSError) as exc:
        return {"available": False, "presentation_id": presentation_id,
                "reason": f"Google Slides request failed ({type(exc).__name__})"}
    if len(raw) > 5 * 1024 * 1024:
        return {"available": False, "presentation_id": presentation_id,
                "reason": "Google Slides response exceeded 5 MiB"}
    try:
        presentation = json.loads(raw.decode("utf-8"))
    except (UnicodeError, ValueError):
        return {"available": False, "presentation_id": presentation_id,
                "reason": "Google Slides returned invalid JSON"}
    if not isinstance(presentation, dict):
        return {"available": False, "presentation_id": presentation_id,
                "reason": "Google Slides returned an unexpected presentation object"}

    slides = presentation.get("slides")
    if not isinstance(slides, list):
        return {"available": False, "presentation_id": presentation_id,
                "reason": "Google Slides response did not contain a slides list"}
    result_slides = []
    for slide in slides[:500]:
        if not isinstance(slide, dict):
            continue
        elements = []
        for element in slide.get("pageElements", []) if isinstance(slide.get("pageElements"), list) else []:
            if not isinstance(element, dict):
                continue
            shape = element.get("shape")
            if isinstance(shape, dict):
                text_obj = shape.get("text")
                text_elements = text_obj.get("textElements", []) if isinstance(text_obj, dict) else []
                text = "".join(item.get("textRun", {}).get("content", "")
                               for item in text_elements if isinstance(item, dict)
                               and isinstance(item.get("textRun"), dict)
                               and isinstance(item["textRun"].get("content"), str))
                if text:
                    elements.append({"object_id": element.get("objectId"), "text": text[:20000]})
        slide_text = "\n".join(item["text"] for item in elements)
        result_slides.append({"slide_id": slide.get("objectId"), "text": slide_text[:50000],
                              "elements": elements[:200]})
    return {"available": True, "presentation_id": presentation_id,
            "title": str(presentation.get("title") or "")[:1000],
            "revision_id": presentation.get("revisionId"),
            "slide_count": len(slides), "slides": result_slides,
            "slides_truncated": len(slides) > 500}


def google_slides_create(args: dict[str, Any]) -> dict[str, Any]:
    title = str(args.get("title") or "Untitled presentation").strip()
    if not title or len(title) > 250:
        raise ValueError("title must contain 1 to 250 characters")
    token = _token()
    if not token:
        return {"available": False, "reason": "Set GOOGLE_OAUTH_ACCESS_TOKEN to create Google Slides"}
    result = _slides_api("POST", "https://slides.googleapis.com/v1/presentations", token,
                         {"title": title})
    if result.get("_error"):
        return {"available": False, "reason": result["_error"]}
    presentation_id = result.get("presentationId")
    if not isinstance(presentation_id, str) or not _PRESENTATION_ID.fullmatch(presentation_id):
        return {"available": False, "reason": "Google Slides returned no valid presentation ID"}
    return {"available": True, "presentation_id": presentation_id,
            "title": str(result.get("title") or title),
            "url": f"https://docs.google.com/presentation/d/{presentation_id}/edit",
            "revision_id": result.get("revisionId")}


def google_slides_batch_update(args: dict[str, Any]) -> dict[str, Any]:
    presentation_id = args.get("presentation_id")
    requests = args.get("requests")
    if not isinstance(presentation_id, str) or not _PRESENTATION_ID.fullmatch(presentation_id):
        raise ValueError("presentation_id must be a valid Google Slides presentation ID")
    if not isinstance(requests, list) or not requests or len(requests) > 1000 or any(
        not isinstance(item, dict) for item in requests
    ):
        raise ValueError("requests must be a non-empty array of at most 1000 request objects")
    revision = args.get("required_revision_id")
    if revision is not None and (not isinstance(revision, str) or not revision or len(revision) > 512):
        raise ValueError("required_revision_id must be a non-empty revision token")
    payload: dict[str, Any] = {"requests": requests}
    if revision:
        payload["writeControl"] = {"requiredRevisionId": revision}
    if len(json.dumps(payload, ensure_ascii=False).encode("utf-8")) > 2 * 1024 * 1024:
        raise ValueError("batch update payload exceeds 2 MiB")
    token = _token()
    if not token:
        return {"available": False, "presentation_id": presentation_id,
                "reason": "Set GOOGLE_OAUTH_ACCESS_TOKEN to update Google Slides"}
    url = f"https://slides.googleapis.com/v1/presentations/{quote(presentation_id, safe='')}:batchUpdate"
    result = _slides_api("POST", url, token, payload)
    if result.get("_error"):
        return {"available": False, "presentation_id": presentation_id,
                "reason": result["_error"]}
    return {"available": True, "presentation_id": presentation_id,
            "replies": result.get("replies", [])[:1000] if isinstance(result.get("replies"), list) else [],
            "revision_id": (result.get("writeControl") or {}).get("requiredRevisionId")
            if isinstance(result.get("writeControl"), dict) else None}


def google_slides_fill_two_column(args: dict[str, Any]) -> dict[str, Any]:
    presentation_id = args.get("presentation_id")
    slides = args.get("slides")
    if not isinstance(presentation_id, str) or not _PRESENTATION_ID.fullmatch(presentation_id):
        raise ValueError("presentation_id must be a valid Google Slides presentation ID")
    if not isinstance(slides, list) or not slides or len(slides) > 100:
        raise ValueError("slides must contain between 1 and 100 slide objects")
    revision = args.get("required_revision_id")
    if revision is not None and (not isinstance(revision, str) or not revision or len(revision) > 512):
        raise ValueError("required_revision_id must be a non-empty revision token")
    requests: list[dict[str, Any]] = []
    for index, item in enumerate(slides):
        if not isinstance(item, dict):
            raise ValueError(f"slides[{index}] must be an object")
        slide_id = item.get("slide_id")
        title = item.get("title", "")
        summary = item.get("summary", "")
        details = item.get("details", "")
        if not isinstance(slide_id, str) or not re.fullmatch(r"[A-Za-z0-9_:-]{5,128}", slide_id):
            raise ValueError(f"slides[{index}].slide_id must be a valid Google Slides object ID")
        if any(not isinstance(value, str) or len(value) > 12000 for value in (title, summary, details)):
            raise ValueError(f"slides[{index}] title, summary, and details must be strings under 12000 characters")
        for role, content, x, y, width, height, font_size in (
            ("title", title, 36, 20, 648, 55, 26),
            ("summary", summary, 36, 92, 310, 285, 16),
            ("details", details, 374, 92, 310, 285, 13),
        ):
            if not content:
                continue
            object_id = "mcp" + secrets.token_hex(8)
            requests.extend([
                {"createShape": {"objectId": object_id, "shapeType": "TEXT_BOX",
                                 "elementProperties": {"pageObjectId": slide_id,
                                     "size": {"width": {"magnitude": width, "unit": "PT"},
                                              "height": {"magnitude": height, "unit": "PT"}},
                                     "transform": {"scaleX": 1, "scaleY": 1,
                                                   "translateX": x, "translateY": y,
                                                   "unit": "PT"}}}},
                {"insertText": {"objectId": object_id, "text": content}},
                {"updateTextStyle": {"objectId": object_id,
                                      "style": {"fontSize": {"magnitude": font_size, "unit": "PT"}},
                                      "textRange": {"type": "ALL"}, "fields": "fontSize"}},
            ])
    batch_args = {"presentation_id": presentation_id, "requests": requests}
    if revision:
        batch_args["required_revision_id"] = revision
    result = google_slides_batch_update(batch_args)
    return {**result, "slides_requested": len(slides), "requests_submitted": len(requests)}
