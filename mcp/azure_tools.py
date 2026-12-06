from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from urllib.parse import quote, urlparse
from pathlib import Path
from typing import Any


_SERVER_FIELDS = (
    "id", "name", "type", "location", "state", "fullyQualifiedDomainName",
    "version", "administratorLogin", "sku", "storage", "highAvailability",
    "replicationRole", "replicaCapacity", "sourceServerResourceId", "network",
    "backup", "createMode", "pointInTimeUtc",
)


def _az_executable() -> str | None:
    executable = shutil.which("az")
    if executable:
        return executable
    for variable in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)"):
        base = os.environ.get(variable)
        if base:
            candidate = Path(base) / "Microsoft SDKs" / "Azure" / "CLI2" / "wbin" / "az.cmd"
            if candidate.is_file():
                return str(candidate)
    return None


def _command(executable: str, arguments: list[str]) -> list[str]:
    if os.name == "nt" and Path(executable).suffix.casefold() in {".cmd", ".bat"}:
        return [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/s", "/c",
                subprocess.list2cmdline([executable, *arguments])]
    return [executable, *arguments]


def _run(arguments: list[str], timeout: int = 90) -> tuple[int, Any]:
    executable = _az_executable()
    if not executable:
        return -1, {"reason": "Azure CLI was not found"}
    try:
        completed = subprocess.run(_command(executable, arguments), shell=False, capture_output=True,
                                   text=True, encoding="utf-8", errors="replace", timeout=timeout,
                                   check=False, env={**os.environ, "AZURE_CORE_ONLY_SHOW_ERRORS": "true"})
    except (OSError, subprocess.TimeoutExpired) as exc:
        return -1, {"error_type": type(exc).__name__}
    if completed.returncode:
        return completed.returncode, {"reason": "Azure CLI command failed; output suppressed"}
    if not completed.stdout.strip():
        return 0, {}
    try:
        return 0, json.loads(completed.stdout)
    except json.JSONDecodeError:
        return 0, {"output_available": True}


def _server_args(args: dict[str, Any]) -> list[str]:
    subscription = str(args["subscription"]).strip()
    resource_group = str(args["resource_group"]).strip()
    name = str(args["name"]).strip()
    if not subscription or not resource_group or not name:
        raise ValueError("subscription, resource_group, and name must be non-empty")
    if any(value.startswith("-") or any(ord(char) < 32 for char in value)
           for value in (subscription, resource_group, name)):
        raise ValueError("Azure resource selectors cannot start with '-' or contain control characters")
    return ["--subscription", subscription, "--resource-group", resource_group, "--name", name]


def azure_flexible_server_get(args: dict[str, Any]) -> dict[str, Any]:
    command = ["postgres", "flexible-server", "show", *_server_args(args), "--output", "json"]
    code, result = _run(command)
    if code:
        return {"available": False, "exit_code": code, **result}
    if not isinstance(result, dict):
        return {"available": False, "reason": "Azure CLI returned an unexpected response"}
    return {"available": True, "server": {key: result[key] for key in _SERVER_FIELDS if key in result}}


def azure_flexible_server_restart(args: dict[str, Any]) -> dict[str, Any]:
    action = str(args.get("action") or "status")
    if action not in {"status", "restart"}:
        raise ValueError("action must be status or restart")
    server_args = _server_args(args)
    if action == "status":
        return azure_flexible_server_get(args)
    if not args.get("confirm", False):
        return {"available": True, "action": "restart", "changed": False,
                "confirm_required": True, "resource": {
                    "subscription": args["subscription"], "resource_group": args.get("resource_group"),
                    "name": args["name"]}}
    code, result = _run(["postgres", "flexible-server", "restart", *server_args, "--output", "json"], timeout=900)
    if code:
        return {"available": False, "action": "restart", "changed": False, "exit_code": code, **result}
    return {"available": True, "action": "restart", "changed": True,
            "resource": {"subscription": args["subscription"], "resource_group": args.get("resource_group"),
                         "name": args["name"]}, "result": result}


