from __future__ import annotations

from pathlib import Path
import re
from typing import Any

_TEMPLATE = Path(__file__).resolve().parent / "spec" / "postgres-ops-request-template.md"
_HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$", re.MULTILINE)


def _outline(markdown: str) -> list[tuple[int, str, int]]:
    return [(len(match[1]), match[2].strip(), match.start()) for match in _HEADING.finditer(markdown)]


def get_prompt_template(args: dict[str, Any]) -> dict[str, Any]:
    """Return the public request template, its outline, or one section."""
    markdown = _TEMPLATE.read_text(encoding="utf-8")
    outline = _outline(markdown)
    section = str(args.get("section") or "").strip()
    mode = args.get("mode")
    if "section" in args and not section:
        raise ValueError("section must not be blank")
    if section:
        needle = section.casefold()
        matches = [i for i, (_, title, _) in enumerate(outline) if title.casefold() == needle]
        if not matches:
            matches = [i for i, (_, title, _) in enumerate(outline) if needle in title.casefold()]
        if len(matches) != 1:
            return {
                "status": "ambiguous_section" if matches else "section_not_found",
                "section": section,
                "headings": [outline[i][1] for i in matches] if matches else [title for _, title, _ in outline],
            }
        index = matches[0]
        level, title, start = outline[index]
        stop = next((offset for depth, _, offset in outline[index + 1 :] if depth <= level), len(markdown))
        markdown = markdown[start:stop].rstrip() + "\n"
        outline = _outline(markdown)
    else:
        title = None
    if mode == "headings":
        return {"section": title, "headings": [{"level": depth, "title": heading} for depth, heading, _ in outline]}
    return {"section": title, "template": markdown}
