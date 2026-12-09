from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
from pathlib import Path
from typing import Any


def run_pr_unapproved(args: dict[str,Any]) -> dict[str,Any]:
    repos=args.get("repos") or []
    if not isinstance(repos,list) or len(repos)>100:
        raise ValueError("repos must be a list of at most 100 repository names")
    selected=[]
    for repo in repos:
        if not isinstance(repo,str) or not re.fullmatch(r"(?:[A-Za-z0-9_.-]+/)?[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",repo.strip()):
            raise ValueError("repos must contain owner/repository or host/owner/repository names")
        if repo.strip() not in selected: selected.append(repo.strip())
    max_prs=args.get("max_prs",100)
    if isinstance(max_prs,bool) or not isinstance(max_prs,int) or not 1<=max_prs<=500:
        raise ValueError("max_prs must be an integer from 1 to 500")
    repo_path=str(args.get("repo_path") or "").strip()
    if repo_path:
        path=Path(repo_path).expanduser()
        if not path.is_dir() or path.is_symlink() or getattr(path,"is_junction",lambda:False)():
            raise ValueError("repo_path must be an existing regular non-link directory")
        repo_path=str(path.resolve())
    dry_run=bool(args.get("dry_run",True)); confirm=bool(args.get("confirm",False))
    plan={"repos":selected,"max_prs":max_prs,"skip_describe":bool(args.get("skip_describe",False)),
          "repo_path":repo_path or None}
    if dry_run or not confirm:
        return {"available":True,"completed":False,"dry_run":True,"plan":plan,
                "confirm_required":not confirm}
    configured=os.environ.get("POSTGRES_COMMON_RUN_PR_UNAPPROVED_COMMAND","").strip()
    if not configured:
        return {"available":False,"completed":False,"dry_run":False,"plan":plan,
                "reason":"Set POSTGRES_COMMON_RUN_PR_UNAPPROVED_COMMAND to the configured PR automation command"}
    try: command=json.loads(configured)
    except json.JSONDecodeError: command=shlex.split(configured,posix=os.name!="nt")
    if not isinstance(command,list) or not command or any(not isinstance(item,str) or not item for item in command):
        raise ValueError("POSTGRES_COMMON_RUN_PR_UNAPPROVED_COMMAND must be a command string or JSON string array")
    payload={**plan,"dry_run":False,"confirm":confirm}
    try:
        result=subprocess.run([*command,"--json-stdin"],input=json.dumps(payload).encode("utf-8"),
                              stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=3600,
                              shell=False,check=False)
    except subprocess.TimeoutExpired as exc:
        from database_registry_tools import _redact
        raw=exc.stdout or b""
        if isinstance(raw,str): raw=raw.encode("utf-8",errors="replace")
        return {"available":True,"completed":False,"dry_run":False,"timed_out":True,
                "output":_redact(raw[:65536].decode("utf-8",errors="replace")),
                "output_truncated":len(raw)>65536}
    except OSError as exc:
        return {"available":False,"completed":False,"dry_run":False,"plan":plan,
                "reason":f"PR automation command could not start ({type(exc).__name__})"}
    from database_registry_tools import _redact
    output=_redact(result.stdout[:65536].decode("utf-8",errors="replace"))
    return {"available":True,"completed":result.returncode==0,"dry_run":False,
            "exit_code":result.returncode,"plan":plan,"output":output,
            "output_truncated":len(result.stdout)>65536}


def run_pr_apply(args: dict[str,Any]) -> dict[str,Any]:
    repos=args.get("repos") or []
    if not isinstance(repos,list) or len(repos)>100:
        raise ValueError("repos must be a list of at most 100 repository names")
    selected=[]
    for repo in repos:
        if not isinstance(repo,str) or not re.fullmatch(r"(?:[A-Za-z0-9_.-]+/)?[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",repo.strip()):
            raise ValueError("repos must contain owner/repository or host/owner/repository names")
        if repo.strip() not in selected: selected.append(repo.strip())
    max_prs=args.get("max_prs",5)
    if isinstance(max_prs,bool) or not isinstance(max_prs,int) or not 1<=max_prs<=100:
        raise ValueError("max_prs must be an integer from 1 to 100")
    run_id=str(args.get("run_id") or "").strip()
    if run_id and not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}",run_id):
        raise ValueError("run_id must be a simple identifier")
    status_path=str(args.get("status_path") or "").strip()
    if status_path:
        path=Path(status_path).expanduser()
        if path.is_symlink() or getattr(path,"is_junction",lambda:False)() or (path.exists() and not path.is_file()):
            raise ValueError("status_path must be a regular non-link file path")
        status_path=str(path)
    plan={"repos":selected,"max_prs":max_prs,"skip_describe":bool(args.get("skip_describe",False)),
          "run_id":run_id or None,"status_path":status_path or None}
    dry_run=bool(args.get("dry_run",True)); confirm=bool(args.get("confirm",False))
    if dry_run or not confirm:
        return {"available":True,"completed":False,"dry_run":True,"plan":plan,
                "confirm_required":not confirm}
    configured=os.environ.get("POSTGRES_COMMON_RUN_PR_APPLY_COMMAND","").strip()
    if not configured:
        return {"available":False,"completed":False,"dry_run":False,"plan":plan,
                "reason":"Set POSTGRES_COMMON_RUN_PR_APPLY_COMMAND to the configured PR apply command"}
    try: command=json.loads(configured)
    except json.JSONDecodeError: command=shlex.split(configured,posix=os.name!="nt")
    if not isinstance(command,list) or not command or any(not isinstance(item,str) or not item for item in command):
        raise ValueError("POSTGRES_COMMON_RUN_PR_APPLY_COMMAND must be a command string or JSON string array")
    try:
        result=subprocess.run([*command,"--json-stdin"],input=json.dumps({**plan,"dry_run":False,"confirm":True}).encode("utf-8"),
                              stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=7200,
                              shell=False,check=False)
    except subprocess.TimeoutExpired as exc:
        from database_registry_tools import _redact
        raw=exc.stdout or b""
        if isinstance(raw,str): raw=raw.encode("utf-8",errors="replace")
        return {"available":True,"completed":False,"dry_run":False,"timed_out":True,
                "output":_redact(raw[:65536].decode("utf-8",errors="replace")),
                "output_truncated":len(raw)>65536}
    except OSError as exc:
        return {"available":False,"completed":False,"dry_run":False,"plan":plan,
                "reason":f"PR apply command could not start ({type(exc).__name__})"}
    from database_registry_tools import _redact
    output=_redact(result.stdout[:65536].decode("utf-8",errors="replace"))
    return {"available":True,"completed":result.returncode==0,"dry_run":False,
            "exit_code":result.returncode,"plan":plan,"output":output,
            "output_truncated":len(result.stdout)>65536}
