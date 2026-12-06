from __future__ import annotations

import json
import os
import shutil
import subprocess
from typing import Any


def kill_postgres_mcp(args:dict[str,Any])->dict[str,Any]:
    """Stop other local Python processes running this repository's MCP server."""
    if os.name!="nt":
        return {"available":False,"reason":"This process terminator requires Windows CIM and PowerShell."}
    powershell=shutil.which("powershell.exe") or shutil.which("powershell")
    if not powershell:
        return {"available":False,"reason":"Windows PowerShell was not found."}
    script=r"""$caller=__CALLER_PID__
$self=$PID
$pattern='(?i)(?:^|[\\/ ])postgres_mcp\.py(?=[\s" ]|$)'
$targets=@(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
  Where-Object { $_.ProcessId -ne $caller -and $_.ProcessId -ne $self -and $_.Name -match '(?i)^pythonw?\.exe$' -and $_.CommandLine -match $pattern } |
  Select-Object ProcessId,CreationDate,Name)
$results=@()
foreach($match in $targets) {
  $id=[int]$match.ProcessId
  if($id -eq $PID) { $results+=@{pid=$id;status='skipped_current_process'}; continue }
  try {
    $current=Get-CimInstance Win32_Process -Filter "ProcessId=$id" -ErrorAction Stop
    if($null -eq $current -or $current.CreationDate -ne $match.CreationDate -or $current.CommandLine -notmatch $pattern) {
      $results+=@{pid=$id;status='skipped_process_changed'}; continue
    }
    Stop-Process -Id $id -Force -ErrorAction Stop
    $results+=@{pid=$id;status='terminated'}
  } catch { $results+=@{pid=$id;status='failed';error_type=$_.Exception.GetType().Name} }
}
@{available=$true;matched=$targets.Count;terminated=@($results|Where-Object status -eq 'terminated').Count;results=$results} |
  ConvertTo-Json -Compress -Depth 4
"""
    script=script.replace("__CALLER_PID__",str(os.getpid()))
    try:
        completed=subprocess.run([powershell,"-NoProfile","-NonInteractive","-Command",script],
                                 capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=20,check=False)
    except subprocess.TimeoutExpired:
        return {"available":False,"timed_out":True,"timeout_seconds":20}
    if completed.returncode!=0:
        return {"available":False,"exit_code":completed.returncode,"error":"PowerShell process termination failed."}
    try: result=json.loads(completed.stdout.strip())
    except json.JSONDecodeError:
        return {"available":False,"error":"PowerShell returned an invalid termination response."}
    return result


def inspect_mcp_processes(args:dict[str,Any])->dict[str,Any]:
    if os.name!="nt":
        return {"available":False,"reason":"This process inspector requires Windows CIM and Security event logs."}
    powershell=shutil.which("powershell.exe") or shutil.which("powershell")
    if not powershell:
        return {"available":False,"reason":"Windows PowerShell was not found."}
    window=max(1,min(int(args.get("kill_window_minutes",120)),10080))
    script=rf"""
$window={window}
$running=@(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
  Where-Object {{ $_.Name -match '(?i)^(python|pythonw|uv|node)\.exe$' -and $_.CommandLine -match '(?i)(mcp|postgres_mcp|myoracle)' }} |
  ForEach-Object {{ [pscustomobject]@{{ pid=$_.ProcessId; name=$_.Name; executable=[IO.Path]::GetFileName([string]$_.ExecutablePath); started=if($_.CreationDate){{$_.CreationDate.ToString('o')}}else{{$null}} }} }})
$terminated=@(); $eventError=$null; $mcpPids=@{{}}
function Convert-EventPid([object]$value) {{
  $text=[string]$value
  try {{ if($text -match '^0x[0-9a-f]+$') {{ return ([Convert]::ToInt64($text.Substring(2),16)).ToString() }}; return ([int64]$text).ToString() }} catch {{ return $text }}
}}
try {{
  $starts=@(Get-WinEvent -FilterHashtable @{{LogName='Security';Id=4688;StartTime=(Get-Date).AddMinutes(-$window)}} -MaxEvents 1000 -ErrorAction Stop)
  foreach($start in $starts) {{
    $p=$start.Properties; if($p.Count -gt 9) {{
      $details=($p | ForEach-Object {{ [string]$_.Value }}) -join ' '
      if($details -match '(?i)(mcp|postgres_mcp|myoracle)') {{ $mcpPids[(Convert-EventPid $p[4].Value)]=$true }}
    }}
  }}
  $terminated=@(Get-WinEvent -FilterHashtable @{{LogName='Security';Id=4689;StartTime=(Get-Date).AddMinutes(-$window)}} -MaxEvents 500 -ErrorAction Stop |
    ForEach-Object {{ $p=$_.Properties; if($p.Count -gt 5) {{ $image=[IO.Path]::GetFileName([string]$p[5].Value); $pid=Convert-EventPid $p[4].Value; if($mcpPids.ContainsKey($pid)) {{ [pscustomobject]@{{ time=$_.TimeCreated.ToString('o'); pid=$pid; image=$image }} }} }} }} |
    Where-Object {{ $_ -ne $null }} | Select-Object -First 100)
}} catch {{ $eventError=$_.Exception.GetType().Name }}
$out=@{{available=$true;window_minutes=$window;running=$running;recent_terminations=$terminated;event_log_available=($null -eq $eventError);event_log_error=$eventError;termination_note='Termination events are attributed only when a matching process creation command line is present in the same window; earlier starts may be omitted.'}}
$out | ConvertTo-Json -Compress -Depth 5
"""
    try:
        completed=subprocess.run([powershell,"-NoProfile","-NonInteractive","-Command",script],
                                 capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=25,check=False)
    except subprocess.TimeoutExpired:
        return {"available":False,"timed_out":True,"timeout_seconds":25,"window_minutes":window}
    if completed.returncode!=0:
        return {"available":False,"exit_code":completed.returncode,"error":"PowerShell process inspection failed."}
    try: result=json.loads(completed.stdout.strip())
    except json.JSONDecodeError:
        return {"available":False,"error":"PowerShell returned an invalid inspection response."}
    return result
