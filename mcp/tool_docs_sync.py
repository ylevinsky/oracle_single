from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from catalog import ToolSpec, load_catalog


_ROOT = Path(__file__).resolve().parent
_DOC = _ROOT / "spec" / "postgres-common-tools.md"
_ROW = re.compile(r"^\| \[`exp-([A-Za-z0-9_]+)`\]\(([^)]+)\) \| (.*?) \| (.*?) \|$", re.MULTILINE)


def _type_name(schema: dict[str, Any]) -> str:
    kind = schema.get("type")
    if kind == "array":
        return f"{_type_name(schema.get('items') or {})}[]"
    if isinstance(kind, str):
        return kind
    alternatives = schema.get("oneOf") or schema.get("anyOf")
    if isinstance(alternatives, list):
        names = sorted({_type_name(item) for item in alternatives if isinstance(item, dict)})
        return "|".join(names) if names else "object"
    return "object"


def _row(spec: ToolSpec) -> str:
    required = set(spec.input_schema.get("required") or [])
    properties = spec.input_schema.get("properties") or {}
    required_cells = [f"`{key}: {_type_name(properties[key])}`" for key in sorted(required) if key in properties]
    optional_cells = [f"`{key}: {_type_name(properties[key])}`" for key in sorted(properties) if key not in required]
    location = _DOC.parent / "postgres-common-contracts" / f"{spec.name[0].lower()}.md"
    rel = location.relative_to(_DOC.parent).as_posix()
    return f"| [`{spec.alias}`]({rel}#{spec.alias}) | {', '.join(required_cells)} | {', '.join(optional_cells)} |"


def _render(rows: dict[str, str], heading: str) -> str:
    letters = sorted({name[0].upper() for name in rows})
    links = " | ".join(f"[{letter}](#{letter.lower()})" for letter in letters)
    output = [heading, "", "[Посібник із відтворення](postgres-common-recipe.md) | [Довідник сховища RAG](postgres-common-tables.md)", "",
              "Кожен рядок відповідає одному інструменту з `tools/list` базового сервера. За посиланням наведено призначення та повну схему вхідних даних. У стовпцях перелічено ключі верхнього рівня; для окремих комбінацій аргументів і режимів обробника можливі додаткові вимоги. Імена для виклику, закриті варіанти вибору та пропущені типові значення уточнюйте через `tools/list`.", "",
              f"За першою літерою: {links}", ""]
    for letter in letters:
        output.extend([f"## {letter}", "", "| Інструмент | Обов’язкові аргументи | Необов’язкові аргументи |", "|---|---|---|"])
        output.extend(rows[name] for name in sorted(rows) if name[0].upper() == letter)
        output.append("")
    return "\n".join(output).rstrip() + "\n"


def sync_tool_docs(args: dict[str, Any]) -> dict[str, Any]:
    action = str(args.get("action") or "audit").strip().casefold()
    if action not in {"audit", "sync", "prune"}:
        raise ValueError("action must be audit, sync, or prune")
    limit = args.get("limit", 25)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
        raise ValueError("limit must be an integer from 1 to 500")
    raw_only = args.get("only", [])
    if not isinstance(raw_only, list) or len(raw_only) > 472 or any(not isinstance(item, str) for item in raw_only):
        raise ValueError("only must be a list of tool names")
    only = {item.strip().removeprefix("exp-") for item in raw_only if item.strip()}
    specs = load_catalog()
    registry = {spec.name: spec for spec in specs}
    text = _DOC.read_text(encoding="utf-8")
    documented = {match.group(1): match.group(0) for match in _ROW.finditer(text)}
    expected = {name: _row(spec) for name, spec in registry.items()}
    selected = only or set(registry) | set(documented)
    missing = sorted(name for name in selected if name in expected and name not in documented)
    stale = sorted(name for name in selected if name in documented and name not in expected)
    changed = sorted(name for name in selected if name in expected and documented.get(name) != expected[name])
    summary = {"action": action, "catalog_count": len(registry), "documented_count": len(documented),
               "missing": missing[:limit], "stale": stale[:limit], "different": changed[:limit],
               "truncated": len(missing) > limit or len(stale) > limit or len(changed) > limit,
               "changed": False, "path": str(_DOC)}
    if action == "audit":
        return summary
    if action == "sync":
        preview_names = sorted(name for name in selected if name in expected and documented.get(name) != expected[name])
        rows = dict(documented)
        for name in selected:
            if name in expected:
                rows[name] = expected[name]
    else:
        preview_names = sorted(name for name in selected if name in documented and name not in expected)
        rows = {name: row for name, row in documented.items() if name not in preview_names}
    if not preview_names:
        return {**summary, "preview": [], "reason": "No documentation changes are needed"}
    summary["preview"] = preview_names[:limit]
    summary["preview_truncated"] = len(preview_names) > limit
    if not bool(args.get("confirm", False)):
        summary["confirm_required"] = True
        return summary
    _DOC.write_text(_render(rows, "# Сервер `postgres-common`: каталог інструментів"), encoding="utf-8", newline="\n")
    return {**summary, "changed": True, "updated_count": len(preview_names)}