def get_azure_support_ticket_communications(args: dict[str, Any]) -> dict[str, Any]:
    subscription = str(args.get("subscription_id") or "").strip()
    ticket = str(args.get("support_ticket_id") or args.get("ticket_name") or "").strip()
    if not ticket:
        raise ValueError("ticket_name or support_ticket_id is required")
    if not subscription:
        code, account = _run(["account", "show", "--output", "json"], timeout=30)
        subscription = str(account.get("id") or "") if code == 0 and isinstance(account, dict) else ""
    if not re.fullmatch(r"[0-9a-fA-F-]{36}", subscription):
        return {"available": False, "reason": "Provide subscription_id or sign in to Azure CLI"}
    if len(ticket) > 128 or any(ord(char) < 33 for char in ticket):
        raise ValueError("ticket name contains invalid characters")
    prefix = ("/subscriptions/" + quote(subscription, safe="") +
              "/providers/Microsoft.Support/supportTickets/" + quote(ticket, safe="") + "/communications")
    page_token = str(args.get("page_token") or "").strip()
    if page_token:
        parsed = urlparse(page_token)
        if parsed.scheme != "https" or parsed.netloc.casefold() != "management.azure.com" or parsed.path != prefix:
            raise ValueError("page_token must be the nextLink for this subscription and support ticket")
        url = page_token
    else:
        url = "https://management.azure.com" + prefix + "?api-version=2024-04-01"
    code, result = _run(["rest", "--method", "get", "--url", url, "--output", "json"], timeout=60)
    if code:
        return {"available": False, "subscription_id": subscription, "ticket_name": ticket,
                "reason": result.get("reason", "Azure Support request failed") if isinstance(result, dict)
                else "Azure Support request failed"}
    if not isinstance(result, dict) or not isinstance(result.get("value"), list):
        return {"available": False, "subscription_id": subscription, "ticket_name": ticket,
                "reason": "Azure Support returned an unexpected communications response"}
    communications = []
    for row in result["value"][:100]:
        if not isinstance(row, dict):
            continue
        item = {key: row[key] for key in ("id", "name", "type") if key in row}
        props = row.get("properties")
        if isinstance(props, dict):
            details = {key: props[key] for key in ("communicationType", "createdDate", "sender", "subject")
                       if key in props}
            body = props.get("body")
            if isinstance(body, str):
                details["body"] = body[:20000]
                if len(body) > 20000:
                    details["body_truncated"] = True
            item["properties"] = details
        communications.append(item)
    next_link = result.get("nextLink")
    return {"available": True, "subscription_id": subscription, "ticket_name": ticket,
            "support_ticket_id": args.get("support_ticket_id"),
            "communication_count": len(communications), "communications": communications,
            "page_token": next_link if isinstance(next_link, str) else None}


