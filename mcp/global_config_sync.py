from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
import uuid
from pathlib import Path
from typing import Any


_CLIENTS = {"hermes", "cursor", "claude", "vscode", "codex"}
_PARTS = {"rules", "skills", "hooks", "agents"}
_MAX_FILES = 5000
_MAX_BYTES = 50 * 1024 * 1024


def _roots() -> dict[str, Path]:
    home = Path.home()
    appdata = Path(os.environ.get("APPDATA", str(home / "AppData" / "Roaming")))
    return {"hermes": home / ".hermes", "cursor": home / ".cursor",
            "claude": home / ".claude", "vscode": appdata / "Code" / "User",
            "codex": home / ".codex"}


def _dest_part(client: str, part: str, root: Path) -> Path:
    if part == "skills":
        env_key = "POSTGRES_COMMON_SKILL_HOME_" + client.upper()
        configured = os.environ.get(env_key)
        if configured:
            return Path(configured).expanduser()
        if client == "vscode":
            return Path.home() / ".agents" / "skills"
    if part == "rules" and client == "vscode":
        return root / "prompts"
    return root / part


def _regular_files(root: Path) -> tuple[list[Path], int]:
    if root.is_symlink() or not root.is_dir():
        return [], 0
    files: list[Path] = []
    total = 0
    for current, dirs, names in os.walk(root, followlinks=False):
        base = Path(current)
        if any((base / name).is_symlink() for name in dirs):
            raise ValueError("configuration source contains a symbolic link")
        dirs[:] = list(dirs)
        for name in names:
            path = base / name
            if path.is_symlink():
                raise ValueError("configuration source contains a symbolic link")
            if not path.is_file():
                continue
            size = path.stat().st_size
            total += size
            if len(files) >= _MAX_FILES or total > _MAX_BYTES:
                raise ValueError("configuration source exceeds the bounded file or size limit")
            files.append(path)
    return files, total


