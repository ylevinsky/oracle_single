from __future__ import annotations

import json
import math
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from database_registry_tools import _KINDS, _load, _redact


_KEY_RE = re.compile(r"[A-Za-z0-9_.-]{1,160}\Z")
_SECTION_RE = re.compile(r"[A-Za-z0-9_-]+\Z")


def _key(value: Any, name: str, optional: bool = False) -> str | None:
    if value is None and optional:
        return None
    if not isinstance(value, str) or not _KEY_RE.fullmatch(value):
        raise ValueError(f"{name} must be a simple identifier of at most 160 characters")
    return value


def _target(document: dict[str, Any], kind: str, map_var: str | None,
            parent: str | None, create: bool) -> dict[str, Any]:
    target: Any = document
    if map_var:
        if map_var not in document:
            if not create:
                raise KeyError("map_var was not found in the file")
            document[map_var] = {}
        target = document[map_var]
    elif kind in document:
        target = document[kind]
    elif create:
        document[kind] = {}
        target = document[kind]
    else:
        raise KeyError("kind map was not found in the file")
    if not isinstance(target, dict):
        raise ValueError("selected map is not an object")
    if parent:
        if parent not in target:
            if not create:
                raise KeyError("parent was not found in the selected map")
            target[parent] = {}
        target = target[parent]
        if not isinstance(target, dict):
            raise ValueError("parent entry is not an object")
    return target


def _toml_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _toml_key(value: str) -> str:
    return value if _SECTION_RE.fullmatch(value) else _toml_string(value)


def _toml_value(value: Any) -> str:
    if isinstance(value, str):
        return _toml_string(value)
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, float) and math.isfinite(value):
        return repr(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(item) for item in value) + "]"
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{_toml_key(str(k))} = {_toml_value(v)}" for k, v in value.items()) + " }"
    if value is None:
        raise ValueError("TOML does not support null values")
    if hasattr(value, "isoformat"):
        return value.isoformat()
    raise ValueError(f"unsupported TOML value type: {type(value).__name__}")


def _toml_dump(document: dict[str, Any]) -> str:
    lines: list[str] = []

    def render(table: dict[str, Any], prefix: tuple[str, ...], emit_header: bool) -> None:
        if emit_header:
            if lines and lines[-1] != "":
                lines.append("")
            lines.append("[" + ".".join(_toml_key(item) for item in prefix) + "]")
        nested: list[tuple[str, Any]] = []
        for key, value in table.items():
            if isinstance(value, dict):
                nested.append((str(key), value))
            elif isinstance(value, list) and value and all(isinstance(item, dict) for item in value):
                nested.append((str(key), value))
            else:
                lines.append(f"{_toml_key(str(key))} = {_toml_value(value)}")
        for key, value in nested:
            if isinstance(value, list):
                for item in value:
                    if lines and lines[-1] != "":
                        lines.append("")
                    child = (*prefix, key)
                    lines.append("[[" + ".".join(_toml_key(part) for part in child) + "]]")
                    for child_key, child_value in item.items():
                        if isinstance(child_value, dict):
                            lines.append(f"{_toml_key(str(child_key))} = {_toml_value(child_value)}")
                        else:
                            lines.append(f"{_toml_key(str(child_key))} = {_toml_value(child_value)}")
            else:
                render(value, (*prefix, key), True)

    render(document, (), False)
    return "\n".join(lines).rstrip() + "\n"


