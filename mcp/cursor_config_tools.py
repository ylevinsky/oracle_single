from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
import tomllib
from pathlib import Path
from typing import Any, Iterator


_TEXT_SUFFIXES={".json",".jsonc",".yaml",".yml",".toml",".ini",".cfg",".conf",".env",".txt",".md"}
_SQLITE_SUFFIXES={".db",".sqlite",".sqlite3"}
_MAX_FILE_BYTES=2*1024*1024
_MAX_SQLITE_BYTES=50*1024*1024
_MAX_FILES=2000
_MAX_TOTAL_BYTES=100*1024*1024
_SECRET_KEY=re.compile(r"(?:password|passwd|secret|token|api.?key|private.?key|credential|authorization|access.?key)",re.I)
_SECRET_VALUE=re.compile(r"(?i)(?:bearer\s+[a-z0-9._~+/=-]{12,}|\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,}|xox[baprs]-[A-Za-z0-9-]{15,}|(?:AKIA|ASIA)[A-Z0-9]{16}|sk-[A-Za-z0-9_-]{20,})|-----BEGIN [A-Z ]*PRIVATE KEY-----)")


def enforce_cursor_permissions(args:dict[str,Any])->dict[str,Any]:
    """Restrict Cursor settings permissions to the current user."""
    dry_run=bool(args.get("dry_run",False))
    appdata=Path(os.environ.get("APPDATA",Path.home()/"AppData"/"Roaming"))
    roots=[appdata/"Cursor"/"User",Path.home()/".cursor"]
    targets=[]
    for root in roots:
        if root.is_symlink() or not root.is_dir():
            continue
        targets.append(root)
    if not targets:
        return {"available":True,"dry_run":dry_run,"changed":False,"paths":[],
                "reason":"No Cursor settings directories were found"}
    if dry_run:
        return {"available":True,"dry_run":True,"changed":False,
                "paths":[str(path) for path in targets],
                "reason":"Preview only; no permissions were changed"}

    if os.name=="nt":
        try:
            identity=subprocess.run(["whoami.exe"],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL,timeout=5,shell=False,check=False)
        except (OSError,subprocess.TimeoutExpired) as exc:
            return {"available":False,"dry_run":False,"changed":False,
                    "reason":f"Could not identify the current Windows user ({type(exc).__name__})"}
        user=identity.stdout.decode("utf-8",errors="replace").strip() if identity.returncode==0 else ""
        if not user or len(user)>256 or any(ord(ch)<32 for ch in user):
            return {"available":False,"dry_run":False,"changed":False,
                    "reason":"Could not identify a safe current Windows user name"}
        icacls=shutil.which("icacls.exe") or shutil.which("icacls")
        if not icacls:
            return {"available":False,"dry_run":False,"changed":False,"reason":"icacls was not found"}
        results=[]
        for path in targets:
            try:
                result=subprocess.run([icacls,str(path),"/grant:r",f"{user}:(OI)(CI)F","/T","/C"],
                                      stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL,timeout=60,shell=False,check=False)
            except (OSError,subprocess.TimeoutExpired) as exc:
                results.append({"path":str(path),"available":False,"reason":type(exc).__name__})
                continue
            results.append({"path":str(path),"available":result.returncode==0,
                            "reason":None if result.returncode==0 else "icacls failed; output suppressed"})
    else:
        results=[]
        for root in targets:
            candidates=[root]
            for current,dirs,files in os.walk(root,followlinks=False):
                base=Path(current)
                dirs[:]=[name for name in dirs if not (base/name).is_symlink()]
                candidates.extend(base/name for name in files if not (base/name).is_symlink())
            failed=0
            for path in candidates:
                try:
                    mode=stat.S_IMODE(path.stat(follow_symlinks=False).st_mode)
                    path.chmod(mode & 0o700,follow_symlinks=False)
                except (OSError,NotImplementedError):
                    failed+=1
            results.append({"path":str(root),"available":failed==0,
                            "reason":None if failed==0 else f"Could not update permissions on {failed} entries"})
    success=all(row["available"] for row in results)
    return {"available":success,"dry_run":False,"changed":success,
            "paths":results,"reason":None if success else "One or more settings directories could not be updated"}


def _redact(value: Any, key: str) -> str:
    if _SECRET_KEY.search(key): return "[REDACTED]"
    text=str(value)
    if re.search(r"-----BEGIN [A-Z ]*PRIVATE KEY-----",text): return "[REDACTED]"
    if _SECRET_VALUE.search(text): return "[REDACTED]"
    text=re.sub(r"(?i)(password|passwd|token|api[_-]?key|secret|authorization)\s*[:=]\s*([^\s,;]+)",r"\1=[REDACTED]",text)
    text=re.sub(r"(?i)(://[^:/\s]+:)[^@/\s]+@",r"\1[REDACTED]@",text)
    return _SECRET_VALUE.sub("[REDACTED]",text)


def _flatten(value: Any, prefix: str="") -> Iterator[tuple[str,Any]]:
    if isinstance(value,dict):
        for key,item in value.items():
            name=f"{prefix}.{key}" if prefix else str(key)
            yield from _flatten(item,name)
    elif isinstance(value,list):
        for index,item in enumerate(value): yield from _flatten(item,f"{prefix}[{index}]")
    else:
        yield prefix,value


