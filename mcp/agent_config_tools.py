from __future__ import annotations

import hashlib
import json
import os
import re
import tomllib
from pathlib import Path
from typing import Any


_CLIENTS={"hermes","cursor","claude","vscode","codex"}
_MAX_CONFIG_BYTES=4*1024*1024
_MAX_RULE_FILES=300
_SKIP_DIRS={".git","cache","caches","node_modules","sessions","logs","backups"}


def _path_info(path:Path,label:str)->dict[str,Any]|None:
    if path.is_symlink() or not path.is_file(): return None
    try:
        size=path.stat().st_size
        if size>_MAX_CONFIG_BYTES:
            return {"file":label,"status":"too_large","size_bytes":size}
        digest=hashlib.sha256(path.read_bytes()).hexdigest()
        return {"file":label,"status":"read","size_bytes":size,"sha256":digest}
    except OSError as exc:
        return {"file":label,"status":"unreadable","error_type":type(exc).__name__}


def _rule_inventory(root:Path)->list[dict[str,Any]]:
    if not root.is_dir() or root.is_symlink(): return []
    found=[]
    for current,dirs,files in os.walk(root,followlinks=False):
        dirs[:]=[name for name in dirs if name.casefold() not in _SKIP_DIRS and not (Path(current)/name).is_symlink()]
        for filename in files:
            path=Path(current)/filename
            if path.is_symlink() or path.suffix.casefold() not in {".md",".mdc",".txt",".toml",".json"}: continue
            try:
                size=path.stat().st_size
                if size>_MAX_CONFIG_BYTES: continue
                found.append({"file":path.relative_to(root).as_posix(),"sha256":hashlib.sha256(path.read_bytes()).hexdigest()})
            except OSError:
                continue
            if len(found)>=_MAX_RULE_FILES: return found
    return sorted(found,key=lambda item:item["file"].casefold())


def _skill_inventory(roots:list[Path])->dict[str,dict[str,str]]:
    result={}
    for root in roots:
        if not root.is_dir() or root.is_symlink(): continue
        try: children=list(root.iterdir())
        except OSError: continue
        for child in children:
            if child.name.startswith("."): continue
            if child.is_symlink():
                state="linked" if child.exists() else "broken_link"
                digest=""
            elif child.is_dir():
                skill_file=child/"SKILL.md"
                if not skill_file.is_file() or skill_file.is_symlink(): continue
                try:
                    if skill_file.stat().st_size>_MAX_CONFIG_BYTES: continue
                    digest=hashlib.sha256(skill_file.read_bytes()).hexdigest()
                    state="directory"
                except OSError: continue
            else: continue
            result[child.name]={"state":state,"sha256":digest}
    return result


def _hook_count(files:list[Path])->int:
    total=0
    def walk(value:Any)->None:
        nonlocal total
        if isinstance(value,dict):
            for key,item in value.items():
                if str(key).casefold() in {"hooks","event_handlers","handlers"}:
                    if isinstance(item,(dict,list)): total+=len(item)
                    elif item is not None: total+=1
                walk(item)
        elif isinstance(value,list):
            for item in value: walk(item)
    for path in files:
        if path.is_symlink() or not path.is_file(): continue
        try:
            if path.stat().st_size>_MAX_CONFIG_BYTES: continue
            text=path.read_text(encoding="utf-8")
            if path.suffix.casefold()==".json": data=json.loads(text)
            elif path.suffix.casefold()==".toml": data=tomllib.loads(text)
            else: continue
            walk(data)
        except (OSError,UnicodeError,json.JSONDecodeError,tomllib.TOMLDecodeError):
            continue
    return total