class _JsoncReader:
    """Parse JSONC while retaining source offsets for comment-preserving edits."""

    def __init__(self, text: str):
        self.text = text
        self.position = 0
        self.decoder = json.JSONDecoder()

    def _skip(self) -> None:
        while self.position < len(self.text):
            if self.text[self.position].isspace():
                self.position += 1
            elif self.text.startswith("//", self.position):
                newline = self.text.find("\n", self.position + 2)
                self.position = len(self.text) if newline < 0 else newline + 1
            elif self.text.startswith("/*", self.position):
                close = self.text.find("*/", self.position + 2)
                if close < 0:
                    raise ValueError("unterminated JSONC block comment")
                self.position = close + 2
            else:
                break

    def _string(self) -> tuple[str, int, int]:
        start = self.position
        value, end = self.decoder.raw_decode(self.text[start:])
        if not isinstance(value, str):
            raise ValueError("JSONC object keys must be quoted strings")
        self.position += end
        return value, start, self.position

    def parse(self) -> dict[str, Any]:
        node = self._value()
        self._skip()
        if self.position != len(self.text) or node["kind"] != "object":
            raise ValueError("JSONC registry root must be one object")
        return node

    def _value(self) -> dict[str, Any]:
        self._skip()
        if self.position >= len(self.text):
            raise ValueError("unexpected end of JSONC input")
        start = self.position
        char = self.text[self.position]
        if char == "{":
            return self._object()
        if char == "[":
            return self._array()
        value, end = self.decoder.raw_decode(self.text[self.position:])
        self.position += end
        return {"kind": "scalar", "start": start, "end": self.position, "value": value}

    def _object(self) -> dict[str, Any]:
        start = self.position
        self.position += 1
        members: list[dict[str, Any]] = []
        self._skip()
        if self.position < len(self.text) and self.text[self.position] == "}":
            close = self.position
            self.position += 1
            return {"kind": "object", "start": start, "open_end": start + 1,
                    "close": close, "end": self.position, "members": members}
        while True:
            self._skip()
            key, key_start, key_end = self._string()
            self._skip()
            if self.position >= len(self.text) or self.text[self.position] != ":":
                raise ValueError("expected ':' after JSONC object key")
            self.position += 1
            value = self._value()
            self._skip()
            comma_start = None
            comma_end = None
            if self.position < len(self.text) and self.text[self.position] == ",":
                comma_start = self.position
                self.position += 1
                comma_end = self.position
            members.append({"key": key, "key_start": key_start, "key_end": key_end,
                            "value": value, "comma_start": comma_start, "comma_end": comma_end})
            self._skip()
            if self.position >= len(self.text):
                raise ValueError("unterminated JSONC object")
            if self.text[self.position] == "}":
                close = self.position
                self.position += 1
                return {"kind": "object", "start": start, "open_end": start + 1,
                        "close": close, "end": self.position, "members": members}
            if comma_start is None:
                raise ValueError("expected ',' or '}' in JSONC object")

    def _array(self) -> dict[str, Any]:
        start = self.position
        self.position += 1
        elements: list[dict[str, Any]] = []
        self._skip()
        if self.position < len(self.text) and self.text[self.position] == "]":
            close = self.position
            self.position += 1
            return {"kind": "array", "start": start, "open_end": start + 1,
                    "close": close, "end": self.position, "elements": elements}
        while True:
            value = self._value()
            self._skip()
            comma_start = None
            comma_end = None
            if self.position < len(self.text) and self.text[self.position] == ",":
                comma_start = self.position
                self.position += 1
                comma_end = self.position
            elements.append({"value": value, "comma_start": comma_start, "comma_end": comma_end})
            self._skip()
            if self.position < len(self.text) and self.text[self.position] == "]":
                close = self.position
                self.position += 1
                return {"kind": "array", "start": start, "open_end": start + 1,
                        "close": close, "end": self.position, "elements": elements}
            if comma_start is None:
                raise ValueError("expected ',' or ']' in JSONC array")


def _jsonc_member(node: dict[str, Any], key: str) -> dict[str, Any] | None:
    matches = [member for member in node.get("members", []) if member["key"] == key]
    if len(matches) > 1:
        raise ValueError(f"JSONC object contains duplicate key: {key}")
    return matches[0] if matches else None


def _jsonc_property_text(key: str, value: Any, child_indent: str) -> str:
    encoded = json.dumps(value, ensure_ascii=False, indent=2)
    if "\n" in encoded:
        encoded = encoded.replace("\n", "\n" + child_indent)
    return json.dumps(key, ensure_ascii=False) + ": " + encoded


def _jsonc_insert(text: str, node: dict[str, Any], key: str, value: Any) -> str:
    if _jsonc_member(node, key) is not None:
        raise ValueError(f"JSONC object already contains key: {key}")
    newline = "\r\n" if "\r\n" in text else "\n"
    members = node["members"]
    close = node["close"]
    pretty = newline in text[node["start"]:node["end"]]
    if members:
        first_start = members[0]["key_start"]
        first_line = text.rfind("\n", node["open_end"], first_start) + 1
        child_indent = text[first_line:first_start]
        if not child_indent.isspace() and child_indent != "":
            child_indent = ""
        if not child_indent:
            close_line = text.rfind("\n", node["open_end"], close) + 1
            parent_indent = text[close_line:close]
            child_indent = (parent_indent if parent_indent.isspace() or not parent_indent else "") + "  "
        prop = _jsonc_property_text(key, value, child_indent)
        last = members[-1]
        if last["comma_end"] is not None:
            position = last["comma_end"]
            insert = (newline + child_indent + prop) if pretty else (" " + prop)
        else:
            position = last["value"]["end"]
            insert = (("," + newline + child_indent + prop) if pretty else (", " + prop))
        return text[:position] + insert + text[position:]

    close_line = text.rfind("\n", node["open_end"], close) + 1
    close_indent = text[close_line:close]
    if pretty and (not close_indent or close_indent.isspace()):
        child_indent = close_indent + "  "
        position = close_line
        prop = _jsonc_property_text(key, value, child_indent)
        insert = child_indent + prop + newline + close_indent
    else:
        position = close
        child_indent = ""
        prop = _jsonc_property_text(key, value, child_indent)
        interior = text[node["open_end"]:close]
        insert = (" " + prop + " " if interior.strip() else prop)
    return text[:position] + insert + text[position:]


