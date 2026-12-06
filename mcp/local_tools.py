from __future__ import annotations

import os
import re
import shutil
import hashlib
import shlex
import subprocess
import sys
import tempfile
import base64
import io
import json
import math
import urllib.error
import urllib.request
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from datetime import datetime
from pathlib import Path
from typing import Any


_MAX_FILE_BYTES=25*1024*1024
_WINDOWS_ZONES={"Israel Standard Time":"Asia/Jerusalem","UTC":"Etc/UTC","Pacific Standard Time":"America/Los_Angeles",
    "Mountain Standard Time":"America/Denver","Central Standard Time":"America/Chicago","Eastern Standard Time":"America/New_York",
    "GMT Standard Time":"Europe/London","W. Europe Standard Time":"Europe/Berlin","Tokyo Standard Time":"Asia/Tokyo",
    "India Standard Time":"Asia/Kolkata","AUS Eastern Standard Time":"Australia/Sydney"}


def _zone_name(now: datetime) -> str | None:
    key=getattr(now.tzinfo,"key",None)
    if key: return str(key)
    env=os.environ.get("TZ")
    if env and "/" in env: return env
    try:
        from tzlocal import get_localzone_name
        name=get_localzone_name()
        if name: return name
    except (ImportError,OSError,LookupError):
        pass
    if os.name=="nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,r"SYSTEM\CurrentControlSet\Control\TimeZoneInformation") as key_handle:
                windows_name,_=winreg.QueryValueEx(key_handle,"TimeZoneKeyName")
            return _WINDOWS_ZONES.get(str(windows_name))
        except (OSError,ImportError):
            return None
    return "Etc/UTC" if now.tzname() in {"UTC", "GMT", "UTC+00:00"} else None


def _local_path(value: str) -> Path:
    path=Path(value).expanduser()
    return path.absolute()


def _reject_link(path: Path) -> None:
    if path.is_symlink(): raise ValueError("symbolic links are not supported")


def _regular_source(value: str) -> tuple[Path,os.stat_result]:
    path=_local_path(value); _reject_link(path)
    if not path.exists() or not path.is_file(): raise ValueError("source must be an existing regular file")
    stat=path.stat()
    if stat.st_size>_MAX_FILE_BYTES: raise ValueError("file exceeds the 25 MiB limit")
    return path,stat


def _mutate_gate(args: dict[str,Any]) -> tuple[bool,bool]:
    dry=bool(args.get("dry_run",True)); confirm=bool(args.get("confirm",False))
    return dry or not confirm,dry


def _script_interpreter(value: str | None, script: Path) -> str:
    configured=value
    if value in {"private-choice-1","private-choice-2","private-choice-3"}:
        choice=value.rsplit("-",1)[1]
        configured=os.environ.get(f"POSTGRES_COMMON_SCRIPT_INTERPRETER_{choice}")
        if not configured:
            raise ValueError(f"Set POSTGRES_COMMON_SCRIPT_INTERPRETER_{choice} to configure this interpreter alias")
    if configured:
        if "\n" in configured or "\r" in configured or "\0" in configured:
            raise ValueError("interpreter must identify one executable")
        executable=shutil.which(configured)
        if executable is None:
            candidate=Path(configured).expanduser()
            if candidate.is_file(): executable=str(candidate.resolve())
        if not executable:
            raise ValueError("configured script interpreter was not found")
        return executable

    with script.open("r",encoding="utf-8",errors="replace") as handle:
        first=handle.readline(4096).strip()
    if first.startswith("#!"):
        try: parts=shlex.split(first[2:].strip(),posix=os.name!="nt")
        except ValueError: parts=[]
        if parts:
            if Path(parts[0]).name.casefold() in {"env","env.exe"} and len(parts)==2:
                parts=parts[1:]
            elif Path(parts[0]).name.casefold() in {"env","env.exe"}:
                parts=[]
            if len(parts)==1:
                executable=shutil.which(parts[0])
                if executable: return executable
    extension=script.suffix.casefold()
    candidates={".sh":["bash","sh"],".bash":["bash"],".zsh":["zsh"],".ps1":["pwsh","powershell"]}.get(extension,[])
    for candidate in candidates:
        executable=shutil.which(candidate)
        if executable: return executable
    raise ValueError("interpreter is not configured and could not be inferred from the script")


