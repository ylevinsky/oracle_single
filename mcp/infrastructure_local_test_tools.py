from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
from pathlib import Path
from typing import Any


_MAX_PATHS = 100
_MAX_OUTPUT = 65536


def infrastructure_local_pg_tests(args: dict[str, Any]) -> dict[str, Any]:
    configured = os.environ.get("POSTGRES_COMMON_INFRA_PG_TEST_COMMAND", "").strip()
    if not configured:
        return {"available": False, "executed": False,
                "reason": "Set POSTGRES_COMMON_INFRA_PG_TEST_COMMAND to the configured PostgreSQL infrastructure test command"}
    try:
        command = json.loads(configured)
    except json.JSONDecodeError:
        command = shlex.split(configured, posix=os.name != "nt")
    if not isinstance(command, list) or not command or any(not isinstance(part, str) or not part for part in command):
        raise ValueError("POSTGRES_COMMON_INFRA_PG_TEST_COMMAND must be a command string or JSON string array")
    repo = Path(str(args.get("repo") or "").strip()).expanduser()
    if not repo.is_dir() or repo.is_symlink() or getattr(repo, "is_junction", lambda: False)():
        raise ValueError("repo must be an existing regular directory")
    paths = args.get("paths") or []
    if not isinstance(paths, list) or len(paths) > _MAX_PATHS:
        raise ValueError("paths must be a list of at most 100 repository-relative paths")
    selected: list[str] = []
    root = repo.resolve()
    for raw in paths:
        if not isinstance(raw, str) or not raw.strip() or "\x00" in raw:
            raise ValueError("each path must be a non-empty repository-relative path")
        candidate = Path(raw.strip())
        if candidate.is_absolute() or ".." in candidate.parts:
            raise ValueError("paths must not be absolute or traverse outside the repository")
        resolved = (root / candidate).resolve()
        try:
            resolved.relative_to(root)
        except ValueError as exc:
            raise ValueError("paths must resolve within the repository") from exc
        if not resolved.exists():
            raise ValueError(f"selected path does not exist: {raw.strip()}")
        selected.append(raw.strip())
    keyword = str(args.get("keyword") or "").strip()
    if len(keyword) > 256 or any(ord(char) < 32 for char in keyword):
        raise ValueError("keyword must be at most 256 characters without control characters")
    db_name = str(args.get("db_name") or "").strip()
    if db_name and (len(db_name) > 128 or not re.fullmatch(r"[A-Za-z0-9_.-]+", db_name)):
        raise ValueError("db_name must be a simple database identifier")
    argv = [*command]
    if selected:
        argv.extend(["--paths", *selected])
    if keyword:
        argv.extend(["--keyword", keyword])
    if db_name:
        argv.extend(["--db-name", db_name])
    try:
        result = subprocess.run(argv, cwd=str(root), stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=1800, shell=False, check=False)
    except subprocess.TimeoutExpired as exc:
        from database_registry_tools import _redact

        output = exc.stdout or b""
        if isinstance(output, str):
            output = output.encode("utf-8", errors="replace")
        rendered = _redact(output[:_MAX_OUTPUT].decode("utf-8", errors="replace"))
        return {"available": True, "executed": True, "timed_out": True,
                "timeout_seconds": 1800, "output": rendered,
                "output_truncated": len(output) > _MAX_OUTPUT}
    except OSError as exc:
        return {"available": False, "executed": False,
                "reason": f"Configured test command could not start ({type(exc).__name__})"}
    from database_registry_tools import _redact

    text = result.stdout[:_MAX_OUTPUT].decode("utf-8", errors="replace")
    text = _redact(text)
    return {"available": True, "executed": True, "passed": result.returncode == 0,
            "exit_code": result.returncode, "repo": str(root), "paths": selected,
            "keyword": keyword or None, "db_name": db_name or None,
            "output": text, "output_truncated": len(result.stdout) > _MAX_OUTPUT}


def infrastructure_local_branch_test(args: dict[str, Any]) -> dict[str, Any]:
    configured=os.environ.get("POSTGRES_COMMON_INFRA_BRANCH_TEST_COMMAND","").strip()
    if not configured:
        return {"available":False,"executed":False,
                "reason":"Set POSTGRES_COMMON_INFRA_BRANCH_TEST_COMMAND to the configured branch-test command"}
    try: command=json.loads(configured)
    except json.JSONDecodeError: command=shlex.split(configured,posix=os.name!="nt")
    if not isinstance(command,list) or not command or any(not isinstance(item,str) or not item for item in command):
        raise ValueError("POSTGRES_COMMON_INFRA_BRANCH_TEST_COMMAND must be a command string or JSON string array")
    repo=Path(str(args.get("repo") or "").strip()).expanduser()
    if not repo.is_dir() or repo.is_symlink() or getattr(repo,"is_junction",lambda:False)():
        raise ValueError("repo must be an existing regular directory")
    root=repo.resolve()
    port=args.get("port",8765)
    if isinstance(port,bool) or not isinstance(port,int) or not 1<=port<=65535:
        raise ValueError("port must be an integer from 1 to 65535")
    db_name=str(args.get("db_name") or "").strip()
    if db_name and (len(db_name)>128 or not re.fullmatch(r"[A-Za-z0-9_.-]+",db_name)):
        raise ValueError("db_name must be a simple database identifier")
    argv=[*command,"--repo",str(root),"--port",str(port)]
    if db_name: argv.extend(["--db-name",db_name])
    try:
        result=subprocess.run(argv,cwd=str(root),stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT,timeout=1800,shell=False,check=False)
    except subprocess.TimeoutExpired as exc:
        from database_registry_tools import _redact
        raw=exc.stdout or b""
        if isinstance(raw,str): raw=raw.encode("utf-8",errors="replace")
        return {"available":True,"executed":True,"timed_out":True,"port":port,
                "output":_redact(raw[:_MAX_OUTPUT].decode("utf-8",errors="replace")),
                "output_truncated":len(raw)>_MAX_OUTPUT}
    except OSError as exc:
        return {"available":False,"executed":False,
                "reason":f"Configured branch-test command could not start ({type(exc).__name__})"}
    from database_registry_tools import _redact
    return {"available":True,"executed":True,"passed":result.returncode==0,
            "exit_code":result.returncode,"repo":str(root),"db_name":db_name or None,
            "port":port,"output":_redact(result.stdout[:_MAX_OUTPUT].decode("utf-8",errors="replace")),
            "output_truncated":len(result.stdout)>_MAX_OUTPUT}