def _jsonc_remove(text: str, node: dict[str, Any], key: str) -> str:
    members = node["members"]
    selected = _jsonc_member(node, key)
    if selected is None:
        raise KeyError("JSONC key was not found in the selected object")
    index = members.index(selected)
    member = members[index]
    if member["comma_start"] is not None:
        if index == len(members) - 1 and index > 0:
            start = members[index - 1]["comma_start"]
            if start is None:
                raise ValueError("invalid JSONC property separators")
            end = member["comma_end"]
        else:
            start, end = member["key_start"], member["comma_end"]
    elif index > 0:
        start = members[index - 1]["comma_start"]
        if start is None:
            raise ValueError("invalid JSONC property separators")
        end = member["value"]["end"]
    else:
        start, end = member["key_start"], member["value"]["end"]
    return text[:start] + text[end:]


def _jsonc_edit(text: str, container_path: list[str], key: str, value: Any, remove: bool) -> str:
    root = _JsoncReader(text).parse()
    node = root
    for index, component in enumerate(container_path):
        if node["kind"] != "object":
            raise ValueError("selected JSONC container is not an object")
        member = _jsonc_member(node, component)
        if member is None:
            if remove:
                raise KeyError("selected JSONC container was not found")
            nested: Any = None
            for part in reversed([*container_path[index + 1:], key]):
                nested = {part: value} if nested is None else {part: nested}
            return _jsonc_insert(text, node, component, nested)
        node = member["value"]
    if node["kind"] != "object":
        raise ValueError("selected JSONC container is not an object")
    if remove:
        return _jsonc_remove(text, node, key)
    return _jsonc_insert(text, node, key, value)


def _jsonc_append_array(text: str, node: dict[str, Any], value: Any) -> str:
    elements = node["elements"]
    close = node["close"]
    newline = "\r\n" if "\r\n" in text else "\n"
    pretty = newline in text[node["start"]:node["end"]]
    if elements:
        first_start = elements[0]["value"]["start"]
        first_line = text.rfind("\n", node["open_end"], first_start) + 1
        child_indent = text[first_line:first_start]
        if child_indent and not child_indent.isspace():
            child_indent = ""
        if not child_indent:
            close_line = text.rfind("\n", node["open_end"], close) + 1
            parent_indent = text[close_line:close]
            child_indent = (parent_indent if not parent_indent or parent_indent.isspace() else "") + "  "
        encoded = json.dumps(value, ensure_ascii=False, indent=2)
        if "\n" in encoded:
            encoded = encoded.replace("\n", "\n" + child_indent)
        last = elements[-1]
        if last["comma_end"] is not None:
            position = last["comma_end"]
            insert = newline + child_indent + encoded if pretty else " " + json.dumps(value, ensure_ascii=False)
        else:
            position = last["value"]["end"]
            insert = ("," + newline + child_indent + encoded if pretty
                      else ", " + json.dumps(value, ensure_ascii=False))
        return text[:position] + insert + text[position:]

    close_line = text.rfind("\n", node["open_end"], close) + 1
    close_indent = text[close_line:close]
    if pretty and (not close_indent or close_indent.isspace()):
        child_indent = close_indent + "  "
        position = close_line
        encoded = json.dumps(value, ensure_ascii=False, indent=2)
        if "\n" in encoded:
            encoded = encoded.replace("\n", "\n" + child_indent)
        insert = child_indent + encoded + newline + close_indent
    else:
        position = close
        interior = text[node["open_end"]:close]
        insert = (" " + json.dumps(value, ensure_ascii=False) + " " if interior.strip()
                  else json.dumps(value, ensure_ascii=False))
    return text[:position] + insert + text[position:]


