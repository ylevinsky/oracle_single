from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any


def run(args: dict[str, Any]) -> dict[str, Any]:
    links = args.get("links") or []
    if args.get("name") is not None or args.get("target") is not None:
        if links:
            raise ValueError("use either links or the name/target pair, not both")
        if not args.get("name") or not args.get("target"):
            raise ValueError("provide both name and target")
        links = [{"name": args["name"], "target": args["target"]}]
    if not isinstance(links, list) or not 1 <= len(links) <= 50:
        raise ValueError("provide between 1 and 50 links")

    base = str(args.get("base", "temp"))
    if base == "temp":
        root = Path(os.environ.get("POSTGRES_COMMON_TEMP_LINK_DIR") or
                    (Path(tempfile.gettempdir()) / "postgres-common-links")).expanduser().resolve()
    elif base == "local_bin":
        root = Path(os.environ.get("POSTGRES_COMMON_LOCAL_BIN_DIR") or
                    (Path.home() / ".local" / "bin")).expanduser().resolve()
        if not root.exists() and not args.get("allow_local_bin_create", False):
            raise ValueError("local_bin does not exist; set allow_local_bin_create=true to create it")
    else:
        raise ValueError("base must be temp or local_bin")

    replace = bool(args.get("replace", False))
    dry_run = bool(args.get("dry_run", True))
    plan = []
    destinations: set[str] = set()
    for item in links:
        if not isinstance(item, dict):
            raise ValueError("each link must be an object with name and target")
        name = str(item.get("name", "")).strip()
        target_text = str(item.get("target", "")).strip()
        if not name or name in {".", ".."} or Path(name).name != name or "/" in name or "\\" in name:
            raise ValueError("link names must be simple file names")
        if not target_text:
            raise ValueError(f"target is required for link {name!r}")
        key = name.casefold() if os.name == "nt" else name
        if key in destinations:
            raise ValueError(f"duplicate link name {name!r}")
        destinations.add(key)
        destination = root / name
        target = Path(target_text).expanduser().resolve()
        exists = destination.is_symlink() or destination.exists()
        is_link = destination.is_symlink()
        if exists and not (replace and is_link):
            raise FileExistsError(f"destination already exists and cannot be replaced: {destination}")
        plan.append({"name": name, "target": str(target), "path": str(destination),
                     "replaces_symlink": bool(exists and is_link)})

    if dry_run:
        return {"base": base, "directory": str(root), "dry_run": True, "created": False,
                "links": plan, "note": "Set dry_run=false to create the symbolic links."}

    if not root.exists():
        if base == "local_bin" and not args.get("allow_local_bin_create", False):
            raise ValueError("local_bin does not exist; set allow_local_bin_create=true to create it")
        root.mkdir(parents=True, exist_ok=True)
    if not root.is_dir():
        raise ValueError("link base must be a directory")

    old_targets: dict[Path, Path] = {}
    created: list[Path] = []
    try:
        for item in plan:
            destination = Path(item["path"])
            if destination.is_symlink():
                old_targets[destination] = destination.readlink()
                destination.unlink()
            target = Path(item["target"])
            destination.symlink_to(target, target_is_directory=target.is_dir())
            created.append(destination)
    except OSError as exc:
        for destination in reversed(created):
            try:
                if destination.is_symlink():
                    destination.unlink()
            except OSError:
                pass
        for destination, old_target in old_targets.items():
            try:
                if not destination.exists() and not destination.is_symlink():
                    destination.symlink_to(old_target, target_is_directory=old_target.is_dir())
            except OSError:
                pass
        raise RuntimeError(f"could not create the symbolic links: {type(exc).__name__}") from None

    return {"base": base, "directory": str(root), "dry_run": False, "created": True,
            "links": plan, "created_count": len(created)}


def ensure_service_deployer_config_link(args: dict[str, Any]) -> dict[str, Any]:
    deployer = Path(str(args["deployer_dir"])).expanduser().resolve()
    config = Path(str(args["config_dir"])).expanduser().resolve()
    if not deployer.is_dir():
        raise ValueError("deployer_dir must be an existing directory")
    if not config.is_dir():
        raise ValueError("config_dir must be an existing directory")
    destination = deployer / "config"
    if destination.is_symlink():
        current = destination.resolve(strict=False)
        if current == config:
            return {"created": False, "already_configured": True, "link": str(destination),
                    "target": str(config)}
        raise FileExistsError("deployer_dir/config is already a symbolic link to a different target")
    if destination.exists():
        raise FileExistsError("deployer_dir/config already exists and is not a symbolic link")
    if args.get("dry_run", True) or not args.get("confirm", False):
        return {"created": False, "already_configured": False, "requires_confirm": not bool(args.get("confirm", False)),
                "dry_run": bool(args.get("dry_run", True)), "link": str(destination), "target": str(config)}
    try:
        destination.symlink_to(config, target_is_directory=True)
    except OSError as exc:
        raise RuntimeError(f"could not create the deployer config link: {type(exc).__name__}") from None
    return {"created": True, "link": str(destination), "target": str(config)}