def _candidate_files(roots:list[str],include_sqlite:bool)->Iterator[Path]:
    suffixes=_TEXT_SUFFIXES|(_SQLITE_SUFFIXES if include_sqlite else set())
    for raw in roots:
        root=Path(raw).expanduser()
        if root.is_symlink(): continue
        if root.is_file():
            if root.suffix.lower() in suffixes: yield root
            continue
        if not root.is_dir(): continue
        for current,dirs,files in os.walk(root,followlinks=False):
            dirs[:]=[name for name in dirs if name not in {".git","node_modules","Cache","Code Cache"}
                     and not (Path(current)/name).is_symlink()]
            for filename in files:
                path=Path(current)/filename
                if path.suffix.lower() in suffixes and not path.is_symlink(): yield path


def _flatten_sqlite(path:Path)->Iterator[tuple[str,Any]]:
    uri=path.resolve().as_uri()+"?mode=ro"
    connection=sqlite3.connect(uri,uri=True,timeout=2)
    try:
        tables=connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' LIMIT 100").fetchall()
        for (table,) in tables:
            quoted='"'+str(table).replace('"','""')+'"'
            try:
                cursor=connection.execute(f"SELECT * FROM {quoted} LIMIT 2000")
                columns=[d[0] for d in cursor.description or []]
                for row_index,row in enumerate(cursor):
                    for column,value in zip(columns,row):
                        if isinstance(value,(str,int,float,bool)) or value is None:
                            yield f"{table}[{row_index}].{column}",value
            except sqlite3.Error:
                continue
    finally:
        connection.close()


def _flatten_text(path:Path,text:str)->Iterator[tuple[str,Any]]:
    try:
        if path.suffix.lower()==".toml":
            yield from _flatten(tomllib.loads(text)); return
        if path.suffix.lower() in {".json",".jsonc"}:
            yield from _flatten(json.loads(text)); return
    except (ValueError,TypeError):
        pass
    text=re.sub(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----",
                "[REDACTED PRIVATE KEY]",text)
    for index,line in enumerate(text.splitlines(),1):
        match=re.match(r"^\s*([\w.$-]+)\s*[:=]\s*(.*?)\s*$",line)
        if match:
            yield f"line[{index}].{match.group(1)}",match.group(2).strip("\"'")
        else:
            yield f"line[{index}]",line


def search(args:dict[str,Any])->dict[str,Any]:
    pattern=args.get("pattern"); get_key=args.get("get_key")
    if not pattern and not get_key: raise ValueError("provide pattern or get_key to bound the configuration search")
    try: regex=re.compile(str(pattern),re.I) if pattern else None
    except re.error as exc: raise ValueError(f"invalid regular expression: {exc}") from exc
    roots=args.get("roots") or []
    if not roots:
        appdata=Path(os.environ.get("APPDATA",Path.home()/"AppData"/"Roaming"))
        roots=[str(appdata/"Cursor"/"User"/"globalStorage"),str(appdata/"Cursor"/"User"/"workspaceStorage"),
               str(Path.home()/".cursor")]
    max_hits=max(1,min(int(args.get("max_hits",80)),500))
    keys_only=bool(args.get("keys_only",False)); include_sqlite=bool(args.get("include_sqlite",True))
    hits=[]; errors=[]; scanned=0; total_bytes=0; truncated=False
    for path in _candidate_files([str(root) for root in roots],include_sqlite):
        if scanned>=_MAX_FILES or total_bytes>=_MAX_TOTAL_BYTES:
            truncated=True; break
        try:
            size=path.stat().st_size
            cap=_MAX_SQLITE_BYTES if path.suffix.lower() in _SQLITE_SUFFIXES else _MAX_FILE_BYTES
            if size>cap: continue
            if total_bytes+size>_MAX_TOTAL_BYTES: truncated=True; break
            total_bytes+=size; scanned+=1
            items=_flatten_sqlite(path) if path.suffix.lower() in _SQLITE_SUFFIXES else _flatten_text(path,path.read_text(encoding="utf-8",errors="replace"))
            for key,value in items:
                key=str(key)
                if get_key and key.casefold()!=str(get_key).casefold() and key.rsplit(".",1)[-1].casefold()!=str(get_key).casefold(): continue
                value_text="" if value is None else str(value)
                searchable=key if keys_only else key+" "+value_text
                if regex and not regex.search(searchable): continue
                row={"file":str(path),"key":key}
                if not keys_only: row["value"]=_redact(value_text,key)
                hits.append(row)
                if len(hits)>=max_hits:
                    truncated=True; break
            if len(hits)>=max_hits: break
        except (OSError,sqlite3.Error,UnicodeError) as exc:
            if len(errors)<20: errors.append({"file":str(path),"error_type":type(exc).__name__})
    return {"roots":roots,"files_scanned":scanned,"bytes_scanned":total_bytes,"hits":hits,
            "hit_count":len(hits),"truncated":truncated,"errors":errors,
            "note":"Credential-like keys and common token formats are redacted. SQLite databases are opened read-only."}
