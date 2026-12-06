from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


_CONFIG_SUFFIXES={".json",".jsonc",".toml",".yaml",".yml",".ini",".cfg",".conf",".env"}
_SKIP_DIRS={".git","cache","code cache","gpu cache","logs","node_modules","backups"}
_SECRET_KEY=re.compile(r"(?:password|passwd|secret|token|api.?key|private.?key|credential|authorization|access.?key)",re.I)
_SECRET_TOKEN=re.compile(r"(?i)(?:bearer\s+[a-z0-9._~+/=-]{12,}|\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,}|xox[baprs]-[A-Za-z0-9-]{15,}|(?:AKIA|ASIA)[A-Z0-9]{16}|sk-[A-Za-z0-9_-]{20,})|-----BEGIN [A-Z ]*PRIVATE KEY-----)")


def _roots()->list[Path]:
    candidates=[]
    for variable in ("HERMES_HOME","HERMES_DATA_DIR"):
        if os.environ.get(variable): candidates.append(Path(os.environ[variable]).expanduser())
    candidates.extend([
        Path.home()/".hermes",
        Path(os.environ.get("APPDATA",Path.home()/"AppData"/"Roaming"))/"Hermes",
        Path(os.environ.get("LOCALAPPDATA",Path.home()/"AppData"/"Local"))/"Hermes",
    ])
    roots=[]; seen=set()
    for path in candidates:
        try:
            resolved=path.resolve()
            key=str(resolved).casefold() if os.name=="nt" else str(resolved)
            if resolved.is_dir() and key not in seen:
                seen.add(key); roots.append(resolved)
        except OSError:
            continue
    return roots


def _iter_files(roots:list[Path],suffixes:set[str],excluded_names:set[str],backup_root:Path|None=None)->list[tuple[Path,Path]]:
    result=[]
    for root in roots:
        for current,dirs,files in os.walk(root,followlinks=False):
            kept=[]
            for directory in dirs:
                candidate=Path(current)/directory
                if directory.casefold() in _SKIP_DIRS or candidate.is_symlink(): continue
                if backup_root is not None and candidate.resolve()==backup_root.resolve(): continue
                kept.append(directory)
            dirs[:]=kept
            for filename in files:
                path=Path(current)/filename
                if path.is_symlink() or path.suffix.casefold() not in suffixes: continue
                if path.name.casefold() in excluded_names: continue
                if path.name.casefold().endswith(("-wal","-shm","-journal")): continue
                try:
                    if path.stat().st_size>200*1024*1024: continue
                except OSError:
                    continue
                result.append((root,path))
                if len(result)>=2000: return result
    return result


def _sanitize_json(value:Any,key:str="")->Any:
    if _SECRET_KEY.search(key): return "[REDACTED]"
    if isinstance(value,dict): return {str(k):_sanitize_json(v,str(k)) for k,v in value.items()}
    if isinstance(value,list): return [_sanitize_json(item,key) for item in value]
    if isinstance(value,str):
        value=re.sub(r"(?i)(://[^:/\s]+:)[^@/\s]+@",r"\1[REDACTED]@",value)
        return _SECRET_TOKEN.sub("[REDACTED]",value)
    return value