def _jsonc_add_db_info(text: str, record: dict[str, Any]) -> str:
    root = _JsoncReader(text).parse()
    member = _jsonc_member(root, "db_info_entries")
    if member is None:
        return _jsonc_insert(text, root, "db_info_entries", [record])
    value = member["value"]
    if value["kind"] == "array":
        return _jsonc_append_array(text, value, record)
    if value["kind"] == "scalar" and value.get("value") is None:
        return text[:value["start"]] + json.dumps([record], ensure_ascii=False) + text[value["end"]:]
    raise ValueError("db_info_entries must be a list when present")


def _serialize(path: Path, document: dict[str, Any]) -> str:
    suffix = path.suffix.casefold()
    if suffix == ".json":
        return json.dumps(document, ensure_ascii=False, indent=2) + "\n"
    if suffix == ".toml":
        return _toml_dump(document)
    if suffix in {".yaml", ".yml"}:
        try:
            import yaml
        except ImportError:
            raise RuntimeError("YAML registry writes require PyYAML") from None
        return yaml.safe_dump(document, sort_keys=False, allow_unicode=True)
    if suffix == ".jsonc":
        raise ValueError("JSONC edits are not supported because rewriting would discard comments")
    raise ValueError("file must use JSON, TOML, YAML, or YML format")


def _write_atomic(path: Path, content: str) -> None:
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, path.stat().st_mode & 0o777)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def _edit(args: dict[str, Any], remove: bool) -> dict[str, Any]:
    kind = args.get("kind")
    if kind not in _KINDS:
        raise ValueError("kind must be one of the supported database resource kinds")
    path_text = args.get("file")
    if not isinstance(path_text, str) or not path_text.strip():
        raise ValueError("file is required")
    path = Path(path_text).expanduser()
    if path.is_symlink() or not path.is_file():
        raise ValueError("file must be an existing regular non-symlink file")
    path = path.resolve()
    if path.stat().st_size > 10 * 1024 * 1024:
        raise ValueError("file exceeds the 10 MB limit")
    if path.suffix.casefold() not in {".json", ".jsonc", ".toml", ".yaml", ".yml"}:
        raise ValueError("file must use JSON, TOML, YAML, or YML format")
    key = _key(args.get("key"), "key", optional=True)
    map_var = _key(args.get("map_var"), "map_var", optional=True)
    parent = _key(args.get("parent"), "parent", optional=True)
    primary = _key(args.get("primary"), "primary", optional=True)
    if not remove:
        values = args.get("values") or {}
        if not isinstance(values, dict) or len(values) > 300:
            raise ValueError("values must be an object with at most 300 fields")
        try:
            encoded = json.dumps(values, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError):
            raise ValueError("values must contain only finite JSON values") from None
        if len(encoded) > 1_000_000:
            raise ValueError("values exceeds the 1 MB limit")
        if key is None:
            candidate = next((values.get(name) for name in ("key", "name", "identifier", "cloud_resource_name")
                              if isinstance(values.get(name), str)), None)
            key = _key(candidate, "key")
        entry = dict(values)
        if primary:
            entry.setdefault("primary", primary)
    else:
        values = {}
        entry = None
        if key is None:
            raise ValueError("key is required when removing a database entry")
    document = _load(path)
    if not isinstance(document, dict):
        raise ValueError("file root must be an object")
    target = _target(document, kind, map_var, parent, create=not remove)
    exists = key in target
    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    action = "remove" if remove else "add"
    result: dict[str, Any] = {"available": True, "action": action, "file": str(path), "kind": kind,
                              "map_var": map_var, "parent": parent, "key": key,
                              "exists": exists, "dry_run": dry_run, "confirmed": confirm,
                              "entry": _redact(target.get(key) if remove else entry)}
    if remove and not exists:
        result.update(changed=False, reason="The selected key does not exist")
        return result
    if not remove and exists:
        result.update(changed=False, reason="The selected key already exists; existing data was preserved")
        return result
    if dry_run or not confirm:
        result.update(changed=False, reason="Set dry_run=false and confirm=true to write the configuration")
        return result
    suffix = path.suffix.casefold()
    if suffix == ".jsonc":
        source = path.read_text(encoding="utf-8")
        container_path = [map_var if map_var else kind]
        if parent:
            container_path.append(parent)
        content = _jsonc_edit(source, container_path, key, entry, remove)
        _write_atomic(path, content)
        result.update(changed=True, dry_run=False, comments_preserved=True)
        return result
    if remove:
        del target[key]
    else:
        target[key] = entry
    content = _serialize(path, document)
    _write_atomic(path, content)
    result.update(changed=True, dry_run=False)
    return result


