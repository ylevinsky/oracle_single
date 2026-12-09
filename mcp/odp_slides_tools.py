from __future__ import annotations

import html
import json
import os
import shlex
import subprocess
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET


_NS = {"draw": "urn:oasis:names:tc:opendocument:xmlns:drawing:1.0",
       "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
       "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0"}
_SHAPE_TAGS = {f"{{{_NS['draw']}}}{name}" for name in
               ("frame", "custom-shape", "rect", "ellipse", "line", "connector", "caption", "polygon", "path")}


def _path(value: Any, field: str, *, must_exist: bool, suffix: str = ".odp") -> Path:
    raw = str(value or "").strip()
    if not raw or len(raw) > 2048 or any(ord(ch) < 32 for ch in raw):
        raise ValueError(f"{field} must be a path of at most 2048 characters without controls")
    path = Path(raw).expanduser()
    if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
        raise ValueError(f"{field} must not be a symlink or junction")
    if must_exist and (not path.is_file() or path.suffix.casefold() != suffix):
        raise ValueError(f"{field} must identify an existing {suffix} file")
    if not must_exist and path.suffix.casefold() != suffix:
        raise ValueError(f"{field} must have a {suffix} extension")
    return path.resolve(strict=must_exist)


def _presentation(path: Path) -> tuple[list[dict[str, Any]], bytes]:
    if path.stat().st_size > 100 * 1024 * 1024:
        raise ValueError("ODP file exceeds the 100 MiB limit")
    try:
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
            if len(infos) > 5000 or sum(item.file_size for item in infos) > 250 * 1024 * 1024:
                raise ValueError("ODP archive exceeds member-count or expanded-size limits")
            try:
                content = archive.read("content.xml")
            except KeyError:
                raise ValueError("ODP archive has no content.xml") from None
    except zipfile.BadZipFile:
        raise ValueError("path is not a valid OpenDocument presentation archive") from None
    if len(content) > 100 * 1024 * 1024:
        raise ValueError("ODP content.xml exceeds the 100 MiB limit")
    try:
        root = ET.fromstring(content)
    except ET.ParseError:
        raise ValueError("ODP content.xml is invalid XML") from None
    pages = root.findall(".//draw:page", _NS)
    selected = None
    slides: list[int] | None = None
    return root, content


def _analyze(path: Path, requested: list[int] | None, text_chars: int, min_font: float) -> tuple[list[dict[str, Any]], bytes]:
    root, content = _presentation(path)
    pages = root.findall(".//draw:page", _NS)
    if requested and any(index < 1 or index > len(pages) for index in requested):
        raise ValueError("slides contains an index outside the presentation")
    selected = set(requested or range(1, len(pages) + 1))
    result = []
    for number, page in enumerate(pages, start=1):
        if number not in selected:
            continue
        paragraphs = ["".join(item.itertext()) for item in page.findall(".//text:p", _NS)]
        paragraphs += ["".join(item.itertext()) for item in page.findall(".//text:h", _NS)]
        paragraphs = [line.strip() for line in paragraphs if line.strip()]
        text = "\n".join(paragraphs)
        shapes = sum(node.tag in _SHAPE_TAGS for node in page.iter())
        images = len(page.findall(".//draw:image", _NS))
        warnings = []
        if len(text) > text_chars:
            warnings.append({"code": "long_slide_text", "characters": len(text), "limit": text_chars})
        if shapes == 0:
            warnings.append({"code": "empty_slide"})
        result.append({"slide": number, "name": page.get(f"{{{_NS['draw']}}}name"),
                       "text": text[:20000], "text_characters": len(text),
                       "shape_count": shapes, "image_count": images, "warnings": warnings})
    return result, content


def _write_preview(path: Path, slides: list[dict[str, Any]], output: Path | None) -> dict[str, Any]:
    sections = "".join(f"<section><h2>Slide {item['slide']}</h2><pre>{html.escape(item['text'])}</pre></section>"
                       for item in slides)
    document = "<!doctype html><meta charset=\"utf-8\"><title>ODP preview</title><main>" + sections + "</main>"
    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(document, encoding="utf-8")
        return {"preview_path": str(output), "slide_count": len(slides)}
    if len(document) > 1_000_000:
        raise ValueError("Generated HTML preview exceeds the 1 MB response limit; provide output_path")
    return {"html": document, "slide_count": len(slides)}