def run_shell_script(args:dict[str,Any])->dict[str,Any]:
    raw_path=Path(str(args["path"])).expanduser()
    if not raw_path.is_absolute(): raise ValueError("path must be absolute")
    if raw_path.is_symlink() or getattr(raw_path,"is_junction",lambda:False)():
        raise ValueError("script path must not be a symbolic link or junction")
    if not raw_path.is_file(): raise ValueError("path must identify an existing regular script file")
    script=raw_path.resolve()
    stat=script.stat()
    if stat.st_size>_MAX_FILE_BYTES: raise ValueError("script exceeds the 25 MiB limit")
    argv=args.get("args") or []
    if not isinstance(argv,list) or len(argv)>128 or any(not isinstance(item,str) or len(item)>16000 for item in argv):
        raise ValueError("args must be an array of at most 128 strings, each no longer than 16,000 characters")
    executable=_script_interpreter(args.get("interpreter"),script)
    name=Path(executable).name.casefold()
    if name in {"pwsh","pwsh.exe","powershell","powershell.exe"}:
        command=[executable,"-NoProfile","-NonInteractive","-File",str(script),*argv]
    else:
        command=[executable,str(script),*argv]
    from postgres_mcp import _sanitize_error
    summary={"script":str(script),"script_sha256":hashlib.sha256(script.read_bytes()).hexdigest(),
             "interpreter":Path(executable).name,"cwd":None}
    cwd=args.get("cwd")
    if cwd:
        cwd_path=Path(str(cwd)).expanduser().resolve()
        if not cwd_path.is_dir(): raise ValueError("cwd must identify an existing directory")
    else:
        cwd_path=script.parent
    summary["cwd"]=str(cwd_path)
    if not args.get("confirm",False):
        return {"executed":False,"confirmation_required":True,**summary,
                "argument_count":len(argv),"note":"Set confirm=true to run the script."}
    timeout=max(1,min(int(args.get("timeout_s",300)),21600))
    try:
        completed=subprocess.run(command,cwd=str(cwd_path),shell=False,capture_output=True,
                                 text=True,encoding="utf-8",errors="replace",timeout=timeout,check=False)
        return {"executed":True,"timed_out":False,"exit_code":completed.returncode,**summary,
                "argument_count":len(argv),"stdout":_sanitize_error(completed.stdout[-20000:]),
                "stderr":_sanitize_error(completed.stderr[-20000:]),
                "output_truncated":len(completed.stdout)>20000 or len(completed.stderr)>20000}
    except subprocess.TimeoutExpired as exc:
        stdout=exc.stdout.decode("utf-8",errors="replace") if isinstance(exc.stdout,bytes) else (exc.stdout or "")
        stderr=exc.stderr.decode("utf-8",errors="replace") if isinstance(exc.stderr,bytes) else (exc.stderr or "")
        return {"executed":True,"timed_out":True,"timeout_seconds":timeout,**summary,
                "argument_count":len(argv),"stdout":_sanitize_error(stdout[-20000:]),
                "stderr":_sanitize_error(stderr[-20000:]),
                "output_truncated":len(stdout)>20000 or len(stderr)>20000}
    except OSError as exc:
        return {"executed":False,"error_type":type(exc).__name__,"error":"could not start the configured script interpreter.",**summary}