def capture_azure_flexible_primary_flags(args: dict[str, Any]) -> dict[str, Any]:
    """Read PostgreSQL replication flags from production Flexible Server Terraform resources."""
    subscriptions=args.get("subscription_by_region")
    if not isinstance(subscriptions,dict) or not subscriptions:
        raise ValueError("subscription_by_region must map Azure Regions to subscription IDs")
    normalized_subscriptions={}
    for region,subscription in subscriptions.items():
        region_text=str(region).strip().casefold(); subscription_text=str(subscription).strip()
        if not re.fullmatch(r"[a-z0-9-]{2,64}",region_text) or not re.fullmatch(r"[0-9a-fA-F-]{36}",subscription_text):
            raise ValueError("subscription_by_region contains an invalid Region or subscription ID")
        normalized_subscriptions[region_text]=subscription_text
    root_text=str(args.get("repo_path") or "").strip()
    if not root_text: return {"available":False,"reason":"Provide repo_path to the production Terraform configuration"}
    root=Path(root_text).expanduser()
    if not root.exists() or root.is_symlink(): return {"available":False,"reason":"repo_path is unavailable or is a symbolic link"}
    requested=args.get("files") or []
    if not isinstance(requested,list) or len(requested)>200 or any(not isinstance(item,str) or not item.strip() for item in requested):
        raise ValueError("files must contain at most 200 non-empty paths")
    if requested:
        candidates=[]
        for item in requested:
            path=Path(item).expanduser()
            if not path.is_absolute(): path=root/path
            try: path=path.resolve(strict=True); path.relative_to(root.resolve())
            except (OSError,ValueError): continue
            if path.is_file() and not path.is_symlink(): candidates.append(path)
    elif root.is_file(): candidates=[root.resolve()]
    else:
        candidates=[]
        for current,dirs,names in os.walk(root,followlinks=False):
            dirs[:]=[name for name in dirs if name.casefold() not in {".git",".terraform","node_modules"}
                     and not (Path(current)/name).is_symlink()]
            for name in names:
                path=Path(current)/name
                if name.casefold().endswith((".tf",".tfvars")) and not path.is_symlink(): candidates.append(path)
            if len(candidates)>=500: break
        candidates=[path for path in candidates if any(part.casefold() in {"prod","production"}
                    for part in path.relative_to(root).parts[:-1])]
    from aws_account_tools import _terraform_blocks
    resources=[]; scanned=0
    for path in sorted(set(candidates))[:500]:
        try:
            if path.stat().st_size>2_000_000: continue
            content=path.read_text(encoding="utf-8")
        except (OSError,UnicodeError): continue
        scanned+=1
        for kind,label,body in _terraform_blocks(content,"resource"):
            if kind!="azurerm_postgresql_flexible_server": continue
            attr=lambda name: (re.search(r'(?m)^\s*'+re.escape(name)+r'\s*=\s*"([^"]+)"',body))
            name_match=attr("name"); region_match=attr("location"); group_match=attr("resource_group_name")
            if not name_match or not region_match or not group_match: continue
            mode=attr("create_mode")
            if mode and mode.group(1).casefold() in {"replica","pointintimerestore","georestore"}: continue
            region=region_match.group(1).casefold()
            if region.startswith(("usgov","usdod","china","germany","ussec","usnat")): continue
            subscription=normalized_subscriptions.get(region)
            if not subscription: continue
            resources.append({"file":str(path),"resource":label,"server_name":name_match.group(1),
                              "region":region,"resource_group":group_match.group(1),"subscription_id":subscription})
    unique=[]; seen=set()
    for item in resources:
        key=(item["subscription_id"],item["resource_group"],item["server_name"])
        if key not in seen: seen.add(key); unique.append(item)
    if not unique:
        return {"available":False,"repo_path":str(root),"files_scanned":scanned,
                "reason":"No primary Flexible Server resources matched the supplied commercial Region subscriptions"}
    flags_to_read={"max_worker_processes","max_wal_senders","max_replication_slots"}
    results=[]
    for item in unique[:100]:
        code,result=_run(["postgres","flexible-server","parameter","list","--server-name",item["server_name"],
                          "--resource-group",item["resource_group"],"--subscription",item["subscription_id"],"--output","json"],timeout=90)
        if code:
            results.append({**item,"available":False,"reason":result.get("reason","Azure CLI operation failed")
                            if isinstance(result,dict) else "Azure CLI operation failed"}); continue
        if not isinstance(result,list):
            results.append({**item,"available":False,"reason":"Azure CLI returned an unexpected parameter list"}); continue
        flags={}
        for parameter in result:
            if not isinstance(parameter,dict): continue
            name=str(parameter.get("name") or parameter.get("Name") or "").rsplit("/",1)[-1]
            if name in flags_to_read:
                flags[name]={key:parameter.get(source) for key,source in
                    (("value","value"),("source","source"),("default_value","defaultValue"),
                     ("is_config_pending_restart","isConfigPendingRestart")) if source in parameter}
        results.append({**item,"available":True,"flags":flags,"missing_flags":sorted(flags_to_read-set(flags))})
    return {"available":any(item.get("available") for item in results),"repo_path":str(root),
            "files_scanned":scanned,"target_count":len(unique),"results":results}


