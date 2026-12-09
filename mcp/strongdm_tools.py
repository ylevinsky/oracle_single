from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from typing import Any


def _sdm(executable: str, arguments: list[str], timeout: int=30) -> tuple[int | None,str,str | None]:
    try:
        result=subprocess.run([executable,*arguments],stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                              timeout=timeout,shell=False,check=False)
    except subprocess.TimeoutExpired:
        return None,"","timeout"
    except OSError as exc:
        return None,"",type(exc).__name__
    from database_registry_tools import _redact
    output=_redact(result.stdout[:32768].decode("utf-8",errors="replace"))
    return result.returncode,output,None


def sdm_login(args: dict[str,Any]) -> dict[str,Any]:
    executable=shutil.which(os.environ.get("SDM_CLI_PATH","sdm"))
    if not executable:
        return {"available":False,"authenticated":False,"reason":"StrongDM CLI was not found"}
    try: wait_seconds=float(args.get("wait_seconds",0))
    except (TypeError,ValueError): raise ValueError("wait_seconds must be numeric") from None
    if not 0<=wait_seconds<=300: raise ValueError("wait_seconds must be between 0 and 300 seconds")
    code,output,error=_sdm(executable,["status"],30)
    if error:
        return {"available":False,"authenticated":False,"reason":f"StrongDM status command failed ({error})"}
    authenticated=code==0 and not re.search(r"(?i)not\s+logged\s+in|not\s+authenticated|login\s+required",output)
    login_started=False
    if not authenticated and bool(args.get("open_app",False)):
        if not bool(args.get("confirm",False)):
            return {"available":True,"authenticated":False,"confirm_required":True,
                    "reason":"Set confirm=true to launch the StrongDM login flow"}
        login_code,login_output,login_error=_sdm(executable,["login"],30)
        login_started=login_error is None and login_code==0
        if login_error:
            return {"available":False,"authenticated":False,"login_started":False,
                    "reason":f"StrongDM login command failed ({login_error})"}
        deadline=time.monotonic()+wait_seconds
        while wait_seconds and time.monotonic()<deadline:
            time.sleep(min(2,deadline-time.monotonic()))
            code,output,error=_sdm(executable,["status"],20)
            if error is None and code==0 and not re.search(r"(?i)not\s+logged\s+in|not\s+authenticated|login\s+required",output):
                authenticated=True; break
    result={"available":True,"authenticated":authenticated,"login_started":login_started,
            "wait_seconds":wait_seconds,"status":output[:4000]}
    resource_filter=str(args.get("resource_filter") or "").strip()
    if resource_filter:
        if len(resource_filter)>256 or any(ord(ch)<32 for ch in resource_filter):
            raise ValueError("resource_filter must be at most 256 characters without controls")
        list_code,list_output,list_error=_sdm(executable,["list"],30)
        if list_error:
            result["resource_filter_available"]=False
            result["resource_filter_reason"]=f"StrongDM resource listing failed ({list_error})"
        else:
            rows=[line.strip()[:1000] for line in list_output.splitlines()
                  if resource_filter.casefold() in line.casefold()][:100]
            result["resource_filter_available"]=list_code==0
            result["matching_resources"]=rows
            result["resource_matches_truncated"]=sum(resource_filter.casefold() in line.casefold() for line in list_output.splitlines())>100
    if bool(args.get("probe_ssh",False)):
        port=args.get("local_ssh_port"); user=str(args.get("local_ssh_user") or "").strip()
        if isinstance(port,bool) or not isinstance(port,int) or not 1<=port<=65535:
            raise ValueError("local_ssh_port must be an integer from 1 to 65535 when probe_ssh is true")
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}",user):
            raise ValueError("local_ssh_user must be a simple SSH user name when probe_ssh is true")
        ssh=shutil.which("ssh")
        if not ssh:
            result["ssh_probe"]={"available":False,"reason":"OpenSSH client was not found"}
        else:
            try:
                probe=subprocess.run([ssh,"-o","BatchMode=yes","-o","ConnectTimeout=5","-o","StrictHostKeyChecking=yes",
                                      "-p",str(port),f"{user}@127.0.0.1","exit"],stdin=subprocess.DEVNULL,
                                     stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                     timeout=10,shell=False,check=False)
                result["ssh_probe"]={"available":True,"connected":probe.returncode==0,
                                     "exit_code":probe.returncode,"port":port}
            except subprocess.TimeoutExpired:
                result["ssh_probe"]={"available":True,"connected":False,"timed_out":True,"port":port}
            except OSError as exc:
                result["ssh_probe"]={"available":False,"connected":False,
                                     "reason":f"SSH probe failed ({type(exc).__name__})"}
    return result