def set_dotenv_variable(args:dict[str,Any])->dict[str,Any]:
    path=Path(str(args["path"])).expanduser()
    if not path.is_absolute(): raise ValueError("path must be absolute")
    if path.is_symlink() or getattr(path,"is_junction",lambda:False)():
        raise ValueError("configuration path must not be a symbolic link or junction")
    if not path.is_file(): raise ValueError("path must identify an existing regular file")
    if path.stat().st_size>_MAX_FILE_BYTES: raise ValueError("configuration file exceeds the 25 MiB limit")
    name=args["name"]
    if not isinstance(name,str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*",name):
        raise ValueError("name must be a valid environment variable identifier")
    value=args["value"]
    if not isinstance(value,str) or any(char in value for char in "\r\n\0"):
        raise ValueError("value must be a single-line string without NUL characters")
    raw=path.read_bytes()
    bom=b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
    body=raw[len(bom):]
    try: text=body.decode("utf-8")
    except UnicodeDecodeError as exc: raise ValueError("configuration file must be UTF-8 text") from exc
    newline="\r\n" if "\r\n" in text else "\n"
    lines=text.splitlines(keepends=True)
    match=re.compile(r"^(\s*(?:export\s+)?"+re.escape(name)+r"\s*=).*(\r?\n)?$")
    indexes=[i for i,line in enumerate(lines) if match.match(line)]
    if len(indexes)>1: raise ValueError("configuration contains duplicate assignments for this variable")
    escaped=value.replace("\\","\\\\").replace('"','\\"')
    replacement=f'{name}="{escaped}"'
    if indexes:
        i=indexes[0]; m=match.match(lines[i]); assert m is not None
        replacement=m.group(1)+f'"{escaped}"'+(m.group(2) or "")
        lines[i]=replacement
    else:
        if lines and not lines[-1].endswith(("\n","\r")): lines[-1]+=newline
        lines.append(replacement+newline)
    updated=(bom+"".join(lines).encode("utf-8"))
    if not args.get("confirm",False) or args.get("dry_run",True):
        return {"path":str(path),"name":name,"updated":False,"dry_run":bool(args.get("dry_run",True)),
                "requires_confirm":not bool(args.get("confirm",False)),"changed":updated!=raw}
    if updated==raw:
        return {"path":str(path),"name":name,"updated":False,"changed":False}
    with tempfile.NamedTemporaryFile(dir=path.parent,prefix=path.name+".",suffix=".tmp",delete=False) as handle:
        temp=Path(handle.name)
        try:
            handle.write(updated); handle.flush(); os.fsync(handle.fileno())
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
    try:
        shutil.copystat(path,temp)
        os.replace(temp,path)
    finally:
        temp.unlink(missing_ok=True)
    return {"path":str(path),"name":name,"updated":True,"changed":True}


def remove_untracked_file(args:dict[str,Any])->dict[str,Any]:
    path=Path(str(args["path"])).expanduser()
    if not path.is_absolute(): raise ValueError("path must be absolute")
    if path.is_symlink() or getattr(path,"is_junction",lambda:False)():
        raise ValueError("target must not be a symbolic link or junction")
    if not path.is_file(): raise ValueError("path must identify an existing regular file")
    path=path.resolve(strict=True)
    try:
        root_result=subprocess.run(["git","-C",str(path.parent),"rev-parse","--show-toplevel"],
            shell=False,capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=10,check=False)
    except (OSError,subprocess.TimeoutExpired) as exc:
        raise ValueError("could not determine the Git working tree for this file") from exc
    if root_result.returncode:
        raise ValueError("target must be inside a Git working tree")
    root=Path(root_result.stdout.strip()).resolve()
    try: relative=path.relative_to(root).as_posix()
    except ValueError as exc: raise ValueError("target must be inside the Git working tree") from exc
    try:
        tracked=subprocess.run(["git","-C",str(root),"ls-files","--error-unmatch","--",relative],
            shell=False,capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=10,check=False)
    except (OSError,subprocess.TimeoutExpired) as exc:
        raise ValueError("could not verify whether Git tracks the target") from exc
    if tracked.returncode==0: raise ValueError("refusing to delete a file tracked by Git")
    if tracked.returncode!=1: raise ValueError("Git could not determine whether it tracks the target")
    dry=bool(args.get("dry_run",True)); confirm=bool(args.get("confirm",False))
    if dry or not confirm:
        return {"path":str(path),"repository":str(root),"tracked":False,"deleted":False,
                "dry_run":dry,"requires_confirm":not confirm}
    size=path.stat().st_size
    path.unlink()
    return {"path":str(path),"repository":str(root),"tracked":False,"deleted":True,"bytes":size}


def run(name: str,args: dict[str,Any])->dict[str,Any]:
    if name == "cursor_agent_cli":
        action=str(args.get("action","help"))
        if action not in {"help","version","models","about","search_bundle"}:
            raise ValueError("action must be help, version, models, about, or search_bundle")
        timeout=max(1,min(int(args.get("timeout_seconds",60)),120))
        if action=="search_bundle":
            bundle=args.get("bundle_file")
            if not bundle: raise ValueError("bundle_file is required for search_bundle")
            path,stat=_regular_source(str(bundle))
            pattern=args.get("pattern")
            if not pattern: raise ValueError("pattern is required for search_bundle")
            try: regex=re.compile(str(pattern),re.IGNORECASE if args.get("ignore_case",True) else 0)
            except re.error as exc: raise ValueError(f"invalid regular expression: {exc}") from exc
            text=path.read_text(encoding="utf-8",errors="replace")
            context=max(0,min(int(args.get("context_chars",200)),4000))
            limit=max(1,min(int(args.get("max_matches",30)),100)); matches=[]
            for match in regex.finditer(text):
                start=max(0,match.start()-context); end=min(len(text),match.end()+context)
                matches.append({"offset":match.start(),"match":match.group(0)[:1000],"context":text[start:end]})
                if len(matches)>limit: break
            truncated=len(matches)>limit
            matches=matches[:limit]
            from postgres_mcp import _sanitize_error
            for item in matches:
                item["match"]=_sanitize_error(item["match"]); item["context"]=_sanitize_error(item["context"])
            return {"action":action,"bundle_file":str(path),"size_bytes":stat.st_size,
                    "matches":matches,"match_count":len(matches),"truncated":truncated}
        command_names=("cursor-agent.exe","cursor-agent","agent.exe","agent") if os.name=="nt" else ("cursor-agent","agent")
        executable=next((shutil.which(candidate) for candidate in command_names if shutil.which(candidate)),None)
        if executable is None:
            return {"action":action,"available":False,"message":"Cursor Agent CLI was not found on PATH."}
        argv={"help":["--help"],"version":["--version"],"models":["models"],"about":["about"]}.get(action)
        assert argv is not None
        try:
            completed=subprocess.run([executable,*argv],capture_output=True,text=True,encoding="utf-8",errors="replace",
                                     timeout=timeout,check=False)
        except subprocess.TimeoutExpired as exc:
            from postgres_mcp import _sanitize_error
            output=exc.stdout.decode("utf-8",errors="replace") if isinstance(exc.stdout,bytes) else (exc.stdout or "")
            return {"action":action,"available":True,"timed_out":True,"timeout_seconds":timeout,
                    "output":_sanitize_error(output[-20000:])}
        from postgres_mcp import _sanitize_error
        output=(completed.stdout+completed.stderr)[-20000:]
        return {"action":action,"available":True,"executable":os.path.basename(executable),
                "exit_code":completed.returncode,"output":_sanitize_error(output),
                "output_truncated":len(completed.stdout+completed.stderr)>20000}

    if name == "run_os_command":
        raw=args["command"]
        shell=bool(args.get("shell",True))
        if isinstance(raw,str):
            command_text=raw.strip()
            if not command_text: raise ValueError("command must not be empty")
            if shell:
                command: str|list[str]=command_text
            else:
                raise ValueError("shell=false requires command as an array of executable and arguments")
        elif isinstance(raw,list) and all(isinstance(item,str) for item in raw):
            if not raw or not raw[0].strip(): raise ValueError("command array must start with a non-empty executable")
            if len(raw)>128 or any(len(item)>16000 for item in raw): raise ValueError("command array exceeds the configured size limits")
            command=(subprocess.list2cmdline(raw) if os.name=="nt" else shlex.join(raw)) if shell else raw
            command_text=shlex.join(raw)
        else:
            raise ValueError("command must be a string or an array of strings")
        if len(command_text)>16000: raise ValueError("command exceeds the 16,000 character limit")
        from postgres_mcp import _sanitize_error
        display_command=_sanitize_error(command_text)
        if not bool(args.get("confirm",False)):
            return {"executed":False,"confirmation_required":True,"command":display_command,
                    "shell":shell,"cwd":args.get("cwd")}
        cwd=args.get("cwd")
        if cwd:
            cwd_path=Path(cwd).expanduser().resolve()
            if not cwd_path.is_dir(): raise ValueError("cwd must be an existing directory")
            cwd=str(cwd_path)
        else:
            cwd=None
        timeout=max(1,min(int(args.get("timeout_s",120)),3600))
        try:
            completed=subprocess.run(command,cwd=cwd,shell=shell,capture_output=True,text=True,
                                     encoding="utf-8",errors="replace",timeout=timeout,check=False)
            stdout=_sanitize_error(completed.stdout[-30000:])
            stderr=_sanitize_error(completed.stderr[-30000:])
            return {"executed":True,"timed_out":False,"command":display_command,"shell":shell,
                    "cwd":cwd,"exit_code":completed.returncode,"stdout":stdout,"stderr":stderr,
                    "output_truncated":len(completed.stdout)>30000 or len(completed.stderr)>30000}
        except subprocess.TimeoutExpired as exc:
            stdout=exc.stdout.decode("utf-8",errors="replace") if isinstance(exc.stdout,bytes) else (exc.stdout or "")
            stderr=exc.stderr.decode("utf-8",errors="replace") if isinstance(exc.stderr,bytes) else (exc.stderr or "")
            return {"executed":True,"timed_out":True,"timeout_seconds":timeout,"command":display_command,
                    "cwd":cwd,"stdout":_sanitize_error(stdout[-30000:]),"stderr":_sanitize_error(stderr[-30000:]),
                    "output_truncated":len(stdout)>30000 or len(stderr)>30000}

    if name == "run_shell_script":
        return run_shell_script(args)

    if name == "set_dotenv_variable":
        return set_dotenv_variable(args)

    if name == "remove_untracked_file":
        return remove_untracked_file(args)

    if name == "storage_plus_30":
        try: existing=Decimal(str(args["existing_gb"]))
        except (InvalidOperation,ValueError) as exc: raise ValueError("existing_gb must be a finite number") from exc
        if not existing.is_finite() or existing<0: raise ValueError("existing_gb must be a finite non-negative number")
        adjusted=existing*Decimal("1.3")
        rounded=(adjusted/Decimal(10)).quantize(Decimal("1"),rounding=ROUND_HALF_UP)*10
        return {"existing_gb":float(existing),"with_30_percent_headroom_gb":float(adjusted),
                "rounded_gb":int(rounded),"rounding":"nearest 10 GB; ties round upward"}

    if name == "run_postgres_mcp_smoke":
        from pathlib import Path
        repo=Path(args.get("repo_path") or Path(__file__).resolve().parent.parent).expanduser().resolve()
        mcp_dir=repo/"mcp"
        if not (mcp_dir/"postgres_mcp.py").is_file() or not (mcp_dir/"catalog.py").is_file():
            raise ValueError("repo_path must identify a repository containing mcp/postgres_mcp.py and mcp/catalog.py")
        timeout=max(1,min(int(args.get("timeout",300)),600))
        tail_lines=max(1,min(int(args.get("tail_lines",40)),200))
        env=os.environ.copy()
        env["PYTHONPATH"]=str(mcp_dir)+(os.pathsep+env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        script=("import json,postgres_mcp; from catalog import load_catalog; "
                "tools=load_catalog(); known=postgres_mcp._CORE_TOOLS|postgres_mcp._SESSION_TOOLS|postgres_mcp._POSTGRES_TOOLS|postgres_mcp._GRAPH_TOOLS; "
                "print(json.dumps({'server':postgres_mcp.SERVER_NAME,'contracts':len(tools),'registered':sum(t.name in known for t in tools)}))")
        try:
            proc=subprocess.run([sys.executable,"-B","-c",script],cwd=repo,env=env,capture_output=True,
                                text=True,timeout=timeout,check=False)
        except subprocess.TimeoutExpired:
            return {"ok":False,"timed_out":True,"timeout_seconds":timeout,"output":[]}
        lines=(proc.stdout+proc.stderr).splitlines()
        summary=None
        if proc.returncode==0 and proc.stdout.strip():
            try: summary=json.loads(proc.stdout.strip().splitlines()[-1])
            except json.JSONDecodeError: summary=None
        return {"ok":proc.returncode==0 and summary is not None,"exit_code":proc.returncode,
                "summary":summary,"output":lines[-tail_lines:],"checks":["import MCP server","load tool catalog","count registered handlers"]}

    if name == "evaluation_score":
        context=str(args["context"])
        options=[str(option) for option in args["options"]]
        norm=str(args.get("norm", "mean"))
        if norm == "private-choice-2": norm="mean"
        if not options or len(options)>32: raise ValueError("options must contain between 1 and 32 strings")
        context_tokens=re.findall(r"[\w'-]+",context.casefold())
        context_counts:dict[str,int]={}
        for token in context_tokens: context_counts[token]=context_counts.get(token,0)+1
        raw=[]
        for option in options:
            tokens=re.findall(r"[\w'-]+",option.casefold())
            if not tokens: raw.append(-20.0); continue
            # A transparent local baseline: average context token log-frequency.
            score=sum(math.log1p(context_counts.get(token,0)) for token in tokens)
            raw.append(score/len(tokens) if norm=="mean" else score)
        peak=max(raw)
        weights=[math.exp(max(-60.0,score-peak)) for score in raw]
        total=sum(weights) or 1.0
        ranked=sorted(({"option":option,"score":score,"probability":weight/total}
                       for option,score,weight in zip(options,raw,weights)),
                      key=lambda row:row["probability"],reverse=True)
        return {"ranking":ranked,"best_option":ranked[0]["option"],"method":"context-token-frequency baseline",
                "note":"This is a local heuristic, not a language-model likelihood."}

    if name == "embed_service":
        action=str(args.get("action", "status"))
        configured=bool(os.environ.get("POSTGRES_COMMON_EMBEDDING_URL"))
        model=os.environ.get("POSTGRES_COMMON_EMBEDDING_MODEL")
        if action in {"install","configure","unconfigure"}:
            return {"action":action,"changed":False,"supported":False,
                    "message":"This MCP server reports embedding configuration but does not install packages or mutate its parent process environment."}
        result={"action":action,"configured":configured,"model":model,"ready":False,"dimensions":None}
        if action=="selfcheck":
            if not configured: return {**result,"message":"Set POSTGRES_COMMON_EMBEDDING_URL to enable the embedding service."}
            from postgres_mcp import _embed
            vector=_embed(["embedding service self-check"])[0]
            result.update({"ready":True,"dimensions":len(vector)})
        return result

    if name == "hermes_mem0_backend_check":
        action=str(args.get("action", "config"))
        base=os.environ.get("MEM0_HOST") or os.environ.get("MEM0_BASE_URL")
        configured=bool(base)
        result={"action":action,"configured":configured,"host_configured":configured,
                "api_key_configured":bool(os.environ.get("MEM0_API_KEY")),"reachable":None}
        if action=="ensure":
            return {**result,"changed":False,"supported":False,
                    "message":"Backend installation/configuration is not performed by this local MCP server."}
        if action=="probe" and base:
            url=base.rstrip("/")+"/health"
            request=urllib.request.Request(url,headers={"Accept":"application/json"})
            try:
                with urllib.request.urlopen(request,timeout=5) as response:
                    result.update({"reachable":200 <= response.status < 300,"http_status":response.status})
            except (urllib.error.URLError,TimeoutError,OSError) as exc:
                result.update({"reachable":False,"error_type":type(exc).__name__})
        elif action=="probe":
            result["message"]="Set MEM0_HOST or MEM0_BASE_URL to probe the configured backend."
        return result

    if name=="current_local_date":
        now=datetime.now().astimezone(); offset=now.strftime("%z")
        if len(offset)==5: offset=offset[:3]+":"+offset[3:]
        zone=_zone_name(now)
        return {"date":now.date().isoformat(),"weekday":now.strftime("%A"),"local_datetime":now.isoformat(timespec="seconds"),
                "timezone_iana":zone,"utc_offset":offset,"iana_available":zone is not None}

    if name=="file_text_extract":
        path,stat=_regular_source(args["path"])
        text=path.read_text(encoding="utf-8",errors="replace")
        flags=re.IGNORECASE if args.get("ignore_case",True) else 0
        try: pattern=re.compile(str(args["pattern"]),flags)
        except re.error as exc: raise ValueError(f"invalid regular expression: {exc}") from exc
        context=max(0,min(int(args.get("context_chars",200)),4000)); limit=max(1,min(int(args.get("max_matches",5)),100))
        hits=[]
        for match in pattern.finditer(text):
            start=max(0,match.start()-context); end=min(len(text),match.end()+context)
            hits.append({"offset":match.start(),"match":match.group(0)[:1000],"context":text[start:end]})
            if len(hits)>=limit: break
        from postgres_mcp import _sanitize_error
        for hit in hits:
            hit["match"]=_sanitize_error(hit["match"])
            hit["context"]=_sanitize_error(hit["context"])
        return {"path":str(path),"size_bytes":stat.st_size,"matches":hits,"match_count":len(hits),"truncated":len(hits)>=limit}

    if name=="extract_pdf_text":
        payload:bytes
        source:dict[str,Any]
        if args.get("pdf_path"):
            path,stat=_regular_source(args["pdf_path"])
            if stat.st_size>_MAX_FILE_BYTES: raise ValueError("PDF exceeds the 25 MiB limit")
            payload=path.read_bytes(); source={"path":str(path)}
        elif args.get("json_path"):
            path,stat=_regular_source(args["json_path"])
            raw=path.read_text(encoding="utf-8")
            try: record=json.loads(raw)
            except json.JSONDecodeError as exc: raise ValueError("json_path does not contain valid UTF-8 JSON") from exc
            field=str(args.get("base64_field") or "pdf_base64")
            encoded=record.get(field) if isinstance(record,dict) else None
            if not isinstance(encoded,str): raise ValueError(f"JSON field {field!r} must contain a base64 string")
            try: payload=base64.b64decode(encoded,validate=True)
            except (ValueError,base64.binascii.Error) as exc: raise ValueError("configured JSON field is not valid base64") from exc
            source={"json_path":str(path),"base64_field":field}
        else:
            raise ValueError("provide pdf_path or json_path")
        if len(payload)>_MAX_FILE_BYTES: raise ValueError("PDF exceeds the 25 MiB limit")
        text=""; method="pypdf"; errors=[]
        try:
            from pypdf import PdfReader
            reader=PdfReader(io.BytesIO(payload),strict=False)
            if len(reader.pages)>1000: raise ValueError("PDF exceeds the 1000-page limit")
            text="\n".join(page.extract_text() or "" for page in reader.pages)
        except ImportError:
            errors.append("pypdf is not installed")
        except Exception as exc:
            errors.append(f"pypdf: {type(exc).__name__}: {exc}")
        if not text.strip():
            method="pdftotext"
            command=["pdftotext","-layout","-","-"]
            try:
                completed=subprocess.run(command,input=payload,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=60,check=False)
                if completed.returncode==0: text=completed.stdout.decode("utf-8",errors="replace")
                else: errors.append("pdftotext returned a non-zero exit status")
            except (OSError,subprocess.TimeoutExpired) as exc:
                errors.append(f"pdftotext: {type(exc).__name__}")
        if not text.strip():
            method="strings"
            try:
                completed=subprocess.run(["strings","-n","4"],input=payload,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=30,check=False)
                if completed.returncode==0: text=completed.stdout.decode("utf-8",errors="replace")
                else: errors.append("strings returned a non-zero exit status")
            except (OSError,subprocess.TimeoutExpired) as exc:
                errors.append(f"strings: {type(exc).__name__}")
        from postgres_mcp import _sanitize_error
        text=_sanitize_error(text)
        limit=100000
        return {**source,"bytes":len(payload),"characters":len(text),"text":text[:limit],"truncated":len(text)>limit,
                "method":method,"errors":errors if not text.strip() else []}

    if name=="local_file_create":
        path=_local_path(args["path"]); _reject_link(path)
        content=str(args["content"]).encode("utf-8")
        if len(content)>_MAX_FILE_BYTES: raise ValueError("content exceeds the 25 MiB limit")
        exists=path.exists()
        if exists and (not path.is_file() or not args.get("overwrite",False)): raise FileExistsError("destination exists; set overwrite=true to replace a regular file")
        gated,dry=_mutate_gate(args)
        if gated: return {"path":str(path),"created":False,"dry_run":dry,"requires_confirm":not bool(args.get("confirm",False)),"bytes":len(content)}
        if not path.parent.is_dir(): raise ValueError("parent directory must already exist")
        if args.get("overwrite",False):
            with tempfile.NamedTemporaryFile(dir=path.parent,prefix=path.name+".",suffix=".tmp",delete=False) as handle:
                tmp=Path(handle.name); handle.write(content); handle.flush(); os.fsync(handle.fileno())
            try: os.replace(tmp,path)
            finally: tmp.unlink(missing_ok=True)
        else:
            with path.open("xb") as handle: handle.write(content)
        return {"path":str(path),"created":True,"bytes":len(content)}

    if name=="local_file_copy":
        source,stat=_regular_source(args["source"]); destination=_local_path(args["destination"]); _reject_link(destination)
        if destination.exists() and (not args.get("overwrite",False) or not destination.is_file()): raise FileExistsError("destination exists and overwrite is disabled")
        gated,dry=_mutate_gate(args)
        if gated: return {"source":str(source),"destination":str(destination),"copied":False,"dry_run":dry,"requires_confirm":not bool(args.get("confirm",False)),"bytes":stat.st_size}
        if not destination.parent.is_dir(): raise ValueError("destination parent directory must already exist")
        if args.get("overwrite",False):
            with tempfile.NamedTemporaryFile(dir=destination.parent,prefix=destination.name+".",suffix=".tmp",delete=False) as handle: tmp=Path(handle.name)
            try: shutil.copyfile(source,tmp); shutil.copystat(source,tmp); os.replace(tmp,destination)
            finally: tmp.unlink(missing_ok=True)
        else:
            with source.open("rb") as src, destination.open("xb") as dst: shutil.copyfileobj(src,dst)
        return {"source":str(source),"destination":str(destination),"copied":True,"bytes":stat.st_size}

    if name=="local_file_delete":
        path=_local_path(args["path"]); _reject_link(path)
        if not path.exists() or not path.is_file(): raise ValueError("path must be an existing regular file")
        size=path.stat().st_size; gated,dry=_mutate_gate(args)
        if gated: return {"path":str(path),"deleted":False,"dry_run":dry,"requires_confirm":not bool(args.get("confirm",False)),"bytes":size}
        path.unlink()
        return {"path":str(path),"deleted":True,"bytes":size}

    if name=="local_file_rename":
        source,stat=_regular_source(args["source"]); destination=_local_path(args["destination"]); _reject_link(destination)
        if destination.exists(): raise FileExistsError("destination must not exist")
        gated,dry=_mutate_gate(args)
        if gated: return {"source":str(source),"destination":str(destination),"renamed":False,"dry_run":dry,"requires_confirm":not bool(args.get("confirm",False))}
        if not destination.parent.is_dir(): raise ValueError("destination parent directory must already exist")
        source.rename(destination)
        return {"source":str(source),"destination":str(destination),"renamed":True,"bytes":stat.st_size}

    if name=="open_local_file":
        path,stat=_regular_source(args["path"])
        if sys.platform=="darwin":
            command=["open"]
            if args.get("app"): command.extend(["-a",str(args["app"])])
            command.append(str(path))
        elif os.name=="nt":
            os.startfile(str(path))
            return {"opened":True,"path":str(path),"size_bytes":stat.st_size,"app":"default file association"}
        else:
            command=["xdg-open",str(path)]
        subprocess.Popen(command,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        return {"opened":True,"path":str(path),"size_bytes":stat.st_size,"app":args.get("app") or "default file association"}

    raise NotImplementedError(name)