def add_db_entry(args: dict[str, Any]) -> dict[str, Any]:
    return _edit(args, remove=False)


def remove_db_entry(args: dict[str, Any]) -> dict[str, Any]:
    return _edit(args, remove=True)


def add_db_info_entry(args: dict[str, Any]) -> dict[str, Any]:
    environment = args.get("environment")
    if environment not in {"production", "staging", "development"}:
        raise ValueError("environment must be production, staging, or development")
    region = _key(args.get("region"), "region")
    resource = _key(args.get("cloud_resource_name"), "cloud_resource_name")
    record: dict[str, Any] = {
        "environment": environment,
        "region": region,
        "cloud_resource_name": resource,
        "port": args.get("port", 5432),
        "type": args.get("type", "postgresql"),
    }
    allowed = (
        "hostname", "password_from", "username", "port", "type", "cloud_service_name",
        "ssl_enabled", "pgbouncer_enabled", "pgbouncer_endpoint", "dr_hostname", "rdr_hostname",
    )
    for name in allowed:
        if name not in args or args[name] is None:
            continue
        value = args[name]
        if name in {"hostname", "password_from", "username", "type", "cloud_service_name",
                    "pgbouncer_endpoint", "dr_hostname", "rdr_hostname"}:
            if not isinstance(value, str) or not value.strip() or len(value) > 2048 or "\x00" in value:
                raise ValueError(f"{name} must be a non-empty string of at most 2048 characters")
            value = value.strip()
        elif name == "port":
            if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= 65535:
                raise ValueError("port must be an integer from 1 to 65535")
        elif not isinstance(value, bool):
            raise ValueError(f"{name} must be a boolean")
        record[name] = value
    if record.get("type", "postgresql") not in {"postgresql", "mysql"}:
        raise ValueError("type must be postgresql or mysql")

    configured = os.environ.get("POSTGRES_COMMON_DB_INFO_REGISTRY_FILES", "")
    paths = [Path(item.strip()).expanduser() for item in configured.split(os.pathsep) if item.strip()]
    if len(paths) != 1:
        return {"available": False, "changed": False,
                "reason": "Set POSTGRES_COMMON_DB_INFO_REGISTRY_FILES to exactly one registry file."}
    path = paths[0]
    if path.is_symlink() or getattr(path, "is_junction", lambda: False)() or not path.is_file():
        return {"available": False, "changed": False,
                "reason": "The configured DB info registry must be an existing regular file."}
    path = path.resolve()
    if path.stat().st_size > 10 * 1024 * 1024:
        raise ValueError("DB info registry exceeds the 10 MB limit")
    if path.suffix.casefold() not in {".json", ".jsonc", ".toml", ".yaml", ".yml"}:
        return {"available": False, "changed": False,
                "reason": "DB info registry writes support JSON, JSONC, TOML, YAML, and YML files."}
    document = _load(path)
    if not isinstance(document, dict):
        raise ValueError("DB info registry root must be an object")
    from database_registry_tools import _walk_records

    duplicate = next((existing for _, existing in _walk_records(document)
                      if str(existing.get("environment", "")).casefold() == environment
                      and str(existing.get("region", "")).casefold() == region.casefold()
                      and str(existing.get("cloud_resource_name", "")).casefold() == resource.casefold()), None)
    result: dict[str, Any] = {"available": True, "changed": False, "dry_run": bool(args.get("dry_run", True)),
                              "confirmed": bool(args.get("confirm", False)), "file": str(path),
                              "identity": {"environment": environment, "region": region,
                                           "cloud_resource_name": resource},
                              "duplicate": duplicate is not None}
    if duplicate is not None:
        result["reason"] = "An entry with the same environment, region, and resource name already exists."
        return result
    result["entry"] = _redact(record)
    if result["dry_run"] or not result["confirmed"]:
        result["reason"] = "Set dry_run=false and confirm=true to write the entry."
        return result
    if path.suffix.casefold() == ".jsonc":
        source = path.read_text(encoding="utf-8")
        content = _jsonc_add_db_info(source, record)
        _write_atomic(path, content)
        result.update(changed=True, dry_run=False, comments_preserved=True)
        return result
    entries = document.get("db_info_entries")
    if entries is None:
        document["db_info_entries"] = [record]
    elif isinstance(entries, list):
        entries.append(record)
    else:
        raise ValueError("db_info_entries must be a list when present")
    _write_atomic(path, _serialize(path, document))
    result.update(changed=True, dry_run=False)
    return result