def odp_slides(args: dict[str, Any]) -> dict[str, Any]:
    source = _path(args.get("path"), "path", must_exist=True)
    mode = str(args.get("mode") or "inspect").strip().casefold()
    if mode not in {"inspect", "fix", "edit_slide", "preview_html"}:
        raise ValueError("mode must be inspect, fix, edit_slide, or preview_html")
    raw_slides = args.get("slides") or []
    if not isinstance(raw_slides, list) or len(raw_slides) > 500:
        raise ValueError("slides must contain at most 500 indexes")
    if any(isinstance(item, bool) or not isinstance(item, int) or item < 1 for item in raw_slides):
        raise ValueError("slides indexes must be positive integers")
    text_chars = args.get("text_chars", 60)
    min_font = args.get("min_font_pt", 14)
    if isinstance(text_chars, bool) or not isinstance(text_chars, int) or not 1 <= text_chars <= 10000:
        raise ValueError("text_chars must be an integer from 1 to 10000")
    if isinstance(min_font, bool) or not isinstance(min_font, (int, float)) or not 1 <= float(min_font) <= 200:
        raise ValueError("min_font_pt must be between 1 and 200")
    raw_output = str(args.get("output_path") or "").strip()
    output_suffix = ".html" if mode == "preview_html" else ".odp"
    output = _path(raw_output, "output_path", must_exist=False, suffix=output_suffix) if raw_output else None
    if output and output.exists() and (output.is_symlink() or getattr(output, "is_junction", lambda: False)()):
        raise ValueError("output_path must not be a symlink or junction")
    if mode in {"inspect", "preview_html"}:
        slides, _ = _analyze(source, raw_slides, text_chars, float(min_font))
        if mode == "inspect":
            return {"available": True, "mode": mode, "path": str(source),
                    "slide_count": len(_presentation(source)[0].findall(".//draw:page", _NS)),
                    "slides": slides}
        return {"available": True, "mode": mode, **_write_preview(source, slides, output)}
    if mode == "edit_slide":
        edits = args.get("edits") or []
        if not isinstance(edits, list) or len(edits) > 500:
            raise ValueError("edits must contain at most 500 edit objects")
        if any(not isinstance(item, dict) for item in edits):
            raise ValueError("each edit must be an object")
    else:
        edits = []
    shapes = args.get("shapes") or []
    font_map = args.get("font_map") or {}
    picture = args.get("picture") or {}
    if not isinstance(shapes, list) or len(shapes) > 500 or not all(isinstance(item, dict) for item in shapes):
        raise ValueError("shapes must contain at most 500 objects")
    if not isinstance(font_map, dict) or len(font_map) > 100 or not isinstance(picture, dict):
        raise ValueError("font_map and picture must be objects within size bounds")
    payload = {"path": str(source), "mode": mode, "slides": raw_slides,
               "output_path": str(output) if output else None,
               "edits": edits, "text_chars": text_chars, "shapes": shapes,
               "picture": picture, "min_font_pt": float(min_font),
               "font_map": font_map, "margin_cm": args.get("margin_cm", 1.0),
               "gap_cm": args.get("gap_cm", 0.8)}
    variable = "POSTGRES_COMMON_ODP_SLIDES_COMMAND"
    configured = os.environ.get(variable, "").strip()
    if not configured:
        return {"available": False, "mode": mode,
                "reason": f"Set {variable} to the configured ODP repair/editor"}
    try:
        command = json.loads(configured)
    except json.JSONDecodeError:
        command = shlex.split(configured, posix=os.name != "nt")
    if not isinstance(command, list) or not command or any(not isinstance(part, str) or not part for part in command):
        raise ValueError(f"{variable} must be a command string or JSON string array")
    try:
        result = subprocess.run([*command, "--json-stdin"], input=json.dumps(payload).encode("utf-8"),
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=900, shell=False, check=False)
    except subprocess.TimeoutExpired as exc:
        from database_registry_tools import _redact
        data = exc.stdout or b""
        if isinstance(data, str):
            data = data.encode("utf-8", errors="replace")
        return {"available": True, "completed": False, "timed_out": True,
                "output": _redact(data[:65536].decode("utf-8", errors="replace")),
                "output_truncated": len(data) > 65536}
    except OSError as exc:
        return {"available": False, "completed": False,
                "reason": f"ODP editor could not start ({type(exc).__name__})"}
    from database_registry_tools import _redact
    return {"available": True, "completed": result.returncode == 0,
            "mode": mode, "exit_code": result.returncode,
            "output": _redact(result.stdout[:65536].decode("utf-8", errors="replace")),
            "output_truncated": len(result.stdout) > 65536}