def azure_tenant_id(args: dict[str, Any]) -> dict[str, Any]:
    subscription = str(args.get("subscription") or "").strip()
    environment = str(args.get("environment") or "").strip()
    if not subscription and environment:
        suffix = "".join(char if char.isalnum() else "_" for char in environment).upper()
        subscription = os.environ.get(f"POSTGRES_COMMON_AZURE_SUBSCRIPTION_{suffix}", "").strip()
        if not subscription:
            return {"available": False, "environment": environment,
                    "reason": f"Set POSTGRES_COMMON_AZURE_SUBSCRIPTION_{suffix} or provide subscription"}
    arguments = ["account", "show"]
    if subscription:
        if subscription.startswith("-") or any(ord(char) < 32 for char in subscription):
            raise ValueError("subscription cannot start with '-' or contain control characters")
        arguments.extend(["--subscription", subscription])
    arguments.extend(["--output", "json"])
    code, result = _run(arguments)
    if code:
        return {"available": False, "environment": environment or None,
                "subscription": subscription or None, "exit_code": code, **result}
    if not isinstance(result, dict):
        return {"available": False, "reason": "Azure CLI returned an unexpected response"}
    allowed = {key: result[key] for key in ("id", "name", "tenantId", "state", "environmentName") if key in result}
    if not allowed.get("tenantId"):
        return {"available": False, "reason": "Azure CLI response did not include tenantId"}
    return {"available": True, "environment": environment or None,
            "subscription": allowed.get("id"), "tenant_id": allowed.get("tenantId"),
            "subscription_name": allowed.get("name"), "state": allowed.get("state"),
            "cloud": allowed.get("environmentName")}


def azure_cli_login(args: dict[str, Any]) -> dict[str, Any]:
    action = str(args.get("action") or "status")
    if action not in {"status", "start"}:
        raise ValueError("action must be status or start")
    tenant = str(args.get("tenant") or "").strip()
    subscription = str(args.get("subscription") or "").strip()
    if any(value.startswith("-") or any(ord(char) < 32 for char in value)
           for value in (tenant, subscription) if value):
        raise ValueError("tenant and subscription cannot start with '-' or contain control characters")
    if action == "start":
        if not args.get("confirm", False):
            return {"available": True, "action": "start", "changed": False,
                    "confirm_required": True, "tenant": tenant or None,
                    "subscription": subscription or None}
        executable = _az_executable()
        if not executable:
            return {"available": False, "action": "start", "changed": False,
                    "reason": "Azure CLI was not found"}
        command = ["login"]
        if tenant:
            command.extend(["--tenant", tenant])
        command.extend(["--output", "none"])
        environment = {**os.environ, "AZURE_CORE_ONLY_SHOW_ERRORS": "true",
                       "AZURE_CORE_LOGIN_EXPERIENCE_V2": "off"}
        try:
            login = subprocess.run(_command(executable, command), stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   shell=False, timeout=300, check=False, env=environment)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {"available": False, "action": "start", "changed": False,
                    "error_type": type(exc).__name__, "reason": "Azure CLI login did not complete"}
        if login.returncode:
            return {"available": False, "action": "start", "changed": False,
                    "exit_code": login.returncode, "reason": "Azure CLI login failed; output suppressed"}
        if subscription:
            code, _ = _run(["account", "set", "--subscription", subscription], timeout=90)
            if code:
                return {"available": True, "action": "start", "changed": True,
                        "subscription_selected": False, "exit_code": code,
                        "reason": "Login succeeded but the requested subscription could not be selected"}
        code, account = _run(["account", "show", "--output", "json"])
        if code or not isinstance(account, dict):
            return {"available": True, "action": "start", "changed": True,
                    "authenticated": True, "account_status_available": False}
        return {"available": True, "action": "start", "changed": True,
                "authenticated": True, "subscription_selected": bool(subscription),
                "account": {key: account[key] for key in ("id", "name", "tenantId", "state", "environmentName")
                            if key in account}}
    code, account = _run(["account", "show", *( ["--subscription", subscription] if subscription else [] ),
                          "--output", "json"])
    if code or not isinstance(account, dict):
        return {"available": False, "action": "status", "authenticated": False,
                "reason": "Azure CLI account is unavailable"}
    tenant_matches = not tenant or str(account.get("tenantId", "")).casefold() == tenant.casefold()
    return {"available": True, "action": "status", "authenticated": tenant_matches,
            "tenant_matches": tenant_matches,
            "account": {key: account[key] for key in ("id", "name", "tenantId", "state", "environmentName")
                        if key in account}}
