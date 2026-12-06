from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit

from github_cli_tools import _gh, _repo


_PR_URL=re.compile(r"^/([^/]+)/([^/]+)/pull/(\d+)(?:/.*)?/?$")
_SUBREGION=re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")


def _parse_target(pr: str, repo: str) -> tuple[int,str|None]:
    number=None
    url_repo=None
    if pr.startswith("https://"):
        parsed=urlsplit(pr)
        match=_PR_URL.fullmatch(parsed.path)
        if not parsed.hostname or parsed.username or parsed.password or not match:
            raise ValueError("pr URL must be an HTTPS GitHub pull request URL")
        host=parsed.hostname.casefold()
        prefix="" if host in {"github.com","www.github.com"} else host+"/"
        url_repo=f"{prefix}{match.group(1)}/{match.group(2)}"
        number=int(match.group(3))
    else:
        raw=pr[1:] if pr.startswith("#") else pr
        if not raw.isdigit() or int(raw)<1:
            raise ValueError("pr must be a positive number or GitHub pull request URL")
        number=int(raw)
    if repo:
        repo=_repo(repo)
        if url_repo and url_repo.casefold()!=repo.casefold():
            raise ValueError("repo does not match the PR URL")
    return number,url_repo


def _path_map() -> dict[str,list[str]]:
    raw=os.environ.get("POSTGRES_COMMON_SUBREGION_PATHS_JSON","").strip()
    if not raw:
        return {"subregions":[],"regions":[]}
    try:
        value=json.loads(raw)
    except ValueError:
        raise ValueError("POSTGRES_COMMON_SUBREGION_PATHS_JSON must be a JSON object") from None
    if not isinstance(value,dict):
        raise ValueError("POSTGRES_COMMON_SUBREGION_PATHS_JSON must be a JSON object")
    result={}
    for name,paths in value.items():
        if not isinstance(name,str) or not _SUBREGION.fullmatch(name) or not isinstance(paths,list):
            raise ValueError("subregion path mapping must map valid subregion names to path arrays")
        normalized=[]
        for path in paths:
            if not isinstance(path,str) or not path or path.startswith(("/","\\")) or ".." in path.split("/") or ".." in path.split("\\"):
                raise ValueError("subregion paths must be safe repository-relative prefixes")
            normalized.append(path.replace("\\","/").strip("/").casefold())
        result[name]=normalized
    return result


def _status_checks(value: Any) -> tuple[bool|None,list[dict[str,Any]]]:
    rows=value if isinstance(value,list) else []
    checks=[]
    if not rows:
        return None,checks
    all_passed=True
    for item in rows[:500]:
        if not isinstance(item,dict):
            all_passed=False
            continue
        state=str(item.get("conclusion") or item.get("state") or item.get("status") or "UNKNOWN").upper()
        name=str(item.get("name") or item.get("context") or item.get("__typename") or "check")[:200]
        passed=state in {"SUCCESS","SUCCEEDED","COMPLETED"}
        checks.append({"name":name,"state":state,"passed":passed})
        all_passed=all_passed and passed
    return all_passed,checks


