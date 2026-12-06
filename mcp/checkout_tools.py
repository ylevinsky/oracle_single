from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any


def _git(root: Path, *args: str) -> str:
    try:
        result=subprocess.run(["git","-C",str(root),*args],shell=False,capture_output=True,
            text=True,encoding="utf-8",errors="replace",timeout=15,check=False)
    except (OSError,subprocess.TimeoutExpired) as exc:
        raise ValueError("Git could not inspect the requested checkout") from exc
    if result.returncode:
        raise ValueError("Git could not inspect the requested checkout")
    return result.stdout.strip()


def remove_local_git_checkout(args: dict[str, Any]) -> dict[str, Any]:
    requested=Path(str(args["path"])).expanduser()
    if not requested.is_absolute():
        raise ValueError("path must be absolute")
    if requested.is_symlink() or getattr(requested,"is_junction",lambda:False)():
        raise ValueError("checkout path must not be a symbolic link or junction")
    if not requested.is_dir():
        raise ValueError("path must identify an existing Git working tree directory")
    target=requested.resolve(strict=True)
    if target == Path(target.anchor) or target == Path.home().resolve():
        raise ValueError("refusing to remove a filesystem or profile root")
    top=Path(_git(target,"rev-parse","--show-toplevel")).resolve()
    if top != target:
        raise ValueError("path must identify the working tree root, not a subdirectory")
    common_dir=Path(_git(target,"rev-parse","--git-common-dir"))
    if not common_dir.is_absolute(): common_dir=(target/common_dir).resolve()
    else: common_dir=common_dir.resolve()
    current=Path.cwd().resolve()
    try:
        current.relative_to(target)
    except ValueError:
        pass
    else:
        raise ValueError("refusing to remove the working tree containing the running process")
    branch=_git(target,"branch","--show-current") or None
    commit=_git(target,"rev-parse","--short","HEAD")
    dirty=bool(_git(target,"status","--porcelain","--untracked-files=all"))
    is_linked=target.joinpath(".git").is_file()
    common_root=common_dir.parent.resolve()
    if is_linked:
        removal={"method":"git_worktree_remove","repository":str(common_root)}
    else:
        removal={"method":"directory_removal","repository":str(target)}
    summary={"path":str(target),"branch":branch,"commit":commit,"dirty":dirty,"linked_worktree":is_linked,**removal}
    dry=bool(args.get("dry_run",True)); confirm=bool(args.get("confirm",False))
    if dry or not confirm:
        return {**summary,"removed":False,"dry_run":dry,"requires_confirm":not confirm}

    if is_linked:
        # Run outside the target tree so Windows can release its current-directory lock.
        result=subprocess.run(["git","-C",str(common_root),"worktree","remove","--force",str(target)],
            cwd=str(common_root),shell=False,capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=120,check=False)
        if result.returncode:
            raise RuntimeError("Git could not remove the linked worktree")
    else:
        shutil.rmtree(target)
    return {**summary,"removed":True,"dry_run":False}
