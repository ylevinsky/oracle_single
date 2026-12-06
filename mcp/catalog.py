from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any


SPEC_ROOT = Path(__file__).with_name("spec") / "postgres-common-contracts"
_TOOL = re.compile(r"^## exp-([a-zA-Z0-9_]+)\s*$", re.MULTILINE)
_CODE = re.compile(r"```json\s*\n(.*?)\n```", re.DOTALL)


@dataclass(frozen=True)
class ToolSpec:
    name: str
    alias: str
    description: str
    input_schema: dict[str, Any]


def load_catalog(root: Path = SPEC_ROOT) -> list[ToolSpec]:
    """Load documented input contracts and give aliases neutral protocol names."""
    tools: list[ToolSpec] = []
    names: set[str] = set()
    for path in sorted(root.glob("*.md")):
        content = path.read_text(encoding="utf-8")
        headings = list(_TOOL.finditer(content))
        for index, match in enumerate(headings):
            end = headings[index + 1].start() if index + 1 < len(headings) else len(content)
            block = content[match.end():end]
            schema_match = _CODE.search(block)
            if not schema_match:
                raise ValueError(f"Missing JSON input schema for {match.group(1)} in {path}")
            schema = json.loads(schema_match.group(1))
            detail = re.search(r"\s*([\s\S]*?)\s*<details>", block)
            description = re.sub(r"\s+", " ", detail.group(1).strip()) if detail else ""
            alias = match.group(1)
            name = alias  # `exp-` aliases in the source docs are not protocol names.
            if name in names:
                raise ValueError(f"Duplicate MCP tool name: {name}")
            names.add(name)
            tools.append(ToolSpec(name, f"exp-{alias}", description, schema))
    return tools


if __name__ == "__main__":
    catalog = load_catalog()
    print(f"Loaded {len(catalog)} tool contracts")