def _digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def sync_global_config(args: dict[str, Any]) -> dict[str, Any]:
    parts = args.get("parts", sorted(_PARTS))
    if not isinstance(parts, list) or not parts or any(not isinstance(item, str) or item not in _PARTS for item in parts):
        raise ValueError("parts must contain one or more of rules, skills, hooks, or agents")
    if len(set(parts)) != len(parts):
        raise ValueError("parts must not contain duplicates")
    homes = args.get("repo_skill_homes")
    if homes is None:
        roots = _roots()
        selected = [name for name, root in roots.items() if root.is_dir()]
        if "codex" not in selected:
            selected.append("codex")
    else:
        if not isinstance(homes, list) or not homes or any(not isinstance(item, str) or item not in _CLIENTS for item in homes):
            raise ValueError("repo_skill_homes must contain known clients")
        if len(set(homes)) != len(homes):
            raise ValueError("repo_skill_homes must not contain duplicates")
        selected = homes
        roots = _roots()
    source_setting = os.environ.get("POSTGRES_COMMON_GLOBAL_CONFIG_SOURCE")
    source_candidate = Path(source_setting).expanduser() if source_setting else Path.home() / ".codex"
    if source_candidate.is_symlink() or not source_candidate.is_dir():
        return {"available": False, "changed": False,
                "reason": "The configured Codex global configuration source is not a regular directory"}
    source_root = source_candidate.resolve()
    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    prune = bool(args.get("prune", False))
    replace_dir = bool(args.get("replace_dir", False))
    plan: list[dict[str, Any]] = []
    for part in parts:
        source = source_root / part
        if source.is_symlink():
            return {"available": False, "changed": False,
                    "reason": f"The source {part} directory is a symbolic link"}
        if not source.is_dir():
            return {"available": False, "changed": False,
                    "reason": f"The source {part} directory is missing"}
        source_files, _ = _regular_files(source)
        source_rel = {path.relative_to(source).as_posix(): path for path in source_files}
        for client in selected:
            if roots[client].is_symlink():
                plan.append({"part": part, "client": client, "path": str(roots[client]), "action": "skip_link"})
                continue
            destination = _dest_part(client, part, roots[client])
            if destination.resolve() == source.resolve():
                plan.append({"part": part, "client": client, "path": str(destination), "action": "source"})
                continue
            if destination.is_symlink():
                plan.append({"part": part, "client": client, "path": str(destination), "action": "skip_link"})
                continue
            if destination.exists() and not destination.is_dir():
                plan.append({"part": part, "client": client, "path": str(destination), "action": "skip_non_directory"})
                continue
            dest_files, _ = _regular_files(destination)
            dest_rel = {path.relative_to(destination).as_posix(): path for path in dest_files}
            if replace_dir and destination.is_dir():
                plan.append({"part": part, "client": client, "path": str(destination), "action": "replace_directory",
                             "file_count": len(source_rel)})
                continue
            for relative, source_file in source_rel.items():
                target = destination / Path(relative)
                if target.is_symlink():
                    plan.append({"part": part, "client": client, "path": str(target), "action": "skip_link"})
                elif target.exists() and not target.is_file():
                    plan.append({"part": part, "client": client, "path": str(target), "action": "skip_non_file"})
                elif not target.exists() or _digest(source_file) != _digest(target):
                    plan.append({"part": part, "client": client, "path": str(target),
                                 "action": "create" if not target.exists() else "update"})
            if prune:
                for relative, target in dest_rel.items():
                    if relative not in source_rel:
                        plan.append({"part": part, "client": client, "path": str(target), "action": "remove"})
    changed_plan = [item for item in plan if item["action"] in {"replace_directory", "create", "update", "remove"}]
    result = {"available": True, "source": str(source_root), "parts": parts,
              "clients": selected, "dry_run": dry_run, "prune": prune,
              "replace_dir": replace_dir, "actions": plan, "planned_count": len(changed_plan),
              "changed": False}
    if dry_run or not confirm:
        result["confirm_required"] = bool(changed_plan) and not confirm
        return result
    completed = 0
    failures: list[dict[str, str]] = []
    for item in changed_plan:
        target = Path(item["path"])
        part = item["part"]
        source = source_root / part
        client = item["client"]
        destination = _dest_part(client, part, roots[client])
        try:
            if item["action"] == "replace_directory":
                if destination.is_symlink() or (destination.exists() and not destination.is_dir()):
                    failures.append({"path": str(destination), "reason": "Destination changed after preview"})
                    continue
                destination.parent.mkdir(parents=True, exist_ok=True)
                stage = Path(tempfile.mkdtemp(prefix=f".{destination.name}.sync-stage-", dir=str(destination.parent)))
                backup = destination.with_name(f".{destination.name}.sync-backup-{uuid.uuid4().hex}")
                shutil.rmtree(stage)
                shutil.copytree(source, stage, symlinks=False)
                if destination.exists():
                    destination.rename(backup)
                try:
                    stage.rename(destination)
                except OSError:
                    if backup.exists() and not destination.exists():
                        backup.rename(destination)
                    raise
                if backup.exists():
                    shutil.rmtree(backup)
                completed += 1
            elif item["action"] == "remove":
                if target.is_symlink() or not target.is_file():
                    failures.append({"path": str(target), "reason": "Destination changed after preview"})
                    continue
                target.unlink()
                completed += 1
            else:
                relative = target.relative_to(destination)
                source_file = source / relative
                if source_file.is_symlink() or not source_file.is_file() or target.is_symlink():
                    failures.append({"path": str(target), "reason": "Source or destination changed after preview"})
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source_file, target)
                completed += 1
        except OSError as exc:
            failures.append({"path": str(target), "reason": type(exc).__name__})
    return {**result, "dry_run": False, "changed": completed > 0,
            "changed_count": completed, "failures": failures}
