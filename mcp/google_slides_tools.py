from __future__ import annotations

import json
import os
import re
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


_PRESENTATION_ID = re.compile(r"[A-Za-z0-9_-]{10,256}\Z")


def google_slides_get(args: dict[str, Any]) -> dict[str, Any]:
    presentation_id = args.get("presentation_id")
    if not isinstance(presentation_id, str) or not _PRESENTATION_ID.fullmatch(presentation_id):
        raise ValueError("presentation_id must be a valid Google Slides presentation ID")
    token = next((os.environ[name].strip() for name in
                  ("GOOGLE_OAUTH_ACCESS_TOKEN", "GOOGLE_ACCESS_TOKEN")
                  if os.environ.get(name, "").strip()), "")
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
