from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any


_FORMULA_RE=re.compile(r"[A-Za-z0-9@+._-]{1,128}\Z")


def _brew_output(brew: str, args: list[str], timeout: int=30) -> tuple[str|None,str|None]:
    try:
        result=subprocess.run([brew,*args],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL,timeout=timeout,shell=False,check=False)
    except subprocess.TimeoutExpired:
        return None,"Homebrew command timed out"
    except OSError as exc:
        return None,f"Homebrew command could not start ({type(exc).__name__})"
    if result.returncode:
        return None,f"Homebrew command failed with exit code {result.returncode}; diagnostics suppressed"
    if len(result.stdout)>1_000_000:
        return None,"Homebrew output exceeded the 1 MB limit"
    return result.stdout.decode("utf-8",errors="replace").strip(),None


def fix_brew_path_shadow(args: dict[str,Any]) -> dict[str,Any]:
    """Find and optionally move aside earlier PATH entries hiding Homebrew binaries."""
    formula=str(args.get("formula") or "").strip()
    if not _FORMULA_RE.fullmatch(formula):
        raise ValueError("formula must be a Homebrew formula name")
    dry_run=bool(args.get("dry_run",True))
    confirm=bool(args.get("confirm",False))
    if os.name!="posix" or not shutil.which("brew"):
        return {"available":False,"formula":formula,"dry_run":dry_run,
                "reason":"This tool requires macOS with Homebrew installed"}
    brew=shutil.which("brew")
    prefix_text,error=_brew_output(brew,["--prefix",formula])
    if error:
        return {"available":False,"formula":formula,"reason":error}
    prefix=Path(prefix_text or "").expanduser()
    try:
        prefix=prefix.resolve(strict=True)
    except OSError:
        return {"available":False,"formula":formula,"reason":"Homebrew returned a missing formula prefix"}
    if not prefix.is_dir():
        return {"available":False,"formula":formula,"reason":"Homebrew formula prefix is not a directory"}
    installed_bins=[]
    for subdir in ("bin","sbin"):
        directory=prefix/subdir
        if not directory.is_dir() or directory.is_symlink():
            continue
        try:
            installed_bins.extend(item for item in directory.iterdir()
                                  if item.is_file() and os.access(item,os.X_OK))
        except OSError:
            continue
    if not installed_bins:
        return {"available":True,"formula":formula,"dry_run":dry_run,"changed":False,
                "shadows":[],"reason":"No executable files were found in the formula bin or sbin directories"}
    path_dirs=[]
    for raw in os.environ.get("PATH","").split(os.pathsep):
        if not raw:
            continue
        directory=Path(raw).expanduser()
        try:
            resolved=directory.resolve(strict=True)
        except OSError:
            continue
        if resolved.is_dir() and resolved not in path_dirs:
            path_dirs.append(resolved)
    shadows=[]
    for binary in installed_bins:
        binary_dir=binary.parent.resolve()
        if binary_dir not in path_dirs:
            continue
        target_position=path_dirs.index(binary_dir)
        for directory in path_dirs[:target_position]:
            candidate=directory/binary.name
            if not candidate.exists() and not candidate.is_symlink():
                continue
            try:
                if candidate.is_dir() or (candidate.resolve()==binary.resolve()):
                    continue
                if not candidate.is_file() and not candidate.is_symlink():
                    continue
            except OSError:
                continue
            backup=candidate.with_name(candidate.name+".codex-shadow-backup")
            shadows.append({"command":binary.name,"shadow_path":str(candidate),
                            "homebrew_path":str(binary),"backup_path":str(backup),
                            "backup_exists":backup.exists() or backup.is_symlink()})
            break
    if not shadows:
        return {"available":True,"formula":formula,"dry_run":dry_run,"changed":False,
                "shadows":[],"reason":"No earlier PATH entries shadow this formula's executables"}
    blocked=[row for row in shadows if row["backup_exists"]]
    if dry_run:
        return {"available":True,"formula":formula,"dry_run":True,"changed":False,
                "shadows":shadows,"blocked_count":len(blocked),
                "reason":"Preview only; apply requires dry_run=false and confirm=true"}
    if not confirm:
        return {"available":True,"formula":formula,"dry_run":False,"changed":False,
                "shadows":shadows,"reason":"Set confirm=true to rename the shadowing PATH entries"}
    if blocked:
        return {"available":False,"formula":formula,"dry_run":False,"changed":False,
                "shadows":shadows,"reason":"A backup path already exists; no files were changed"}
    renamed=[]
    try:
        for row in shadows:
            source=Path(row["shadow_path"])
            backup=Path(row["backup_path"])
            if source.parent.resolve()!=backup.parent.resolve() or backup.exists() or backup.is_symlink():
                raise OSError("shadow path changed or backup path became occupied")
            if source.is_dir() or not (source.is_file() or source.is_symlink()):
                raise OSError("shadow path is no longer a file")
            source.rename(backup)
            renamed.append(row)
    except OSError:
        for row in reversed(renamed):
            try:
                Path(row["backup_path"]).rename(Path(row["shadow_path"]))
            except OSError:
                pass
        return {"available":False,"formula":formula,"dry_run":False,"changed":False,
                "shadows":shadows,"reason":"Could not safely move every shadow; completed moves were rolled back where possible"}
    return {"available":True,"formula":formula,"dry_run":False,"changed":True,
            "shadows":shadows,"reason":"Shadowing PATH entries were moved to adjacent backup files"}