def audit_global_config(args:dict[str,Any])->dict[str,Any]:
    profile=Path.home()
    appdata=Path(os.environ.get("APPDATA",str(profile/"AppData"/"Roaming")))
    definitions={
        "hermes":{"root":profile/".hermes","configs":["config.yaml","settings.yaml"],"rules":["rules"],"skills":["skills"]},
        "cursor":{"root":profile/".cursor","configs":["mcp.json","cli-config.json"],"rules":["rules"],"skills":["skills","skills-cursor"]},
        "claude":{"root":profile/".claude","configs":["settings.json"],"rules":["rules"],"skills":["skills"]},
        "vscode":{"root":appdata/"Code"/"User","configs":["settings.json","keybindings.json","tasks.json"],"rules":["prompts"],"skills":[profile/".agents"/"skills"]},
        "codex":{"root":profile/".codex","configs":["config.toml","hooks.json"],"rules":["rules"],"skills":["skills"]},
    }
    selected=args.get("repo_skill_homes")
    if selected is not None and (not isinstance(selected,list) or any(item not in _CLIENTS for item in selected)):
        raise ValueError("repo_skill_homes must contain known clients")
    clients={}; all_skill_names=set(); all_rule_names=set()
    for client,definition in definitions.items():
        root=definition["root"].expanduser()
        config_files=[]; config_summaries=[]
        for name in definition["configs"]:
            path=root/name
            summary=_path_info(path,f"{client}/{name}")
            if summary:
                config_summaries.append(summary)
                config_files.append(path)
        rule_files=[]
        for name in definition["rules"]:
            rule_files.extend(_rule_inventory(root/name))
        skills={}
        if (selected is None and root.is_dir()) or (selected is not None and client in selected):
            skill_roots=[]
            for name in definition["skills"]:
                skill_roots.append(Path(name) if isinstance(name,Path) else root/name)
            skills=_skill_inventory(skill_roots)
            all_skill_names.update(skills)
        all_rule_names.update(item["file"] for item in rule_files)
        hooks=_hook_count(config_files)
        clients[client]={"installed_root_exists":root.is_dir(),"configs":config_summaries,
                         "rule_files":rule_files,"skill_count":len(skills),"skills":skills,
                         "hook_count":hooks}
    discrepancies=[]
    comparable={client:report for client,report in clients.items()
                if report["installed_root_exists"] and (selected is None or client in selected)}
    for client,report in comparable.items():
        present=set(report["skills"])
        missing=sorted(all_skill_names-present)
        if missing: discrepancies.append({"client":client,"kind":"skills_missing_from_home","names":missing})
        rule_present={item["file"] for item in report["rule_files"]}
        missing_rules=sorted(all_rule_names-rule_present)
        if missing_rules: discrepancies.append({"client":client,"kind":"rule_files_missing_from_home","names":missing_rules})
    hook_counts={name:row["hook_count"] for name,row in comparable.items()}
    if len(hook_counts)>1 and len(set(hook_counts.values()))>1:
        discrepancies.append({"kind":"hook_count_differs_by_client","counts":hook_counts})
    return {"clients":clients,"discrepancies":discrepancies,
            "note":"This read-only audit compares file presence, fingerprints, skill names, rule names, and handler counts. Differences are signals for review, not proof of invalid client configuration; file contents and credential values are never returned."}


def audit_agent_guardrails(args:dict[str,Any])->dict[str,Any]:
    requested=args.get("skill")
    if requested is not None and (not isinstance(requested,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}",requested)):
        raise ValueError("skill must be a simple skill directory name")
    profile=Path.home()
    appdata=Path(os.environ.get("APPDATA",str(profile/"AppData"/"Roaming")))
    rule_roots={
        "hermes":[profile/".hermes"/"rules"],
        "cursor":[profile/".cursor"/"rules"],
        "claude":[profile/".claude"/"rules"],
        "vscode":[appdata/"Code"/"User"/"prompts"],
        "codex":[profile/".codex"/"rules"],
    }
    error_terms=re.compile(r"\b(errors?|exceptions?|failures?|retries?|rollback|fallback)\b",re.IGNORECASE)
    tool_terms=re.compile(r"\b(tools?|mcp|commands?)\b",re.IGNORECASE)
    global_clients=audit_global_config({})["clients"]
    clients={}; error_guidance_presence={}; event_handler_counts={}; selected_skill_presence={}
    for client,roots in rule_roots.items():
        files=[]
        for root in roots:
            if not root.is_dir() or root.is_symlink(): continue
            for item in _rule_inventory(root):
                path=root/item["file"]
                mentions_error=False; mentions_tool=False
                try:
                    content=path.read_text(encoding="utf-8")
                    mentions_error=bool(error_terms.search(content))
                    mentions_tool=bool(tool_terms.search(content))
                except (OSError,UnicodeError):
                    pass
                files.append({"file":item["file"],"error_terms_present":mentions_error,
                              "tool_terms_present":mentions_tool,
                              "tool_error_signal":mentions_error and mentions_tool})
        config=global_clients[client]
        skill_map=config["skills"]
        if requested is not None:
            selected_skill_presence[client]=skill_map.get(requested,{}).get("state","missing")
        signals=sum(bool(item["tool_error_signal"]) for item in files)
        installed=bool(config["installed_root_exists"])
        error_guidance_presence[client]=bool(signals) if installed else None
        event_handler_counts[client]=config["hook_count"] if installed else None
        clients[client]={"installed_root_exists":installed,"policy_files_scanned":len(files),
                         "tool_error_signal_files":signals,"event_handler_count":config["hook_count"],
                         "skill_state":selected_skill_presence.get(client)}
    differences=[]
    if len({value for value in error_guidance_presence.values() if value is not None})>1:
        differences.append({"kind":"tool_error_guidance_presence_differs","clients":error_guidance_presence})
    if len({value for value in event_handler_counts.values() if value is not None})>1:
        differences.append({"kind":"event_handler_counts_differ","clients":event_handler_counts})
    return {"skill":requested,"clients":clients,"differences":differences,
            "note":"Read-only lexical audit: term matches and hook counts are review signals, not proof that a policy is correct or complete. File contents, secret values, and fingerprints are not returned."}
