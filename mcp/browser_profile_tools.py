from __future__ import annotations

import json
import os
import shutil
import sqlite3
import tempfile
from pathlib import Path
from typing import Any


_FILES = {
    "cookies": {"Cookies", "cookies.sqlite"},
    "passwords": {"Login Data", "logins.json", "key4.db", "cert9.db"},
}
_MAX_FILES = 32


def _is_link(path: Path) -> bool:
    try:
        return path.is_symlink() or bool(getattr(path, "is_junction", lambda: False)())
    except OSError:
        return True


def _sqlite_merge(source: Path, target: Path) -> tuple[int, list[str]]:
    merged = 0
    skipped: list[str] = []
    src = sqlite3.connect(f"file:{source.resolve().as_posix()}?mode=ro", uri=True, timeout=10)
    dst = sqlite3.connect(str(target), timeout=10)
    try:
        src_tables = [row[0] for row in src.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        dst_tables = {row[0] for row in dst.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        for table in src_tables:
            if table not in dst_tables:
                skipped.append(f"{table}: table missing in target")
                continue
            source_columns = {row[1] for row in src.execute(f'PRAGMA table_info("{table.replace(chr(34), chr(34)*2)}")')}
            target_info = list(dst.execute(f'PRAGMA table_info("{table.replace(chr(34), chr(34)*2)}")'))
            common = [row[1] for row in target_info if row[1] in source_columns]
            if not common:
                skipped.append(f"{table}: no common columns")
                continue
            pk = [row[1] for row in sorted(target_info, key=lambda item: item[5]) if row[5] and row[1] in common]
            if not pk:
                skipped.append(f"{table}: no target primary key")
                continue
            quoted_table='"'+table.replace('"','""')+'"'
            quoted_columns=','.join('"'+column.replace('"','""')+'"' for column in common)
            placeholders=','.join("?" for _ in common)
            cursor=src.execute(f"SELECT {quoted_columns} FROM {quoted_table}")
            while True:
                rows=cursor.fetchmany(500)
                if not rows: break
                before=dst.total_changes
                dst.executemany(f"INSERT OR IGNORE INTO {quoted_table} ({quoted_columns}) VALUES ({placeholders})",rows)
                merged += dst.total_changes-before
        dst.commit()
    finally:
        dst.close(); src.close()
    return merged, skipped


def migrate_browser_profile(args: dict[str, Any]) -> dict[str, Any]:
    source=Path(str(args.get("source_profile_dir") or "").strip()).expanduser()
    target=Path(str(args.get("target_profile_dir") or "").strip()).expanduser()
    if not source.is_dir() or _is_link(source) or not target.is_dir() or _is_link(target):
        raise ValueError("source_profile_dir and target_profile_dir must be existing regular directories")
    source=source.resolve(); target=target.resolve()
    if source==target or source in target.parents or target in source.parents:
        raise ValueError("source and target profile directories must be distinct and non-nested")
    scope=str(args.get("scope") or "both").casefold()
    mode=str(args.get("mode") or "replace").casefold()
    if scope not in {"both","cookies","passwords"}:
        raise ValueError("scope must be both, cookies, or passwords")
    if mode not in {"replace","merge"}:
        raise ValueError("mode must be replace or merge")
    groups=["cookies","passwords"] if scope=="both" else [scope]
    allowed=set().union(*(_FILES[group] for group in groups))
    files=[path for path in source.iterdir() if path.name in allowed and path.is_file() and not _is_link(path)]
    if len(files)>_MAX_FILES:
        raise ValueError("profile contains more than 32 supported data files")
    plan=[]
    for path in files:
        destination=target/path.name
        plan.append({"file":path.name,"bytes":path.stat().st_size,
                     "action":"merge_sqlite" if mode=="merge" and path.name in {"Cookies","cookies.sqlite","Login Data"} and destination.exists() else
                              "preserve_existing" if mode=="merge" and destination.exists() else
                              "copy_replace" if mode=="replace" else "copy_missing"})
    dry_run=bool(args.get("dry_run",True))
    keychain_supplied=bool(args.get("source_keychain_service") or args.get("target_keychain_service"))
    result={"available":True,"changed":False,"dry_run":dry_run,"scope":scope,"mode":mode,
            "source_profile_dir":str(source),"target_profile_dir":str(target),"files":plan,
            "keychain_migration_performed":False,
            "warnings":["Encrypted browser values remain encrypted; no keychain or OS credential store is migrated."]}
    if keychain_supplied:
        result["warnings"].append("Keychain service names were not used by this file-transfer operation.")
    if dry_run:
        result["confirm_required"]="Set dry_run=false to perform the planned file transfer"
        return result
    copied=[]; merged_rows=0; skipped=[]
    for path in files:
        destination=target/path.name
        if mode=="merge" and destination.exists():
            if path.name in {"Cookies","cookies.sqlite","Login Data"}:
                try:
                    count,rows_skipped=_sqlite_merge(path,destination)
                    merged_rows+=count; skipped.extend(f"{path.name}: {item}" for item in rows_skipped)
                    copied.append({"file":path.name,"action":"merged","rows_added":count})
                except (sqlite3.Error,OSError) as exc:
                    skipped.append(f"{path.name}: merge failed ({type(exc).__name__})")
            else:
                skipped.append(f"{path.name}: preserved existing target file")
            continue
        if path.name in {"Cookies","cookies.sqlite","Login Data"}:
            fd,temporary=tempfile.mkstemp(prefix=".browser-profile-",dir=str(target))
            os.close(fd)
            try:
                source_db=sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro",uri=True,timeout=10)
                target_db=sqlite3.connect(temporary,timeout=10)
                source_db.backup(target_db)
                target_db.close(); source_db.close()
                os.replace(temporary,destination)
            except BaseException:
                try: os.unlink(temporary)
                except OSError: pass
                raise
        else:
            fd,temporary=tempfile.mkstemp(prefix=".browser-profile-",dir=str(target))
            os.close(fd)
            try:
                shutil.copy2(path,temporary)
                os.replace(temporary,destination)
            except BaseException:
                try: os.unlink(temporary)
                except OSError: pass
                raise
        copied.append({"file":path.name,"action":"copied"})
    result.update(dry_run=False,changed=bool(copied),files=copied,
                  merged_rows=merged_rows,skipped=skipped)
    return result
