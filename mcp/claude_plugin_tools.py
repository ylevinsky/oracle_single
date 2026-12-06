from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

from developer_tools import _find_cli, _windows_command


_PLUGIN_ID="git-oracle-agent@git-agent"


def _run(executable: str, arguments: list[str], timeout: int=180) -> tuple[int,str]:
    try:
        result=subprocess.run(_windows_command(executable,arguments),stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=timeout,
                              shell=False,check=False,env={**os.environ,"NO_COLOR":"1"})
    except subprocess.TimeoutExpired:
        return -1,"Claude Code CLI operation timed out"
    except OSError as exc:
        return -1,f"Claude Code CLI operation failed ({type(exc).__name__})"
    if len(result.stdout)>1_000_000:
        return -1,"Claude Code CLI output exceeded the 1 MB limit"
    return result.returncode,result.stdout.decode("utf-8",errors="replace")


def _json_array(output: str) -> list[dict[str,Any]] | None:
    try:
        value=json.loads(output)
    except ValueError:
        return None
    return [item for item in value if isinstance(item,dict)] if isinstance(value,list) else None


def claude_plugin_install(args: dict[str,Any]) -> dict[str,Any]:
    """Report status or explicitly install the repository's Claude Code plugin."""
    action=str(args.get("action") or "status").casefold()
    if action not in {"status","install"}:
        raise ValueError("action must be status or install")
    dry_run=bool(args.get("dry_run",True))
    confirm=bool(args.get("confirm",False))
    executable_name=os.environ.get("POSTGRES_COMMON_CLAUDE_CLI","claude").strip() or "claude"
    executable=_find_cli(executable_name)
    if not executable:
        return {"available":False,"action":action,"plugin":_PLUGIN_ID,
                "reason":"Claude Code CLI was not found"}
    status_code,status_output=_run(executable,["plugin","list","--json"],timeout=45)
    installed=_json_array(status_output) if status_code==0 else None
    if status_code or installed is None:
        return {"available":False,"action":action,"plugin":_PLUGIN_ID,
                "reason":"Claude Code plugin list failed or returned an unsupported JSON format"}
    current=next((item for item in installed if str(item.get("id") or "").casefold()==_PLUGIN_ID.casefold()),None)
    if action=="status":
        return {"available":True,"action":"status","installed":current is not None,
                "plugin":current,"plugin_id":_PLUGIN_ID}
    if current is not None and current.get("enabled") is True:
        return {"available":True,"action":"install","installed":True,"changed":False,
                "plugin":current,"plugin_id":_PLUGIN_ID,"reason":"Plugin is already installed"}
    if current is not None:
        scope=str(current.get("scope") or "user")
        if scope not in {"user","project","local","managed"}:
            scope="user"
        enable_command=[executable,"plugin","enable",_PLUGIN_ID,"--scope",scope,"--json"]
        if dry_run or not confirm:
            return {"available":True,"action":"install","installed":True,"enabled":False,
                    "changed":False,"dry_run":dry_run,"confirm_required":not confirm,
                    "plan":{"command":enable_command},
                    "note":"Set dry_run=false and confirm=true to enable the installed plugin."}
        code,output=_run(executable,["plugin","enable",_PLUGIN_ID,"--scope",scope,"--json"],timeout=180)
        if code:
            return {"available":False,"action":"install","installed":True,"enabled":False,
                    "changed":False,"reason":"Claude Code could not enable the installed plugin; diagnostic output was suppressed"}
        last_line=next((line for line in reversed(output.splitlines()) if line.strip()),"")
        try: enable_result=json.loads(last_line)
        except ValueError: enable_result={"message":"Claude Code reported plugin enabled"}
        return {"available":True,"action":"install","installed":True,"enabled":True,
                "changed":True,"plugin_id":_PLUGIN_ID,"scope":scope,"result":enable_result}
    workspace=Path(__file__).resolve().parent.parent/"workspace-agent"
    marketplace=workspace/".claude-plugin-marketplace.json"
    if not marketplace.is_file():
        return {"available":False,"action":"install","plugin_id":_PLUGIN_ID,
                "reason":"Repository plugin marketplace file was not found"}
    plan={"marketplace_source":str(marketplace),"plugin_id":_PLUGIN_ID,"scope":"user",
          "commands":[[executable,"plugin","marketplace","add",str(marketplace),"--scope","user"],
                      [executable,"plugin","install",_PLUGIN_ID,"--scope","user","--yes","--json"]]}
    if dry_run or not confirm:
        return {"available":True,"action":"install","installed":False,"changed":False,
                "dry_run":dry_run,"confirm_required":not confirm,"plan":plan,
                "note":"Set dry_run=false and confirm=true to add the marketplace and install the plugin."}
    marketplaces_code,marketplaces_output=_run(executable,["plugin","marketplace","list","--json"],timeout=45)
    marketplaces=_json_array(marketplaces_output) if marketplaces_code==0 else None
    if marketplaces is None:
        return {"available":False,"action":"install","installed":False,"changed":False,
                "reason":"Could not read configured Claude Code marketplaces"}
    configured=next((item for item in marketplaces if str(item.get("name") or "")=="git-agent"),None)
    if configured is None:
        code,output=_run(executable,["plugin","marketplace","add",str(marketplace),"--scope","user"],timeout=300)
        if code:
            return {"available":False,"action":"install","installed":False,"changed":False,
                    "reason":"Claude Code could not add the local marketplace; diagnostic output was suppressed"}
    code,output=_run(executable,["plugin","install",_PLUGIN_ID,"--scope","user","--yes","--json"],timeout=900)
    if code:
        return {"available":False,"action":"install","installed":False,"changed":configured is None,
                "marketplace_added":configured is None,
                "reason":"Claude Code plugin installation failed; diagnostic output was suppressed"}
    last_line=next((line for line in reversed(output.splitlines()) if line.strip()),"")
    try: install_result=json.loads(last_line)
    except ValueError: install_result={"message":"Claude Code reported installation success"}
    return {"available":True,"action":"install","installed":True,"changed":True,
            "marketplace_added":configured is None,"plugin_id":_PLUGIN_ID,
            "install_result":install_result}