def _sanitize_text(text:str)->str:
    text=re.sub(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----","[REDACTED PRIVATE KEY]",text)
    text=re.sub(r"(?im)^(\s*[^#\n]*(?:password|passwd|secret|token|api.?key|private.?key|credential|authorization|access.?key)[^:=\n]*\s*[:=]\s*).+$",r"\1[REDACTED]",text)
    text=re.sub(r"(?i)(://[^:/\s]+:)[^@/\s]+@",r"\1[REDACTED]@",text)
    return _SECRET_TOKEN.sub("[REDACTED]",text)


def run(args:dict[str,Any])->dict[str,Any]:
    what=str(args.get("what","all"))
    if what not in {"all","databases","configs"}: raise ValueError("what must be all, databases, or configs")
    roots=_roots()
    if not roots: return {"ok":False,"created":False,"reason":"No Hermes data directory was found; set HERMES_HOME."}
    configured_backup=os.environ.get("POSTGRES_COMMON_HERMES_BACKUP_DIR")
    backup_root=Path(configured_backup).expanduser().resolve() if configured_backup else roots[0]/"backups"
    selected_dbs=[str(x).casefold() for x in args.get("dbs",[]) if str(x).strip()]
    database_suffixes={".db",".sqlite",".sqlite3"}
    db_files=[]
    if what in {"all","databases"}:
        db_files=_iter_files(roots,database_suffixes,{"declarative_performance_observer.db"},backup_root)
        db_files=[item for item in db_files if "cache" not in item[1].name.casefold()]
        if selected_dbs:
            db_files=[item for item in db_files if item[1].name.casefold() in selected_dbs or item[1].stem.casefold() in selected_dbs]
            found={item[1].name.casefold() for item in db_files}|{item[1].stem.casefold() for item in db_files}
            missing=sorted(set(selected_dbs)-found)
            if missing: raise ValueError("requested SQLite database selection was not found")

    config_files=[]
    if what in {"all","configs"}:
        config_files=_iter_files(roots,_CONFIG_SUFFIXES,set(),backup_root)
        config_files=[item for item in config_files if not _SECRET_KEY.search(item[1].name)]
    if not db_files and not config_files:
        return {"ok":False,"created":False,"roots_scanned":len(roots),"reason":"No matching Hermes databases or configuration files were found."}

    backup_root.mkdir(parents=True,exist_ok=True)
    if not backup_root.is_dir(): raise ValueError("backup destination must be a directory")
    stamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    snapshot=backup_root/f"hermes_backup_{stamp}"
    snapshot.mkdir()
    created_dbs=[]; created_configs=[]
    root_labels={root:f"root{index}-{root.name}" for index,root in enumerate(roots)}
    try:
        for root,path in db_files:
            relative=Path(root_labels[root])/path.relative_to(root)
            destination=snapshot/"databases"/relative
            destination.parent.mkdir(parents=True,exist_ok=True)
            source_uri=path.resolve().as_uri()+"?mode=ro"
            source=sqlite3.connect(source_uri,uri=True,timeout=5)
            target=sqlite3.connect(destination)
            try:
                source.backup(target,pages=256,sleep=0.02)
            finally:
                target.close()
                source.close()
            created_dbs.append({"name":path.name,"file":str(destination.relative_to(snapshot))})
        for root,path in config_files:
            relative=Path(root_labels[root])/path.relative_to(root)
            destination=snapshot/"configs"/relative
            destination.parent.mkdir(parents=True,exist_ok=True)
            text=path.read_text(encoding="utf-8",errors="replace")
            if path.suffix.casefold() in {".json",".jsonc"}:
                try:
                    text=json.dumps(_sanitize_json(json.loads(text)),ensure_ascii=False,indent=2)+"\n"
                except json.JSONDecodeError:
                    text=_sanitize_text(text)
            else:
                text=_sanitize_text(text)
            destination.write_text(text,encoding="utf-8")
            created_configs.append({"name":path.name,"file":str(destination.relative_to(snapshot))})
    except Exception:
        shutil.rmtree(snapshot,ignore_errors=True)
        raise

    retain=max(1,min(int(args.get("retain",10)),100))
    snapshots=sorted((p for p in backup_root.iterdir() if p.is_dir() and re.fullmatch(r"hermes_backup_\d{8}T\d{12}Z",p.name)),
                     key=lambda p:p.name,reverse=True)
    removed=[]
    for old in snapshots[retain:]:
        if old.resolve().parent==backup_root.resolve():
            shutil.rmtree(old)
            removed.append(old.name)
    return {"ok":True,"created":True,"backup_dir":str(snapshot),"databases":created_dbs,
            "configs":created_configs,"database_count":len(created_dbs),"config_count":len(created_configs),
            "retention":retain,"removed_old_backups":removed,
            "note":"Configuration copies redact credential-like keys and common token formats."}
