from __future__ import annotations

import json
import re
import shutil
import subprocess
from typing import Any


def _kubectl(args:list[str],timeout:int)->subprocess.CompletedProcess[str]:
    executable=shutil.which("kubectl.exe") or shutil.which("kubectl")
    if not executable: raise RuntimeError("kubectl was not found on PATH")
    try:
        return subprocess.run([executable,*args],capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=timeout,check=False)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"kubectl command timed out after {timeout} seconds") from None


def _json_result(result:subprocess.CompletedProcess[str])->Any:
    if result.returncode:
        from postgres_mcp import _sanitize_error
        detail=_sanitize_error((result.stderr or result.stdout or "kubectl failed").strip())[:1500]
        raise RuntimeError(f"kubectl exited {result.returncode}: {detail}")
    try: return json.loads(result.stdout)
    except json.JSONDecodeError: raise RuntimeError("kubectl returned invalid JSON") from None


def _sanitize_log(text:str)->str:
    from postgres_mcp import _sanitize_error
    text=re.sub(r"(?is)-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----","[REDACTED PRIVATE KEY]",text)
    text=re.sub(r"(?i)(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,}|xox[baprs]-[A-Za-z0-9-]{15,}|(?:AKIA|ASIA)[A-Z0-9]{16}|sk-[A-Za-z0-9_-]{20,})","[REDACTED]",text)
    return _sanitize_error(text)


def _context_flags(context:str,namespace:str)->list[str]:
    return ["--context",context,"--namespace",namespace]


def _selector(deployment:dict[str,Any])->str:
    selector=deployment.get("spec",{}).get("selector",{})
    labels=selector.get("matchLabels",{})
    terms=[f"{key}={value}" for key,value in sorted(labels.items())]
    for item in selector.get("matchExpressions",[]):
        key=item.get("key"); operator=item.get("operator"); values=item.get("values",[])
        if not key: continue
        if operator=="In": terms.append(f"{key} in ({','.join(map(str,values))})")
        elif operator=="NotIn": terms.append(f"{key} notin ({','.join(map(str,values))})")
        elif operator=="Exists": terms.append(str(key))
        elif operator=="DoesNotExist": terms.append("!"+str(key))
    if not terms: raise ValueError("deployment has no supported pod selector")
    return ",".join(terms)


def _pod_summary(pod:dict[str,Any])->dict[str,Any]:
    from postgres_mcp import _sanitize_error
    metadata=pod.get("metadata",{}); status=pod.get("status",{}); spec=pod.get("spec",{})
    statuses={item.get("name"):item for item in status.get("containerStatuses",[])}
    containers=[]
    for item in spec.get("containers",[]):
        state=statuses.get(item.get("name"),{})
        waiting=state.get("state",{}).get("waiting",{})
        terminated=state.get("state",{}).get("terminated",{})
        containers.append({"name":item.get("name"),"image":_sanitize_error(str(item.get("image",""))),"ready":state.get("ready",False),
                           "restart_count":state.get("restartCount",0),"state_reason":waiting.get("reason") or terminated.get("reason")})
    return {"name":metadata.get("name"),"phase":status.get("phase"),"pod_ip":status.get("podIP"),
            "node":spec.get("nodeName"),"containers":containers}


def _deployment(context:str,namespace:str,name:str,timeout:int)->dict[str,Any]:
    flags=_context_flags(context,namespace)
    deployment=_json_result(_kubectl([*flags,"get","deployment",name,"-o","json"],timeout))
    status=deployment.get("status",{}); spec=deployment.get("spec",{})
    selector=_selector(deployment)
    pods=_json_result(_kubectl([*flags,"get","pods","-l",selector,"-o","json"],timeout))
    from postgres_mcp import _sanitize_error
    return {"context":context,"namespace":namespace,"deployment":name,
            "generation":deployment.get("metadata",{}).get("generation"),"observed_generation":status.get("observedGeneration"),
            "replicas":{"desired":spec.get("replicas",1),"updated":status.get("updatedReplicas",0),
                        "ready":status.get("readyReplicas",0),"available":status.get("availableReplicas",0),
                        "unavailable":status.get("unavailableReplicas",0)},
            "strategy":spec.get("strategy",{}).get("type"),
            "conditions":[{"type":x.get("type"),"status":x.get("status"),"reason":_sanitize_error(str(x.get("reason","")))} for x in status.get("conditions",[])],
            "images":[_sanitize_error(str(c.get("image",""))) for c in spec.get("template",{}).get("spec",{}).get("containers",[])],
            "pods":[_pod_summary(pod) for pod in pods.get("items",[])[:100]]}