def check_pr_subregion_influence_and_apply(args: dict[str,Any]) -> dict[str,Any]:
    """Map pull-request file changes to configured subregions and optionally dispatch a guarded workflow."""
    pr=str(args.get("pr") or "").strip()
    repo=str(args.get("repo") or "").strip()
    if not pr:
        raise ValueError("pr is required")
    number,url_repo=_parse_target(pr,repo)
    selected_repo=repo or url_repo
    if selected_repo: selected_repo=_repo(selected_repo)
    dry_run=bool(args.get("dry_run",True))
    confirm=bool(args.get("confirm",False))
    skip_describe=bool(args.get("skip_describe",False))
    try:
        timeout_s=max(0.0,min(7200.0,float(args.get("plan_timeout_s",7200))))
        poll_s=max(0.01,min(60.0,float(args.get("poll_s",5))))
    except (TypeError,ValueError):
        raise ValueError("plan_timeout_s and poll_s must be numeric") from None
    approvals=args.get("approve_subregions") or []
    acknowledgements=args.get("acknowledge_gate_failures") or []
    if not isinstance(approvals,list) or len(approvals)>200 or any(not isinstance(item,str) or not _SUBREGION.fullmatch(item) for item in approvals):
        raise ValueError("approve_subregions must contain valid subregion names")
    if not isinstance(acknowledgements,list) or len(acknowledgements)>50 or any(not isinstance(item,str) or not re.fullmatch(r"[a-z0-9_]{1,64}",item) for item in acknowledgements):
        raise ValueError("acknowledge_gate_failures must contain gate names")
    command=["pr","view",str(number),"--json",
             "number,url,state,title,headRefName,baseRefName,headRefOid,files,reviewDecision,mergeable,repository"]
    if selected_repo: command.extend(["--repo",selected_repo])
    code,output=_gh(command,timeout=60)
    if code:
        return {"available":False,"repo":selected_repo,"pr":number,"reason":output}
    try: pull=json.loads(output)
    except ValueError: return {"available":False,"repo":selected_repo,"pr":number,"reason":"GitHub returned invalid pull request JSON"}
    if not isinstance(pull,dict):
        return {"available":False,"repo":selected_repo,"pr":number,"reason":"GitHub returned an unexpected pull request"}
    if not selected_repo:
        repository=pull.get("repository") if isinstance(pull.get("repository"),dict) else {}
        selected_repo=str(repository.get("nameWithOwner") or "") or None
    files=pull.get("files") if isinstance(pull.get("files"),list) else []
    if not files:
        diff_command=["pr","diff",str(number),"--name-only"]
        if selected_repo: diff_command.extend(["--repo",selected_repo])
        diff_code,diff_output=_gh(diff_command,timeout=60)
        if diff_code:
            return {"available":False,"repo":selected_repo,"pr":number,"reason":diff_output}
        files=[line.strip() for line in diff_output.splitlines() if line.strip()]
    changed=[]
    for item in files[:3000]:
        path=str(item.get("path") or item.get("name") or "") if isinstance(item,dict) else str(item)
        path=path.replace("\\","/").strip("/")
        if path and ".." not in path.split("/"):
            changed.append(path)
    path_map=_path_map()
    subregions=set()
    unmapped=[]
    for path in changed:
        lower=path.casefold()
        matched={name for name,prefixes in path_map.items() if any(lower==prefix or lower.startswith(prefix+"/") for prefix in prefixes)}
        if not matched:
            parts=lower.split("/")
            if len(parts)>1 and parts[0] in {"subregions","regions"} and _SUBREGION.fullmatch(parts[1]):
                matched.add(parts[1])
        if matched: subregions.update(matched)
        else: unmapped.append(path)
    if skip_describe:
        checks_passed=None
        checks=[]
    else:
        check_command=["pr","view",str(number),"--json","statusCheckRollup"]
        if selected_repo: check_command.extend(["--repo",selected_repo])
        check_code,check_text=_gh(check_command,timeout=60)
        if check_code:
            checks_passed=None
            checks=[]
        else:
            try: check_data=json.loads(check_text)
            except ValueError: check_data={}
            checks_passed,checks=_status_checks(check_data.get("statusCheckRollup") if isinstance(check_data,dict) else None)
    gates=[{"name":"subregions_identified","passed":bool(subregions),"subregions":sorted(subregions),
            "reason":None if subregions else "No changed paths map to a subregion"},
           {"name":"all_paths_mapped","passed":not unmapped,"unmapped_paths":unmapped[:100],
            "reason":None if not unmapped else "Some changed paths have no configured subregion mapping"},
           {"name":"checks_passed","passed":checks_passed is True,"checks":checks,
            "reason":None if checks_passed is True else "Pull request checks are failing, pending, unavailable, or were skipped"},
           {"name":"subregions_approved","passed":subregions.issubset(set(approvals)),
            "approved":sorted(set(approvals)),"affected":sorted(subregions),
            "reason":None if subregions.issubset(set(approvals)) else "Explicit approval is required for every affected subregion"},
           {"name":"pull_request_state","passed":str(pull.get("state") or "").upper() in {"OPEN","MERGED"},
            "observed":pull.get("state"),"reason":None if str(pull.get("state") or "").upper() in {"OPEN","MERGED"} else "Closed unmerged pull requests cannot be deployed"},
           {"name":"mergeability","passed":str(pull.get("mergeable") or "UNKNOWN").upper()!="CONFLICTING",
            "observed":pull.get("mergeable"),"reason":None if str(pull.get("mergeable") or "UNKNOWN").upper()!="CONFLICTING" else "Pull request has merge conflicts"}]
    known_acks=set(acknowledgements)
    overridable={"all_paths_mapped","checks_passed"}
    for gate in gates:
        if not gate.get("passed") and gate.get("name") in overridable and gate.get("name") in known_acks:
            gate["acknowledged"]=True
    ready=all(gate.get("passed") or gate.get("acknowledged") for gate in gates)
    result={"available":True,"repo":selected_repo,"pr":number,"url":pull.get("url"),
            "state":pull.get("state"),"title":pull.get("title"),"head_branch":pull.get("headRefName"),
            "base_branch":pull.get("baseRefName"),"head_sha":pull.get("headRefOid"),
            "changed_file_count":len(changed),"changed_files":changed[:500],
            "affected_subregions":sorted(subregions),"gates":gates,"ready":ready,
            "dry_run":dry_run,"applied":False}
    if dry_run:
        result["note"]="Dry run only; no workflow was dispatched. Configure POSTGRES_COMMON_SUBREGION_DEPLOY_WORKFLOW to enable explicit apply."
        return result
    if not confirm:
        result["reason"]="Set confirm=true to dispatch the configured deployment workflow"
        return result
    workflow=os.environ.get("POSTGRES_COMMON_SUBREGION_DEPLOY_WORKFLOW","").strip()
    ref=os.environ.get("POSTGRES_COMMON_SUBREGION_DEPLOY_REF","").strip() or str(pull.get("headRefName") or "")
    if not selected_repo or not workflow or not ref:
        result["reason"]="Apply requires repo, POSTGRES_COMMON_SUBREGION_DEPLOY_WORKFLOW, and a PR head branch"
        return result
    if not ready:
        result["reason"]="Required deployment gates did not pass or were not explicitly acknowledged"
        return result
    dispatch_started=datetime.now(timezone.utc)
    dispatch=["workflow","run",workflow,"--repo",selected_repo,"--ref",ref,
              "--field",f"pr={number}","--field",f"subregions={','.join(sorted(subregions))}"]
    dispatch_code,dispatch_output=_gh(dispatch,timeout=90)
    if dispatch_code:
        result["reason"]=dispatch_output
        return result
    deadline=time.monotonic()+timeout_s
    run_id=None
    run_url=None
    workflow_file=workflow.rsplit("/",1)[-1]
    while time.monotonic()<deadline and run_id is None:
        list_code,list_text=_gh(["run","list","--repo",selected_repo,"--workflow",workflow_file,
            "--branch",ref,"--limit","20","--json","databaseId,event,headSha,createdAt,url"],timeout=45)
        if not list_code:
            try: runs=json.loads(list_text)
            except ValueError: runs=[]
            for run in runs if isinstance(runs,list) else []:
                if not isinstance(run,dict) or run.get("event")!="workflow_dispatch" or run.get("headSha")!=pull.get("headRefOid"):
                    continue
                try: created=datetime.fromisoformat(str(run.get("createdAt")).replace("Z","+00:00"))
                except ValueError: continue
                if created>=dispatch_started:
                    run_id=run.get("databaseId"); run_url=run.get("url"); break
        if run_id is None: time.sleep(min(poll_s,max(0.0,deadline-time.monotonic())))
    if run_id is None:
        result.update({"applied":True,"workflow":workflow,"timed_out":True,
                       "reason":"Workflow dispatch was accepted, but its run ID was not observed before timeout"})
        return result
    run_status="UNKNOWN"; conclusion=None
    while time.monotonic()<deadline:
        view_code,view_text=_gh(["run","view",str(run_id),"--repo",selected_repo,
                                 "--json","status,conclusion,url"],timeout=45)
        if view_code: break
        try: current=json.loads(view_text)
        except ValueError: current={}
        if not isinstance(current,dict): break
        run_status=str(current.get("status") or "UNKNOWN").upper()
        conclusion=current.get("conclusion"); run_url=current.get("url") or run_url
        if run_status=="COMPLETED": break
        time.sleep(min(poll_s,max(0.0,deadline-time.monotonic())))
    result.update({"applied":True,"workflow":workflow,"workflow_run_id":run_id,"workflow_run_url":run_url,
                   "workflow_status":run_status,"workflow_conclusion":conclusion,
                   "timed_out":run_status!="COMPLETED"})
    return result