def run(name:str,args:dict[str,Any])->dict[str,Any]:
    if name=="k8s_rollout_restart":
        context=str(args["context"]).strip(); namespace=str(args["namespace"]).strip(); deployment=str(args["deployment"]).strip()
        if not context or not namespace or not deployment: raise ValueError("context, namespace, and deployment must not be empty")
        wait_seconds=max(1,min(int(args.get("wait_seconds",300)),1800))
        target=f"deployment/{deployment}"
        if not args.get("confirm",False):
            return {"context":context,"namespace":namespace,"deployment":deployment,"planned_action":"rollout restart",
                    "executed":False,"note":"Set confirm=true to initiate the deployment restart."}
        flags=_context_flags(context,namespace)
        restarted=_kubectl([*flags,"rollout","restart",target],30)
        if restarted.returncode:
            from postgres_mcp import _sanitize_error
            detail=_sanitize_error((restarted.stderr or restarted.stdout or "kubectl rollout restart failed").strip())[:1500]
            raise RuntimeError(f"kubectl exited {restarted.returncode}: {detail}")
        try:
            rollout=_kubectl([*flags,"rollout","status",target,f"--timeout={wait_seconds}s"],wait_seconds+15)
            from postgres_mcp import _sanitize_error
            return {"context":context,"namespace":namespace,"deployment":deployment,"executed":True,
                    "rollout_complete":rollout.returncode==0,"wait_seconds":wait_seconds,
                    "message":_sanitize_error((rollout.stdout or rollout.stderr or "").strip())[:1500]}
        except RuntimeError as exc:
            from postgres_mcp import _sanitize_error
            return {"context":context,"namespace":namespace,"deployment":deployment,"executed":True,
                    "rollout_complete":False,"wait_seconds":wait_seconds,"message":_sanitize_error(str(exc))[:1500]}

    if name=="k8s_find_namespace_contexts":
        namespace=str(args["namespace"]).strip()
        if not namespace: raise ValueError("namespace must not be empty")
        timeout=max(1,min(int(args.get("timeout_seconds",15)),120))
        requested=args.get("contexts")
        if requested is None:
            result=_kubectl(["config","get-contexts","-o","name"],timeout)
            if result.returncode: raise RuntimeError("could not enumerate configured Kubernetes contexts")
            contexts=[item.strip() for item in result.stdout.splitlines() if item.strip()]
        else: contexts=list(dict.fromkeys(str(item).strip() for item in requested if str(item).strip()))
        if len(contexts)>100: raise ValueError("contexts is limited to 100 entries")
        matches=[]; results=[]
        for context in contexts:
            probe=_kubectl(["--context",context,"get","namespace",namespace,"-o","name"],timeout)
            if probe.returncode==0:
                matches.append(context); results.append({"context":context,"status":"found"})
            elif "notfound" in (probe.stderr or "").replace(" ","").lower():
                results.append({"context":context,"status":"not_found"})
            else:
                from postgres_mcp import _sanitize_error
                results.append({"context":context,"status":"inaccessible","error":_sanitize_error((probe.stderr or "kubectl failed").strip())[:800]})
        return {"namespace":namespace,"contexts_checked":len(contexts),"matching_contexts":matches,"results":results}

    if name=="k8s_deployment_status":
        return _deployment(str(args["context"]),str(args["namespace"]),str(args["deployment"]),30)

    if name=="k8s_pod_logs":
        context=str(args["context"]); namespace=str(args["namespace"])
        pod=args.get("pod"); deployment=args.get("deployment")
        if bool(pod)==bool(deployment): raise ValueError("provide exactly one of pod or deployment")
        tail=max(1,min(int(args.get("tail_lines",300)),5000)); max_chars=max(1000,min(int(args.get("max_chars",20000)),100000))
        timeout=30; flags=_context_flags(context,namespace)
        targets=[str(pod)]
        if deployment:
            info=_json_result(_kubectl([*flags,"get","deployment",str(deployment),"-o","json"],timeout))
            listed=_json_result(_kubectl([*flags,"get","pods","-l",_selector(info),"-o","json"],timeout))
            targets=[str(item.get("metadata",{}).get("name")) for item in listed.get("items",[])[:10]]
        if not targets: return {"context":context,"namespace":namespace,"target":pod or deployment,"logs":[],"note":"No pods matched the deployment selector."}
        contains=[str(value).casefold() for value in args.get("contains",[]) if str(value)]
        results=[]; remaining=max_chars
        for target in targets:
            command=[*flags,"logs",target,"--tail",str(tail)]
            if args.get("container"): command.extend(["--container",str(args["container"])])
            if args.get("previous"): command.append("--previous")
            if args.get("timestamps",True): command.append("--timestamps=true")
            if args.get("since_seconds") is not None: command.extend(["--since",f"{max(1,min(int(args['since_seconds']),604800))}s"])
            result=_kubectl(command,timeout)
            if result.returncode:
                from postgres_mcp import _sanitize_error
                results.append({"pod":target,"error":_sanitize_error((result.stderr or "kubectl logs failed").strip())[:1000]}); continue
            lines=result.stdout.splitlines()
            if contains: lines=[line for line in lines if any(term in line.casefold() for term in contains)]
            body=_sanitize_log("\n".join(lines))
            truncated=len(body)>remaining
            body=body[:remaining]; remaining-=len(body)
            results.append({"pod":target,"logs":body,"lines_returned":len(body.splitlines()),"truncated":truncated})
            if remaining<=0: break
        return {"context":context,"namespace":namespace,"target":pod or deployment,"results":results,
                "max_chars":max_chars,"truncated":remaining<=0}

    raise NotImplementedError(name)
