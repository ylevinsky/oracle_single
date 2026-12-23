from __future__ import annotations

import hashlib
import base64
import json
import ctypes
import ctypes.wintypes
from datetime import datetime, timedelta, timezone
import os
import re
import secrets
import stat
import subprocess
import sys
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ElementTree
import zipfile

import oracledb
import paramiko
import psycopg2
import socket
from mcp.server.fastmcp import FastMCP

import philippines_refresh
import public_database_link
import clone_time
import saved_query
import schema_movement
import ephemeral_oracle
import table_timestamps
import readonly_user
import object_retire
import connection_migration
import local_postgres
import transfer_queue
import ph_remaining_copy
import ph_rf_conflict_repair
import hungary_targeted_copy
import site_force_refresh
import site_index_maintenance
import remote_copy
import exact_table_stats
import codex_spain_setup
import schema_datapump
import schema_sql_copy
import package_overloads
import scheduled_task_logon
import site_backlog
import rag_status
import remote_permissions
import performance_lab
import performance_review


def _ensure_windows_programdata() -> None:
    """Give Windows child processes ProgramData when the MCP host omitted it.

    The MCP stdio transport inherits a short environment allowlist that does not
    include ProgramData. Windows OpenSSH exits 255 with no output unless it is set.
    """
    if os.name != "nt" or os.environ.get("ProgramData"):
        return
    os.environ["ProgramData"] = r"C:\ProgramData"


_ensure_windows_programdata()

REPOSITORY_ROOT = Path(__file__).resolve().parent.parent
CONNECTIONS_FILE = REPOSITORY_ROOT / ".db" / "connections.json"
DAILY_ROUTINE_CONFIG_FILE = Path(__file__).with_name("config.yaml")
DAILY_ROUTINE_TASK_NAME = r"\OracleMCP\DailyRoutine"
TOKEN_LIFETIME_SECONDS = 10 * 60

mcp = FastMCP(
    "myoracle",
    instructions=(
        "Oracle tools scoped to this repository. Use the saved connection records "
        "and validate all tool inputs before connecting or changing Oracle state."
    ),
)

_pending_confirmations: dict[str, tuple[str, float]] = {}
_token_lock = threading.Lock()


def _read_connection(connection_name: str) -> dict[str, Any]:
    try:
        document = json.loads(CONNECTIONS_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError(f"Connection file not found: {CONNECTIONS_FILE}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in {CONNECTIONS_FILE}: {exc}") from exc

    connections = document.get("connections")
    if not isinstance(connections, dict):
        raise ValueError("connections.json must contain a 'connections' object")

    connection = connections.get(connection_name)
    if not isinstance(connection, dict):
        available = ", ".join(sorted(connections)) or "(none)"
        raise ValueError(
            f"Unknown connection '{connection_name}'. Available: {available}"
        )

    required = (
        "engine",
        "host",
        "port",
        "database",
        "username",
        "sslmode",
        "purpose",
    )
    missing = [key for key in required if connection.get(key) in (None, "")]
    if missing:
        raise ValueError(
            f"Connection '{connection_name}' is incomplete; missing: {', '.join(missing)}"
        )
    if str(connection["engine"]).lower() != "oracle":
        raise ValueError(f"Connection '{connection_name}' is not an Oracle connection")
    connection = dict(connection)
    connection["connection_name"] = connection_name
    return connection


def _read_postgres_connection(connection_name: str) -> dict[str, Any]:
    """Load one saved PostgreSQL connection, including its password."""
    try:
        document = json.loads(CONNECTIONS_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError(f"Connection file not found: {CONNECTIONS_FILE}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in {CONNECTIONS_FILE}: {exc}") from exc

    connections = document.get("connections")
    if not isinstance(connections, dict):
        raise ValueError("connections.json must contain a 'connections' object")

    connection = connections.get(connection_name)
    if not isinstance(connection, dict):
        available = ", ".join(
            sorted(
                name
                for name, details in connections.items()
                if isinstance(details, dict)
                and str(details.get("engine", "")).lower() == "postgresql"
            )
        ) or "(none)"
        raise ValueError(
            f"Unknown PostgreSQL connection '{connection_name}'. Available: {available}"
        )

    required = ("engine", "host", "port", "database", "username", "password")
    missing = [key for key in required if connection.get(key) in (None, "")]
    if missing:
        raise ValueError(
            f"Connection '{connection_name}' is incomplete; missing: {', '.join(missing)}"
        )
    if str(connection["engine"]).lower() != "postgresql":
        raise ValueError(f"Connection '{connection_name}' is not a PostgreSQL connection")
    loaded = dict(connection)
    loaded["connection_name"] = connection_name
    return loaded


def _local_rag_database_url() -> str:
    """Return the RAG URL from this process or the Windows user environment."""
    url = os.environ.get("RAG_DATABASE_URL", "").strip()
    if not url:
        url = _read_windows_user_environment_variable("RAG_DATABASE_URL")
    if not url:
        raise RuntimeError("Set RAG_DATABASE_URL before using the local RAG database.")
    return url


def _default_daily_routine_slack_user_id() -> str:
    """Return the configured default Slack recipient user ID."""
    try:
        config = json.loads(DAILY_ROUTINE_CONFIG_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return ""
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Invalid daily routine YAML configuration: {exc.msg}") from exc
    user_id = str(config.get("daily_routine", {}).get("slack_user_id", "")).strip()
    if user_id and not re.fullmatch(r"U[A-Z0-9]{8,}", user_id):
        raise RuntimeError("daily_routine.slack_user_id must be a Slack user ID")
    return user_id


def _read_windows_user_environment_variable(name: str) -> str:
    """Read a non-persistent user environment value without exposing it."""
    if sys.platform != "win32":
        return ""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Environment") as key:
            value, _ = winreg.QueryValueEx(key, name)
    except (FileNotFoundError, OSError):
        return ""
    return str(value).strip()


def _credential_target(connection_name: str, connection: dict[str, Any]) -> str:
    """Return the configured Windows Credential Manager target."""
    target = str(connection.get("credential_target") or "").strip()
    return target or f"OracleMCP/{connection_name}/SYS"


def _read_windows_credential(target: str) -> str:
    """Read a generic password from Windows Credential Manager."""
    if not hasattr(ctypes, "windll"):
        raise RuntimeError("Windows Credential Manager is only available on Windows")

    class CREDENTIAL(ctypes.Structure):
        _fields_ = [
            ("Flags", ctypes.wintypes.DWORD),
            ("Type", ctypes.wintypes.DWORD),
            ("TargetName", ctypes.wintypes.LPWSTR),
            ("Comment", ctypes.wintypes.LPWSTR),
            ("LastWritten", ctypes.c_byte * 8),
            ("CredentialBlobSize", ctypes.wintypes.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
            ("Persist", ctypes.wintypes.DWORD),
            ("AttributeCount", ctypes.wintypes.DWORD),
            ("Attributes", ctypes.c_void_p),
            ("TargetAlias", ctypes.wintypes.LPWSTR),
            ("UserName", ctypes.wintypes.LPWSTR),
        ]

    credential_ptr = ctypes.POINTER(CREDENTIAL)()
    advapi32 = ctypes.windll.advapi32
    advapi32.CredReadW.argtypes = [
        ctypes.wintypes.LPCWSTR,
        ctypes.wintypes.DWORD,
        ctypes.wintypes.DWORD,
        ctypes.POINTER(ctypes.POINTER(CREDENTIAL)),
    ]
    advapi32.CredReadW.restype = ctypes.wintypes.BOOL
    advapi32.CredFree.argtypes = [ctypes.c_void_p]
    advapi32.CredFree.restype = None

    if not advapi32.CredReadW(target, 1, 0, ctypes.byref(credential_ptr)):
        error = ctypes.get_last_error()
        raise ValueError(
            f"Windows Credential Manager entry not found for target '{target}' "
            f"(error {error})"
        )
    try:
        credential = credential_ptr.contents
        blob = ctypes.string_at(credential.CredentialBlob, credential.CredentialBlobSize)
        return blob.decode("utf-16-le").rstrip("\x00")
    finally:
        advapi32.CredFree(credential_ptr)


def _daily_routine_notification_lines(result: dict[str, Any], compact: bool = False) -> list[str]:
    """Return one line per reported problem, optionally in compact form.

    ``compact`` renders every problem of a target on one line and shortens the
    alert-log and refresh text, so the same findings need far less room.
    """
    lines = [
        "Oracle capacity, alert-log, RMAN backup, and Spain refresh alerts: " + ("OK" if result["ok_count"] == result["target_count"] else "ATTENTION"),
        f"Targets: {result['target_count']} | Alerts: {result['issue_count']} | Unreachable: {result.get('failed_count', 0)}",
        f"Minimum free space: {result['minimum_free_percent']:g}%",
    ]
    for target in result["targets"]:
        name = target["connection_name"]
        if target.get("status") == "failed":
            error = " ".join(str(target.get("error") or "connection failed").split())
            limit = 120 if compact else 180
            if len(error) > limit:
                error = error[: limit - 3] + "..."
            lines.append(f"\n{name} — NOT CONNECTED")
            lines.append(f"Connection ALERT: {error}")
            continue
        if not target.get("space_issues") and not target.get("backup_alerts") and not target.get("refresh_mv_alerts") and not target.get("alert_log_alerts"):
            continue
        parts: list[str] = []
        for issue in target.get("space_issues", []):
            if compact:
                parts.append(f"Space {issue['tablespace_name']} {issue['free_percent']:.2f}%")
            else:
                parts.append(
                    f"Space: {issue['tablespace_name']} {issue['free_percent']:.2f}% free; {issue['issue']}"
                )
        for alert in target.get("backup_alerts", []):
            if alert["type"] == "failed_backup":
                parts.append(f"Backup {alert['status']} ended {alert['end_time']}")
            elif compact:
                parts.append(f"no L{alert['incremental_level']} in {alert['days']}d")
            else:
                parts.append(
                    "Backup ALERT: no incremental level "
                    f"{alert['incremental_level']} completed in {alert['days']} days"
                )
        alert_log_alerts = target.get("alert_log_alerts") or []
        if alert_log_alerts and alert_log_alerts[0].get("type") == "alert_log_check_failed":
            error = alert_log_alerts[0]["error"]
            if compact:
                parts.append(f"Log unreadable: {error[:80]}")
            else:
                parts.append(f"Alert log ALERT: check failed; {error}")
        elif alert_log_alerts:
            shown = alert_log_alerts[: 5 if compact else 8]
            summary = "; ".join(f"{alert['code']} x{alert['count']}" for alert in shown)
            extra = len(alert_log_alerts) - len(shown)
            if extra:
                summary += f"; and {extra} more"
            parts.append(("Log " if compact else "Alert log: ") + summary)
        refresh_alerts = target.get("refresh_mv_alerts") or []
        if compact:
            backlog_alerts = [alert for alert in refresh_alerts if alert["type"] in {
                "refresh_mv_backlog_breach", "refresh_mv_backlog_check_failed"
            }]
            other_alerts = [alert for alert in refresh_alerts if alert not in backlog_alerts]
            refresh_alerts = backlog_alerts + other_alerts[:2]
        for alert in refresh_alerts:
            alert_type = alert["type"]
            if alert_type == "refresh_mv_error":
                if compact:
                    parts.append(f"RefreshMV ERROR ended {alert['ended_at']}")
                else:
                    parts.append(
                        "Refresh-MV ALERT: ERROR; "
                        f"ended {alert['ended_at']}; {alert['error']}"
                    )
            elif alert_type == "refresh_mv_stuck":
                parts.append(f"RefreshMV stuck: {alert.get('site')}")
            elif alert_type == "refresh_mv_backlog_breach":
                parts.append(f"RefreshMV backlog: {alert.get('site')} eligible={alert.get('eligible')}")
            elif alert_type == "refresh_mv_backlog_check_failed":
                parts.append(f"RefreshMV backlog check failed: {alert.get('site')} {alert.get('error')}")
            elif alert_type == "refresh_mv_not_executed":
                if compact:
                    parts.append(f"RefreshMV not run in {alert['hours']}h")
                else:
                    parts.append(
                        "Refresh-MV ALERT: status FAILURE; not executed in "
                        f"the last {alert['hours']} hours"
                    )
            else:
                parts.append(f"RefreshMV alert: {alert_type}")
        if compact:
            lines.append(f"\n{name} — {target['status'].upper()}: " + " | ".join(parts))
        else:
            lines.append(f"\n{name} — {target['status'].upper()}")
            lines.extend(parts)
    return lines


def _daily_routine_notification_chunks(lines: list[str]) -> list[str]:
    """Pack notification lines into messages of at most 800 characters."""
    messages: list[str] = []
    current = ""
    for line in lines:
        candidate = f"{current}\n{line}" if current else line
        if len(candidate) > 800 and current:
            messages.append(current)
            current = line
        else:
            current = candidate
    if current:
        messages.append(current)
    return messages


def _daily_routine_notification_messages(result: dict[str, Any]) -> list[str]:
    """Format every daily-routine problem into at most three Slack messages.

    The detailed rendering is used while it fits. When the findings outgrow
    three messages, the compact rendering is used instead so the notification
    still carries every problem rather than being dropped.
    """
    messages = _daily_routine_notification_chunks(_daily_routine_notification_lines(result))
    if len(messages) > 3:
        compact_messages = _daily_routine_notification_chunks(
            _daily_routine_notification_lines(result, compact=True)
        )
        if len(compact_messages) <= 3:
            messages = compact_messages
    if len(messages) > 3:
        raise RuntimeError("Daily routine notification exceeds the three-message limit")
    return [
        f"Daily routine report {index}/{len(messages)}\n{message}"
        for index, message in enumerate(messages, start=1)
    ]


def _send_daily_routine_slack_message(channel_id: str, result: dict[str, Any]) -> dict[str, Any]:
    """Upload the generated Markdown report to Slack as a single file."""
    normalized_channel_id = channel_id.strip()
    if not re.fullmatch(r"[CDG][A-Z0-9]{8,}", normalized_channel_id):
        raise ValueError("slack_channel_id must be a Slack channel, DM, or group-DM ID")

    report_info = result.get("markdown_report") or {}
    report_path_value = report_info.get("path")
    if not report_info.get("written") and not report_path_value:
        raise RuntimeError("Markdown report was not written; cannot upload it to Slack")
    report_path = Path(report_path_value) if report_path_value else REPOSITORY_ROOT / "report.md"
    if not report_path.is_file():
        raise RuntimeError("Markdown report file does not exist; cannot upload it to Slack")
    report_bytes = report_path.read_bytes()
    if not report_bytes:
        raise RuntimeError("Markdown report file is empty; cannot upload it to Slack")
    token = _read_windows_credential("MCP/Slack")

    def slack_api_call(method_name: str, payload: dict[str, Any]) -> dict[str, Any]:
        is_form = method_name.endswith("getUploadURLExternal")
        request = Request(
            f"https://slack.com/api/{method_name}",
            data=(urlencode(payload).encode("utf-8") if is_form else json.dumps(payload).encode("utf-8")),
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/x-www-form-urlencoded; charset=utf-8"
                if is_form else "application/json; charset=utf-8",
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=30) as response:
                response_payload = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            raise RuntimeError(f"Slack {method_name} failed with HTTP status {exc.code}") from exc
        except URLError as exc:
            raise RuntimeError(f"Slack {method_name} could not reach the Slack API") from exc
        if not response_payload.get("ok"):
            raise RuntimeError(
                f"Slack {method_name} rejected: {response_payload.get('error', 'unknown_error')}"
            )
        return response_payload

    upload = slack_api_call(
        "files.getUploadURLExternal",
        {"filename": report_path.name, "length": len(report_bytes)},
    )
    upload_url = str(upload.get("upload_url") or "")
    if not upload_url.startswith("https://files.slack.com/"):
        raise RuntimeError("Slack returned an invalid file upload URL")
    upload_request = Request(
        upload_url, data=report_bytes,
        headers={"Content-Type": "text/markdown; charset=utf-8"}, method="POST",
    )
    try:
        with urlopen(upload_request, timeout=60) as response:
            if response.status < 200 or response.status >= 300:
                raise RuntimeError(f"Slack file upload failed with HTTP status {response.status}")
    except HTTPError as exc:
        raise RuntimeError(f"Slack file upload failed with HTTP status {exc.code}") from exc
    except URLError as exc:
        raise RuntimeError("Slack file upload could not reach the upload service") from exc

    slack_api_call(
        "files.completeUploadExternal",
        {
            "files": [{"id": upload["file_id"], "title": "Daily Routine Report"}],
            "channel_id": normalized_channel_id,
            "initial_comment": (
                f"Daily routine: {result['target_count']} targets, "
                f"{result['issue_count']} with issues, {result.get('failed_count', 0)} unreachable. "
                f"Free-space threshold: {result['minimum_free_percent']:g}%."
            ),
        },
    )
    return {
        "delivered": True,
        "channel_id": normalized_channel_id,
        "file_id": upload["file_id"],
        "filename": report_path.name,
        "file_count": 1,
    }


def _write_daily_routine_report(result: dict[str, Any]) -> dict[str, Any]:
    """Write the complete daily routine result using readable Markdown tables."""
    def cell(value: Any) -> str:
        if value is None:
            rendered = "—"
        elif isinstance(value, dict):
            rendered = "; ".join(f"{key}: {item}" for key, item in value.items())
        elif isinstance(value, list):
            rendered = "; ".join(map(str, value))
        else:
            rendered = str(value)
        return rendered.replace("|", "\\|").replace("\r", " ").replace("\n", " ")

    def table(headers: list[str], rows: list[list[Any]]) -> list[str]:
        if not rows:
            return []
        return (["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
                + ["| " + " | ".join(cell(value) for value in row) + " |" for row in rows])

    def error_message(alert: dict[str, Any]) -> str:
        message = alert.get("error_message") or alert.get("error")
        if message:
            return str(message)
        alert_type = alert.get("type")
        if alert_type == "alert_log_error":
            return f"{alert.get('code', 'Database error')} reported {alert.get('count', 0)} times in the alert log."
        if alert_type in {"missing_full", "missing_incremental"}:
            return (
                f"No RMAN level {alert.get('incremental_level')} backup completed "
                f"within {alert.get('days')} days."
            )
        if alert_type == "failed_backup":
            return f"RMAN backup ended with status {alert.get('status', 'unknown')}."
        if alert_type == "refresh_mv_not_executed":
            return f"No Spain sync execution was recorded in the last {alert.get('hours', 48)} hours."
        return f"Alert requires attention: {alert_type or 'unknown'}"
    lines = [
        "# Daily Routine Report",
        "",
        f"Generated: {datetime.now().astimezone().isoformat(timespec='seconds')}",
        f"Minimum free space threshold: {result['minimum_free_percent']:.2f}%",
        "",
        "## Summary",
        "",
        "| Metric | Count |",
        "| --- | ---: |",
        f"| Targets checked | {result['target_count']} |",
        f"| OK | {result['ok_count']} |",
        f"| Issues | {result['issue_count']} |",
        f"| Failed | {result['failed_count']} |",
        "",
        "## Target details",
        "",
    ]
    for target in result["targets"]:
        name = target["connection_name"]
        lines.append(f"### {name} — {target['status'].upper()}")
        if target["status"] == "failed":
            lines.extend(["", "| Check | Error Message |", "| --- | --- |", f"| Connection | {cell(target['error'])} |", ""])
            continue

        space_issues = target.get("space_issues", [])
        if space_issues:
            lines.extend(["", "**Tablespace capacity alerts**", ""])
            lines.extend(table(
                ["Tablespace", "Free %", "Issue"],
                [[item["tablespace_name"], f"{item['free_percent']:.2f}", item["issue"]]
                 for item in space_issues],
            ))
        for label, key in (
            ("Backup alerts", "backup_alerts"),
            ("Alert-log alerts", "alert_log_alerts"),
            ("Refresh/job alerts", "refresh_mv_alerts"),
        ):
            alerts = target.get(key, [])
            if alerts:
                lines.extend(["", f"**{label}**", ""])
                is_sync = key == "refresh_mv_alerts"
                for alert in alerts:
                    alert.setdefault("error_message", error_message(alert))
                    if is_sync:
                        alert.setdefault("site", "unknown")
                fields = list(dict.fromkeys(
                    field for alert in alerts for field in alert
                    if field not in {"error", "error_message"} and not (is_sync and field == "site")
                ))
                headers = ["Type"]
                if is_sync:
                    headers.append("Site")
                headers.extend(field.replace("_", " ").title() for field in fields if field != "type")
                headers.append("Error Message")
                lines.extend(table(
                    headers,
                    [[alert.get("type", "alert"), *([alert.get("site", "unknown")] if is_sync else []),
                      *[alert.get(field, "") for field in fields if field != "type"],
                      error_message(alert)]
                     for alert in alerts],
                ))
        if not space_issues and not any(
            target.get(key) for key in ("backup_alerts", "alert_log_alerts", "refresh_mv_alerts")
        ):
            lines.extend(["", "No alerts.", ""])
        else:
            lines.append("")

    report_path = REPOSITORY_ROOT / "report.md"
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"path": str(report_path), "file": report_path.name}


def _open_slack_direct_message(user_id: str) -> str:
    """Open a bot-accessible direct message and return its channel ID."""
    if not re.fullmatch(r"U[A-Z0-9]{8,}", user_id):
        raise ValueError("slack user ID must start with U")
    token = _read_windows_credential("MCP/Slack")
    request = Request(
        "https://slack.com/api/conversations.open",
        data=json.dumps({"users": user_id}).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json; charset=utf-8",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=20) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        raise RuntimeError(f"Slack DM open failed with HTTP status {exc.code}") from exc
    except URLError as exc:
        raise RuntimeError("Slack DM open could not reach the Slack API") from exc
    if not payload.get("ok"):
        raise RuntimeError(f"Slack DM open rejected: {payload.get('error', 'unknown_error')}")
    channel_id = str(payload.get("channel", {}).get("id", "")).strip()
    if not re.fullmatch(r"D[A-Z0-9]{8,}", channel_id):
        raise RuntimeError("Slack DM open returned no valid direct-message channel ID")
    return channel_id


def _is_copy_schema_job(job: dict[str, Any]) -> bool:
    """Exclude schema-copy/Data Pump artifacts from operational job alerts."""
    owner = str(job.get("owner") or job.get("schema_user") or "").upper()
    action = str(job.get("job_action") or job.get("what") or "").upper()
    return owner == "COPY_SCHEMA" or "DBMS_DATAPUMP" in action


def _daily_backup_status(connection_name: str) -> tuple[dict[str, Any], bool]:
    """Return a compact, independently collected backup-log status."""
    try:
        backup = inspect_saved_backup_log_errors(connection_name)
        status = str(backup.get("status", "unknown"))
        task_query = run_ssh_command(
            connection_name, "schtasks /query /fo CSV /v", timeout_seconds=60
        )
        scheduled_tasks = [
            line for line in task_query["stdout"].splitlines()
            if re.search(r"(?i)rman|backup", line)
        ]
        return {
            "status": status,
            "files_considered": backup.get("files_considered"),
            "match_count": backup.get("match_count"),
            "scheduled_backup_tasks": scheduled_tasks,
        }, status != "no_errors_found"
    except Exception as exc:
        return {
            "status": "unverified",
            "error": f"{type(exc).__name__}: {exc}",
        }, True


def _rman_backup_alerts(connection_name: str) -> list[dict[str, Any]]:
    """Return only RMAN conditions that require a daily alert."""
    connection = _read_connection(connection_name)
    columns = "session_key, status, to_char(start_time, 'YYYY-MM-DD HH24:MI:SS'), to_char(end_time, 'YYYY-MM-DD HH24:MI:SS'), output_bytes_display"
    completed_at_level_sql = f"""
        select {columns}
        from v$rman_backup_job_details job
        where job.status = 'COMPLETED'
          and job.start_time > sysdate - :days
          and exists (
              select 1
              from v$backup_set_details backup_set
              where backup_set.session_key = job.session_key
                and backup_set.incremental_level = :incremental_level
          )
        order by job.end_time desc
        fetch first 1 row only
    """
    alerts: list[dict[str, Any]] = []
    with _connect(connection) as database:
        with database.cursor() as cursor:
            for incremental_level, days, label in ((0, 14, "missing_full"), (1, 3, "missing_incremental")):
                cursor.execute(
                    completed_at_level_sql,
                    {"incremental_level": incremental_level, "days": days},
                )
                if cursor.fetchone() is None:
                    alerts.append(
                        {
                            "type": label,
                            "incremental_level": incremental_level,
                            "days": days,
                        }
                    )
            cursor.execute(f"select {columns} from v$rman_backup_job_details where status != 'COMPLETED' and start_time > sysdate - 14 order by end_time desc")
            for row in cursor:
                alerts.append({"type": "failed_backup", "session_key": row[0], "status": row[1], "start_time": row[2], "end_time": row[3], "backup_size": row[4]})
    return alerts


def _spain_refresh_mv_alerts() -> list[dict[str, Any]]:
    """Return Spain refresh errors, stuck workers, and backlog alerts."""
    status = inspect_saved_sync_process_status(
        "es_db2_orclsp_sys", history_days=2
    )
    recent_runs = list(status.get("recent_runs", []))
    alerts: list[dict[str, Any]] = []
    for worker in status.get("stuck_workers", [])[:5]:
        alerts.append({
            "type": "refresh_mv_stuck",
            "site": worker.get("site"),
            "sid": worker.get("sid"),
            "serial": worker.get("serial"),
            "event": worker.get("event"),
            "wait_class": worker.get("wait_class"),
            "seconds_in_wait": worker.get("seconds_in_wait"),
            "sql_id": worker.get("sql_id"),
        })
    for site_name, entry in (status.get("backlog") or {}).items():
        if not isinstance(entry, dict):
            continue
        if entry.get("error"):
            alerts.append({
                "type": "refresh_mv_backlog_check_failed",
                "site": site_name,
                "error": entry["error"],
            })
        elif site_backlog.is_breach(entry):
            alerts.append({
                "type": "refresh_mv_backlog_breach",
                "site": site_name,
                "eligible": entry.get("eligible"),
                "staging": entry.get("staging"),
                "serial_match": entry.get("serial_match"),
                "rf_conflict": entry.get("rf_conflict"),
                "oldest": entry.get("oldest"),
                "as_of": entry.get("as_of"),
            })
    error_count = 0
    for run in recent_runs:
        if str(run.get("state") or "").upper() != "ERROR":
            continue
        error_text = " ".join(
            str(run.get("output") or run.get("input") or "No error text recorded").split()
        )
        alerts.append({
            "type": "refresh_mv_error",
            "site": str(run.get("input") or "unknown").split(":", 1)[0].strip() or "unknown",
            "started_at": run.get("started_at"),
            "ended_at": run.get("ended_at"),
            "error": error_text,
            "error_message": error_text,
        })
        error_count += 1
        if error_count == 5:
            break
    if not recent_runs and not alerts:
        return [{
            "type": "refresh_mv_not_executed",
            "status": "failure",
            "hours": 48,
            "error_message": "No DAILY_TRANSFER execution was recorded in the last 48 hours.",
        }]
    return alerts


@mcp.tool()
def resolve_slack_channel(channel_name: str) -> dict[str, str]:
    """Resolve a visible Slack channel name to the ID required by notification tools."""
    normalized_name = channel_name.strip().lstrip("#").lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,79}", normalized_name):
        raise ValueError("channel_name must be a valid Slack channel name")

    token = _read_windows_credential("MCP/Slack")
    cursor = ""
    for _ in range(10):
        query = {
            "exclude_archived": "true",
            "limit": "200",
            "types": "public_channel,private_channel",
        }
        if cursor:
            query["cursor"] = cursor
        request = Request(
            "https://slack.com/api/conversations.list?" + urlencode(query),
            headers={"Authorization": f"Bearer {token}"},
            method="GET",
        )
        try:
            with urlopen(request, timeout=20) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            raise RuntimeError(f"Slack channel lookup failed with HTTP status {exc.code}") from exc
        except URLError as exc:
            raise RuntimeError("Slack channel lookup could not reach the Slack API") from exc
        if not payload.get("ok"):
            raise RuntimeError(
                f"Slack channel lookup rejected: {payload.get('error', 'unknown_error')}"
            )
        for channel in payload.get("channels", []):
            if str(channel.get("name", "")).lower() == normalized_name:
                return {"channel_name": channel["name"], "channel_id": channel["id"]}
        cursor = str(payload.get("response_metadata", {}).get("next_cursor") or "")
        if not cursor:
            break
    raise ValueError(f"Slack channel not found or not visible to the bot: #{normalized_name}")


def _fingerprint(connection_name: str, connection: dict[str, Any]) -> str:
    fingerprint_connection = {
        key: value for key, value in connection.items() if key != "password"
    }
    canonical = json.dumps(
        {"name": connection_name, "connection": fingerprint_connection},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _purge_expired_tokens(now: float) -> None:
    expired = [
        token
        for token, (_, created_at) in _pending_confirmations.items()
        if now - created_at > TOKEN_LIFETIME_SECONDS
    ]
    for token in expired:
        _pending_confirmations.pop(token, None)


def _consume_confirmation(
    connection_name: str, confirmation_token: str
) -> dict[str, Any]:
    # Re-read immediately before connecting so edits invalidate the confirmation.
    connection = _read_connection(connection_name)
    expected_fingerprint = _fingerprint(connection_name, connection)
    now = time.monotonic()
    with _token_lock:
        _purge_expired_tokens(now)
        pending = _pending_confirmations.pop(confirmation_token, None)
    if pending is None:
        raise ValueError(
            "Invalid, expired, or already-used confirmation token. Call "
            "prepare_connection and obtain fresh user confirmation."
        )
    confirmed_fingerprint, _ = pending
    if not secrets.compare_digest(confirmed_fingerprint, expected_fingerprint):
        raise ValueError(
            "The saved connection changed after it was shown. Call "
            "prepare_connection again and reconfirm the current details."
        )
    return connection


def _connect(connection: dict[str, Any]) -> oracledb.Connection:
    sslmode = str(connection["sslmode"]).lower()
    if sslmode not in {"disable", "require"}:
        raise ValueError("Oracle sslmode must be 'disable' or 'require'")

    connect_target = {
        "host": str(connection["host"]),
        "port": int(connection["port"]),
        "protocol": "tcps" if sslmode == "require" else "tcp",
    }
    service_name = str(connection.get("service_name") or "").strip()
    if service_name:
        connect_target["service_name"] = service_name
    else:
        connect_target["sid"] = str(connection.get("sid") or connection["database"])
    params = oracledb.ConnectParams(**connect_target)
    mode = None
    privilege_mode = str(connection.get("privilege_mode", "")).upper()
    if privilege_mode == "SYSDBA":
        mode = oracledb.AUTH_MODE_SYSDBA
    elif privilege_mode:
        raise ValueError(f"Unsupported Oracle privilege_mode: {privilege_mode}")

    password = _read_windows_credential(
        _credential_target(str(connection.get("connection_name", "")), connection)
    )
    kwargs: dict[str, Any] = {
        "user": str(connection["username"]),
        "password": str(password),
        "params": params,
    }
    if mode is not None:
        kwargs["mode"] = mode
    return oracledb.connect(**kwargs)


def _connect_saved_oracle(connection_name: str) -> oracledb.Connection:
    """Connect to a saved Oracle target using its current credentials."""
    return _connect(_read_connection(connection_name))


def _json_value(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if hasattr(value, "read"):
        return value.read()
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _fetch_dicts(cursor: oracledb.Cursor) -> list[dict[str, Any]]:
    columns = [description[0].lower() for description in cursor.description]
    return [
        {column: _json_value(value) for column, value in zip(columns, row)}
        for row in cursor
    ]


def _ssh_settings(connection_name: str, connection: dict[str, Any]) -> tuple[str, str, int]:
    username = str(connection.get("ssh_username") or "").strip()
    if not username:
        raise ValueError(
            f"Connection '{connection_name}' needs an ssh_username before SSH use"
        )
    target = str(connection.get("ssh_credential_target") or "").strip()
    target = target or f"SSH/{connection['host']}"
    return username, target, int(connection.get("ssh_port", 22))


def _tcp_port_open(host: str, port: int) -> bool:
    return schema_datapump.tcp_open(host, port)


def _open_saved_remote(connection_name: str):
    """Open SSH when port 22 answers, otherwise the saved Windows admin share."""
    connection = _read_connection(connection_name)
    host = str(connection["host"])
    port = int(connection.get("ssh_port", 22))
    if _tcp_port_open(host, port):
        return schema_datapump.ParamikoRemote(_open_ssh(connection_name))
    username, target, _port = _ssh_settings(connection_name, connection)
    return schema_datapump.SmbRemote(host, username, _read_windows_credential(target))


def _open_ssh(connection_name: str) -> paramiko.SSHClient:
    connection = _read_connection(connection_name)
    username, target, port = _ssh_settings(connection_name, connection)
    client = paramiko.SSHClient()
    client.load_system_host_keys()
    client.set_missing_host_key_policy(paramiko.RejectPolicy())
    client.connect(
        hostname=str(connection["host"]),
        port=port,
        username=username,
        password=_read_windows_credential(target),
        look_for_keys=False,
        allow_agent=False,
        timeout=15,
        banner_timeout=15,
        auth_timeout=15,
    )
    return client


@mcp.tool()
def check_ssh_connectivity(connection_name: str) -> dict[str, Any]:
    """Check SSH connectivity for a saved Oracle host without running a command."""
    client = _open_ssh(connection_name)
    try:
        connection = _read_connection(connection_name)
        username, target, port = _ssh_settings(connection_name, connection)
        return {
            "connection_name": connection_name,
            "host": connection["host"],
            "port": port,
            "username": username,
            "credential_target": target,
            "status": "connected",
        }
    finally:
        client.close()


@mcp.tool()
def run_ssh_command(
    connection_name: str, command: str, timeout_seconds: int = 30
) -> dict[str, Any]:
    """Run one explicitly supplied remote SSH command and return its output.

    The timeout supports long-running backup and Data Pump operations up to
    ten hours.
    """
    command = command.strip()
    if not command:
        raise ValueError("command must not be empty")
    if not 1 <= timeout_seconds <= 36_000:
        raise ValueError("timeout_seconds must be between 1 and 36000")
    client = _open_ssh(connection_name)
    try:
        _stdin, stdout, stderr = client.exec_command(
            command, timeout=timeout_seconds, get_pty=False
        )
        exit_status = stdout.channel.recv_exit_status()
        return {
            "connection_name": connection_name,
            "command": command,
            "exit_status": int(exit_status),
            "stdout": stdout.read().decode("utf-8", errors="replace"),
            "stderr": stderr.read().decode("utf-8", errors="replace"),
        }
    finally:
        client.close()


@mcp.tool()
def run_ssh_command_with_input(
    connection_name: str,
    command: str,
    input_text: str,
    timeout_seconds: int = 30,
) -> dict[str, Any]:
    """Run a remote SSH command with a pseudo-terminal and supplied input."""
    command = command.strip()
    if not command:
        raise ValueError("command must not be empty")
    if not 1 <= timeout_seconds <= 36_000:
        raise ValueError("timeout_seconds must be between 1 and 36000")
    client = _open_ssh(connection_name)
    try:
        stdin, stdout, stderr = client.exec_command(
            command, timeout=timeout_seconds, get_pty=True
        )
        stdin.write(input_text)
        stdin.flush()
        stdin.channel.shutdown_write()
        exit_status = stdout.channel.recv_exit_status()
        return {
            "connection_name": connection_name,
            "command": command,
            "exit_status": int(exit_status),
            "stdout": stdout.read().decode("utf-8", errors="replace"),
            "stderr": stderr.read().decode("utf-8", errors="replace"),
        }
    finally:
        client.close()


@mcp.tool()
def collect_saved_backup_scripts(
    connection_name: str,
    remote_root: str = "F:/Backup/Oracle/RMAN",
    local_root: str = "rman/scripts",
) -> dict[str, Any]:
    """Copy remote Oracle backup, dependency, and restore scripts into a site folder."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", connection_name):
        raise ValueError("connection_name must be a saved target name")
    if not remote_root or not local_root:
        raise ValueError("remote_root and local_root must not be empty")
    client = _open_ssh(connection_name)
    destination = REPOSITORY_ROOT / local_root / connection_name
    destination.mkdir(parents=True, exist_ok=True)
    copied: list[str] = []
    try:
        sftp = client.open_sftp()
        try:
            root_stat = sftp.stat(remote_root)
            if not stat.S_ISDIR(root_stat.st_mode):
                relative = Path(remote_root).name
                target = destination / relative
                sftp.get(remote_root, str(target))
                copied.append(str(target.relative_to(REPOSITORY_ROOT)))
                return {"connection_name": connection_name, "remote_root": remote_root, "local_root": str(destination), "copied": copied}

            def walk(path: str) -> None:
                for entry in sftp.listdir_attr(path):
                    trimmed = path.rstrip("/\\")
                    remote = f"{trimmed}/{entry.filename}"
                    if stat.S_ISDIR(entry.st_mode):
                        walk(remote)
                    elif Path(entry.filename).suffix.lower() in {".bat", ".cmd", ".ps1", ".sql", ".vbs", ".xml"}:
                        relative = remote[len(remote_root):].lstrip("/\\").replace("\\", "/")
                        target = destination / Path(relative)
                        target.parent.mkdir(parents=True, exist_ok=True)
                        sftp.get(remote, str(target))
                        copied.append(str(target.relative_to(REPOSITORY_ROOT)))
            walk(remote_root)
        finally:
            sftp.close()
    finally:
        client.close()
    return {"connection_name": connection_name, "remote_root": remote_root, "local_root": str(destination), "copied": copied}


@mcp.tool()
def upload_files_to_saved_host(
    connection_name: str,
    local_files: list[str],
    remote_directory: str,
) -> dict[str, Any]:
    """Upload explicitly selected repository files to a saved SSH host with scp."""
    if not local_files or not remote_directory:
        raise ValueError("local_files and remote_directory are required")
    remote = remote_directory.replace("\\", "/")
    if not re.fullmatch(r"[A-Za-z]:/[^<>:\"|?*]+", remote):
        raise ValueError("remote_directory must be an absolute Windows drive path")
    repo = (REPOSITORY_ROOT.parent / "ORCL").resolve()
    sources = []
    for relative in local_files:
        source = (repo / relative).resolve()
        if repo not in source.parents or not source.is_file():
            raise ValueError(f"local file is outside ORCL or missing: {relative}")
        sources.append(source)
    connection = _read_connection(connection_name)
    username, target, port = _ssh_settings(connection_name, connection)
    password = _read_windows_credential(target)
    host = str(connection["host"])
    try:
        result = remote_copy.upload_with_scp(host, port, username, password, sources, remote)
    except RuntimeError as exc:
        if not remote_copy.missing_directory(str(exc)):
            raise
        remote_copy.create_remote_directory(host, port, username, password, remote)
        result = remote_copy.upload_with_scp(host, port, username, password, sources, remote)
    return {
        "connection_name": connection_name,
        "remote_directory": remote,
        "uploaded": result["uploaded"],
        "seconds": result["seconds"],
    }


@mcp.tool()
def install_codex_remove_cursor_on_spain(
    codex_api_key: str = "",
    confirmed: bool = False,
    connection_name: str = codex_spain_setup.SPAIN_CONNECTION,
    repo_codex_config: str = r"C:\git\oracle_single\.codex\config.toml",
) -> dict[str, Any]:
    """Install Codex on the Spain host, apply your API key, and remove Cursor.

    Stops ``Cursor.exe`` and uninstalls the Cursor app via winget when present.
    Installs Codex non-interactively, sets the per-user ``CODEX_API_KEY``, and
    copies ``oracle_single/.codex/config.toml``. Does not reboot the server or
    restart Oracle. Pass ``codex_api_key`` or set ``CODEX_API_KEY`` in the MCP
    server environment. ``confirmed`` must be true before any remote change.
    Credentials and the API key are not returned.
    """
    key = str(codex_api_key or os.environ.get("CODEX_API_KEY", "")).strip()
    if not key:
        raise ValueError("pass codex_api_key or set CODEX_API_KEY in the MCP server environment")
    return codex_spain_setup.run_codex_spain_setup(
        key,
        connection_name=connection_name,
        confirmed=confirmed,
        repo_codex_config=repo_codex_config,
    )


def _validated_windows_path(path: str, label: str) -> str:
    normalized = path.replace("\\", "/")
    if not re.fullmatch(r"[A-Za-z]:/[^<>:\"|?*]+", normalized):
        raise ValueError(f"{label} must be an absolute Windows drive path")
    return normalized


@mcp.tool()
def inspect_saved_remote_file_hashes(
    connection_name: str, remote_paths: list[str]
) -> dict[str, Any]:
    """Return SHA-256 and byte count for explicitly named remote files over SFTP."""
    if not remote_paths:
        raise ValueError("remote_paths must not be empty")
    paths = [_validated_windows_path(path, "remote_paths entry") for path in remote_paths]
    client = _open_ssh(connection_name)
    try:
        sftp = client.open_sftp()
        try:
            files = []
            for path in paths:
                digest = hashlib.sha256()
                with sftp.open(path, "rb") as source:
                    while chunk := source.read(1024 * 1024):
                        digest.update(chunk)
                files.append({"path": path, "sha256": digest.hexdigest(), "bytes": sftp.stat(path).st_size})
        finally:
            sftp.close()
    finally:
        client.close()
    return {"connection_name": connection_name, "files": files}


@mcp.tool()
def backup_saved_remote_files(
    connection_name: str, remote_paths: list[str], backup_directory: str
) -> dict[str, Any]:
    """Copy explicitly named remote files to an absolute backup directory over SFTP."""
    if not remote_paths:
        raise ValueError("remote_paths must not be empty")
    paths = [_validated_windows_path(path, "remote_paths entry") for path in remote_paths]
    backup = _validated_windows_path(backup_directory, "backup_directory").rstrip("/")
    client = _open_ssh(connection_name)
    try:
        sftp = client.open_sftp()
        try:
            try:
                sftp.mkdir(backup)
            except OSError:
                pass
            remote_permissions.grant_with_client(client, backup, directory=True)
            copied = []
            for path in paths:
                target = f"{backup}/{Path(path).name}"
                with sftp.open(path, "rb") as source, sftp.open(target, "wb") as destination:
                    while chunk := source.read(1024 * 1024):
                        destination.write(chunk)
                remote_permissions.grant_with_client(client, target, directory=False)
                copied.append(target)
        finally:
            sftp.close()
    finally:
        client.close()
    return {"connection_name": connection_name, "backup_directory": backup, "copied": copied}


@mcp.tool()
def inspect_saved_scheduled_task(connection_name: str, task_name: str) -> dict[str, Any]:
    """Return the registered definition of one Windows scheduled task without changing it."""
    if not re.fullmatch(r"\\[A-Za-z0-9_. ()-]+(?:\\[A-Za-z0-9_. ()-]+)*", task_name):
        raise ValueError("task_name must be an absolute Windows Task Scheduler path")
    result = run_ssh_command(connection_name, f'schtasks /query /tn "{task_name}" /fo LIST /v')
    return {"connection_name": connection_name, "task_name": task_name, **result}


@mcp.tool()
def set_saved_scheduled_task_run_whether_logged_on(connection_name: str, task_name: str) -> dict[str, Any]:
    """Make one saved-host scheduled task run whether its account is logged on.

    The password is the saved SSH credential for ``connection_name``. It is sent
    on the remote PowerShell process stdin and is never returned. The task keeps
    its existing account and switches that principal to a stored-password logon.
    """
    connection = _read_connection(connection_name)
    _username, target, _port = _ssh_settings(connection_name, connection)
    password = _read_windows_credential(target)
    client = _open_ssh(connection_name)
    try:
        updated = scheduled_task_logon.set_run_whether_logged_on(client, task_name, password)
    finally:
        client.close()
    return {
        "connection_name": connection_name,
        "credential_target": target,
        **updated,
    }


def _powershell_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _remote_error_lines(connection_name: str, paths_expression: str, tail: int) -> dict[str, Any]:
    patterns = r"(?i)error|ora-\d+|rman-\d+|failed|failure|fatal|exception|aborted|no space"
    command = (
        "$ErrorActionPreference='Stop'; "
        f"$rx={_powershell_literal(patterns)}; $files=@({paths_expression}); $out=@(); "
        "foreach($f in $files) { if(Test-Path -LiteralPath $f -PathType Leaf) { "
        f"$n=0; Get-Content -LiteralPath $f -Tail {tail} | ForEach-Object {{ $n++; "
        "if($_ -match $rx) { $out += [pscustomobject]@{file=$f; line=$n; text=$_} } } } } "
        "$out | ConvertTo-Json -Compress -Depth 3"
    )
    client = _open_ssh(connection_name)
    try:
        encoded = base64.b64encode(command.encode("utf-16le")).decode("ascii")
        _, stdout, stderr = client.exec_command(
            "powershell -NoProfile -NonInteractive -EncodedCommand " + encoded,
            timeout=60, get_pty=False,
        )
        status = stdout.channel.recv_exit_status()
        raw = stdout.read().decode("utf-8", errors="replace").strip()
        err = stderr.read().decode("utf-8", errors="replace").strip()
        if status:
            raise RuntimeError(err or raw or f"remote command exited {status}")
        parsed = json.loads(raw) if raw else []
        matches = parsed if isinstance(parsed, list) else [parsed]
        return {"matches": matches, "match_count": len(matches)}
    finally:
        client.close()


def _alert_log_alerts(connection_name: str, last_records: int = 5000) -> list[dict[str, Any]]:
    """Summarize ORA, TNS, and RMAN codes in the recent remote alert log."""
    try:
        result = inspect_saved_alert_log_errors(connection_name, last_records)
    except Exception as exc:
        return [{
            "type": "alert_log_check_failed",
            "error": f"{type(exc).__name__}: {exc}",
        }]
    counts: dict[str, int] = {}
    examples: dict[str, str] = {}
    for match in result.get("matches") or []:
        text = match.get("text")
        if isinstance(text, dict):
            text = text.get("value") or ""
        raw_text = str(text)
        codes = [
            found.upper()
            for found in re.findall(r"\b(?:ORA|TNS|RMAN)-\d+\b", raw_text, flags=re.IGNORECASE)
        ]
        for found in re.findall(r"Fatal NI connect error\s+(\d+)", raw_text, flags=re.IGNORECASE):
            codes.append(f"TNS-{found}")
        for code in dict.fromkeys(codes):
            counts[code] = counts.get(code, 0) + 1
            if code not in examples:
                examples[code] = " ".join(raw_text.split())
    return [
        {
            "type": "alert_log_error",
            "code": code,
            "count": count,
            "error_message": examples.get(code),
        }
        for code, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    ]


@mcp.tool()
def inspect_saved_alert_log_errors(connection_name: str, last_records: int = 500) -> dict[str, Any]:
    """Check the saved target's remote Oracle alert log for errors."""
    if not 1 <= last_records <= 5000:
        raise ValueError("last_records must be between 1 and 5000")
    diagnostics = inspect_saved_oracle_diagnostics(connection_name)
    alert_log = diagnostics.get("text_alert_log")
    if not alert_log:
        raise ValueError("Oracle did not return a text alert-log path")
    result = _remote_error_lines(connection_name, _powershell_literal(str(alert_log)), last_records)
    return {"connection_name": connection_name, "log_path": str(alert_log),
            "records_checked": last_records,
            "status": "errors_found" if result["match_count"] else "no_errors_found", **result}


@mcp.tool()
def summarize_saved_alert_log_codes(connection_name: str, last_records: int = 5000) -> dict[str, Any]:
    """Count ORA, TNS, and RMAN codes in the recent remote alert log."""
    if not 1 <= last_records <= 5000:
        raise ValueError("last_records must be between 1 and 5000")
    return {
        "connection_name": connection_name,
        "last_records": last_records,
        "alerts": _alert_log_alerts(connection_name, last_records),
    }


@mcp.tool()
def check_saved_oracle_connectivity(connection_name: str) -> dict[str, Any]:
    """Open and close one saved Oracle connection."""
    connection = _read_connection(connection_name)
    with _connect(connection):
        pass
    return {
        "connection_name": connection_name,
        "host": str(connection["host"]),
        "port": int(connection["port"]),
        "sid": str(connection.get("sid") or connection["database"]),
        "status": "connected",
    }


@mcp.tool()
def get_local_current_date() -> dict[str, str]:
    """Return today's local date in ISO 8601 format."""
    from local_clock import get_current_date

    return {"date": get_current_date().isoformat()}


@mcp.tool()
def inspect_saved_backup_log_errors(connection_name: str, remote_log_root: str = "F:/Backup/Oracle/RMAN", last_records: int = 500) -> dict[str, Any]:
    """Scan recent remote Oracle/RMAN backup logs and report errors."""
    if not remote_log_root.strip():
        raise ValueError("remote_log_root must not be empty")
    if not 1 <= last_records <= 5000:
        raise ValueError("last_records must be between 1 and 5000")
    root = _powershell_literal(remote_log_root)
    paths = (f"Get-ChildItem -LiteralPath {root} -Recurse -File -ErrorAction Stop "
             "| Where-Object {$_.Extension -in '.log','.out','.txt'} "
             "| Sort-Object LastWriteTime -Descending | Select-Object -First 20 "
             "| ForEach-Object {$_.FullName}")
    result = _remote_error_lines(connection_name, paths, last_records)
    return {"connection_name": connection_name, "remote_log_root": remote_log_root,
            "files_considered": "up to 20 newest .log/.out/.txt files",
            "records_checked_per_file": last_records,
            "status": "errors_found" if result["match_count"] else "no_errors_found", **result}


@mcp.tool()
def connections_list() -> list[str]:
    """List saved Oracle connection names without connecting to a database."""
    document = json.loads(CONNECTIONS_FILE.read_text(encoding="utf-8"))
    connections = document.get("connections", {})
    return sorted(
        name
        for name, details in connections.items()
        if isinstance(details, dict)
        and str(details.get("engine", "")).lower() == "oracle"
    )


@mcp.tool()
def migrate_mobaxterm_to_mremoteng(
    source_path: str,
    destination_path: str,
    overwrite_existing: bool = False,
    remove_names: list[str] | None = None,
) -> dict[str, Any]:
    """Import MobaXterm SSH/RDP bookmarks into mRemoteNG and match Windows credentials."""
    if not source_path.strip() or not destination_path.strip():
        raise ValueError("source_path and destination_path are required")
    return connection_migration.migrate_mobaxterm_to_mremoteng(
        source_path=source_path,
        destination_path=destination_path,
        overwrite_existing=overwrite_existing,
        remove_names=remove_names,
    )


@mcp.tool()
def set_mremoteng_file_password(destination_path: str, password: str) -> dict[str, Any]:
    """Set the mRemoteNG connection-file password and re-encrypt stored secrets."""
    if not destination_path.strip() or not password.strip():
        raise ValueError("destination_path and password are required")
    return connection_migration.set_mremoteng_file_password(destination_path, password)


@mcp.tool()
def restore_mobaxterm_passwords(destination_path: str, file_password: str) -> dict[str, Any]:
    """Copy saved MobaXterm account passwords into an mRemoteNG connection file."""
    if not destination_path.strip() or not file_password.strip():
        raise ValueError("destination_path and file_password are required")
    return connection_migration.restore_mobaxterm_passwords(destination_path, file_password)


@mcp.tool()
def prepare_connection(connection_name: str) -> dict[str, Any]:
    """Read and return the full saved connection details without connecting."""
    connection = _read_connection(connection_name)
    token = secrets.token_urlsafe(32)
    now = time.monotonic()
    with _token_lock:
        _purge_expired_tokens(now)
        _pending_confirmations[token] = (
            _fingerprint(connection_name, connection),
            now,
        )
    safe_details = {
        key: value for key, value in connection.items()
        if key not in {"password", "connection_name"}
    }
    safe_details["credential_target"] = _credential_target(connection_name, connection)
    return {
        "connection_name": connection_name,
        "details": safe_details,
        "confirmation_token": token,
        "expires_in_seconds": TOKEN_LIFETIME_SECONDS,
        "note": "The token is retained for backward compatibility and is not required.",
    }


@mcp.tool()
def list_schemas(connection_name: str) -> dict[str, Any]:
    """Connect once and list schemas from a saved Oracle connection."""
    connection = _read_connection(connection_name)
    with _connect(connection) as database:
        with database.cursor() as cursor:
            cursor.execute("select username from dba_users order by username")
            schemas = [str(row[0]) for row in cursor]
    return {
        "connection_name": connection_name,
        "database": connection["database"],
        "schema_count": len(schemas),
        "schemas": schemas,
    }


def _connection_aliases(connection: dict[str, Any]) -> list[str]:
    """Return host, address, service, and SID strings used to recognize a database link."""
    aliases = [
        str(connection.get("host") or ""),
        str(connection.get("database") or ""),
        str(connection.get("sid") or ""),
    ]
    host = aliases[0]
    if host:
        try:
            aliases.append(socket.gethostbyname(host))
        except OSError:
            pass
    return [alias for alias in aliases if alias]


@mcp.tool()
def inspect_saved_database_container(connection_name: str) -> dict[str, Any]:
    """Show the connected container and how many user tables it contains.

    When the saved SID opens the root of a multitenant database, the session
    moves into the single open pluggable database before counting. The check
    is read-only aside from that session container switch and never returns
    credentials.
    """
    connection = _read_connection(connection_name)
    with _connect(connection) as database:
        with database.cursor() as cursor:
            container = schema_movement.enter_open_pluggable_database(cursor)
            cursor.execute(schema_movement.APPLICATION_TABLE_LIST_SQL)
            tables = [(str(owner), str(name)) for owner, name in cursor]
    schemas = sorted({owner for owner, _ in tables})
    return {
        "connection_name": connection_name,
        "host": str(connection["host"]),
        "sid": str(connection.get("sid") or connection["database"]),
        "service_name": str(connection.get("service_name") or ""),
        "container": container,
        "schema_count": len(schemas),
        "table_count": len(tables),
        "schemas": schemas,
    }


@mcp.tool()
def compare_saved_application_objects(
    source_connection: str, target_connection: str
) -> dict[str, Any]:
    """Compare user tables and application PL/SQL between two saved databases.

    Row counts are physical ``COUNT(*)`` results. When a saved SID opens a
    multitenant root, the session moves into the single open pluggable
    database first. Structure is the ordered column name, type, length,
    precision, scale, and nullability. Procedures, functions, and packages
    match when their source line count and checksum match. The check does
    not modify stored data and never returns credentials or source text.
    """
    source = _read_connection(source_connection)
    target = _read_connection(target_connection)

    def catalog(connection: dict[str, Any]) -> dict[str, Any]:
        with _connect(connection) as database:
            with database.cursor() as cursor:
                schema_movement.enter_open_pluggable_database(cursor)
                return schema_movement.collect_application_catalog(cursor, physical_counts=True)

    source_catalog = catalog(source)
    target_catalog = catalog(target)
    compared = schema_movement.compare_application_catalogs(source_catalog, target_catalog)
    return {
        "source_connection": source_connection,
        "target_connection": target_connection,
        "source_host": str(source["host"]),
        "target_host": str(target["host"]),
        "source_sid": str(source.get("sid") or source["database"]),
        "target_sid": str(target.get("sid") or target["database"]),
        "source_service_name": str(source.get("service_name") or ""),
        "target_service_name": str(target.get("service_name") or ""),
        "row_count_basis": "COUNT(*)",
        "source_query_errors": source_catalog["query_errors"],
        "target_query_errors": target_catalog["query_errors"],
        **compared,
    }


@mcp.tool()
def list_saved_user_tables(connection_name: str) -> dict[str, Any]:
    """List user-created schemas and their tables on a saved Oracle connection.

    Oracle-maintained accounts are excluded. A schema with no tables is still
    returned. The check is read-only and never returns credentials.
    """
    connection = _read_connection(connection_name)
    with _connect(connection) as database:
        with database.cursor() as cursor:
            listed = schema_movement.list_user_tables(cursor)
    return {
        "connection_name": connection_name,
        "host": str(connection["host"]),
        "sid": str(connection.get("sid") or connection["database"]),
        **listed,
    }


@mcp.tool()
def compare_saved_schema_movement(
    source_connection: str, target_connection: str
) -> dict[str, Any]:
    """Compare application schemas and read-only evidence of data movement.

    The source is the database being copied from and the target is the
    database that would receive the data. Oracle-maintained schemas are
    excluded. Table row counts come from optimizer statistics, not a live
    count. The check does not modify either database and never returns
    credentials.
    """
    source = _read_connection(source_connection)
    target = _read_connection(target_connection)

    def inventory(connection: dict[str, Any]) -> dict[str, Any]:
        with _connect(connection) as database:
            with database.cursor() as cursor:
                return schema_movement.collect_inventory(cursor)

    source_inventory = inventory(source)
    target_inventory = inventory(target)
    comparison = schema_movement.compare_inventories(
        source_inventory,
        target_inventory,
        _connection_aliases(source),
        _connection_aliases(target),
    )
    return {
        "source_connection": source_connection,
        "target_connection": target_connection,
        "source_host": str(source["host"]),
        "target_host": str(target["host"]),
        "source_sid": str(source.get("sid") or source["database"]),
        "target_sid": str(target.get("sid") or target["database"]),
        "filter": "DBA_USERS.ORACLE_MAINTAINED = 'N'",
        "row_count_basis": "DBA_TABLES.NUM_ROWS optimizer statistics",
        "source_query_errors": source_inventory["query_errors"],
        "target_query_errors": target_inventory["query_errors"],
        "source_schemas": source_inventory["schemas"],
        "target_schemas": target_inventory["schemas"],
        "source_top_tables": source_inventory["top_tables"],
        "target_top_tables": target_inventory["top_tables"],
        "source_database_links": source_inventory["database_links"],
        "target_database_links": target_inventory["database_links"],
        "source_materialized_views": source_inventory["materialized_views"],
        "target_materialized_views": target_inventory["materialized_views"],
        **comparison,
    }


@mcp.tool()
def copy_saved_schemas_with_datapump(
    source_connection: str,
    target_connection: str,
    schemas: list[str],
    tablespace_remap: dict[str, str] | None = None,
    directory_name: str = "PUMP_DIR",
    source_directory_name: str | None = None,
    target_directory_name: str | None = None,
    confirmed: bool = False,
) -> dict[str, Any]:
    """Copy schemas with Data Pump, zip the dump, then transfer and import it.

    Stops before creating a dump when any requested schema already exists on
    the target. The dump file is compressed on the source host and only the
    zip is copied. ``confirmed`` must be true before export or import runs.
    Tablespaces that exist only on the source must be listed in
    ``tablespace_remap``. When SSH is closed, file transfer uses the saved
    Windows account over the admin share. Credentials are never returned.
    """
    return schema_datapump.copy_schemas(
        source_connection,
        target_connection,
        schemas,
        confirmed=confirmed,
        tablespace_remap=tablespace_remap,
        directory_name=directory_name,
        source_directory_name=source_directory_name,
        target_directory_name=target_directory_name,
        connect=_connect_saved_oracle,
        open_ssh=_open_saved_remote,
    )


@mcp.tool()
def copy_saved_schema_without_datapump(
    source_connection: str,
    target_connection: str,
    schema_name: str,
    tablespace_remap: dict[str, str] | None = None,
    confirmed: bool = False,
    resume: bool = False,
) -> dict[str, Any]:
    """Copy one schema with DBMS_METADATA and insert its rows.

    Stops before any change when the schema already exists on the target.
    Pass ``resume=true`` to create objects and rows that are still missing.
    Does not use Data Pump, so a timezone-file mismatch does not block it.
    ``confirmed`` must be true before the target is changed. The source
    password verifier is applied and never returned.
    """
    return schema_sql_copy.copy_schema(
        source_connection,
        target_connection,
        schema_name,
        confirmed=confirmed,
        tablespace_remap=tablespace_remap,
        connect=_connect_saved_oracle,
        resume=resume,
    )


@mcp.tool()
def sync_saved_package_overloads(
    source_connection: str,
    target_connection: str,
    owner: str,
    package_name: str,
    procedure_name: str,
    confirmed: bool = False,
    trigger_owner: str | None = None,
    trigger_name: str | None = None,
) -> dict[str, Any]:
    """Copy every overload of one packaged procedure and compile a trigger.

    The rest of the target package is left in place. ``confirmed`` must be
    true before the target package is replaced. When a trigger is named, it
    is compiled after the package body.
    """
    return package_overloads.sync_overloads(
        source_connection,
        target_connection,
        owner,
        package_name,
        procedure_name,
        confirmed=confirmed,
        connect=_connect_saved_oracle,
        trigger_owner=trigger_owner,
        trigger_name=trigger_name,
    )


@mcp.tool()
def list_custom_jobs(connection_name: str) -> dict[str, Any]:
    """List Scheduler and legacy jobs owned by non-Oracle-maintained users.

    Oracle-maintained owners are excluded using DBA_USERS.
    """
    connection = _read_connection(connection_name)
    scheduler_sql = """
        select j.owner,
               j.job_name,
               j.job_type,
               j.job_action,
               j.enabled,
               j.state,
               j.repeat_interval,
               to_char(
                   j.last_start_date,
                   'YYYY-MM-DD"T"HH24:MI:SS.FF TZH:TZM'
               ) as last_start_date,
               to_char(
                   j.next_run_date,
                   'YYYY-MM-DD"T"HH24:MI:SS.FF TZH:TZM'
               ) as next_run_date,
               j.failure_count
          from dba_scheduler_jobs j
          join dba_users u on u.username = j.owner
         where u.oracle_maintained = 'N'
         order by j.owner, j.job_name
    """
    legacy_sql = """
        select j.job,
               j.log_user,
               j.priv_user,
               j.schema_user,
               j.what,
               j.broken,
               j.failures,
               j.last_date,
               j.next_date,
               j.interval
          from dba_jobs j
          join dba_users u on u.username = j.schema_user
         where u.oracle_maintained = 'N'
         order by j.schema_user, j.job
    """
    with _connect(connection) as database:
        with database.cursor() as cursor:
            cursor.execute(scheduler_sql)
            scheduler_jobs = _fetch_dicts(cursor)
            cursor.execute(legacy_sql)
            legacy_jobs = _fetch_dicts(cursor)
    return {
        "connection_name": connection_name,
        "database": connection["database"],
        "filter": "DBA_USERS.ORACLE_MAINTAINED = 'N'",
        "scheduler_job_count": len(scheduler_jobs),
        "scheduler_jobs": scheduler_jobs,
        "legacy_job_count": len(legacy_jobs),
        "legacy_jobs": legacy_jobs,
    }


@mcp.tool()
def inspect_saved_database_space(
    connection_name: str,
) -> dict[str, Any]:
    """Read permanent and UNDO tablespace capacity from a saved Oracle connection."""
    connection = _read_connection(connection_name)
    space_sql = """
        select t.tablespace_name,
               t.contents,
               df.allocated_bytes,
               df.max_bytes,
               df.autoextend_files,
               nvl(fs.free_bytes, 0) as free_bytes
          from dba_tablespaces t
          join (
                select tablespace_name,
                       sum(bytes) as allocated_bytes,
                       sum(case when autoextensible = 'YES' then 1 else 0 end)
                           as autoextend_files,
                       sum(maxbytes) as max_bytes
                  from dba_data_files
                 group by tablespace_name
               ) df on df.tablespace_name = t.tablespace_name
          left join (
                select tablespace_name, sum(bytes) as free_bytes
                  from dba_free_space
                 group by tablespace_name
               ) fs on fs.tablespace_name = t.tablespace_name
         where t.contents in ('PERMANENT', 'UNDO')
           and t.status = 'ONLINE'
         order by t.tablespace_name
    """
    with _connect(connection) as database:
        with database.cursor() as cursor:
            cursor.execute(space_sql)
            tablespaces = []
            for row in cursor:
                name, contents, allocated, maximum, autoextend_files, free = row
                allocated_int = int(allocated or 0)
                free_int = int(free or 0)
                maximum_int = int(maximum or 0)
                tablespaces.append({
                    "tablespace_name": str(name),
                    "contents": str(contents),
                    "allocated_bytes": allocated_int,
                    "max_bytes": maximum_int,
                    "autoextend_files": int(autoextend_files or 0),
                    "free_bytes": free_int,
                    "free_percent": round(100 * free_int / allocated_int, 2)
                    if allocated_int else 100.0,
                })
    return {
        "connection_name": connection_name,
        "database": connection["database"],
        "tablespace_count": len(tablespaces),
        "tablespaces": tablespaces,
    }


@mcp.tool()
def search_saved_oracle_objects(
    connection_name: str,
    object_name: str,
    owner: str | None = None,
    include_views: bool = False,
) -> dict[str, Any]:
    """Find tables or optionally views by exact Oracle object name."""
    safe_name = object_name.strip().upper()
    if not safe_name or len(safe_name) > 128:
        raise ValueError("object_name must contain 1 to 128 characters.")
    safe_owner = owner.strip().upper() if owner and owner.strip() else None
    connection = _read_connection(connection_name)
    object_types = "('TABLE', 'VIEW', 'MATERIALIZED VIEW')" if include_views else "('TABLE')"
    sql = f"""
        select owner, object_name, object_type, status,
               to_char(created, 'YYYY-MM-DD HH24:MI:SS') as created,
               to_char(last_ddl_time, 'YYYY-MM-DD HH24:MI:SS') as last_ddl_time
          from all_objects
         where object_name = :object_name
           and object_type in {object_types}
           and (:owner is null or owner = :owner)
         order by owner, object_type, object_name
    """
    with _connect(connection) as database:
        with database.cursor() as cursor:
            cursor.execute(sql, object_name=safe_name, owner=safe_owner)
            matches = _fetch_dicts(cursor)
    return {
        "connection_name": connection_name,
        "database": connection["database"],
        "object_name": safe_name,
        "owner_filter": safe_owner,
        "include_views": include_views,
        "matches": matches,
    }


@mcp.tool()
def search_all_saved_oracle_objects(
    object_name: str,
    owner: str | None = None,
    include_views: bool = False,
) -> dict[str, Any]:
    """Search every saved Oracle target for an exact table or object name."""
    results = []
    for connection_name in connections_list():
        try:
            results.append({
                "connection_name": connection_name,
                "ok": True,
                "result": search_saved_oracle_objects(
                    connection_name, object_name, owner, include_views
                ),
            })
        except Exception as exc:
            results.append({
                "connection_name": connection_name,
                "ok": False,
                "error": f"{type(exc).__name__}: {exc}",
            })
    return {"target_count": len(results), "results": results}


@mcp.tool()
def inspect_all_saved_database_space() -> dict[str, Any]:
    """Read tablespace capacity from every saved Oracle target."""
    results = []
    for connection_name in connections_list():
        try:
            results.append({
                "connection_name": connection_name,
                "ok": True,
                "result": inspect_saved_database_space(connection_name),
            })
        except Exception as exc:
            results.append({
                "connection_name": connection_name,
                "ok": False,
                "error": f"{type(exc).__name__}: {exc}",
            })
    return {"target_count": len(results), "results": results}


@mcp.tool()
def daily_rutione_check(
    minimum_free_percent: float = 15.0,
    slack_channel_id: str | None = None,
) -> dict[str, Any]:
    """Check job status and tablespace capacity for every saved Oracle target.

    This is an on-demand, read-only summary of low tablespace capacity, alert-log
    ORA/TNS/RMAN codes from the last 5000 lines, RMAN backup health, Spain
    refresh_mv.py errors or missing execution, and saved targets that cannot be reached.
    """
    if not 0 <= minimum_free_percent <= 100:
        raise ValueError("minimum_free_percent must be between 0 and 100")

    targets: list[dict[str, Any]] = []
    for connection_name in connections_list():
        item: dict[str, Any] = {"connection_name": connection_name}
        try:
            backup_alerts = _rman_backup_alerts(connection_name)
            alert_log_alerts = _alert_log_alerts(connection_name)
            refresh_mv_alerts = (
                _spain_refresh_mv_alerts()
                if connection_name == "es_db2_orclsp_sys"
                else []
            )
            space = inspect_saved_database_space(connection_name)
            space_issues = [
                {
                    **tablespace,
                    "issue": (
                        "free_percent_below_threshold"
                        if tablespace["free_percent"] < minimum_free_percent
                        else "no_autoextend_headroom"
                    ),
                }
                for tablespace in space["tablespaces"]
                if tablespace["free_percent"] < minimum_free_percent
            ]
            item.update({
                "status": "ok" if not space_issues and not backup_alerts and not refresh_mv_alerts and not alert_log_alerts else "issues",
                "space": space,
                "space_issues": space_issues,
                "backup_alerts": backup_alerts,
                "alert_log_alerts": alert_log_alerts,
                "refresh_mv_alerts": refresh_mv_alerts,
            })
        except Exception as exc:
            item.update({
                "status": "failed",
                "error": f"{type(exc).__name__}: {exc}",
            })
        targets.append(item)

    result = {
        "check": "daily_rutione_check",
        "minimum_free_percent": minimum_free_percent,
        "target_count": len(targets),
        "ok_count": sum(item["status"] == "ok" for item in targets),
        "issue_count": sum(item["status"] == "issues" for item in targets),
        "failed_count": sum(item["status"] == "failed" for item in targets),
        "targets": targets,
    }
    try:
        result["markdown_report"] = _write_daily_routine_report(result)
    except Exception as exc:
        result["markdown_report"] = {
            "written": False,
            "error": f"{type(exc).__name__}: {exc}",
        }
    notification_channel_id = slack_channel_id
    if not notification_channel_id:
        default_user_id = _default_daily_routine_slack_user_id()
        if default_user_id:
            notification_channel_id = _open_slack_direct_message(default_user_id)
    if notification_channel_id:
        try:
            result["slack_notification"] = _send_daily_routine_slack_message(
                notification_channel_id, result
            )
        except Exception as exc:
            result["slack_notification"] = {
                "delivered": False,
                "error": f"{type(exc).__name__}: {exc}",
            }
    return result


@mcp.tool()
def configure_daily_routine_schedule() -> dict[str, str]:
    """Create or update the local daily 08:00 Task Scheduler routine check."""
    runner = Path(__file__).with_name("daily_routine_runner.py")
    command = f'"{sys.executable}" "{runner}"'
    create = subprocess.run(
        [
            "schtasks.exe", "/create", "/tn", DAILY_ROUTINE_TASK_NAME,
            "/tr", command, "/sc", "daily", "/st", "08:00", "/f",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if create.returncode:
        raise RuntimeError(
            (create.stderr or create.stdout).strip()
            or "Task Scheduler rejected the daily routine task"
        )
    verify = subprocess.run(
        ["schtasks.exe", "/query", "/tn", DAILY_ROUTINE_TASK_NAME, "/fo", "LIST"],
        capture_output=True,
        text=True,
        check=False,
    )
    if verify.returncode:
        raise RuntimeError("Task Scheduler created the task but could not verify it")
    return {
        "task_name": DAILY_ROUTINE_TASK_NAME,
        "schedule": "daily 08:00",
        "runner": str(runner),
        "verified": "true",
    }


@mcp.tool()
def list_local_postgres_databases(connection_name: str = "local_postgres_admin") -> dict[str, Any]:
    """List databases on one saved local PostgreSQL connection."""
    name = connection_name.strip()
    if not name:
        raise ValueError("connection_name is required")
    return local_postgres.list_databases(_read_postgres_connection(name))


@mcp.tool()
def inspect_local_rag_database() -> dict[str, Any]:
    """Check local RAG PostgreSQL, pgvector, and required tables."""
    with psycopg2.connect(_local_rag_database_url()) as database:
        with database.cursor() as cursor:
            cursor.execute("""
                select current_database(),
                       exists (select 1 from pg_extension where extname = 'vector'),
                       to_regclass('public.rag_documents'),
                       to_regclass('public.rag_chunks')
            """)
            row = cursor.fetchone()
    return {
        "database": row[0],
        "pgvector_installed": bool(row[1]),
        "rag_documents_table": str(row[2]) if row[2] else None,
        "rag_chunks_table": str(row[3]) if row[3] else None,
        "healthy": bool(row[1] and row[2] and row[3]),
    }


@mcp.tool()
def inspect_local_rag_ingestion_status() -> dict[str, Any]:
    """Read RAG indexing timestamps and database session wait/blocking state."""
    with psycopg2.connect(_local_rag_database_url(), connect_timeout=10) as database:
        return rag_status.inspect(database)


@mcp.tool()
def ingest_local_rag_markdown(path: str = "local_rag") -> dict[str, Any]:
    """Ingest a Markdown or Python source file, or directory, into the local RAG."""
    source = (REPOSITORY_ROOT / path).resolve()
    if REPOSITORY_ROOT not in source.parents and source != REPOSITORY_ROOT:
        raise ValueError("path must remain inside the repository")
    if source.is_file() and source.suffix.lower() not in {".md", ".py"}:
        raise ValueError("path must be a Markdown or Python file or directory")
    if not source.exists():
        raise ValueError(f"path does not exist: {path}")
    command = [sys.executable, "-I", str(REPOSITORY_ROOT / "local_rag" / "rag.py"), "ingest", str(source)]
    environment = os.environ.copy()
    environment["RAG_DATABASE_URL"] = _local_rag_database_url()
    completed = subprocess.run(
        command, cwd=str(REPOSITORY_ROOT), capture_output=True, text=True,
        timeout=600, check=False, env=environment, stdin=subprocess.DEVNULL,
    )
    if completed.returncode:
        raise RuntimeError((completed.stderr or completed.stdout).strip() or "RAG ingestion failed")
    return {"path": str(source), "output": completed.stdout.strip()}


@mcp.tool()
def list_top_full_scan_queries(
    connection_name: str,
    limit: int = 10,
) -> dict[str, Any]:
    """Rank custom shared-pool SQL with full table scans by physical reads.

    Custom SQL means the parsing schema has DBA_USERS.ORACLE_MAINTAINED = 'N'.
    Statistics are aggregated across child cursors by SQL ID from V$SQL, and a
    qualifying child plan must contain TABLE ACCESS FULL in V$SQL_PLAN.
    """
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
    connection = _read_connection(connection_name)
    ranking_sql = """
        select sql_id,
               parsing_schema_name,
               physical_reads,
               buffer_gets,
               executions,
               round(physical_reads / nullif(executions, 0), 2)
                   as physical_reads_per_execution,
               elapsed_seconds,
               last_active_time,
               sql_text
          from (
                select s.sql_id,
                       max(s.parsing_schema_name) as parsing_schema_name,
                       sum(s.disk_reads) as physical_reads,
                       sum(s.buffer_gets) as buffer_gets,
                       sum(s.executions) as executions,
                       round(sum(s.elapsed_time) / 1000000, 3)
                           as elapsed_seconds,
                       max(s.last_active_time) as last_active_time,
                       max(s.sql_text) as sql_text
                  from v$sql s
                  join dba_users u
                    on u.username = s.parsing_schema_name
                   and u.oracle_maintained = 'N'
                 where exists (
                           select 1
                             from v$sql_plan p
                            where p.sql_id = s.sql_id
                              and p.child_number = s.child_number
                              and p.plan_hash_value = s.plan_hash_value
                              and p.operation = 'TABLE ACCESS'
                              and p.options = 'FULL'
                       )
                 group by s.sql_id
                 order by physical_reads desc
               )
         where rownum <= :limit
    """
    objects_sql = """
        select distinct p.object_owner, p.object_name
          from v$sql_plan p
         where p.sql_id = :sql_id
           and p.operation = 'TABLE ACCESS'
           and p.options = 'FULL'
           and p.object_name is not null
         order by p.object_owner, p.object_name
    """
    with _connect(connection) as database:
        with database.cursor() as cursor:
            cursor.execute(ranking_sql, limit=limit)
            queries = _fetch_dicts(cursor)
            for query in queries:
                cursor.execute(objects_sql, sql_id=query["sql_id"])
                query["full_scan_objects"] = [
                    ".".join(str(part) for part in row if part is not None)
                    for row in cursor
                ]
    return {
        "connection_name": connection_name,
        "database": connection["database"],
        "source": "V$SQL joined to V$SQL_PLAN",
        "custom_filter": "DBA_USERS.ORACLE_MAINTAINED = 'N'",
        "ranking": "V$SQL.DISK_READS descending",
        "query_count": len(queries),
        "queries": queries,
    }


@mcp.tool()
def list_top_sql_memory(
    connection_name: str,
    limit: int = 10,
) -> dict[str, Any]:
    """Rank non-Oracle-maintained SQL by shared-pool memory consumption."""
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
    connection = _read_connection(connection_name)
    memory_sql = """
        select sql_id,
               parsing_schema_name,
               sum(sharable_mem) as sharable_mem_bytes,
               sum(persistent_mem) as persistent_mem_bytes,
               sum(runtime_mem) as runtime_mem_bytes,
               sum(sharable_mem + persistent_mem + runtime_mem)
                   as total_memory_bytes,
               sum(executions) as executions,
               max(last_active_time) as last_active_time,
               max(sql_text) as sql_text
          from v$sql s
         where exists (
                   select 1
                     from dba_users u
                    where u.username = s.parsing_schema_name
                      and u.oracle_maintained = 'N'
               )
         group by sql_id, parsing_schema_name
         order by total_memory_bytes desc
         fetch first :limit rows only
    """
    with _connect(connection) as database:
        with database.cursor() as cursor:
            cursor.execute(memory_sql, limit=limit)
            queries = _fetch_dicts(cursor)
    return {
        "connection_name": connection_name,
        "database": connection["database"],
        "source": "V$SQL",
        "ranking": "SHARABLE_MEM + PERSISTENT_MEM + RUNTIME_MEM descending",
        "query_count": len(queries),
        "queries": queries,
    }


@mcp.tool()
def inspect_sql_index_context(
    connection_name: str,
    sql_id: str,
) -> dict[str, Any]:
    """Inspect plan predicates, statistics, and indexes for a SQL ID read-only."""
    connection = _read_connection(connection_name)
    plan_sql = """
        select child_number,
               plan_hash_value,
               id,
               parent_id,
               operation,
               options,
               object_owner,
               object_name,
               cardinality,
               cost,
               access_predicates,
               filter_predicates
          from v$sql_plan
         where sql_id = :sql_id
         order by child_number, id
    """
    table_stats_sql = """
        select owner,
               table_name,
               num_rows,
               blocks,
               avg_row_len,
               sample_size,
               to_char(last_analyzed, 'YYYY-MM-DD HH24:MI:SS') as last_analyzed
          from dba_tab_statistics
         where owner = :owner
           and table_name = :table_name
           and partition_name is null
    """
    index_sql = """
        select i.owner,
               i.table_name,
               i.index_name,
               i.uniqueness,
               i.status,
               i.visibility,
               i.blevel,
               i.leaf_blocks,
               i.distinct_keys,
               listagg(c.column_name, ', ')
                   within group (order by c.column_position) as columns
          from dba_indexes i
          join dba_ind_columns c
            on c.index_owner = i.owner
           and c.index_name = i.index_name
         where i.table_owner = :owner
           and i.table_name = :table_name
         group by i.owner,
                  i.table_name,
                  i.index_name,
                  i.uniqueness,
                  i.status,
                  i.visibility,
                  i.blevel,
                  i.leaf_blocks,
                  i.distinct_keys
         order by i.index_name
    """
    column_stats_sql = """
        select owner,
               table_name,
               column_name,
               num_distinct,
               num_nulls,
               density,
               histogram,
               num_buckets,
               to_char(last_analyzed, 'YYYY-MM-DD HH24:MI:SS') as last_analyzed
          from dba_tab_col_statistics
         where owner = :owner
           and table_name = :table_name
           and column_name in (
               'UUT_NAME', 'ID', 'UUT_SERIAL_NUMBER', 'UUT_STATUS',
               'FULL_TEST', 'SCHEMA_NAME', 'START_DATE_TIME', 'RUN_ID',
               'RUN_ID_1'
           )
         order by column_name
    """
    with _connect(connection) as database:
        with database.cursor() as cursor:
            cursor.execute(plan_sql, sql_id=sql_id.lower())
            plan = _fetch_dicts(cursor)
            if not plan:
                raise ValueError(f"SQL ID '{sql_id}' is not in V$SQL_PLAN")
            objects = sorted(
                {
                    (row["object_owner"], row["object_name"])
                    for row in plan
                    if row["object_owner"] and row["object_name"]
                    and row["operation"] in {"TABLE ACCESS", "INDEX"}
                }
            )
            metadata = []
            for owner, object_name in objects:
                cursor.execute(
                    table_stats_sql, owner=owner, table_name=object_name
                )
                table_stats = _fetch_dicts(cursor)
                cursor.execute(index_sql, owner=owner, table_name=object_name)
                indexes = _fetch_dicts(cursor)
                cursor.execute(
                    column_stats_sql, owner=owner, table_name=object_name
                )
                column_stats = _fetch_dicts(cursor)
                metadata.append(
                    {
                        "owner": owner,
                        "table_name": object_name,
                        "table_statistics": table_stats,
                        "indexes": indexes,
                        "relevant_column_statistics": column_stats,
                    }
                )
    return {
        "connection_name": connection_name,
        "database": connection["database"],
        "sql_id": sql_id.lower(),
        "plan": plan,
        "object_metadata": metadata,
    }


def _xlsx_tables(path: Path) -> list[list[list[str]]]:
    """Read cell text from XLSX worksheets using only the standard library."""
    spreadsheet_ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(path) as archive:
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in archive.namelist():
            root = ElementTree.fromstring(archive.read("xl/sharedStrings.xml"))
            shared_strings = ["".join(item.itertext()) for item in root.findall(f"{spreadsheet_ns}si")]
        tables: list[list[list[str]]] = []
        for name in sorted(item for item in archive.namelist() if item.startswith("xl/worksheets/") and item.endswith(".xml")):
            rows: list[list[str]] = []
            root = ElementTree.fromstring(archive.read(name))
            for row in root.findall(f".//{spreadsheet_ns}row"):
                values: list[str] = []
                for cell in row.findall(f"{spreadsheet_ns}c"):
                    value = cell.findtext(f"{spreadsheet_ns}v", default="")
                    if cell.get("t") == "s" and value.isdigit() and int(value) < len(shared_strings):
                        value = shared_strings[int(value)]
                    elif cell.get("t") == "inlineStr":
                        value = "".join(cell.itertext())
                    values.append(value.strip())
                if any(values):
                    rows.append(values)
            if rows:
                tables.append(rows)
    return tables


def _ods_tables(path: Path) -> list[list[list[str]]]:
    """Read cell text from ODS worksheets using only the standard library."""
    table_ns = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}"
    with zipfile.ZipFile(path) as archive:
        root = ElementTree.fromstring(archive.read("content.xml"))
    tables: list[list[list[str]]] = []
    for table in root.findall(f".//{table_ns}table"):
        rows: list[list[str]] = []
        for row in table.findall(f"{table_ns}table-row"):
            values: list[str] = []
            for cell in row.findall(f"{table_ns}table-cell"):
                value = "".join(cell.itertext()).strip()
                repeat = int(cell.get(f"{table_ns}number-columns-repeated", "1"))
                values.extend([value] * repeat)
            if any(values):
                rows.append(values)
        if rows:
            tables.append(rows)
    return tables


def _connection_metadata(tables: list[list[list[str]]]) -> tuple[list[dict[str, str]], list[str]]:
    """Convert worksheet rows to records while omitting secret-bearing columns."""
    secret_markers = ("password", "passwd", "token", "secret", "credential", "private key", "private_key")
    records: list[dict[str, str]] = []
    ignored_columns: set[str] = set()
    for rows in tables:
        header = rows[0]
        safe_columns = [
            index for index, column in enumerate(header)
            if column and not any(marker in column.lower() for marker in secret_markers)
        ]
        ignored_columns.update(
            column for column in header
            if column and any(marker in column.lower() for marker in secret_markers)
        )
        for row in rows[1:]:
            record = {
                header[index]: row[index]
                for index in safe_columns
                if index < len(row) and row[index]
            }
            if record:
                records.append(record)
    return records, sorted(ignored_columns)


@mcp.tool()
def inspect_oracle_connection_spreadsheet(file_path: str) -> dict[str, object]:
    """Read non-secret Oracle connection metadata from an XLSX or ODS spreadsheet.

    Passwords, tokens, credential references, and private-key columns are
    deliberately skipped. The result is read-only and does not connect to
    Oracle or any other service.
    """
    path = Path(file_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Spreadsheet not found: {path}")
    suffix = path.suffix.lower()
    if suffix == ".xlsx":
        tables = _xlsx_tables(path)
    elif suffix == ".ods":
        tables = _ods_tables(path)
    else:
        raise ValueError("Only .xlsx and .ods files are supported.")
    records, ignored_columns = _connection_metadata(tables)
    return {
        "source_file": path.name,
        "records": records,
        "ignored_secret_columns": ignored_columns,
        "record_count": len(records),
    }

@mcp.tool()
def expand_saved_tablespace(connection_name: str, tablespace_name: str, additional_gib: int) -> dict[str, object]:
    """Permanently add one non-autoextending datafile to a saved tablespace.

    This is a write operation. It uses a Windows Credential Manager-backed
    saved connection, validates identifiers and capacity, then returns the
    before/after capacity figures. The datafile is placed alongside an existing
    file for the tablespace, unless Oracle Managed Files is enabled.
    """
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_$#]{0,29}", tablespace_name):
        raise ValueError("tablespace_name must be a simple Oracle identifier.")
    if not 1 <= additional_gib <= 1024:
        raise ValueError("additional_gib must be between 1 and 1024.")
    safe_name = tablespace_name.upper()
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select sum(bytes), sum(case when autoextensible='YES' then maxbytes else bytes end) "
                "from dba_data_files where tablespace_name = :name",
                {"name": safe_name},
            )
            before_allocated, before_maximum = cursor.fetchone()
            if before_allocated is None:
                raise ValueError(f"Tablespace {safe_name!r} has no datafiles.")
            cursor.execute(
                "select bigfile from dba_tablespaces where tablespace_name = :name",
                {"name": safe_name},
            )
            tablespace_row = cursor.fetchone()
            if tablespace_row is None:
                raise ValueError(f"Tablespace {safe_name!r} was not found.")
            is_bigfile = str(tablespace_row[0]).upper() == "YES"
            cursor.execute("select value from v$parameter where name = 'db_block_size'")
            db_block_size = int((cursor.fetchone() or [8192])[0])
            # Smallfile datafiles are limited to 4,194,303 blocks. Leave a
            # small margin so Oracle does not reject a boundary-size request.
            max_file_gib = 1024 if is_bigfile else max(
                1, ((4_194_303 * db_block_size) // (1024 ** 3)) - 1
            )
            cursor.execute("select value from v$parameter where name = 'db_create_file_dest'")
            omf_destination = (cursor.fetchone() or [""])[0] or ""
            if not omf_destination:
                cursor.execute(
                    "select file_name from dba_data_files where tablespace_name = :name order by file_id fetch first 1 rows only",
                    {"name": safe_name},
                )
                source_file = cursor.fetchone()[0]
                separator = "\\" if source_file.rfind("\\") > source_file.rfind("/") else "/"
                directory = source_file.rsplit(separator, 1)[0]
            remaining_gib = additional_gib
            added_datafiles: list[int] = []
            suffix = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
            sequence = 1
            while remaining_gib:
                file_gib = min(remaining_gib, max_file_gib)
                if omf_destination:
                    datafile_clause = " DATAFILE"
                else:
                    datafile_clause = (
                        f" DATAFILE '{directory}{separator}{safe_name.lower()}_capacity_{suffix}_{sequence}.dbf'"
                    )
                cursor.execute(
                    f"alter tablespace {safe_name} add{datafile_clause} size {file_gib}G autoextend off"
                )
                added_datafiles.append(file_gib)
                remaining_gib -= file_gib
                sequence += 1
            connection.commit()
            cursor.execute(
                "select sum(bytes), sum(case when autoextensible='YES' then maxbytes else bytes end) "
                "from dba_data_files where tablespace_name = :name",
                {"name": safe_name},
            )
            after_allocated, after_maximum = cursor.fetchone()
        return {
            "connection": connection_name,
            "tablespace_name": safe_name,
            "added_gib": additional_gib,
            "before_allocated_bytes": int(before_allocated),
            "before_max_bytes": int(before_maximum),
            "after_allocated_bytes": int(after_allocated),
            "after_max_bytes": int(after_maximum),
            "datafiles_added_gib": added_datafiles,
        }
    finally:
        connection.close()

@mcp.tool()
def test_saved_table_compression(connection_name: str, confirmed: bool) -> dict[str, object]:
    """Create and immediately remove a disposable basic-compression table.

    The probe is restricted to the saved PH connection. It returns Oracle's
    feature error if compression is unavailable; no table is retained after a
    successful create.
    """
    if not confirmed:
        raise ValueError("confirmed=true is required for this write operation.")
    if connection_name != "PH":
        raise ValueError("This compression probe is restricted to the PH connection.")
    table_name = f"CX_COMP_{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            try:
                cursor.execute(f"CREATE TABLE {table_name} (id NUMBER) COMPRESS")
            except oracledb.DatabaseError as exc:
                error, = exc.args
                return {
                    "connection": connection_name,
                    "table_name": table_name,
                    "compression_enabled": False,
                    "oracle_error": str(error),
                }
            cursor.execute(f"DROP TABLE {table_name} PURGE")
        return {
            "connection": connection_name,
            "table_name": table_name,
            "compression_enabled": True,
            "cleanup": "dropped",
        }
    finally:
        connection.close()

@mcp.tool()
def inspect_saved_compressed_tables(connection_name: str) -> dict[str, object]:
    """List compressed tables owned by non-Oracle-maintained schemas."""
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select t.owner, t.table_name, t.compression, t.compress_for "
                "from dba_tables t join dba_users u on u.username = t.owner "
                "where t.compression = 'ENABLED' and u.oracle_maintained = 'N' "
                "order by t.owner, t.table_name"
            )
            tables = [
                {
                    "owner": str(owner),
                    "table_name": str(table_name),
                    "compression": str(compression),
                    "compress_for": str(compress_for) if compress_for else None,
                }
                for owner, table_name, compression, compress_for in cursor
            ]
        return {"connection": connection_name, "compressed_tables": tables, "count": len(tables)}
    finally:
        connection.close()

@mcp.tool()
def search_saved_scheduler_job_history(connection_name: str, search_term: str) -> dict[str, object]:
    """Search Scheduler run history output and diagnostics for a text term."""
    term = search_term.strip()
    if not 1 <= len(term) <= 128:
        raise ValueError("search_term must contain between 1 and 128 characters.")
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select log_date, owner, job_name, status, error#, additional_info, output "
                "from dba_scheduler_job_run_details "
                "where upper(nvl(additional_info, ' ') || ' ' || nvl(output, ' ')) like :pattern "
                "order by log_date desc",
                {"pattern": f"%{term.upper()}%"},
            )
            runs = [
                {
                    "log_date": str(log_date),
                    "owner": str(owner),
                    "job_name": str(job_name),
                    "status": str(status),
                    "error_number": int(error_number) if error_number is not None else None,
                    "additional_info": str(additional_info) if additional_info else None,
                    "output": str(output) if output else None,
                }
                for log_date, owner, job_name, status, error_number, additional_info, output in cursor
            ]
        return {"connection": connection_name, "search_term": term, "runs": runs, "count": len(runs)}
    finally:
        connection.close()

@mcp.tool()
def inspect_saved_scheduler_job(
    connection_name: str, job_name: str, history_days: int = 30
) -> dict[str, object]:
    """Inspect a saved Oracle Scheduler job definition and dated run history.

    This read-only diagnostic returns the matching ``DBA_SCHEDULER_JOBS``
    definition, including its action and recurrence, plus all run details from
    the requested trailing date window. It never returns credentials.
    """
    safe_job_name = job_name.strip().upper()
    if not 1 <= len(safe_job_name) <= 128:
        raise ValueError("job_name must contain between 1 and 128 characters.")
    safe_history_days = int(history_days)
    if not 1 <= safe_history_days <= 365:
        raise ValueError("history_days must be between 1 and 365.")
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select owner, job_name, enabled, state, job_type, job_action, program_owner, program_name, "
                "schedule_owner, schedule_name, repeat_interval, "
                "to_char(start_date, 'YYYY-MM-DD HH24:MI:SS TZH:TZM'), "
                "to_char(next_run_date, 'YYYY-MM-DD HH24:MI:SS TZH:TZM'), "
                "to_char(last_start_date, 'YYYY-MM-DD HH24:MI:SS TZH:TZM'), "
                "run_count, failure_count, logging_level, store_output, comments "
                "from dba_scheduler_jobs where upper(job_name) = :job_name order by owner",
                {"job_name": safe_job_name},
            )
            jobs = [
                {
                    "owner": str(owner),
                    "job_name": str(name),
                    "enabled": str(enabled),
                    "state": str(state),
                    "job_type": str(job_type) if job_type else None,
                    "job_action": str(job_action) if job_action else None,
                    "program_owner": str(program_owner) if program_owner else None,
                    "program_name": str(program_name) if program_name else None,
                    "schedule_owner": str(schedule_owner) if schedule_owner else None,
                    "schedule_name": str(schedule_name) if schedule_name else None,
                    "repeat_interval": str(repeat_interval) if repeat_interval else None,
                    "start_date": str(start_date) if start_date else None,
                    "next_run_date": str(next_run_date) if next_run_date else None,
                    "last_start_date": str(last_start_date) if last_start_date else None,
                    "run_count": int(run_count or 0),
                    "failure_count": int(failure_count or 0),
                    "logging_level": str(logging_level) if logging_level else None,
                    "store_output": str(store_output) if store_output else None,
                    "comments": str(comments) if comments else None,
                }
                for owner, name, enabled, state, job_type, job_action, program_owner, program_name,
                schedule_owner, schedule_name, repeat_interval, start_date, next_run_date, last_start_date,
                run_count, failure_count, logging_level, store_output, comments in cursor
            ]
            cursor.execute(
                "select to_char(log_date, 'YYYY-MM-DD HH24:MI:SS TZH:TZM'), owner, job_name, status, error#, additional_info, output, "
                "to_char(req_start_date, 'YYYY-MM-DD HH24:MI:SS TZH:TZM'), "
                "to_char(actual_start_date, 'YYYY-MM-DD HH24:MI:SS TZH:TZM'), "
                "to_char(run_duration), instance_id "
                "from dba_scheduler_job_run_details where upper(job_name) = :job_name "
                "and log_date >= systimestamp - numtodsinterval(:history_days, 'DAY') "
                "order by log_date desc",
                {"job_name": safe_job_name, "history_days": safe_history_days},
            )
            runs = [
                {
                    "log_date": str(log_date),
                    "owner": str(owner),
                    "job_name": str(name),
                    "status": str(status),
                    "error_number": int(error_number) if error_number is not None else None,
                    "additional_info": str(additional_info) if additional_info else None,
                    "output": str(output) if output else None,
                    "requested_start": str(requested_start) if requested_start else None,
                    "actual_start": str(actual_start) if actual_start else None,
                    "run_duration": str(run_duration) if run_duration else None,
                    "instance_id": int(instance_id) if instance_id is not None else None,
                }
                for log_date, owner, name, status, error_number, additional_info, output,
                requested_start, actual_start, run_duration, instance_id in cursor
            ]
        return {
            "connection": connection_name,
            "job_name": safe_job_name,
            "history_days": safe_history_days,
            "jobs": jobs,
            "runs": runs,
        }
    finally:
        connection.close()

@mcp.tool()
def inspect_saved_schema_sql_execution_plans(
    connection_name: str, schema_name: str, search_terms: list[str], history_days: int = 30
) -> dict[str, object]:
    """Inspect retained plans for SQL from one schema on any saved Oracle target.

    The read-only diagnostic searches recent ``V$SQL`` cursors for one parsing
    schema and one to three SQL-text terms, returns every matching retained
    child-cursor plan, and inventories statistics and indexes for physical
    tables referenced by those plans. It never executes the matched SQL.
    """
    safe_schema = schema_name.strip().upper()
    if not re.fullmatch(r"[A-Z][A-Z0-9_$#]{0,127}", safe_schema):
        raise ValueError("schema_name must be a valid Oracle schema identifier.")
    safe_terms = [term.strip().upper() for term in search_terms if term.strip()]
    if not 1 <= len(safe_terms) <= 3:
        raise ValueError("search_terms must contain between 1 and 3 non-empty terms.")
    if any(len(term) > 128 for term in safe_terms):
        raise ValueError("Each search term must contain at most 128 characters.")
    safe_history_days = int(history_days)
    if not 1 <= safe_history_days <= 365:
        raise ValueError("history_days must be between 1 and 365.")
    predicates = " or ".join(f"upper(q.sql_text) like :term{index}" for index in range(len(safe_terms)))
    binds: dict[str, object] = {"schema_name": safe_schema, "history_days": safe_history_days}
    binds.update({f"term{index}": f"%{term}%" for index, term in enumerate(safe_terms)})
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select q.sql_id, q.child_number, q.module, q.action, c.command_name, q.executions, "
                "q.elapsed_time, q.cpu_time, q.buffer_gets, q.disk_reads, q.rows_processed, "
                "to_char(q.last_active_time, 'YYYY-MM-DD HH24:MI:SS'), dbms_lob.substr(q.sql_fulltext, 4000, 1) "
                "from v$sql q left join v$sqlcommand c on c.command_type = q.command_type "
                "where upper(q.parsing_schema_name) = :schema_name "
                "and q.last_active_time >= systimestamp - numtodsinterval(:history_days, 'DAY') "
                f"and ({predicates}) order by q.last_active_time desc nulls last",
                binds,
            )
            statement_rows = list(cursor)
            statements = []
            table_objects: set[tuple[str, str]] = set()
            for sql_id, child_number, module, action, command, executions, elapsed, cpu, buffer_gets, disk_reads, rows_processed, last_active, sql_text in statement_rows:
                cursor.execute(
                    "select id, parent_id, depth, operation, options, object_owner, object_name, object_type, "
                    "cardinality, cost, bytes, dbms_lob.substr(access_predicates, 1000, 1), "
                    "dbms_lob.substr(filter_predicates, 1000, 1) "
                    "from v$sql_plan where sql_id = :sql_id and child_number = :child_number order by id",
                    {"sql_id": sql_id, "child_number": child_number},
                )
                plan = []
                for plan_id, parent_id, depth, operation, options, object_owner, object_name, object_type, cardinality, cost, bytes_value, access_predicates, filter_predicates in cursor:
                    if object_owner and object_name and object_type and "TABLE" in str(object_type).upper():
                        table_objects.add((str(object_owner).upper(), str(object_name).upper()))
                    plan.append({"id": int(plan_id), "parent_id": int(parent_id) if parent_id is not None else None,
                                 "depth": int(depth), "operation": str(operation), "options": str(options) if options else None,
                                 "object_owner": str(object_owner) if object_owner else None, "object_name": str(object_name) if object_name else None,
                                 "object_type": str(object_type) if object_type else None, "cardinality": int(cardinality) if cardinality is not None else None,
                                 "cost": int(cost) if cost is not None else None, "bytes": int(bytes_value) if bytes_value is not None else None,
                                 "access_predicates": str(access_predicates) if access_predicates else None,
                                 "filter_predicates": str(filter_predicates) if filter_predicates else None})
                statements.append({"sql_id": str(sql_id), "child_number": int(child_number), "module": str(module) if module else None,
                                   "action": str(action) if action else None, "command": str(command) if command else None,
                                   "executions": int(executions or 0), "elapsed_time_microseconds": int(elapsed or 0),
                                   "cpu_time_microseconds": int(cpu or 0), "buffer_gets": int(buffer_gets or 0),
                                   "disk_reads": int(disk_reads or 0), "rows_processed": int(rows_processed or 0),
                                   "last_active_time": str(last_active), "sql_text": str(sql_text) if sql_text else None, "plan": plan})
            objects = []
            for owner, table_name in sorted(table_objects):
                cursor.execute("select num_rows, blocks, last_analyzed, stale_stats from dba_tab_statistics where owner = :owner and table_name = :table_name",
                               {"owner": owner, "table_name": table_name})
                statistics = cursor.fetchone()
                cursor.execute(
                    "select c.index_name, i.status, i.visibility, i.uniqueness, "
                    "listagg(c.column_name, ', ') within group (order by c.column_position) "
                    "from dba_ind_columns c join dba_indexes i on i.owner = c.index_owner and i.index_name = c.index_name "
                    "and i.table_owner = c.table_owner and i.table_name = c.table_name "
                    "where c.table_owner = :owner and c.table_name = :table_name "
                    "group by c.index_name, i.status, i.visibility, i.uniqueness order by c.index_name",
                    {"owner": owner, "table_name": table_name},
                )
                indexes = [{"index_name": str(index_name), "status": str(status), "visibility": str(visibility),
                            "uniqueness": str(uniqueness), "columns": str(columns)}
                           for index_name, status, visibility, uniqueness, columns in cursor]
                objects.append({"owner": owner, "table_name": table_name,
                                "statistics": ({"num_rows": int(statistics[0]) if statistics and statistics[0] is not None else None,
                                                "blocks": int(statistics[1]) if statistics and statistics[1] is not None else None,
                                                "last_analyzed": str(statistics[2]) if statistics and statistics[2] else None,
                                                "stale_stats": str(statistics[3]) if statistics and statistics[3] else None}),
                                "indexes": indexes})
        return {"connection": connection_name, "schema_name": safe_schema, "search_terms": safe_terms,
                "history_days": safe_history_days, "statements": statements, "referenced_tables": objects}
    finally:
        connection.close()

@mcp.tool()
def inspect_saved_materialized_view_refreshes(connection_name: str) -> dict[str, object]:
    """Read active materialized-view refresh activity from a saved Oracle connection.

    The result combines active database sessions and in-progress long
    operations. It is read-only and never returns credentials.
    """
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select s.sid, s.serial#, s.username, s.module, s.action, s.sql_id, "
                "dbms_lob.substr(q.sql_fulltext, 1000, 1) sql_text "
                "from v$session s left join v$sql q on q.sql_id=s.sql_id and q.child_number=s.sql_child_number "
                "where s.username is not null and s.sid != sys_context('USERENV', 'SID') and "
                "(upper(nvl(s.module, ' ')) like '%MVIEW%' or upper(nvl(s.action, ' ')) like '%MVIEW%' "
                "or upper(nvl(q.sql_fulltext, ' ')) like '%DBMS_MVIEW%' "
                "or upper(nvl(q.sql_fulltext, ' ')) like '%MV_REFRESH%') "
                "order by s.sid"
            )
            active_sessions = [
                {"sid": int(sid), "serial": int(serial), "username": str(username) if username else None,
                 "module": str(module) if module else None, "action": str(action) if action else None,
                 "sql_id": str(sql_id) if sql_id else None, "sql_text": str(sql_text) if sql_text else None}
                for sid, serial, username, module, action, sql_id, sql_text in cursor
            ]
            cursor.execute(
                "select sid, serial#, opname, target, target_desc, sofar, totalwork, units, "
                "elapsed_seconds, time_remaining "
                "from v$session_longops where sofar < totalwork and totalwork > 0 and "
                "(upper(nvl(opname, ' ')) like '%MVIEW%' or upper(nvl(target_desc, ' ')) like '%MATERIALIZED VIEW%') "
                "order by start_time"
            )
            long_operations = [
                {"sid": int(sid), "serial": int(serial), "operation": str(operation), "target": str(target) if target else None,
                 "target_description": str(description) if description else None, "sofar": int(sofar), "totalwork": int(totalwork),
                 "units": str(units) if units else None, "elapsed_seconds": int(elapsed or 0), "time_remaining_seconds": int(remaining or 0)}
                for sid, serial, operation, target, description, sofar, totalwork, units, elapsed, remaining in cursor
            ]
        return {"connection": connection_name, "active_sessions": active_sessions,
                "long_operations": long_operations}
    finally:
        connection.close()

@mcp.tool()
def inspect_saved_materialized_view_refresh_waits(connection_name: str) -> dict[str, object]:
    """Read current wait and blocking details for active materialized-view refresh sessions.

    This read-only check identifies sessions using the same materialized-view
    refresh criteria as the activity inspector. It reports the point-in-time
    wait event, wait class, wait duration, and local blocking-session chain.
    """
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select s.sid, s.serial#, s.username, s.status, s.module, s.action, s.sql_id, "
                "s.event, s.wait_class, s.state, s.seconds_in_wait, s.wait_time_micro, "
                "s.blocking_instance, s.blocking_session, s.blocking_session_status, "
                "s.final_blocking_instance, s.final_blocking_session, s.final_blocking_session_status "
                "from v$session s left join v$sql q on q.sql_id=s.sql_id and q.child_number=s.sql_child_number "
                "where s.username is not null and s.sid != sys_context('USERENV', 'SID') and "
                "(upper(nvl(s.module, ' ')) like '%MVIEW%' or upper(nvl(s.action, ' ')) like '%MVIEW%' "
                "or upper(nvl(q.sql_fulltext, ' ')) like '%DBMS_MVIEW%' "
                "or upper(nvl(q.sql_fulltext, ' ')) like '%MV_REFRESH%') "
                "order by s.sid"
            )
            sessions = [
                {
                    "sid": int(sid),
                    "serial": int(serial),
                    "username": str(username) if username else None,
                    "status": str(status),
                    "module": str(module) if module else None,
                    "action": str(action) if action else None,
                    "sql_id": str(sql_id) if sql_id else None,
                    "event": str(event) if event else None,
                    "wait_class": str(wait_class) if wait_class else None,
                    "wait_state": str(wait_state) if wait_state else None,
                    "seconds_in_wait": int(seconds_in_wait or 0),
                    "wait_time_microseconds": int(wait_time_micro or 0),
                    "blocking_instance": int(blocking_instance) if blocking_instance is not None else None,
                    "blocking_session": int(blocking_session) if blocking_session is not None else None,
                    "blocking_session_status": str(blocking_status) if blocking_status else None,
                    "final_blocking_instance": int(final_blocking_instance) if final_blocking_instance is not None else None,
                    "final_blocking_session": int(final_blocking_session) if final_blocking_session is not None else None,
                    "final_blocking_session_status": str(final_blocking_status) if final_blocking_status else None,
                }
                for sid, serial, username, status, module, action, sql_id, event, wait_class,
                wait_state, seconds_in_wait, wait_time_micro, blocking_instance, blocking_session,
                blocking_status, final_blocking_instance, final_blocking_session, final_blocking_status in cursor
            ]
        return {"connection": connection_name, "sessions": sessions}
    finally:
        connection.close()

@mcp.tool()
def inspect_saved_sync_process_status(connection_name: str, history_days: int = 7, stuck_threshold_seconds: int = 7200) -> dict[str, object]:
    """Return the current status of the TRANSFER_USER materialized-view sync process.

    The standalone ``refresh_mv.py`` process identifies active workers with
    ``MODULE=DAILY_TRANSFER_PY`` and writes completed or failed site outcomes
    to ``TRANSFER_USER.LOG_PROCEDURE`` as ``DAILY_TRANSFER`` records. This
    read-only diagnostic combines those lifecycle records with active worker
    sessions, matching long operations, and current refresh metadata for the
    ``TRANSFER_USER`` materialized views. Audit history is limited by date,
    defaulting to the trailing seven days. It never returns credentials or data.

    Workers waiting longer than ``stuck_threshold_seconds`` (default two hours)
    are flagged ``stuck`` and reported per site in ``sites`` alongside each
    site's last success and last error timestamps. The top-level ``status`` is
    ``stuck`` when any worker is stuck, otherwise ``running`` when workers are
    active, ``failed``/``completed`` from the latest audit record, or
    ``unknown`` when nothing usable was found.
    """
    safe_history_days = int(history_days)
    if not 1 <= safe_history_days <= 90:
        raise ValueError("history_days must be between 1 and 90.")
    safe_stuck_threshold = int(stuck_threshold_seconds)
    if not 60 <= safe_stuck_threshold <= 604800:
        raise ValueError("stuck_threshold_seconds must be between 60 and 604800.")
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select s.sid, s.serial#, s.status, s.username, s.action, s.sql_id, "
                "s.event, s.wait_class, s.seconds_in_wait "
                "from v$session s where s.module = 'DAILY_TRANSFER_PY' "
                "and s.sid != sys_context('USERENV', 'SID') order by s.sid"
            )
            active_workers = [
                {
                    "sid": int(sid),
                    "serial": int(serial),
                    "status": str(status),
                    "username": str(username) if username else None,
                    "site": str(action) if action else None,
                    "sql_id": str(sql_id) if sql_id else None,
                    "event": str(event) if event else None,
                    "wait_class": str(wait_class) if wait_class else None,
                    "seconds_in_wait": int(seconds_in_wait or 0),
                    "stuck": int(seconds_in_wait or 0) > safe_stuck_threshold,
                }
                for sid, serial, status, username, action, sql_id, event, wait_class, seconds_in_wait in cursor
            ]
            cursor.execute(
                "select l.sid, l.serial#, l.opname, l.target, l.sofar, l.totalwork, l.units, "
                "l.elapsed_seconds, l.time_remaining "
                "from v$session_longops l join v$session s on s.sid = l.sid and s.serial# = l.serial# "
                "where s.module = 'DAILY_TRANSFER_PY' and l.sofar < l.totalwork and l.totalwork > 0 "
                "order by l.start_time"
            )
            active_long_operations = [
                {
                    "sid": int(sid),
                    "serial": int(serial),
                    "operation": str(operation),
                    "target": str(target) if target else None,
                    "sofar": int(sofar),
                    "totalwork": int(totalwork),
                    "units": str(units) if units else None,
                    "elapsed_seconds": int(elapsed or 0),
                    "time_remaining_seconds": int(remaining or 0),
                }
                for sid, serial, operation, target, sofar, totalwork, units, elapsed, remaining in cursor
            ]
            cursor.execute(
                "select proc_state, proc_start, proc_end, proc_input, proc_output, proc_user, proc_system "
                "from transfer_user.log_procedure where proc_name = 'DAILY_TRANSFER' "
                "and proc_start >= systimestamp - numtodsinterval(:history_days, 'DAY') "
                "order by proc_start desc nulls last",
                {"history_days": safe_history_days},
            )
            recent_runs = [
                {
                    "state": str(state) if state else None,
                    "started_at": str(started_at) if started_at else None,
                    "ended_at": str(ended_at) if ended_at else None,
                    "input": str(input_text) if input_text else None,
                    "output": str(output_text) if output_text else None,
                    "user": str(user) if user else None,
                    "system": str(system) if system else None,
                }
                for state, started_at, ended_at, input_text, output_text, user, system in cursor
            ]
            cursor.execute(
                "select mview_name, last_refresh_date, staleness, compile_state "
                "from dba_mviews where owner = 'TRANSFER_USER' order by mview_name"
            )
            materialized_views = [
                {
                    "name": str(name),
                    "last_refresh_date": str(last_refresh_date) if last_refresh_date else None,
                    "staleness": str(staleness) if staleness else None,
                    "compile_state": str(compile_state) if compile_state else None,
                }
                for name, last_refresh_date, staleness, compile_state in cursor
            ]
        latest_state = recent_runs[0]["state"].upper() if recent_runs and recent_runs[0]["state"] else None
        stuck_workers = [worker for worker in active_workers if worker.get("stuck")]
        backlog = {}
        for site in site_backlog.SITE_STAGING_TABLES:
            try:
                with connection.cursor() as backlog_cursor:
                    backlog[site] = site_backlog.fetch_site_backlog(backlog_cursor, site)
            except Exception as exc:
                backlog[site] = {
                    "site": site, "staging": None, "eligible": None,
                    "serial_match": None, "rf_conflict": None, "oldest": None,
                    "as_of": None, "error": type(exc).__name__,
                }
        sites: dict[str, dict[str, object]] = {}
        for worker in active_workers:
            site_name = worker.get("site") or "unknown"
            entry = sites.setdefault(site_name, {"site": site_name, "worker": None, "last_success_at": None, "last_error_at": None})
            entry["worker"] = worker
        for run in recent_runs:
            input_text = run.get("input") or ""
            site_name = str(input_text).split(":", 1)[0].strip() or "unknown"
            entry = sites.setdefault(site_name, {"site": site_name, "worker": None, "last_success_at": None, "last_error_at": None})
            if str(run.get("state") or "").upper() == "END" and entry["last_success_at"] is None:
                entry["last_success_at"] = run.get("ended_at")
            elif str(run.get("state") or "").upper() == "ERROR" and entry["last_error_at"] is None:
                entry["last_error_at"] = run.get("ended_at")
        for site_name, entry in sites.items():
            if entry["worker"] is not None:
                entry["state"] = "stuck" if entry["worker"].get("stuck") else "running"
            elif entry["last_error_at"] is not None and (
                entry["last_success_at"] is None or str(entry["last_error_at"]) > str(entry["last_success_at"])
            ):
                entry["state"] = "failed"
            elif entry["last_success_at"] is not None:
                entry["state"] = "completed"
            else:
                entry["state"] = "unknown"
        if stuck_workers:
            status = "stuck"
        elif active_workers:
            status = "running"
        elif latest_state == "ERROR":
            status = "failed"
        elif latest_state == "END":
            status = "completed"
        else:
            status = "unknown"
        return {
            "connection": connection_name,
            "history_days": safe_history_days,
            "stuck_threshold_seconds": safe_stuck_threshold,
            "status": status,
            "stuck_workers": stuck_workers,
            "sites": sites,
            "backlog": backlog,
            "active_workers": active_workers,
            "active_long_operations": active_long_operations,
            "recent_runs": recent_runs,
            "materialized_views": materialized_views,
        }
    finally:
        connection.close()

@mcp.tool()
def kill_saved_oracle_session(connection_name: str, sid: int, serial: int) -> dict[str, object]:
    """Immediately terminate one explicitly identified Oracle session.

    This is a write operation. The caller must obtain explicit approval before
    invoking it. The session is located by both SID and serial number before
    Oracle receives ``ALTER SYSTEM KILL SESSION ... IMMEDIATE``.
    """
    safe_sid = int(sid)
    safe_serial = int(serial)
    if not 1 <= safe_sid <= 2_147_483_647 or not 1 <= safe_serial <= 2_147_483_647:
        raise ValueError("sid and serial must be positive Oracle session identifiers.")
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select username, status, module, action from v$session where sid = :sid and serial# = :serial",
                {"sid": safe_sid, "serial": safe_serial},
            )
            row = cursor.fetchone()
            if row is None:
                raise ValueError(f"Session {safe_sid},{safe_serial} is not currently present.")
            username, status, module, action = row
            cursor.execute(f"alter system kill session '{safe_sid},{safe_serial}' immediate")
        return {
            "connection": connection_name,
            "sid": safe_sid,
            "serial": safe_serial,
            "username": str(username) if username else None,
            "status_before_kill": str(status) if status else None,
            "module": str(module) if module else None,
            "action": str(action) if action else None,
            "result": "kill_requested",
        }
    finally:
        connection.close()

@mcp.tool()
def set_saved_oracle_session_trace(
    connection_name: str,
    sid: int,
    serial: int,
    enabled: bool,
    confirmed: bool = False,
    waits: bool = True,
    binds: bool = False,
) -> dict[str, object]:
    """Enable or disable SQL tracing for one explicitly identified Oracle session.

    This is a write operation and requires ``confirmed=true`` after explicit
    user approval. It verifies the SID and serial number immediately before
    calling ``DBMS_MONITOR.SESSION_TRACE_ENABLE`` or
    ``DBMS_MONITOR.SESSION_TRACE_DISABLE``. Wait events are collected by
    default; bind values are disabled by default to avoid recording sensitive
    values in the database trace file.
    """
    safe_sid = int(sid)
    safe_serial = int(serial)
    if not 1 <= safe_sid <= 2_147_483_647 or not 1 <= safe_serial <= 2_147_483_647:
        raise ValueError("sid and serial must be positive Oracle session identifiers.")
    if confirmed is not True:
        raise ValueError("Set confirmed=true only after explicit approval to change session tracing.")

    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select username, status, module, action from v$session where sid = :sid and serial# = :serial",
                {"sid": safe_sid, "serial": safe_serial},
            )
            row = cursor.fetchone()
            if row is None:
                raise ValueError(f"Session {safe_sid},{safe_serial} is not currently present.")
            username, status, module, action = row
            if enabled:
                cursor.execute(
                    "begin dbms_monitor.session_trace_enable("
                    "session_id => :sid, serial_num => :serial, waits => "
                    f"{'true' if waits else 'false'}, binds => {'true' if binds else 'false'}); end;",
                    {"sid": safe_sid, "serial": safe_serial},
                )
            else:
                cursor.execute(
                    "begin dbms_monitor.session_trace_disable("
                    "session_id => :sid, serial_num => :serial); end;",
                    {"sid": safe_sid, "serial": safe_serial},
                )
        return {
            "connection": connection_name,
            "sid": safe_sid,
            "serial": safe_serial,
            "username": str(username) if username else None,
            "status_before_change": str(status) if status else None,
            "module": str(module) if module else None,
            "action": str(action) if action else None,
            "trace_enabled": bool(enabled),
            "waits": bool(waits) if enabled else None,
            "binds": bool(binds) if enabled else None,
        }
    finally:
        connection.close()

@mcp.tool()
def set_saved_all_users_login_trace(
    connection_name: str, enabled: bool, confirmed: bool = False
) -> dict[str, object]:
    """Create or remove the all-users Oracle logon tracing trigger.

    This is a write operation and requires ``confirmed=true`` after explicit
    user approval. When enabled, it creates only ``SYS.ALL_USERS_LOGIN_TRACE``
    on the selected saved database. The trigger labels new trace files with
    ``ALL_USERS`` and enables 10046 level-8 tracing (SQL plus waits, without
    bind values). It suppresses tracing errors so a failed trace setup never
    prevents a user from logging in.
    """
    if confirmed is not True:
        raise ValueError("Set confirmed=true only after explicit approval to change all-users login tracing.")

    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            if enabled:
                cursor.execute(
                    "create or replace trigger SYS.ALL_USERS_LOGIN_TRACE "
                    "after logon on database "
                    "begin "
                    "execute immediate 'alter session set tracefile_identifier = ''ALL_USERS'''; "
                    "execute immediate q'[alter session set events '10046 trace name context forever, level 8']'; "
                    "exception when others then null; end;"
                )
            else:
                cursor.execute(
                    "select status from dba_triggers where owner = 'SYS' and trigger_name = 'ALL_USERS_LOGIN_TRACE'"
                )
                if cursor.fetchone() is None:
                    raise ValueError("Trigger SYS.ALL_USERS_LOGIN_TRACE does not exist.")
                cursor.execute("drop trigger SYS.ALL_USERS_LOGIN_TRACE")

            cursor.execute(
                "select status, triggering_event, trigger_type from dba_triggers "
                "where owner = 'SYS' and trigger_name = 'ALL_USERS_LOGIN_TRACE'"
            )
            row = cursor.fetchone()
        return {
            "connection": connection_name,
            "trigger": "SYS.ALL_USERS_LOGIN_TRACE",
            "trace_enabled": bool(enabled),
            "trigger_status": str(row[0]) if row else None,
            "triggering_event": str(row[1]) if row else None,
            "trigger_type": str(row[2]) if row else None,
            "trace_identifier": "ALL_USERS" if enabled else None,
            "trace_level": 8 if enabled else None,
            "binds_collected": False if enabled else None,
        }
    finally:
        connection.close()

@mcp.tool()
def recreate_saved_sequence_without_cache(
    connection_name: str, owner: str, sequence_name: str, confirmed: bool = False
) -> dict[str, object]:
    """Recreate one sequence with NOCACHE and compile invalid direct dependents.

    This is a write operation and requires ``confirmed=true`` after explicit
    user approval. It obtains the current persisted next value from
    ``DBA_SEQUENCES.LAST_NUMBER``, recreates the sequence from its metadata
    with ``START WITH`` set to that value and ``NOCACHE``, then compiles direct
    invalid PL/SQL dependents. Stop concurrent ``NEXTVAL`` use before calling:
    sequence values can otherwise advance between inspection and recreation.
    """
    safe_owner = str(owner).upper()
    safe_sequence_name = str(sequence_name).upper()
    if not re.fullmatch(r"[A-Z][A-Z0-9_$#]{0,29}", safe_owner):
        raise ValueError("owner must be a simple Oracle identifier.")
    if not re.fullmatch(r"[A-Z][A-Z0-9_$#]{0,29}", safe_sequence_name):
        raise ValueError("sequence_name must be a simple Oracle identifier.")
    if confirmed is not True:
        raise ValueError("Set confirmed=true only after explicit approval to recreate the sequence.")

    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select last_number from dba_sequences where sequence_owner = :owner and sequence_name = :name",
                {"owner": safe_owner, "name": safe_sequence_name},
            )
            row = cursor.fetchone()
            if row is None:
                raise ValueError(f"Sequence {safe_owner}.{safe_sequence_name} was not found.")
            next_value = int(row[0])
            cursor.execute(
                "select dbms_metadata.get_ddl('SEQUENCE', :name, :owner) from dual",
                {"owner": safe_owner, "name": safe_sequence_name},
            )
            ddl_row = cursor.fetchone()
            sequence_ddl = str(ddl_row[0]).strip().rstrip(";") if ddl_row and ddl_row[0] else ""
            if not sequence_ddl:
                raise ValueError(f"Could not obtain DDL for sequence {safe_owner}.{safe_sequence_name}.")
            sequence_ddl, start_replacements = re.subn(
                r"(?im)^\s*START\s+WITH\s+\d+\s*$",
                f"  START WITH {next_value}",
                sequence_ddl,
            )
            if start_replacements != 1:
                raise ValueError("Sequence DDL did not contain exactly one START WITH clause.")
            sequence_ddl, cache_replacements = re.subn(
                r"(?im)^\s*(?:CACHE\s+\d+|NOCACHE)\s*$",
                "  NOCACHE",
                sequence_ddl,
            )
            if cache_replacements == 0:
                sequence_ddl = f"{sequence_ddl}\n  NOCACHE"
            elif cache_replacements != 1:
                raise ValueError("Sequence DDL contained multiple cache clauses.")

            cursor.execute(f"drop sequence {safe_owner}.{safe_sequence_name}")
            cursor.execute(sequence_ddl)
            cursor.execute(
                "select distinct o.owner, o.object_name, o.object_type "
                "from dba_dependencies d join dba_objects o "
                "on o.owner = d.owner and o.object_name = d.name and o.object_type = d.type "
                "where d.referenced_owner = :owner and d.referenced_name = :name and d.referenced_type = 'SEQUENCE' "
                "and o.status = 'INVALID' and o.object_type in "
                "('FUNCTION', 'PACKAGE', 'PACKAGE BODY', 'PROCEDURE', 'TRIGGER', 'TYPE', 'TYPE BODY', 'VIEW') "
                "order by o.owner, o.object_type, o.object_name",
                {"owner": safe_owner, "name": safe_sequence_name},
            )
            dependents = [(str(dep_owner), str(dep_name), str(dep_type)) for dep_owner, dep_name, dep_type in cursor]
            recompiled: list[dict[str, str]] = []
            compilation_errors: list[dict[str, str]] = []
            for dependent_owner, dependent_name, dependent_type in dependents:
                if dependent_type == "PACKAGE BODY":
                    compile_sql = f"alter package {dependent_owner}.{dependent_name} compile body"
                elif dependent_type == "TYPE BODY":
                    compile_sql = f"alter type {dependent_owner}.{dependent_name} compile body"
                else:
                    compile_sql = f"alter {dependent_type.lower()} {dependent_owner}.{dependent_name} compile"
                try:
                    cursor.execute(compile_sql)
                    recompiled.append({"owner": dependent_owner, "name": dependent_name, "type": dependent_type})
                except oracledb.DatabaseError as exc:
                    compilation_errors.append(
                        {"owner": dependent_owner, "name": dependent_name, "type": dependent_type, "error": str(exc)}
                    )
        return {
            "connection": connection_name,
            "owner": safe_owner,
            "sequence_name": safe_sequence_name,
            "start_with": next_value,
            "cache_setting": "NOCACHE",
            "recompiled_dependents": recompiled,
            "compilation_errors": compilation_errors,
        }
    finally:
        connection.close()

@mcp.tool()
def search_saved_oracle_source(
    connection_name: str, search_terms: list[str], max_rows: int = 100
) -> dict[str, object]:
    """Search saved Oracle procedure, function, package, and trigger source.

    Every supplied term must occur in a returned source line.  The search is
    read-only, case-insensitive, capped at 500 rows, and never returns
    credentials.
    """
    if not isinstance(search_terms, list) or not 1 <= len(search_terms) <= 3:
        raise ValueError("Provide between one and three source search terms.")
    terms = [str(term).strip().upper() for term in search_terms]
    if any(not term for term in terms):
        raise ValueError("Source search terms must not be empty.")
    row_limit = max(1, min(int(max_rows), 500))
    predicates = " and ".join(
        f"upper(s.text) like :term{index}" for index in range(len(terms))
    )
    binds = {f"term{index}": f"%{term}%" for index, term in enumerate(terms)}
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select s.owner, s.name, s.type, s.line, rtrim(s.text) "
                "from dba_source s "
                "where s.type in ('PROCEDURE', 'FUNCTION', 'PACKAGE', 'PACKAGE BODY', 'TRIGGER') and "
                f"{predicates} "
                "order by s.owner, s.name, s.type, s.line",
                binds,
            )
            matches = [
                {
                    "owner": str(owner),
                    "name": str(name),
                    "type": str(source_type),
                    "line": int(line),
                    "text": str(text) if text else "",
                }
                for owner, name, source_type, line, text in cursor.fetchmany(row_limit)
            ]
        return {
            "connection": connection_name,
            "search_terms": terms,
            "row_limit": row_limit,
            "matches": matches,
        }
    finally:
        connection.close()

@mcp.tool()
def inspect_saved_table_sync_sources(
    connection_name: str, owner: str, table_name: str
) -> dict[str, object]:
    """Identify stored code and jobs that read or write a saved Oracle table.

    This read-only check finds source references, resolves their enclosing
    procedure or function, lists table triggers and dependencies, and
    correlates Scheduler and legacy jobs that invoke matching program units.
    It never returns credentials or table data.
    """
    safe_owner = str(owner).strip().upper()
    safe_table = str(table_name).strip().upper()
    identifier_pattern = r"[A-Z][A-Z0-9_$#]*"
    if not re.fullmatch(identifier_pattern, safe_owner):
        raise ValueError("owner must be a simple Oracle identifier.")
    if not re.fullmatch(identifier_pattern, safe_table):
        raise ValueError("table_name must be a simple Oracle identifier.")

    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select owner, name, type, line, rtrim(text) from dba_source "
                "where upper(text) like :needle "
                "order by owner, name, type, line",
                needle=f"%{safe_table}%",
            )
            raw_matches = list(cursor)
            source_objects = sorted(
                {(str(row[0]), str(row[1]), str(row[2])) for row in raw_matches}
            )
            source_by_object: dict[tuple[str, str, str], list[tuple[int, str]]] = {}
            for source_owner, source_name, source_type in source_objects:
                cursor.execute(
                    "select line, rtrim(text) from dba_source "
                    "where owner = :owner and name = :name and type = :type "
                    "order by line",
                    owner=source_owner,
                    name=source_name,
                    type=source_type,
                )
                source_by_object[(source_owner, source_name, source_type)] = [
                    (int(line), str(text or "")) for line, text in cursor
                ]

            references = []
            routine_pattern = re.compile(
                r"^\s*(?:procedure|function)\s+([A-Za-z][A-Za-z0-9_$#]*)",
                re.IGNORECASE,
            )
            for source_owner, source_name, source_type, line, text in raw_matches:
                enclosing_routine = None
                for prior_line, prior_text in source_by_object[
                    (str(source_owner), str(source_name), str(source_type))
                ]:
                    if prior_line > int(line):
                        break
                    routine_match = routine_pattern.match(prior_text)
                    if routine_match:
                        enclosing_routine = routine_match.group(1).upper()
                normalized_text = str(text or "").upper()
                operation = "REFERENCE"
                for keyword in ("MERGE", "INSERT", "UPDATE", "DELETE", "SELECT"):
                    if re.search(rf"\b{keyword}\b", normalized_text):
                        operation = keyword
                        break
                references.append(
                    {
                        "owner": str(source_owner),
                        "name": str(source_name),
                        "type": str(source_type),
                        "enclosing_routine": enclosing_routine,
                        "line": int(line),
                        "operation": operation,
                        "text": str(text or ""),
                    }
                )

            cursor.execute(
                "select owner, trigger_name, status, trigger_type, triggering_event "
                "from dba_triggers where table_owner = :owner and table_name = :table_name "
                "order by owner, trigger_name",
                owner=safe_owner,
                table_name=safe_table,
            )
            triggers = [
                {
                    "owner": str(trigger_owner),
                    "trigger_name": str(trigger_name),
                    "status": str(status),
                    "trigger_type": str(trigger_type),
                    "triggering_event": str(triggering_event),
                }
                for trigger_owner, trigger_name, status, trigger_type, triggering_event in cursor
            ]

            cursor.execute(
                "select owner, name, type from dba_dependencies "
                "where referenced_owner = :owner and referenced_name = :table_name "
                "order by owner, name, type",
                owner=safe_owner,
                table_name=safe_table,
            )
            dependencies = [
                {"owner": str(dep_owner), "name": str(name), "type": str(dep_type)}
                for dep_owner, name, dep_type in cursor
            ]

            callable_names = {safe_table}
            callable_names.update(name.upper() for _, name, _ in source_objects)
            callable_names.update(
                str(reference["enclosing_routine"]).upper()
                for reference in references
                if reference["enclosing_routine"]
            )
            cursor.execute(
                "select j.owner, j.job_name, j.enabled, j.state, j.job_type, "
                "j.job_action, j.program_owner, j.program_name, p.program_action, "
                "j.repeat_interval from dba_scheduler_jobs j "
                "left join dba_scheduler_programs p on p.owner = j.program_owner "
                "and p.program_name = j.program_name "
                "order by j.owner, j.job_name"
            )
            scheduler_jobs = []
            for row in cursor:
                searchable = " ".join(str(value or "") for value in row[5:9]).upper()
                matched_names = sorted(name for name in callable_names if name in searchable)
                if matched_names:
                    scheduler_jobs.append(
                        {
                            "owner": str(row[0]),
                            "job_name": str(row[1]),
                            "enabled": bool(row[2]),
                            "state": str(row[3]),
                            "job_type": str(row[4]),
                            "job_action": str(row[5]) if row[5] else None,
                            "program_owner": str(row[6]) if row[6] else None,
                            "program_name": str(row[7]) if row[7] else None,
                            "program_action": str(row[8]) if row[8] else None,
                            "repeat_interval": str(row[9]) if row[9] else None,
                            "matched_names": matched_names,
                        }
                    )

            cursor.execute("select job, schema_user, what, broken, interval from dba_jobs order by job")
            legacy_jobs = []
            for job, schema_user, what, broken, interval in cursor:
                searchable = str(what or "").upper()
                matched_names = sorted(name for name in callable_names if name in searchable)
                if matched_names:
                    legacy_jobs.append(
                        {
                            "job": int(job),
                            "schema_user": str(schema_user),
                            "what": str(what),
                            "broken": str(broken),
                            "interval": str(interval) if interval else None,
                            "matched_names": matched_names,
                        }
                    )

            cursor.execute(
                "select q.sql_id, q.parsing_schema_name, q.module, q.action, "
                "c.command_name, q.executions, "
                "to_char(q.last_active_time, 'YYYY-MM-DD HH24:MI:SS') "
                "from v$sql q left join v$sqlcommand c on c.command_type = q.command_type "
                "where q.command_type in (2, 6, 7, 189) "
                "and upper(q.sql_text) like :needle "
                "order by q.last_active_time desc nulls last",
                needle=f"%{safe_table}%",
            )
            recent_dml = [
                {
                    "sql_id": str(sql_id),
                    "parsing_schema": str(parsing_schema) if parsing_schema else None,
                    "module": str(module) if module else None,
                    "action": str(action) if action else None,
                    "command": str(command_name) if command_name else None,
                    "executions": int(executions),
                    "last_active_time": str(last_active_time) if last_active_time else None,
                }
                for sql_id, parsing_schema, module, action, command_name, executions,
                last_active_time in cursor
            ]

        return {
            "connection": connection_name,
            "owner": safe_owner,
            "table_name": safe_table,
            "source_references": references,
            "triggers": triggers,
            "dependencies": dependencies,
            "scheduler_jobs": scheduler_jobs,
            "legacy_jobs": legacy_jobs,
            "recent_dml": recent_dml,
        }
    finally:
        connection.close()

@mcp.tool()
def inspect_saved_table_statistics(
    connection_name: str, tables: list[dict[str, str]]
) -> dict[str, object]:
    """Return optimizer row-count statistics for explicitly named saved Oracle tables.

    This read-only check reads ``DBA_TABLES.NUM_ROWS`` and ``LAST_ANALYZED``;
    it avoids running potentially expensive full-table ``COUNT(*)`` scans on a
    production database.  ``NUM_ROWS`` is an estimate from the latest
    statistics collection and may be stale.
    """
    if not isinstance(tables, list) or not 1 <= len(tables) <= 25:
        raise ValueError("tables must contain between 1 and 25 owner/table entries.")
    identifier_pattern = r"[A-Z][A-Z0-9_$#]*"
    normalized: list[tuple[str, str]] = []
    for item in tables:
        if not isinstance(item, dict):
            raise ValueError("Each table entry must be an object with owner and table_name.")
        owner = str(item.get("owner", "")).strip().upper()
        table_name = str(item.get("table_name", "")).strip().upper()
        if not re.fullmatch(identifier_pattern, owner) or not re.fullmatch(identifier_pattern, table_name):
            raise ValueError("owner and table_name must be simple Oracle identifiers.")
        normalized.append((owner, table_name))

    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            results: list[dict[str, object]] = []
            for owner, table_name in normalized:
                cursor.execute(
                    "select num_rows, last_analyzed, stale_stats from dba_tab_statistics "
                    "where owner = :owner and table_name = :table_name and partition_name is null",
                    {"owner": owner, "table_name": table_name},
                )
                row = cursor.fetchone()
                if row is None:
                    results.append({"owner": owner, "table_name": table_name, "found": False})
                    continue
                num_rows, last_analyzed, stale_stats = row
                results.append({
                    "owner": owner,
                    "table_name": table_name,
                    "found": True,
                    "estimated_row_count": int(num_rows) if num_rows is not None else None,
                    "last_analyzed": str(last_analyzed) if last_analyzed else None,
                    "stale_stats": str(stale_stats) if stale_stats else None,
                })
        return {"connection": connection_name, "tables": results}
    finally:
        connection.close()

@mcp.tool()
def gather_saved_table_statistics(
    connection_name: str, tables: list[dict[str, str]], confirmed: bool = False
) -> dict[str, object]:
    """Gather Oracle optimizer and index statistics for explicit tables.

    This is a database maintenance operation.  It uses ``AUTO_SAMPLE_SIZE``
    and gathers dependent index statistics, one table at a time.  It requires
    explicit confirmation because it can consume database resources.
    """
    if confirmed is not True:
        raise ValueError("Set confirmed=true only after explicit approval to gather table statistics.")
    if not isinstance(tables, list) or not 1 <= len(tables) <= 25:
        raise ValueError("tables must contain between 1 and 25 owner/table entries.")
    identifier_pattern = r"[A-Z][A-Z0-9_$#]*"
    normalized: list[tuple[str, str]] = []
    for item in tables:
        if not isinstance(item, dict):
            raise ValueError("Each table entry must be an object with owner and table_name.")
        owner = str(item.get("owner", "")).strip().upper()
        table_name = str(item.get("table_name", "")).strip().upper()
        if not re.fullmatch(identifier_pattern, owner) or not re.fullmatch(identifier_pattern, table_name):
            raise ValueError("owner and table_name must be simple Oracle identifiers.")
        normalized.append((owner, table_name))

    connection = _connect_saved_oracle(connection_name)
    try:
        results: list[dict[str, object]] = []
        with connection.cursor() as cursor:
            for owner, table_name in normalized:
                try:
                    cursor.execute(
                        "begin dbms_stats.gather_table_stats("
                        "ownname => :owner, tabname => :table_name, "
                        "estimate_percent => dbms_stats.auto_sample_size, "
                        "method_opt => 'FOR ALL COLUMNS SIZE AUTO', cascade => true); end;",
                        {"owner": owner, "table_name": table_name},
                    )
                    cursor.execute(
                        "select num_rows, last_analyzed, stale_stats from dba_tab_statistics "
                        "where owner = :owner and table_name = :table_name and partition_name is null",
                        {"owner": owner, "table_name": table_name},
                    )
                    row = cursor.fetchone()
                    num_rows, last_analyzed, stale_stats = row if row else (None, None, None)
                    results.append({
                        "owner": owner,
                        "table_name": table_name,
                        "status": "gathered",
                        "estimated_row_count": int(num_rows) if num_rows is not None else None,
                        "last_analyzed": str(last_analyzed) if last_analyzed else None,
                        "stale_stats": str(stale_stats) if stale_stats else None,
                    })
                except oracledb.DatabaseError as exc:
                    results.append({"owner": owner, "table_name": table_name, "status": "failed", "error": str(exc)})
        return {"connection": connection_name, "tables": results}
    finally:
        connection.close()

@mcp.tool()
def gather_saved_exact_table_statistics(
    connection_names: list[str],
    degree: int = 10,
    timeout_seconds: int = 10800,
    confirmed: bool = False,
    resume: bool = False,
    estimate_percent: int = 100,
    unlock_statistics: bool = False,
    locked_only: bool = False,
) -> dict[str, Any]:
    """Gather table statistics on one or more saved Oracle databases.

    Each named connection runs at the same time, in the background, so this
    call returns as soon as the work has started. Tables owned by
    non-Oracle-maintained users are gathered one at a time with
    ``DBMS_STATS.GATHER_TABLE_STATS`` at ``estimate_percent`` (default 100)
    and the requested parallel ``degree``. ``unlock_statistics`` unlocks each
    table before gathering it. ``locked_only`` limits the run to tables whose
    statistics are already locked. Temporary, nested, external, secondary,
    recycle-bin, and ``$`` names are skipped. Work on a connection stops when
    ``timeout_seconds`` is reached (maximum 3 hours). ``resume=true`` skips
    tables already recorded under ``reports/exact_table_stats``. Requires
    ``confirmed=true``.
    """
    if confirmed is not True:
        raise ValueError(
            "Set confirmed=true only after explicit approval to gather exact table statistics."
        )
    names = exact_table_stats.validate_request(connection_names, degree, timeout_seconds)
    exact_table_stats.validate_estimate(estimate_percent)
    progress_dir = Path(__file__).resolve().parent.parent / "reports" / "exact_table_stats"

    def connect(name: str) -> tuple[Any, Any]:
        record = _read_connection(name)
        database = _connect(record)
        cursor = database.cursor()
        schema_movement.enter_open_pluggable_database(cursor)
        return database, cursor

    return exact_table_stats.start_background(
        names,
        connect,
        degree,
        timeout_seconds,
        progress_dir,
        resume,
        estimate_percent,
        unlock_statistics,
        locked_only,
    )

@mcp.tool()
def compare_saved_table_statistics_to_counts(
    connection_name: str, tables: list[dict[str, str]]
) -> dict[str, object]:
    """Compare optimizer row estimates with exact ``COUNT(*)`` results.

    This read-only operation counts each explicitly named table sequentially.
    Exact counts can be resource-intensive on large production tables.
    """
    if not isinstance(tables, list) or not 1 <= len(tables) <= 25:
        raise ValueError("tables must contain between 1 and 25 owner/table entries.")
    identifier_pattern = r"[A-Z][A-Z0-9_$#]*"
    normalized: list[tuple[str, str]] = []
    for item in tables:
        if not isinstance(item, dict):
            raise ValueError("Each table entry must be an object with owner and table_name.")
        owner = str(item.get("owner", "")).strip().upper()
        table_name = str(item.get("table_name", "")).strip().upper()
        if not re.fullmatch(identifier_pattern, owner) or not re.fullmatch(identifier_pattern, table_name):
            raise ValueError("owner and table_name must be simple Oracle identifiers.")
        normalized.append((owner, table_name))

    connection = _connect_saved_oracle(connection_name)
    try:
        results: list[dict[str, object]] = []
        with connection.cursor() as cursor:
            for owner, table_name in normalized:
                cursor.execute(
                    "select num_rows, last_analyzed, stale_stats from dba_tab_statistics "
                    "where owner = :owner and table_name = :table_name and partition_name is null",
                    {"owner": owner, "table_name": table_name},
                )
                stat_row = cursor.fetchone()
                estimated_rows, last_analyzed, stale_stats = stat_row if stat_row else (None, None, None)
                cursor.execute(f"select count(*) from {owner}.{table_name}")
                actual_rows = int(cursor.fetchone()[0])
                results.append({
                    "owner": owner,
                    "table_name": table_name,
                    "estimated_row_count": int(estimated_rows) if estimated_rows is not None else None,
                    "actual_row_count": actual_rows,
                    "difference": actual_rows - int(estimated_rows) if estimated_rows is not None else None,
                    "last_analyzed": str(last_analyzed) if last_analyzed else None,
                    "stale_stats": str(stale_stats) if stale_stats else None,
                })
        return {"connection": connection_name, "tables": results}
    finally:
        connection.close()

@mcp.tool()
def inspect_saved_open_sessions(connection_name: str) -> dict[str, object]:
    """List currently open user sessions on a saved Oracle connection.

    This read-only check uses only a matching Windows Credential Manager entry.
    It excludes Oracle background sessions and never returns credentials or SQL
    text.
    """
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select s.sid, s.serial#, s.username, s.status, s.osuser, s.machine, "
                "s.program, s.module, s.action, s.sql_id, "
                "to_char(s.logon_time, 'YYYY-MM-DD HH24:MI:SS'), s.event, s.wait_class "
                "from v$session s "
                "where s.type = 'USER' "
                "order by case s.status when 'ACTIVE' then 0 else 1 end, s.logon_time, s.sid"
            )
            sessions = [
                {
                    "sid": int(sid),
                    "serial": int(serial),
                    "username": str(username) if username else None,
                    "status": str(status),
                    "osuser": str(osuser) if osuser else None,
                    "machine": str(machine) if machine else None,
                    "program": str(program) if program else None,
                    "module": str(module) if module else None,
                    "action": str(action) if action else None,
                    "sql_id": str(sql_id) if sql_id else None,
                    "logon_time": str(logon_time),
                    "event": str(event) if event else None,
                    "wait_class": str(wait_class) if wait_class else None,
                }
                for sid, serial, username, status, osuser, machine, program, module,
                action, sql_id, logon_time, event, wait_class in cursor
            ]
        return {"connection": connection_name, "sessions": sessions}
    finally:
        connection.close()

@mcp.tool()
def inspect_saved_oracle_locks(connection_name: str) -> dict[str, object]:
    """Inspect current Oracle lock waiters, blockers, and locked objects.

    This read-only check uses ``GV$LOCK`` for waiter-to-holder pairs and
    ``GV$LOCKED_OBJECT`` for schema objects held by active or inactive user
    sessions. It never returns credentials or SQL text.
    """
    lock_modes = {
        0: "None",
        1: "Null",
        2: "Row-S (SS)",
        3: "Row-X (SX)",
        4: "Share",
        5: "S/Row-X (SSX)",
        6: "Exclusive",
    }
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select w.inst_id, w.sid, ws.serial#, ws.username, ws.status, "
                "ws.osuser, ws.machine, ws.program, ws.module, ws.sql_id, "
                "ws.event, ws.wait_class, ws.seconds_in_wait, "
                "h.inst_id, h.sid, bs.serial#, bs.username, bs.status, "
                "bs.osuser, bs.machine, bs.program, bs.module, bs.sql_id, "
                "w.type, h.lmode, w.request, w.id1, w.id2 "
                "from gv$lock w "
                "join gv$lock h on h.type = w.type and h.id1 = w.id1 and h.id2 = w.id2 "
                "and h.lmode > 0 and (h.inst_id <> w.inst_id or h.sid <> w.sid) "
                "left join gv$session ws on ws.inst_id = w.inst_id and ws.sid = w.sid "
                "left join gv$session bs on bs.inst_id = h.inst_id and bs.sid = h.sid "
                "where w.request > 0 "
                "order by ws.seconds_in_wait desc nulls last, w.inst_id, w.sid"
            )
            blocking_pairs = [
                {
                    "waiter_instance": int(waiter_instance),
                    "waiter_sid": int(waiter_sid),
                    "waiter_serial": int(waiter_serial) if waiter_serial is not None else None,
                    "waiter_username": str(waiter_username) if waiter_username else None,
                    "waiter_status": str(waiter_status) if waiter_status else None,
                    "waiter_osuser": str(waiter_osuser) if waiter_osuser else None,
                    "waiter_machine": str(waiter_machine) if waiter_machine else None,
                    "waiter_program": str(waiter_program) if waiter_program else None,
                    "waiter_module": str(waiter_module) if waiter_module else None,
                    "waiter_sql_id": str(waiter_sql_id) if waiter_sql_id else None,
                    "wait_event": str(wait_event) if wait_event else None,
                    "wait_class": str(wait_class) if wait_class else None,
                    "seconds_in_wait": int(seconds_in_wait) if seconds_in_wait is not None else None,
                    "blocker_instance": int(blocker_instance),
                    "blocker_sid": int(blocker_sid),
                    "blocker_serial": int(blocker_serial) if blocker_serial is not None else None,
                    "blocker_username": str(blocker_username) if blocker_username else None,
                    "blocker_status": str(blocker_status) if blocker_status else None,
                    "blocker_osuser": str(blocker_osuser) if blocker_osuser else None,
                    "blocker_machine": str(blocker_machine) if blocker_machine else None,
                    "blocker_program": str(blocker_program) if blocker_program else None,
                    "blocker_module": str(blocker_module) if blocker_module else None,
                    "blocker_sql_id": str(blocker_sql_id) if blocker_sql_id else None,
                    "lock_type": str(lock_type),
                    "held_mode": lock_modes.get(int(held_mode), str(held_mode)),
                    "requested_mode": lock_modes.get(int(requested_mode), str(requested_mode)),
                    "lock_id1": int(lock_id1),
                    "lock_id2": int(lock_id2),
                }
                for waiter_instance, waiter_sid, waiter_serial, waiter_username,
                waiter_status, waiter_osuser, waiter_machine, waiter_program,
                waiter_module, waiter_sql_id, wait_event, wait_class, seconds_in_wait,
                blocker_instance, blocker_sid, blocker_serial, blocker_username,
                blocker_status, blocker_osuser, blocker_machine, blocker_program,
                blocker_module, blocker_sql_id, lock_type, held_mode, requested_mode,
                lock_id1, lock_id2 in cursor
            ]
            cursor.execute(
                "select lo.inst_id, lo.session_id, s.serial#, s.username, s.status, "
                "s.osuser, s.machine, s.program, s.module, s.sql_id, s.event, "
                "s.wait_class, s.seconds_in_wait, lo.locked_mode, o.owner, "
                "o.object_name, o.object_type "
                "from gv$locked_object lo "
                "left join gv$session s on s.inst_id = lo.inst_id and s.sid = lo.session_id "
                "left join dba_objects o on o.object_id = lo.object_id "
                "order by o.owner, o.object_name, lo.inst_id, lo.session_id"
            )
            locked_objects = [
                {
                    "instance": int(instance),
                    "sid": int(sid),
                    "serial": int(serial) if serial is not None else None,
                    "username": str(username) if username else None,
                    "status": str(status) if status else None,
                    "osuser": str(osuser) if osuser else None,
                    "machine": str(machine) if machine else None,
                    "program": str(program) if program else None,
                    "module": str(module) if module else None,
                    "sql_id": str(sql_id) if sql_id else None,
                    "event": str(event) if event else None,
                    "wait_class": str(wait_class) if wait_class else None,
                    "seconds_in_wait": int(seconds_in_wait) if seconds_in_wait is not None else None,
                    "locked_mode": lock_modes.get(int(locked_mode), str(locked_mode)),
                    "object_owner": str(object_owner) if object_owner else None,
                    "object_name": str(object_name) if object_name else None,
                    "object_type": str(object_type) if object_type else None,
                }
                for instance, sid, serial, username, status, osuser, machine,
                program, module, sql_id, event, wait_class, seconds_in_wait,
                locked_mode, object_owner, object_name, object_type in cursor
            ]
        return {
            "connection": connection_name,
            "blocking_pair_count": len(blocking_pairs),
            "blocking_pairs": blocking_pairs,
            "locked_object_count": len(locked_objects),
            "locked_objects": locked_objects,
        }
    finally:
        connection.close()

@mcp.tool()
def inspect_saved_oracle_diagnostics(connection_name: str) -> dict[str, object]:
    """Return Oracle ADR and alert-log locations for a saved connection.

    This read-only check queries ``V$DIAG_INFO``, ``V$INSTANCE``, and the
    ``diagnostic_dest`` parameter. It also returns the database startup time
    and calculated uptime. It does not read diagnostic files and never returns
    credentials.
    """
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select instance_name, host_name, startup_time, "
                "trunc((sysdate - startup_time) * 86400) "
                "from v$instance"
            )
            instance_name, host_name, startup_time, uptime_seconds = cursor.fetchone()
            cursor.execute(
                "select name, value from v$diag_info "
                "where name in ('ADR Base', 'ADR Home', 'Diag Trace', "
                "'Diag Alert', 'Default Trace File') order by name"
            )
            diagnostic_info = {str(name): str(value) for name, value in cursor}
            cursor.execute("select value from v$parameter where name = 'diagnostic_dest'")
            diagnostic_dest_row = cursor.fetchone()
        trace_directory = diagnostic_info.get("Diag Trace")
        alert_log = None
        if trace_directory:
            separator = "\\" if "\\" in trace_directory else "/"
            alert_log = (
                trace_directory.rstrip("\\/")
                + separator
                + f"alert_{str(instance_name).lower()}.log"
            )
        uptime_seconds = int(uptime_seconds)
        uptime_days, remainder = divmod(uptime_seconds, 86400)
        uptime_hours, remainder = divmod(remainder, 3600)
        uptime_minutes, uptime_seconds_remainder = divmod(remainder, 60)
        return {
            "connection": connection_name,
            "instance_name": str(instance_name),
            "host_name": str(host_name),
            "startup_time": (
                startup_time.isoformat(sep=" ")
                if hasattr(startup_time, "isoformat")
                else str(startup_time)
            ),
            "uptime_seconds": int(
                (uptime_days * 86400)
                + (uptime_hours * 3600)
                + (uptime_minutes * 60)
                + uptime_seconds_remainder
            ),
            "uptime": (
                f"{uptime_days}d {uptime_hours:02d}h "
                f"{uptime_minutes:02d}m {uptime_seconds_remainder:02d}s"
            ),
            "diagnostic_dest": (
                str(diagnostic_dest_row[0]) if diagnostic_dest_row else None
            ),
            "adr_base": diagnostic_info.get("ADR Base"),
            "adr_home": diagnostic_info.get("ADR Home"),
            "diag_trace": trace_directory,
            "diag_alert": diagnostic_info.get("Diag Alert"),
            "default_trace_file": diagnostic_info.get("Default Trace File"),
            "text_alert_log": alert_log,
        }
    finally:
        connection.close()

@mcp.tool()
def inspect_saved_session_count(connection_name: str) -> dict[str, object]:
    """Return ``SELECT COUNT(*) FROM V$SESSION`` for a saved Oracle connection.

    This read-only check uses only a matching Windows Credential Manager entry.
    It counts every row in ``V$SESSION``, including Oracle background and the
    MCP query session, and never returns credentials.
    """
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute("select count(*) from v$session")
            (session_count,) = cursor.fetchone()
        return {"connection": connection_name, "session_count": int(session_count)}
    finally:
        connection.close()

@mcp.tool()
def inspect_saved_session_users(connection_name: str) -> dict[str, object]:
    """List distinct authenticated usernames from ``V$SESSION`` on a saved connection.

    This read-only check uses only a matching Windows Credential Manager entry.
    Oracle background processes without a username are excluded, and no
    credentials or SQL text are returned.
    """
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select distinct username from v$session "
                "where username is not null order by username"
            )
            usernames = [str(username) for (username,) in cursor]
        return {"connection": connection_name, "usernames": usernames}
    finally:
        connection.close()

@mcp.tool()
def inspect_saved_routine_callers(
    connection_name: str, owner: str, routine_name: str
) -> dict[str, object]:
    """Find stored-code and Scheduler callers of one saved Oracle routine.

    This read-only check searches ``DBA_SOURCE``, ``DBA_SCHEDULER_JOBS`` and
    their program actions, plus legacy ``DBA_JOBS``. It finds static textual
    calls to the supplied fully-qualified ``owner.routine_name``; dynamic SQL
    and external application calls cannot be proven absent.
    """
    safe_owner = str(owner).strip().upper()
    safe_routine = str(routine_name).strip().upper()
    identifier_pattern = r"[A-Z][A-Z0-9_$#]{0,29}"
    if not re.fullmatch(identifier_pattern, safe_owner):
        raise ValueError("owner must be a simple Oracle identifier.")
    if not re.fullmatch(identifier_pattern, safe_routine):
        raise ValueError("routine_name must be a simple Oracle identifier.")
    qualified_name = f"{safe_owner}.{safe_routine}"
    needle = f"%{qualified_name}%"

    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select owner, name, type, line, rtrim(text) from dba_source "
                "where upper(text) like :needle order by owner, name, type, line",
                {"needle": needle},
            )
            source_callers = [
                {
                    "owner": str(source_owner),
                    "name": str(name),
                    "type": str(object_type),
                    "line": int(line),
                    "text": str(text or ""),
                }
                for source_owner, name, object_type, line, text in cursor
            ]
            cursor.execute(
                "select j.owner, j.job_name, j.job_type, j.job_action, j.program_owner, j.program_name, "
                "j.enabled, j.state, p.program_action "
                "from dba_scheduler_jobs j left join dba_scheduler_programs p "
                "on p.owner = j.program_owner and p.program_name = j.program_name "
                "where upper(nvl(j.job_action, ' ')) like :needle "
                "or upper(nvl(p.program_action, ' ')) like :needle "
                "order by j.owner, j.job_name",
                {"needle": needle},
            )
            scheduler_callers = [
                {
                    "owner": str(job_owner),
                    "job_name": str(job_name),
                    "job_type": str(job_type),
                    "job_action": str(job_action) if job_action else None,
                    "program_owner": str(program_owner) if program_owner else None,
                    "program_name": str(program_name) if program_name else None,
                    "enabled": str(enabled),
                    "state": str(state),
                    "program_action": str(program_action) if program_action else None,
                }
                for job_owner, job_name, job_type, job_action, program_owner, program_name,
                enabled, state, program_action in cursor
            ]
            cursor.execute(
                "select job, schema_user, what, broken from dba_jobs "
                "where upper(nvl(what, ' ')) like :needle order by job",
                {"needle": needle},
            )
            legacy_job_callers = [
                {
                    "job": int(job),
                    "schema_user": str(schema_user),
                    "what": str(what or ""),
                    "broken": str(broken),
                }
                for job, schema_user, what, broken in cursor
            ]
        return {
            "connection": connection_name,
            "owner": safe_owner,
            "routine_name": safe_routine,
            "source_callers": source_callers,
            "scheduler_callers": scheduler_callers,
            "legacy_job_callers": legacy_job_callers,
        }
    finally:
        connection.close()

@mcp.tool()
def export_saved_oracle_object(
    connection_name: str, owner: str, object_name: str, object_type: str
) -> dict[str, object]:
    """Export one saved Oracle object DDL and its direct dependency metadata.

    This read-only check obtains the current DDL with ``DBMS_METADATA`` and
    lists direct referenced objects and direct dependents from
    ``DBA_DEPENDENCIES``. It does not export data or credentials.
    """
    safe_owner = str(owner).strip().upper()
    safe_name = str(object_name).strip().upper()
    safe_type = str(object_type).strip().upper().replace("_", " ")
    identifier_pattern = r"[A-Z][A-Z0-9_$#]{0,29}"
    allowed_types = {"PROCEDURE", "FUNCTION", "PACKAGE", "PACKAGE BODY", "TRIGGER", "TYPE", "TYPE BODY", "VIEW", "MATERIALIZED VIEW", "TABLE", "SEQUENCE"}
    if not re.fullmatch(identifier_pattern, safe_owner) or not re.fullmatch(identifier_pattern, safe_name):
        raise ValueError("owner and object_name must be simple Oracle identifiers.")
    if safe_type not in allowed_types:
        raise ValueError(f"object_type must be one of: {', '.join(sorted(allowed_types))}.")

    metadata_type = safe_type.replace(" ", "_")
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select status from dba_objects where owner = :owner and object_name = :name and object_type = :type",
                {"owner": safe_owner, "name": safe_name, "type": safe_type},
            )
            row = cursor.fetchone()
            if row is None:
                raise ValueError(f"Object {safe_owner}.{safe_name} ({safe_type}) was not found.")
            cursor.execute(
                "select dbms_metadata.get_ddl(:metadata_type, :name, :owner) from dual",
                {"metadata_type": metadata_type, "name": safe_name, "owner": safe_owner},
            )
            ddl_row = cursor.fetchone()
            ddl = str(ddl_row[0]) if ddl_row and ddl_row[0] is not None else ""
            if not ddl:
                raise ValueError(f"Could not retrieve DDL for {safe_owner}.{safe_name} ({safe_type}).")
            cursor.execute(
                "select referenced_owner, referenced_name, referenced_type, dependency_type "
                "from dba_dependencies where owner = :owner and name = :name and type = :type "
                "order by referenced_owner, referenced_type, referenced_name",
                {"owner": safe_owner, "name": safe_name, "type": safe_type},
            )
            dependencies = [
                {"owner": str(dep_owner), "name": str(dep_name), "type": str(dep_type), "dependency_type": str(dep_kind)}
                for dep_owner, dep_name, dep_type, dep_kind in cursor
            ]
            cursor.execute(
                "select owner, name, type, dependency_type from dba_dependencies "
                "where referenced_owner = :owner and referenced_name = :name and referenced_type = :type "
                "order by owner, type, name",
                {"owner": safe_owner, "name": safe_name, "type": safe_type},
            )
            dependents = [
                {"owner": str(dep_owner), "name": str(dep_name), "type": str(dep_type), "dependency_type": str(dep_kind)}
                for dep_owner, dep_name, dep_type, dep_kind in cursor
            ]
        return {
            "connection": connection_name,
            "owner": safe_owner,
            "object_name": safe_name,
            "object_type": safe_type,
            "status": str(row[0]),
            "ddl": ddl,
            "dependencies": dependencies,
            "dependents": dependents,
        }
    finally:
        connection.close()

@mcp.tool()
def drop_saved_materialized_view(connection_name: str, owner: str, name: str, confirmed: bool) -> dict[str, object]:
    """Drop one unused materialized view from a saved Oracle target.

    This is a persistent DDL operation. The caller must obtain explicit
    approval and pass ``confirmed=true``. The view must exist in
    ``DBA_MVIEWS`` and have no dependents in ``DBA_DEPENDENCIES``. Archive
    the ``DBMS_METADATA`` DDL in git before invoking it. The container table
    is dropped with the view. It never returns credentials.
    """
    return object_retire.drop_saved_materialized_view(
        connection_name, owner, name, confirmed, _connect_saved_oracle
    )


@mcp.tool()
def inspect_saved_sys_session_sql(connection_name: str) -> dict[str, object]:
    """List ``SYS`` user sessions and their current SQL text.

    This read-only check uses only a matching Windows Credential Manager entry.
    Oracle background processes are excluded.
    """
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select s.sid, s.serial#, s.status, s.osuser, s.machine, s.program, "
                "s.module, s.sql_id, q.sql_fulltext "
                "from v$session s "
                "left join v$sql q on q.sql_id = s.sql_id and q.child_number = s.sql_child_number "
                "where s.type = 'USER' and s.username = 'SYS' "
                "order by case s.status when 'ACTIVE' then 0 else 1 end, s.sid"
            )
            sessions = [
                {
                    "sid": int(sid),
                    "serial": int(serial),
                    "status": str(status),
                    "osuser": str(osuser) if osuser else None,
                    "machine": str(machine) if machine else None,
                    "program": str(program) if program else None,
                    "module": str(module) if module else None,
                    "sql_id": str(sql_id) if sql_id else None,
                    "sql_text": str(sql_text) if sql_text else None,
                }
                for sid, serial, status, osuser, machine, program, module, sql_id, sql_text in cursor
            ]
        return {"connection": connection_name, "sessions": sessions}
    finally:
        connection.close()

@mcp.tool()
def generate_saved_awr_report(
    connection_name: str,
    begin_snap_id: int,
    end_snap_id: int,
    instance_number: int | None = None,
    output_format: str = "text",
) -> dict[str, object]:
    """Generate a read-only AWR report for an explicit snapshot interval."""
    if begin_snap_id < 1 or end_snap_id <= begin_snap_id:
        raise ValueError("end_snap_id must be greater than begin_snap_id, and both must be positive.")
    if instance_number is not None and instance_number < 1:
        raise ValueError("instance_number must be positive when supplied.")
    report_format = output_format.strip().lower()
    if report_format not in {"text", "html"}:
        raise ValueError("output_format must be 'text' or 'html'.")
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute("select dbid, instance_number from v$database cross join v$instance")
            dbid, detected_instance = cursor.fetchone()
            inst = instance_number or int(detected_instance)
            cursor.execute(
                "select count(*) from dba_hist_snapshot where dbid = :dbid and instance_number = :inst "
                "and snap_id in (:begin_snap, :end_snap)",
                {"dbid": int(dbid), "inst": inst, "begin_snap": begin_snap_id, "end_snap": end_snap_id},
            )
            if int(cursor.fetchone()[0]) != 2:
                raise ValueError("Both snapshot IDs must exist for the selected database and instance.")
            function_name = "awr_report_html" if report_format == "html" else "awr_report_text"
            cursor.execute(
                f"select output from table(dbms_workload_repository.{function_name}(:dbid, :inst, :begin_snap, :end_snap))",
                {"dbid": int(dbid), "inst": inst, "begin_snap": begin_snap_id, "end_snap": end_snap_id},
            )
            report = "".join(str(row[0]) for row in cursor)
        report_dir = Path(__file__).resolve().parent.parent / "awr_reports"
        report_dir.mkdir(parents=True, exist_ok=True)
        safe_name = re.sub(r"[^A-Za-z0-9_.-]+", "_", connection_name).strip("._") or "oracle"
        report_path = report_dir / f"awr_{safe_name}_{begin_snap_id}_{end_snap_id}.{report_format}"
        report_path.write_text(report, encoding="utf-8")
        return {"connection": connection_name, "dbid": int(dbid), "instance_number": inst,
                "begin_snap_id": begin_snap_id, "end_snap_id": end_snap_id,
                "output_format": report_format, "report_path": str(report_path),
                "report_bytes": len(report.encode("utf-8"))}
    finally:
        connection.close()


@mcp.tool()
def generate_saved_awr_report_for_times(
    connection_name: str,
    start_time: str,
    end_time: str,
    output_format: str = "text",
) -> dict[str, object]:
    """Generate an AWR report by selecting snapshots around an ISO time range."""
    try:
        start = datetime.fromisoformat(start_time.strip().replace("Z", "+00:00"))
        end = datetime.fromisoformat(end_time.strip().replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("start_time and end_time must be ISO timestamps.") from exc
    if start.tzinfo is not None:
        start = start.astimezone(timezone.utc).replace(tzinfo=None)
    if end.tzinfo is not None:
        end = end.astimezone(timezone.utc).replace(tzinfo=None)
    if end <= start:
        raise ValueError("end_time must be later than start_time.")
    if end - start > timedelta(days=7):
        raise ValueError("The AWR interval cannot exceed seven days.")

    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select snap_id, instance_number, begin_interval_time "
                "from dba_hist_snapshot where begin_interval_time <= :start_time "
                "order by begin_interval_time desc fetch first 1 rows only",
                {"start_time": start},
            )
            begin_row = cursor.fetchone()
            cursor.execute(
                "select snap_id, instance_number, end_interval_time "
                "from dba_hist_snapshot where end_interval_time >= :end_time "
                "order by end_interval_time fetch first 1 rows only",
                {"end_time": end},
            )
            end_row = cursor.fetchone()
        if begin_row is None or end_row is None:
            raise ValueError("No AWR snapshots bracket the requested time range.")
        begin_snap, begin_instance, begin_boundary = begin_row
        end_snap, end_instance, end_boundary = end_row
        if int(begin_instance) != int(end_instance):
            raise ValueError("The requested time range spans different Oracle instances.")
        if int(end_snap) <= int(begin_snap):
            raise ValueError("The requested time range does not contain two ordered AWR snapshots.")
    finally:
        connection.close()

    report = generate_saved_awr_report(
        connection_name=connection_name,
        begin_snap_id=int(begin_snap),
        end_snap_id=int(end_snap),
        instance_number=int(begin_instance),
        output_format=output_format,
    )
    report.update({
        "requested_start_time": start.isoformat(),
        "requested_end_time": end.isoformat(),
        "begin_snapshot_time": _json_value(begin_boundary),
        "end_snapshot_time": _json_value(end_boundary),
    })
    return report


@mcp.tool()
def inspect_saved_awr_snapshots(
    connection_name: str,
    start_time: str,
    end_time: str,
    limit: int = 20,
) -> dict[str, object]:
    """List AWR snapshots and startup boundaries around an ISO time range."""
    try:
        start = datetime.fromisoformat(start_time.strip().replace("Z", "+00:00"))
        end = datetime.fromisoformat(end_time.strip().replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("start_time and end_time must be ISO timestamps.") from exc
    if start.tzinfo is not None:
        start = start.astimezone(timezone.utc).replace(tzinfo=None)
    if end.tzinfo is not None:
        end = end.astimezone(timezone.utc).replace(tzinfo=None)
    if end <= start:
        raise ValueError("end_time must be later than start_time.")
    if end - start > timedelta(days=7):
        raise ValueError("The snapshot inspection interval cannot exceed seven days.")
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100.")

    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select * from ("
                "select snap_id, instance_number, begin_interval_time, "
                "end_interval_time, startup_time "
                "from dba_hist_snapshot "
                "where end_interval_time >= :start_time "
                "and begin_interval_time <= :end_time "
                "order by begin_interval_time"
                ") where rownum <= :limit",
                {"start_time": start, "end_time": end, "limit": limit},
            )
            snapshots = _fetch_dicts(cursor)
        return {"connection": connection_name, "start_time": start.isoformat(),
                "end_time": end.isoformat(), "snapshots": snapshots}
    finally:
        connection.close()


@mcp.tool()
def inspect_saved_top_pga_consumers(connection_name: str, limit: int = 20) -> dict[str, object]:
    """List current Oracle user sessions with the largest allocated PGA memory.

    This read-only operation joins ``V$SESSION`` and ``V$PROCESS`` and returns
    current allocation, use, peak PGA, SQL identity, and module context.
    """
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100.")
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select * from ("
                "select s.sid, s.serial#, s.username, s.status, s.module, s.action, s.sql_id, "
                "s.event, p.spid, p.pga_used_mem, p.pga_alloc_mem, p.pga_max_mem "
                "from v$session s join v$process p on p.addr = s.paddr "
                "where s.type = 'USER' order by p.pga_alloc_mem desc nulls last"
                ") where rownum <= :limit",
                {"limit": limit},
            )
            sessions = [
                {
                    "sid": int(sid), "serial": int(serial), "username": str(username) if username else None,
                    "status": str(status), "module": str(module) if module else None,
                    "action": str(action) if action else None, "sql_id": str(sql_id) if sql_id else None,
                    "event": str(event) if event else None, "server_process_id": str(spid) if spid else None,
                    "pga_used_bytes": int(used or 0), "pga_allocated_bytes": int(allocated or 0),
                    "pga_max_bytes": int(maximum or 0),
                }
                for sid, serial, username, status, module, action, sql_id, event, spid, used, allocated, maximum in cursor
            ]
        return {"connection": connection_name, "sessions": sessions}
    finally:
        connection.close()


@mcp.tool()
def inspect_saved_ash_client_attribution(
    connection_name: str,
    start_time: str,
    end_time: str,
    limit: int = 20,
) -> dict[str, object]:
    """Attribute historical foreground activity to users and client machines.

    The read-only report groups ASH samples by Oracle user, machine, program,
    module, action, and SQL ID. ``start_time`` and ``end_time`` must be ISO
    timestamps; the interval is limited to seven days and ``limit`` is capped
    at 100 rows. ASH is sampled activity, so counts indicate observed activity
    rather than an exact session-creation count.
    """
    try:
        start = datetime.fromisoformat(start_time.strip().replace("Z", "+00:00"))
        end = datetime.fromisoformat(end_time.strip().replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("start_time and end_time must be ISO timestamps.") from exc
    if start.tzinfo is not None:
        start = start.astimezone(timezone.utc).replace(tzinfo=None)
    if end.tzinfo is not None:
        end = end.astimezone(timezone.utc).replace(tzinfo=None)
    if end <= start:
        raise ValueError("end_time must be later than start_time.")
    if end - start > timedelta(days=7):
        raise ValueError("The ASH interval cannot exceed seven days.")
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100.")

    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select count(*), min(sample_time), max(sample_time) "
                "from dba_hist_active_sess_history"
            )
            total_samples, earliest_sample, latest_sample = cursor.fetchone()
            cursor.execute(
                "select session_type, count(*) from dba_hist_active_sess_history "
                "group by session_type order by session_type"
            )
            session_type_counts = {
                str(session_type) if session_type else "(null)": int(count)
                for session_type, count in cursor
            }
            cursor.execute(
                "select count(*), min(begin_interval_time), max(end_interval_time) "
                "from dba_hist_snapshot"
            )
            snapshot_count, earliest_snapshot, latest_snapshot = cursor.fetchone()
            cursor.execute(
                "select snap_interval, retention from dba_hist_wr_control"
            )
            wr_control = _fetch_dicts(cursor)[0]
            cursor.execute(
                "select name, value from v$parameter where name in "
                "('statistics_level', 'control_management_pack_access') "
                "order by name"
            )
            parameters = {
                str(name): str(value) if value is not None else None
                for name, value in cursor
            }
            cursor.execute(
                "select * from ("
                "select u.username, h.machine, h.program, h.module, h.action, h.sql_id, "
                "count(*) sample_count, count(distinct h.session_id) session_count, "
                "min(h.sample_time) first_sample_time, max(h.sample_time) last_sample_time "
                "from dba_hist_active_sess_history h "
                "left join dba_users u on u.user_id = h.user_id "
                "where h.sample_time >= :start_time and h.sample_time < :end_time "
                "and h.session_type = 'FOREGROUND' "
                "group by u.username, h.machine, h.program, h.module, h.action, h.sql_id "
                "order by count(*) desc, count(distinct h.session_id) desc"
                ") where rownum <= :limit",
                {"start_time": start, "end_time": end, "limit": limit},
            )
            rows = _fetch_dicts(cursor)
        return {
            "connection": connection_name,
            "start_time": start.isoformat(),
            "end_time": end.isoformat(),
            "ash_total_samples": int(total_samples or 0),
            "ash_earliest_sample_time": _json_value(earliest_sample),
            "ash_latest_sample_time": _json_value(latest_sample),
            "ash_session_type_counts": session_type_counts,
            "awr_snapshot_count": int(snapshot_count or 0),
            "awr_earliest_snapshot_time": _json_value(earliest_snapshot),
            "awr_latest_snapshot_time": _json_value(latest_snapshot),
            "awr_workload_repository_control": wr_control,
            "collection_parameters": parameters,
            "rows": rows,
            "note": "ASH sample counts represent observed active-session activity, not exact session creation counts.",
        }
    finally:
        connection.close()


@mcp.tool()
def enable_saved_ash(connection_name: str) -> dict[str, object]:
    """Enable Oracle Diagnostics Pack access for ASH without restarting Oracle.

    This changes only CONTROL_MANAGEMENT_PACK_ACCESS to DIAGNOSTIC with
    SCOPE=BOTH. The caller is responsible for confirming the required Oracle
    Diagnostics Pack licensing before invoking this operation.
    """
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select value from v$parameter "
                "where name = 'control_management_pack_access'"
            )
            before = cursor.fetchone()[0]
            cursor.execute(
                "alter system set control_management_pack_access = 'DIAGNOSTIC' "
                "scope = both"
            )
            cursor.execute(
                "select value from v$parameter "
                "where name = 'control_management_pack_access'"
            )
            after = cursor.fetchone()[0]
        return {
            "connection": connection_name,
            "parameter": "control_management_pack_access",
            "before": str(before) if before is not None else None,
            "after": str(after) if after is not None else None,
            "scope": "BOTH",
            "database_restart": False,
        }
    finally:
        connection.close()


@mcp.tool()
def set_saved_statistics_level(connection_name: str, level: str = "ALL") -> dict[str, object]:
    """Set Oracle STATISTICS_LEVEL dynamically and persistently."""
    normalized = level.strip().upper()
    if normalized not in {"TYPICAL", "ALL", "BASIC"}:
        raise ValueError("level must be one of TYPICAL, ALL, or BASIC.")
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select value from v$parameter where name = 'statistics_level'"
            )
            before = cursor.fetchone()[0]
            cursor.execute(
                f"alter system set statistics_level = '{normalized}' scope = both"
            )
            cursor.execute(
                "select value from v$parameter where name = 'statistics_level'"
            )
            after = cursor.fetchone()[0]
        return {
            "connection": connection_name,
            "parameter": "statistics_level",
            "before": str(before) if before is not None else None,
            "after": str(after) if after is not None else None,
            "requested_level": normalized,
            "scope": "BOTH",
            "database_restart": False,
        }
    finally:
        connection.close()


@mcp.tool()
def inspect_saved_pga_configuration(connection_name: str) -> dict[str, object]:
    """Read current PGA parameters, runtime PGA statistics, and process limits."""
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select name, value from v$parameter where name in "
                "('pga_aggregate_target', 'pga_aggregate_limit', "
                "'memory_target', 'memory_max_target') order by name"
            )
            parameters = {str(name): str(value) if value is not None else None
                          for name, value in cursor}
            cursor.execute("select name, value from v$sga order by name")
            sga = _fetch_dicts(cursor)
            cursor.execute(
                "select name, value, unit from v$pgastat where name in "
                "('aggregate PGA target parameter', 'aggregate PGA auto target', "
                "'total PGA allocated', 'total PGA inuse', 'maximum PGA allocated', "
                "'over allocation count') order by name"
            )
            pga_statistics = _fetch_dicts(cursor)
            cursor.execute(
                "select resource_name, current_utilization, max_utilization, limit_value "
                "from v$resource_limit where resource_name in ('processes', 'sessions') "
                "order by resource_name"
            )
            resource_limits = _fetch_dicts(cursor)
        return {"connection": connection_name, "parameters": parameters,
                "sga": sga, "pga_statistics": pga_statistics,
                "resource_limits": resource_limits}
    finally:
        connection.close()


@mcp.tool()
def inspect_saved_session_pga(connection_name: str, limit: int = 20) -> dict[str, object]:
    """List current Oracle sessions using the most PGA memory.

    This is a read-only diagnostic based on V$SESSION and V$PROCESS.  It
    returns current PGA usage by session, user, client, and SQL ID; it does
    not expose SQL text or credentials.
    """
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100.")
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select * from ("
                "select s.sid, s.serial#, s.username, s.status, s.sql_id, "
                "s.machine, s.program, s.module, s.event, "
                "p.spid, p.pga_used_mem, p.pga_alloc_mem, p.pga_max_mem "
                "from v$session s join v$process p on p.addr = s.paddr "
                "where s.type = 'USER' "
                "order by p.pga_used_mem desc nulls last"
                ") where rownum <= :limit",
                {"limit": limit},
            )
            rows = []
            for row in cursor:
                rows.append({
                    "sid": int(row[0]),
                    "serial": int(row[1]),
                    "username": str(row[2]) if row[2] is not None else None,
                    "status": str(row[3]) if row[3] is not None else None,
                    "sql_id": str(row[4]) if row[4] is not None else None,
                    "machine": str(row[5]) if row[5] is not None else None,
                    "program": str(row[6]) if row[6] is not None else None,
                    "module": str(row[7]) if row[7] is not None else None,
                    "event": str(row[8]) if row[8] is not None else None,
                    "spid": str(row[9]) if row[9] is not None else None,
                    "pga_used_mem": int(row[10]) if row[10] is not None else None,
                    "pga_alloc_mem": int(row[11]) if row[11] is not None else None,
                    "pga_max_mem": int(row[12]) if row[12] is not None else None,
                })
        return {"connection": connection_name, "limit": limit, "rows": rows}
    finally:
        connection.close()


@mcp.tool()
def set_saved_database_connection_limits(
    connection_name: str,
    sessions_limit: int,
    processes_limit: int,
    confirmed: bool = False,
) -> dict[str, object]:
    """Set database-wide SESSIONS and PROCESSES limits dynamically."""
    if not confirmed:
        raise ValueError("confirmed must be true for this persistent database change.")
    if not 100 <= sessions_limit <= 1000000 or not 100 <= processes_limit <= 1000000:
        raise ValueError("limits must be between 100 and 1000000.")
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select name, value from v$parameter "
                "where name in ('sessions', 'processes') order by name"
            )
            before = {str(name): str(value) for name, value in cursor}
            cursor.execute(
                "alter system set processes = :value scope = spfile",
                {"value": processes_limit},
            )
            cursor.execute(
                "alter system set sessions = :value scope = spfile",
                {"value": sessions_limit},
            )
            cursor.execute(
                "select name, value from v$parameter "
                "where name in ('sessions', 'processes') order by name"
            )
            after = {str(name): str(value) for name, value in cursor}
        return {
            "connection": connection_name,
            "before": before,
            "after": after,
            "requested": {"sessions": sessions_limit, "processes": processes_limit},
            "scope": "SPFILE",
            "database_restart_required": True,
        }
    finally:
        connection.close()


@mcp.tool()
def set_saved_pga_parameters(
    connection_name: str,
    target_gib: int,
    limit_gib: int,
) -> dict[str, object]:
    """Set PGA target and limit in GiB without restarting the database."""
    if not 1 <= target_gib <= 128 or not 1 <= limit_gib <= 128:
        raise ValueError("target_gib and limit_gib must be between 1 and 128.")
    if limit_gib < target_gib * 2:
        raise ValueError("limit_gib must be at least twice target_gib.")

    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select name, value from v$parameter where name in "
                "('pga_aggregate_target', 'pga_aggregate_limit') order by name"
            )
            before = {str(name): str(value) if value is not None else None
                      for name, value in cursor}
            cursor.execute(
                f"alter system set pga_aggregate_limit = '{limit_gib}G' scope = both"
            )
            cursor.execute(
                f"alter system set pga_aggregate_target = '{target_gib}G' scope = both"
            )
            cursor.execute(
                "select name, value from v$parameter where name in "
                "('pga_aggregate_target', 'pga_aggregate_limit') order by name"
            )
            after = {str(name): str(value) if value is not None else None
                     for name, value in cursor}
        return {"connection": connection_name, "before": before, "after": after,
                "scope": "BOTH", "database_restart": False}
    finally:
        connection.close()

@mcp.tool()
def inspect_saved_user_connection_limit(
    connection_name: str,
    username: str,
) -> dict[str, object]:
    """Read one Oracle user's profile, connection limit, and active sessions."""
    safe_username = str(username).strip().upper()
    if not re.fullmatch(r"[A-Z][A-Z0-9_$#]{0,127}", safe_username):
        raise ValueError("username must be a simple Oracle identifier.")
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select username, profile, account_status from dba_users "
                "where username = :username", {"username": safe_username}
            )
            user_row = cursor.fetchone()
            if user_row is None:
                raise ValueError(f"Oracle user '{safe_username}' was not found.")
            user = {"username": user_row[0], "profile": user_row[1],
                    "account_status": user_row[2]}
            cursor.execute(
                "select profile, limit from dba_profiles "
                "where profile = :profile and resource_name = 'SESSIONS_PER_USER'",
                {"profile": user_row[1]}
            )
            profile_row = cursor.fetchone()
            cursor.execute(
                "select count(*) from v$session where username = :username",
                {"username": safe_username}
            )
            active_sessions = int(cursor.fetchone()[0])
        return {"connection": connection_name, "user": user,
                "sessions_per_user": profile_row[1] if profile_row else None,
                "active_sessions": active_sessions}
    finally:
        connection.close()


@mcp.tool()
def set_saved_user_connection_limit(
    connection_name: str,
    username: str,
    sessions_per_user: int,
) -> dict[str, object]:
    """Limit one Oracle user through a dedicated profile without disconnecting sessions."""
    safe_username = str(username).strip().upper()
    if not re.fullmatch(r"[A-Z][A-Z0-9_$#]{0,127}", safe_username):
        raise ValueError("username must be a simple Oracle identifier.")
    if not 1 <= sessions_per_user <= 1000000:
        raise ValueError("sessions_per_user must be between 1 and 1000000.")
    profile_name = f"MCP_{safe_username}_SESSIONS"
    if len(profile_name) > 30:
        raise ValueError("username is too long for the generated profile name.")

    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select profile from dba_users where username = :username",
                {"username": safe_username}
            )
            user_row = cursor.fetchone()
            if user_row is None:
                raise ValueError(f"Oracle user '{safe_username}' was not found.")
            before_profile = str(user_row[0])
            cursor.execute(
                "select limit from dba_profiles where profile = :profile "
                "and resource_name = 'SESSIONS_PER_USER'",
                {"profile": profile_name}
            )
            existing = cursor.fetchone()
            if existing is None:
                cursor.execute(
                    f"create profile {profile_name} limit sessions_per_user {sessions_per_user}"
                )
            else:
                cursor.execute(
                    f"alter profile {profile_name} limit sessions_per_user {sessions_per_user}"
                )
            cursor.execute(f"alter user {safe_username} profile {profile_name}")
            cursor.execute(
                "select profile from dba_users where username = :username",
                {"username": safe_username}
            )
            after_profile = str(cursor.fetchone()[0])
            cursor.execute(
                "select limit from dba_profiles where profile = :profile "
                "and resource_name = 'SESSIONS_PER_USER'",
                {"profile": profile_name}
            )
            after_limit = str(cursor.fetchone()[0])
            cursor.execute(
                "select count(*) from v$session where username = :username",
                {"username": safe_username}
            )
            active_sessions = int(cursor.fetchone()[0])
        return {"connection": connection_name, "username": safe_username,
                "before_profile": before_profile, "after_profile": after_profile,
                "profile": profile_name, "sessions_per_user": after_limit,
                "active_sessions": active_sessions, "existing_sessions_disconnected": False}
    finally:
        connection.close()


@mcp.tool()
def inspect_saved_user_session_waits(
    connection_name: str,
    username: str,
    limit: int = 20,
) -> dict[str, object]:
    """Read wait-state and blocking details for one Oracle user's sessions."""
    safe_username = str(username).strip().upper()
    if not re.fullmatch(r"[A-Z][A-Z0-9_$#]{0,127}", safe_username):
        raise ValueError("username must be a simple Oracle identifier.")
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100.")
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select status, state, wait_class, count(*) session_count "
                "from v$session where username = :username "
                "group by status, state, wait_class order by session_count desc",
                {"username": safe_username},
            )
            wait_summary = _fetch_dicts(cursor)
            cursor.execute(
                "select * from (select s.sid, s.serial#, s.status, s.state, s.wait_class, s.event, "
                "s.seconds_in_wait, s.blocking_instance, s.blocking_session, s.sql_id, "
                "s.module, s.machine, q.sql_text "
                "from v$session s left join v$sql q on q.sql_id = s.sql_id "
                "and q.child_number = s.sql_child_number "
                "where s.username = :username and s.state = 'WAITING' "
                "and s.wait_class <> 'Idle' "
                "order by seconds_in_wait desc nulls last) where rownum <= :limit",
                {"username": safe_username, "limit": limit},
            )
            non_idle_waits = _fetch_dicts(cursor)
            cursor.execute(
                "select * from (select s.sid, s.serial#, s.status, s.state, s.wait_class, "
                "s.event, s.seconds_in_wait, s.last_call_et, s.sql_id, s.module, s.machine, "
                "q.sql_text from v$session s left join v$sql q on q.sql_id = s.sql_id "
                "and q.child_number = s.sql_child_number where s.username = :username "
                "and s.status = 'ACTIVE' order by s.last_call_et desc nulls last) "
                "where rownum <= :limit",
                {"username": safe_username, "limit": limit},
            )
            active_queries = _fetch_dicts(cursor)
        return {"connection": connection_name, "username": safe_username,
                "wait_summary": wait_summary, "non_idle_waits": non_idle_waits,
                "active_queries": active_queries}
    finally:
        connection.close()

@mcp.tool()
def inspect_saved_table_indexes(
    connection_name: str, tables: list[dict[str, object]]
) -> dict[str, object]:
    """List index definitions for explicit saved Oracle tables.

    This read-only operation returns normal index metadata and ordered columns
    for one to 25 owner/table pairs. It does not gather statistics or alter DDL.
    """
    identifier = re.compile(r"[A-Za-z][A-Za-z0-9_$#]{0,127}")
    if not 1 <= len(tables) <= 25:
        raise ValueError("tables must contain between one and 25 owner/table entries.")
    normalized = []
    for table in tables:
        if not isinstance(table, dict):
            raise ValueError("Each tables entry must be an object.")
        owner = str(table.get("owner", "")).upper()
        name = str(table.get("table_name", "")).upper()
        if not identifier.fullmatch(owner) or not identifier.fullmatch(name):
            raise ValueError("Each owner and table_name must be simple Oracle identifiers.")
        normalized.append((owner, name))
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            result_tables = []
            for owner, name in normalized:
                cursor.execute(
                    "select i.index_name, i.index_type, i.uniqueness, i.status, i.visibility, "
                    "listagg(c.column_name || case when c.descend = 'DESC' then ' DESC' else '' end, ', ') "
                    "within group (order by c.column_position) "
                    "from dba_indexes i join dba_ind_columns c "
                    "on c.index_owner = i.owner and c.index_name = i.index_name "
                    "where i.table_owner = :owner and i.table_name = :table_name "
                    "group by i.index_name, i.index_type, i.uniqueness, i.status, i.visibility "
                    "order by i.index_name",
                    {"owner": owner, "table_name": name},
                )
                indexes = [
                    {"index_name": str(index_name), "index_type": str(index_type),
                     "uniqueness": str(uniqueness), "status": str(status),
                     "visibility": str(visibility), "columns": str(columns)}
                    for index_name, index_type, uniqueness, status, visibility, columns in cursor
                ]
                result_tables.append({"owner": owner, "table_name": name, "indexes": indexes})
        return {"connection": connection_name, "tables": result_tables}
    finally:
        connection.close()

@mcp.tool()
def set_saved_pga_aggregate_limit(
    connection_name: str, limit_gib: int, confirmed: bool
) -> dict[str, object]:
    """Set PGA_AGGREGATE_LIMIT immediately and persistently on a saved target.

    This is a persistent instance-memory change. It requires explicit
    confirmation and refuses a limit below twice the current PGA target.
    """
    if not confirmed:
        raise ValueError("confirmed must be true after explicit approval for this write operation.")
    if not 2 <= limit_gib <= 4096:
        raise ValueError("limit_gib must be between 2 and 4096.")
    requested_bytes = limit_gib * 1024 ** 3
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute("select value from v$parameter where name = 'pga_aggregate_target'")
            target = int(cursor.fetchone()[0])
            if requested_bytes < target * 2:
                raise ValueError("PGA_AGGREGATE_LIMIT must be at least twice PGA_AGGREGATE_TARGET.")
            cursor.execute("select value from v$parameter where name = 'pga_aggregate_limit'")
            before = int(cursor.fetchone()[0])
            cursor.execute(f"alter system set pga_aggregate_limit = {limit_gib}G scope=both")
            cursor.execute("select value from v$parameter where name = 'pga_aggregate_limit'")
            after = int(cursor.fetchone()[0])
        return {
            "connection": connection_name,
            "before_bytes": before,
            "after_bytes": after,
            "limit_gib": limit_gib,
            "scope": "BOTH",
            "restart_required": False,
        }
    finally:
        connection.close()

@mcp.tool()
def set_saved_pga_aggregate_target(
    connection_name: str, target_gib: int, confirmed: bool
) -> dict[str, object]:
    """Set PGA_AGGREGATE_TARGET immediately and persistently on a saved target.

    This is a persistent instance-memory change. It requires explicit
    confirmation, validates the requested target against the existing PGA hard
    limit, and uses ``SCOPE=BOTH`` without an instance restart.
    """
    if not confirmed:
        raise ValueError("confirmed must be true after explicit approval for this write operation.")
    if not 1 <= target_gib <= 4096:
        raise ValueError("target_gib must be between 1 and 4096.")
    requested_bytes = target_gib * 1024 ** 3
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select value from v$parameter where name = 'pga_aggregate_target'"
            )
            before = int(cursor.fetchone()[0])
            cursor.execute(
                "select value from v$parameter where name = 'pga_aggregate_limit'"
            )
            limit = int(cursor.fetchone()[0])
            if limit > 0 and requested_bytes * 2 > limit:
                raise ValueError("PGA_AGGREGATE_TARGET cannot exceed 50 percent of PGA_AGGREGATE_LIMIT.")
            cursor.execute(
                f"alter system set pga_aggregate_target = {target_gib}G scope=both"
            )
            cursor.execute(
                "select value from v$parameter where name = 'pga_aggregate_target'"
            )
            after = int(cursor.fetchone()[0])
        return {
            "connection": connection_name,
            "before_bytes": before,
            "after_bytes": after,
            "target_gib": target_gib,
            "pga_aggregate_limit_bytes": limit,
            "scope": "BOTH",
            "restart_required": False,
        }
    finally:
        connection.close()

@mcp.tool()
def inspect_saved_oracle_memory_configuration(connection_name: str) -> dict[str, object]:
    """Inspect memory, workarea, optimizer, parallel, and PGA-pressure settings.

    This read-only operation returns the instance settings relevant to hash joins
    and selected runtime PGA counters. It does not change parameters or sessions.
    """
    parameter_names = (
        "memory_target", "memory_max_target", "sga_target", "sga_max_size",
        "pga_aggregate_target", "pga_aggregate_limit", "workarea_size_policy",
        "hash_area_size", "hash_join_multiblock_io_count", "db_block_size",
        "processes", "sessions", "parallel_max_servers", "parallel_degree_policy",
        "parallel_degree_limit", "optimizer_mode", "optimizer_features_enable",
        "cursor_sharing", "statistics_level", "resource_manager_plan",
    )
    binds = {f"name{index}": name for index, name in enumerate(parameter_names)}
    placeholders = ", ".join(f":name{index}" for index in range(len(parameter_names)))
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select name, value, display_value, isdefault, issys_modifiable, ispdb_modifiable "
                f"from v$parameter where name in ({placeholders}) order by name",
                binds,
            )
            parameters = [
                {
                    "name": str(name), "value": str(value) if value is not None else None,
                    "display_value": str(display_value) if display_value is not None else None,
                    "isdefault": str(isdefault), "issys_modifiable": str(modifiable),
                    "ispdb_modifiable": str(pdb_modifiable),
                }
                for name, value, display_value, isdefault, modifiable, pdb_modifiable in cursor
            ]
            cursor.execute(
                "select name, value, unit from v$pgastat "
                "where name in ('aggregate PGA target parameter', 'aggregate PGA auto target', "
                "'global memory bound', 'total PGA allocated', 'maximum PGA allocated', "
                "'over allocation count', 'extra bytes read/written') order by name"
            )
            pga_statistics = [
                {"name": str(name), "value": int(value) if value is not None else None,
                 "unit": str(unit) if unit is not None else None}
                for name, value, unit in cursor
            ]
            cursor.execute(
                "select pga_target_for_estimate, estd_pga_cache_hit_percentage, "
                "estd_overalloc_count, estd_extra_bytes_rw "
                "from v$pga_target_advice order by pga_target_for_estimate"
            )
            pga_target_advice = [
                {
                    "pga_target_for_estimate": int(target),
                    "estimated_cache_hit_percentage": float(cache_hit) if cache_hit is not None else None,
                    "estimated_overalloc_count": int(overalloc) if overalloc is not None else None,
                    "estimated_extra_bytes_read_written": int(extra_bytes) if extra_bytes is not None else None,
                }
                for target, cache_hit, overalloc, extra_bytes in cursor
            ]
        return {
            "connection": connection_name,
            "parameters": parameters,
            "pga_statistics": pga_statistics,
            "pga_target_advice": pga_target_advice,
        }
    finally:
        connection.close()

@mcp.tool()
def disable_saved_sql_tuning_task(connection_name: str) -> dict[str, object]:
    """Disable Oracle's automatic SQL tuning task for a saved connection."""
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "begin dbms_auto_task_admin.disable(" 
                "client_name => 'sql tuning advisor', operation => null, window_name => null); end;"
            )
            connection.commit()
            cursor.execute(
                "select client_name, status from dba_autotask_client "
                "where lower(client_name) = 'sql tuning advisor'"
            )
            row = cursor.fetchone()
        return {
            "connection_name": connection_name,
            "client_name": row[0] if row else "sql tuning advisor",
            "status": row[1] if row else None,
        }
    finally:
        connection.close()


@mcp.tool()
def run_saved_scheduler_job(
    connection_name: str, job_name: str, confirmed: bool
) -> dict[str, object]:
    """Submit one existing saved Oracle Scheduler job asynchronously.

    This is a persistent operation because the job can change database data.
    The owner-qualified job name must be a simple identifier pair, the job
    must exist and be enabled, and no active instance of that job may exist.
    """
    if not confirmed:
        raise ValueError("confirmed must be true after explicit approval for this write operation.")
    match = re.fullmatch(r"([A-Za-z][A-Za-z0-9_$#]{0,29})\.([A-Za-z][A-Za-z0-9_$#]{0,29})", job_name.strip())
    if match is None:
        raise ValueError("job_name must be owner-qualified, for example SYS.FPY_WEEKLY.")
    owner, name = (value.upper() for value in match.groups())
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select enabled, state from dba_scheduler_jobs where owner = :owner and job_name = :job_name",
                {"owner": owner, "job_name": name},
            )
            job = cursor.fetchone()
            if job is None:
                raise ValueError(f"Scheduler job {owner}.{name} was not found.")
            if str(job[0]).upper() != "TRUE":
                raise ValueError(f"Scheduler job {owner}.{name} is not enabled.")
            cursor.execute(
                "select count(*) from dba_scheduler_running_jobs where owner = :owner and job_name = :job_name",
                {"owner": owner, "job_name": name},
            )
            if int(cursor.fetchone()[0]) > 0:
                raise ValueError(f"Scheduler job {owner}.{name} is already running.")
            cursor.execute(
                "begin dbms_scheduler.run_job(job_name => :job_name, use_current_session => false); end;",
                {"job_name": f"{owner}.{name}"},
            )
        return {
            "connection": connection_name,
            "job_name": f"{owner}.{name}",
            "state_before_submission": str(job[1]),
            "status": "submitted_asynchronously",
        }
    finally:
        connection.close()

@mcp.tool()
def create_saved_oracle_index(
    connection_name: str,
    owner: str,
    table_name: str,
    index_name: str,
    columns: list[str],
    confirmed: bool,
) -> dict[str, object]:
    """Create one normal Oracle index on a saved target.

    This is a persistent DDL operation. It permits only simple Oracle
    identifiers, requires explicit confirmation, and refuses an existing
    identical index definition. It performs no DML, drop, or replacement.
    Indexes are built with the ONLINE option.
    """
    identifier = re.compile(r"[A-Za-z][A-Za-z0-9_$#]{0,29}")
    if not confirmed:
        raise ValueError("confirmed must be true after explicit approval for this write operation.")
    if not all(identifier.fullmatch(value) for value in (owner, table_name, index_name)):
        raise ValueError("owner, table_name, and index_name must be simple Oracle identifiers.")
    if not 1 <= len(columns) <= 16 or not all(identifier.fullmatch(column) for column in columns):
        raise ValueError("columns must contain one to 16 simple Oracle column identifiers.")

    safe_owner = owner.upper()
    safe_table = table_name.upper()
    safe_index = index_name.upper()
    safe_columns = [column.upper() for column in columns]
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select index_name from dba_indexes "
                "where owner = :owner and index_name = :index_name",
                {"owner": safe_owner, "index_name": safe_index},
            )
            if cursor.fetchone() is not None:
                raise ValueError(f"Index {safe_owner}.{safe_index} already exists.")
            cursor.execute(
                "select index_name from dba_indexes "
                "where table_owner = :owner and table_name = :table_name and index_type = 'NORMAL'",
                {"owner": safe_owner, "table_name": safe_table},
            )
            existing_names = [str(row[0]) for row in cursor]
            for existing_name in existing_names:
                cursor.execute(
                    "select column_name, descend from dba_ind_columns "
                    "where index_owner = :owner and index_name = :index_name "
                    "order by column_position",
                    {"owner": safe_owner, "index_name": existing_name},
                )
                existing_columns = [(str(row[0]), str(row[1])) for row in cursor]
                if existing_columns == [(column, "ASC") for column in safe_columns]:
                    raise ValueError(
                        f"Identical index {safe_owner}.{existing_name} already exists on "
                        f"{safe_owner}.{safe_table}."
                    )
            cursor.execute(
                f"create index {safe_owner}.{safe_index} on {safe_owner}.{safe_table} "
                f"({', '.join(safe_columns)}) online"
            )
        return {
            "connection": connection_name,
            "owner": safe_owner,
            "table_name": safe_table,
            "index_name": safe_index,
            "columns": safe_columns,
            "online": True,
            "status": "created",
        }
    finally:
        connection.close()

@mcp.tool()
def apply_proposed_site_indexes(
    connection_name: str,
    confirmed: bool,
    skip_test_owners: bool = True,
) -> dict[str, object]:
    """Create missing site index recommendations on a saved Oracle target.

    Applies station-template indexes (STEP_PARENT, UUT serial/date, numeric array
    duplicate key), hub/report/transfer indexes, and foreign-key supporting
    indexes discovered from data dictionary metadata. All new indexes use ONLINE
    builds. Requires confirmed=true.
    """
    return site_index_maintenance.apply_proposed_site_indexes(
        connection_name,
        confirmed,
        _connect_saved_oracle,
        skip_test_owners=skip_test_owners,
    )

@mcp.tool()
def create_saved_transfer_products_queue(connection_name: str, confirmed: bool = False) -> dict[str, object]:
    """Create ATE_RESULTS.TRANSFER_PRODUCTS_QUEUE and enqueue new inserts.

    The existing TRANSFER_PRODUCTS_LOG table stays an insert-only history.
    A new queue table receives the same inserted columns, and the source
    table's insert trigger writes both. When the queue is created by this
    call, current log rows are copied into it once so pending work is kept.
    This is persistent DDL and requires confirmed=true.
    """
    if confirmed is not True:
        raise ValueError("Set confirmed=true only after explicit approval to create the transfer queue.")
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            result = transfer_queue.ensure_transfer_products_queue(cursor)
        result["connection"] = connection_name
        return result
    finally:
        connection.close()


@mcp.tool()
def copy_saved_remaining_ph_units(connection_name: str, confirmed: bool = False) -> dict[str, object]:
    """Copy PH units the refresh left out of the Spain global table.

    Inserts serials still in ``TRANSFER_USER.PH_UUT_ATTRUBUTES`` and listed
    products that are stored only as ``FIRST_UUT_NAME``. A serial already in
    ``ATE_RESULTS.GLOBAL_UUT_ATTRIBUTES`` is left unchanged. Each new serial
    is recorded in ``TRANSFER_USER.TRANSFER_LOG`` with source ``PH``.
    Run this on the Spain Repair Center connection. Requires ``confirmed=true``.
    """
    if confirmed is not True:
        raise ValueError("Set confirmed=true only after explicit approval to copy the remaining PH units.")
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            result = ph_remaining_copy.copy_remaining_ph_units(cursor)
        connection.commit()
        result["connection"] = connection_name
        result["status"] = "copied"
        return result
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@mcp.tool()
def repair_saved_ph_rf_conflict(
    connection_name: str,
    source_serial: str,
    stale_target_serial: str,
    rf_number: str,
    confirmed: bool = False,
) -> dict[str, object]:
    """Resolve one proven PH RF collision in the Spain global target.

    Verifies the PH staging row and confirms the conflicting target serial is
    absent from every current site staging MV. It retains the older global row
    with a NULL RF, inserts the verified PH row, and records its transfer.
    Requires ``confirmed=true``.
    """
    if confirmed is not True:
        raise ValueError("Set confirmed=true only after explicit approval to repair this PH RF conflict.")
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            result = ph_rf_conflict_repair.repair_ph_rf_conflict(
                cursor,
                source_serial=source_serial,
                stale_target_serial=stale_target_serial,
                rf_number=rf_number,
            )
        connection.commit()
        result["connection"] = connection_name
        return result
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@mcp.tool()
def copy_saved_hungary_units_by_rf(
    connection_name: str, rf_numbers: list[str], confirmed: bool = False
) -> dict[str, object]:
    """Copy listed Hungary RF numbers into the Spain global table.

    Inserts only rows from ``TRANSFER_USER.HUNGARY_UUT_ATTRUBUTES`` whose
    ``RF_NUMBER`` is in ``rf_numbers`` and is absent from
    ``ATE_RESULTS.GLOBAL_UUT_ATTRIBUTES`` by serial and by RF. Each new
    serial is recorded in ``TRANSFER_USER.TRANSFER_LOG`` with source
    ``Hungary``. Matching rows in ``HUHGARY_UUT_ATTRIBUTES_UPDATE`` refresh
    the global row and are logged with status ``R``. Serials
    (``HUNGARY_NKEYS_ALLOCATED``) are out of scope and left to the normal
    refresh. Run this on the Spain Repair Center connection. Requires
    ``confirmed=true``.
    """
    rf_list = hungary_targeted_copy.normalize_rf_numbers(rf_numbers)
    if confirmed is not True:
        raise ValueError("Set confirmed=true only after explicit approval to copy the listed Hungary units.")
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            result = hungary_targeted_copy.copy_hungary_units_by_rf(cursor, rf_list)
        connection.commit()
        result["connection"] = connection_name
        result["status"] = "copied"
        return result
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@mcp.tool()
def copy_saved_hungary_remaining_units(
    connection_name: str, confirmed: bool = False
) -> dict[str, object]:
    """Copy every Hungary MV row missing from the Spain global table.

    Inserts all rows from ``TRANSFER_USER.HUNGARY_UUT_ATTRUBUTES`` whose
    serial and RF number are both absent from
    ``ATE_RESULTS.GLOBAL_UUT_ATTRIBUTES``, then records them in
    ``TRANSFER_USER.TRANSFER_LOG`` with source ``Hungary``. Matching rows
    in ``HUHGARY_UUT_ATTRIBUTES_UPDATE`` refresh the global row and are
    logged with status ``R``. Serials (``HUNGARY_NKEYS_ALLOCATED``) are out
    of scope and left to the normal refresh. Run this on the Spain Repair
    Center connection. Requires ``confirmed=true``.
    """
    if confirmed is not True:
        raise ValueError("Set confirmed=true only after explicit approval to copy the remaining Hungary units.")
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            result = hungary_targeted_copy.copy_hungary_remaining_units(cursor)
        connection.commit()
        result["connection"] = connection_name
        result["status"] = "copied"
        return result
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@mcp.tool()
def force_saved_site_refresh(connection_name: str, site: str, confirmed: bool = False) -> dict[str, object]:
    """Force one site's TRANSFER_USER refresh from the Spain Repair Center.

    Refreshes that site's three materialized views (complete refresh),
    gathers their statistics, copies every new UUT row into
    ``ATE_RESULTS.GLOBAL_UUT_ATTRIBUTES`` and ``SERIAL_NUMBER.NKEYS_ALLOCATED``
    without any queue or cooldown gate, records the transfers in
    ``TRANSFER_USER.TRANSFER_LOG`` / ``TRANSFER_LOG_SERIAL``, and writes the
    ``DAILY_TRANSFER`` audit record. ``site`` is one of Hungary, Ofakim, RH,
    PH. Requires ``confirmed=true``.
    """
    if site not in site_force_refresh.SITES:
        raise ValueError(f"Unknown site {site!r}. Choose one of {sorted(site_force_refresh.SITES)}.")
    if confirmed is not True:
        raise ValueError("Set confirmed=true only after explicit approval to force the site refresh.")
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            result = site_force_refresh.force_site_refresh(cursor, site)
        connection.commit()
        result["connection"] = connection_name
        result["status"] = "refreshed"
        return result
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@mcp.tool()
def enqueue_saved_untransferred_products(connection_name: str, confirmed: bool = False) -> dict[str, object]:
    """Enqueue product names the insert trigger never recorded.

    For one saved site, inserts ``LAST_UUT_NAME`` into
    ``ATE_RESULTS.TRANSFER_PRODUCTS_LOG`` and
    ``ATE_RESULTS.TRANSFER_PRODUCTS_QUEUE``, the same two writes the
    AFTER INSERT trigger performs. A name is included only when it is in
    ``TRANSFER_PRODUCTS`` and absent from both the log and the queue.
    Requires ``confirmed=true``.
    """
    if confirmed is not True:
        raise ValueError("Set confirmed=true only after explicit approval to enqueue transfer products.")
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            result = transfer_queue.enqueue_unlogged_products(cursor)
        connection.commit()
        result["connection"] = connection_name
        result["status"] = "queued"
        return result
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@mcp.tool()
def create_saved_table_insert_log(
    connection_name: str,
    owner: str,
    table_name: str,
    log_table_name: str,
    trigger_name: str,
    confirmed: bool,
) -> dict[str, object]:
    """Create a row-copy log table and an AFTER INSERT trigger for one table.

    The log table is created with the source table's columns in the same order
    plus ``TIME_STAMP TIMESTAMP WITH TIME ZONE DEFAULT SYSTIMESTAMP``. The
    trigger copies every inserted source row and leaves the timestamp default
    to Oracle. This is a persistent DDL operation and refuses existing log or
    trigger objects; it performs no data backfill.
    """
    identifier = re.compile(r"[A-Za-z][A-Za-z0-9_$#_]{0,29}")
    if not confirmed:
        raise ValueError("confirmed must be true after explicit approval for this write operation.")
    if not all(identifier.fullmatch(value) for value in (owner, table_name, log_table_name, trigger_name)):
        raise ValueError("owner, table_name, log_table_name, and trigger_name must be simple Oracle identifiers.")
    safe_owner, safe_table = owner.upper(), table_name.upper()
    safe_log, safe_trigger = log_table_name.upper(), trigger_name.upper()
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select object_type from dba_objects where owner = :owner and object_name = :name",
                {"owner": safe_owner, "name": safe_table},
            )
            source = cursor.fetchone()
            if source is None or str(source[0]).upper() != "TABLE":
                raise ValueError(f"Source table {safe_owner}.{safe_table} was not found.")
            cursor.execute(
                "select column_name from dba_tab_columns where owner = :owner and table_name = :table_name "
                "order by column_id",
                {"owner": safe_owner, "table_name": safe_table},
            )
            columns = [str(row[0]).upper() for row in cursor]
            if not columns:
                raise ValueError(f"Source table {safe_owner}.{safe_table} has no usable columns.")
            cursor.execute(
                "select object_name, object_type from dba_objects where owner = :owner and object_name in (:log_name, :trigger_name)",
                {"owner": safe_owner, "log_name": safe_log, "trigger_name": safe_trigger},
            )
            existing = [(str(name), str(object_type)) for name, object_type in cursor]
            if existing:
                raise ValueError(f"Objects already exist: {existing}.")
            column_list = ", ".join(columns)
            new_values = ", ".join(f":new.{column}" for column in columns)
            cursor.execute(
                f"create table {safe_owner}.{safe_log} as select {column_list} from {safe_owner}.{safe_table} where 1 = 0"
            )
            cursor.execute(
                f"alter table {safe_owner}.{safe_log} add (TIME_STAMP TIMESTAMP WITH TIME ZONE default SYSTIMESTAMP not null)"
            )
            cursor.execute(
                f"create or replace trigger {safe_owner}.{safe_trigger} "
                f"after insert on {safe_owner}.{safe_table} for each row "
                "begin "
                f"insert into {safe_owner}.{safe_log} ({column_list}) values ({new_values}); "
                "end;"
            )
            cursor.execute(
                "select status from dba_triggers where owner = :owner and trigger_name = :trigger_name",
                {"owner": safe_owner, "trigger_name": safe_trigger},
            )
            trigger_status = cursor.fetchone()
            cursor.execute(
                "select column_name, data_type, nullable, data_default from dba_tab_columns "
                "where owner = :owner and table_name = :table_name order by column_id",
                {"owner": safe_owner, "table_name": safe_log},
            )
            log_columns = [
                {"name": str(name), "data_type": str(data_type), "nullable": str(nullable), "default": str(default) if default else None}
                for name, data_type, nullable, default in cursor
            ]
        return {
            "connection": connection_name,
            "source_table": f"{safe_owner}.{safe_table}",
            "log_table": f"{safe_owner}.{safe_log}",
            "trigger": f"{safe_owner}.{safe_trigger}",
            "source_columns": columns,
            "log_columns": log_columns,
            "trigger_status": str(trigger_status[0]) if trigger_status else None,
            "status": "created",
        }
    finally:
        connection.close()

@mcp.tool()
def modify_saved_column_length(
    connection_name: str,
    owner: str,
    table_name: str,
    column_name: str,
    new_length: int,
    confirmed: bool,
) -> dict[str, object]:
    """Modify a VARCHAR2 column length on a saved Oracle table."""
    identifier = re.compile(r"[A-Za-z][A-Za-z0-9_$#]{0,29}")
    if not confirmed:
        raise ValueError("confirmed must be true after explicit approval for this write operation.")
    if not all(identifier.fullmatch(value) for value in (owner, table_name, column_name)):
        raise ValueError("owner, table_name, and column_name must be simple Oracle identifiers.")
    if not 1 <= new_length <= 4000:
        raise ValueError("new_length must be between 1 and 4000.")

    safe_owner = owner.upper()
    safe_table = table_name.upper()
    safe_column = column_name.upper()

    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select data_type, data_length, char_length from dba_tab_columns "
                "where owner = :owner and table_name = :table_name and column_name = :column_name",
                {"owner": safe_owner, "table_name": safe_table, "column_name": safe_column},
            )
            col_row = cursor.fetchone()
            if col_row is None:
                raise ValueError(f"Column {safe_owner}.{safe_table}.{safe_column} was not found.")
            data_type, before_length, char_length = col_row
            cursor.execute(
                f"alter table {safe_owner}.{safe_table} modify ({safe_column} varchar2({new_length}))"
            )
            cursor.execute(
                "select data_type, data_length, char_length from dba_tab_columns "
                "where owner = :owner and table_name = :table_name and column_name = :column_name",
                {"owner": safe_owner, "table_name": safe_table, "column_name": safe_column},
            )
            after_type, after_length, after_char_length = cursor.fetchone()
        return {
            "connection": connection_name,
            "owner": safe_owner,
            "table_name": safe_table,
            "column_name": safe_column,
            "before_length": int(char_length or before_length),
            "after_length": int(after_char_length or after_length),
            "status": "modified",
        }
    finally:
        connection.close()


@mcp.tool()
def run_saved_targets_routine(
    remote_log_root: str = "F:/Backup/Oracle/RMAN",
    backup_scripts_root: str = "F:/Backup/Oracle/RMAN",
    copy_local_root: str = "rman/scripts",
    last_records: int = 500,
) -> dict[str, Any]:
    """Sequentially check reachable targets and collect their backup jobs."""
    if not remote_log_root.strip() or not backup_scripts_root.strip():
        raise ValueError("remote_log_root and backup_scripts_root must not be empty")
    if not 1 <= last_records <= 5000:
        raise ValueError("last_records must be between 1 and 5000")
    results: list[dict[str, Any]] = []
    for connection_name in connections_list():
        item: dict[str, Any] = {"connection_name": connection_name}
        try:
            item["ssh"] = check_ssh_connectivity(connection_name)
        except Exception as exc:
            item.update({"status": "not_accessible", "error": str(exc)})
            results.append(item)
            continue
        item["status"] = "accessible"
        checks = (
            ("free_space", lambda name=connection_name: inspect_saved_database_space(name)),
            ("alert_log", lambda name=connection_name: inspect_saved_alert_log_errors(name, last_records)),
            ("backup_logs", lambda name=connection_name: inspect_saved_backup_log_errors(name, remote_log_root, last_records)),
            ("copy_jobs", lambda name=connection_name: collect_saved_backup_scripts(name, backup_scripts_root, copy_local_root)),
        )
        for label, operation in checks:
            try:
                item[label] = operation()
            except Exception as exc:
                item[label] = {"status": "failed", "error": str(exc)}
        results.append(item)
    return {"target_count": len(results),
            "accessible_count": sum(item["status"] == "accessible" for item in results),
            "targets": results}


@mcp.tool()
def summarize_philippines_transfer(started_at: str) -> dict[str, object]:
    """Count Philippines rows copied into Spain since a timestamp."""
    return philippines_refresh.summarize_philippines_transfer(_connect_saved_oracle, started_at)


@mcp.tool()
def unlock_philippines_ate_results(confirmed: bool) -> dict[str, object]:
    """Unlock Philippines ATE_RESULTS. Requires confirmed=true."""
    return philippines_refresh.unlock_ate_results(confirmed, _connect_saved_oracle)


@mcp.tool()
def describe_philippines_refresh_access() -> dict[str, object]:
    """Check whether Spain can read the Philippines objects used by the refresh."""
    return philippines_refresh.describe_refresh_access(_connect_saved_oracle)


@mcp.tool()
def create_philippines_refresh_objects(connection_name: str, confirmed: bool) -> dict[str, object]:
    """Create the Philippines refresh tables, index, and materialized views.

    The objects are TRANSFER_USER.PH_UUT_ATTRUBUTES, PH_UUT_ATTRIBUTES_UPDATE,
    PH_NKEYS_ALLOCATED, and IDX_PH_UUT_ATTRUBUTES_1SN on the Repair Center
    connection. Existing objects are left unchanged. This is persistent DDL,
    requires confirmed=true, and does not refresh data or copy rows.
    """
    return philippines_refresh.create_objects(connection_name, confirmed, _connect_saved_oracle)


@mcp.tool()
def check_saved_database_link(connection_name: str, db_link: str) -> dict[str, object]:
    """Read one row through a database link on a saved Oracle connection.

    Runs ``select 1 from dual@<link>`` and reports whether the link responded.
    The link name must be a simple Oracle identifier. The result lists matching
    link definitions without credentials or remote data.
    """
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_$#]{0,127}", db_link):
        raise ValueError("db_link must be a simple Oracle identifier.")
    safe_link = db_link.upper()
    connection = _connect_saved_oracle(connection_name)
    started = time.monotonic()
    try:
        connection.call_timeout = 90_000
        with connection.cursor() as cursor:
            cursor.execute(
                "select owner, db_link, username from dba_db_links "
                "where db_link = :db_link or db_link like :prefix "
                "order by owner, db_link",
                {"db_link": safe_link, "prefix": f"{safe_link}.%"},
            )
            visible_links = [
                {
                    "owner": str(owner),
                    "db_link": str(name),
                    "username": str(username) if username else None,
                }
                for owner, name, username in cursor
            ]
            probes = [_probe_database_link(cursor, safe_link, None)]
            if not probes[0]["ok"] and "ORA-02019" in str(probes[0]["error"]):
                owners = [
                    link["owner"]
                    for link in visible_links
                    if link["owner"] not in {"PUBLIC", "SYS"}
                ]
                for owner in dict.fromkeys(owners):
                    probes.append(_probe_database_link(cursor, safe_link, owner))
            ok = any(probe["ok"] for probe in probes)
            error = None if ok else probes[-1]["error"]
        return {
            "connection": connection_name,
            "db_link": safe_link,
            "ok": ok,
            "elapsed_ms": int((time.monotonic() - started) * 1000),
            "visible_links": visible_links,
            "probes": probes,
            "error": error,
        }
    finally:
        connection.close()


@mcp.tool()
def create_public_database_link_from_existing(
    connection_name: str,
    source_owner: str,
    source_link: str,
    public_link: str,
    confirmed: bool,
) -> dict[str, object]:
    """Create a public database link by copying an existing link on that database.

    The remote user, connect descriptor, and password verifier are copied inside
    the database. The result does not include the verifier or connect descriptor.
    This is persistent DDL and requires confirmed=true.
    """
    return public_database_link.create_public_link_from_existing(
        connection_name,
        source_owner,
        source_link,
        public_link,
        confirmed,
        _connect_saved_oracle,
    )


@mcp.tool()
def inspect_saved_database_link_descriptors(connection_name: str, db_link: str) -> dict[str, object]:
    """Return link owners and connect-descriptor lengths without the descriptor text."""
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_$#]{0,127}", db_link):
        raise ValueError("db_link must be a simple Oracle identifier.")
    safe_link = db_link.upper()
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select u.name, l.name, l.userid, nvl(length(l.host), 0), l.flag, "
                "case when l.host like '(%' then 'descriptor' else 'alias' end, "
                "case when l.passwordx is null then 0 else 1 end "
                "from sys.link$ l join sys.user$ u on u.user# = l.owner# "
                "where l.name = :db_link or l.name like :prefix order by u.name",
                {"db_link": safe_link, "prefix": f"{safe_link}.%"},
            )
            links = [
                {
                    "owner": str(owner),
                    "db_link": str(name),
                    "username": str(username) if username else None,
                    "host_length": int(host_length),
                    "flag": int(flag) if flag is not None else None,
                    "host_kind": str(host_kind),
                    "password_present": bool(password_present),
                }
                for owner, name, username, host_length, flag, host_kind, password_present in cursor
            ]
            cursor.execute(
                "select l.name, l.userid, l.flag, nvl(length(l.host), 0) "
                "from sys.link$ l join sys.user$ u on u.user# = l.owner# "
                "where u.name = 'PUBLIC' and l.name not like :prefix and rownum <= 15",
                {"prefix": f"{safe_link}.%"},
            )
            other_public = [
                {
                    "db_link": str(name),
                    "username": str(username) if username else None,
                    "flag": int(flag) if flag is not None else None,
                    "host_length": int(host_length),
                }
                for name, username, flag, host_length in cursor
            ]
            cursor.execute(
                "select case when a.host = b.host then 1 else 0 end "
                "from sys.link$ a "
                "join sys.user$ ua on ua.user# = a.owner# "
                "join sys.link$ b on b.name = a.name "
                "join sys.user$ ub on ub.user# = b.owner# "
                "where ua.name = 'PUBLIC' and ub.name = 'TRANSFER_USER' "
                "and a.name like :prefix",
                {"prefix": f"{safe_link}.%"},
            )
            match = cursor.fetchone()
            hosts_match = bool(match and int(match[0]) == 1)
        return {
            "connection": connection_name,
            "db_link": safe_link,
            "hosts_match": hosts_match,
            "other_public_links": other_public,
            "links": links,
        }
    finally:
        connection.close()


@mcp.tool()
def recreate_public_database_link_from_existing(
    connection_name: str,
    source_owner: str,
    source_link: str,
    public_link: str,
    confirmed: bool,
) -> dict[str, object]:
    """Drop one public database link and copy an existing link into its place.

    The remote user, connect descriptor, and password verifier are copied inside
    the database. The result does not include the verifier or connect descriptor.
    This is persistent DDL and requires confirmed=true.
    """
    return public_database_link.recreate_public_link_from_existing(
        connection_name,
        source_owner,
        source_link,
        public_link,
        confirmed,
        _connect_saved_oracle,
    )


@mcp.tool()
def copy_philippines_link_password_to_public(connection_name: str, confirmed: bool) -> dict[str, object]:
    """Copy the private PH_DB password onto the public link. Requires confirmed=true."""
    return public_database_link.copy_private_link_password_to_public(
        connection_name,
        "TRANSFER_USER",
        "PH_DB.SP.ESSENCESECURITY.COM",
        "PH_DB",
        confirmed,
        _connect_saved_oracle,
    )


@mcp.tool()
def probe_philippines_public_database_link(connection_name: str) -> dict[str, object]:
    """Open PH_DB inside the database and return Oracle's own error."""
    return public_database_link.probe_public_link_inside_database(
        connection_name, "PH_DB", _connect_saved_oracle
    )


@mcp.tool()
def remove_stale_philippines_private_link(confirmed: bool) -> dict[str, object]:
    """Delete the superseded private PH_DB row. Requires confirmed=true."""
    return public_database_link.remove_stale_philippines_private_link(
        confirmed, _connect_saved_oracle
    )


@mcp.tool()
def reset_ate_results_password_and_recreate_ph_links(
    password: str, confirmed: bool
) -> dict[str, object]:
    """Set the Philippines ATE_RESULTS password and recreate the PH_DB links.

    The password is not included in the result. This is persistent DDL and
    requires confirmed=true.
    """
    return public_database_link.reset_ate_results_password_and_recreate_links(
        password, confirmed, _connect_saved_oracle
    )


@mcp.tool()
def create_philippines_public_link_as_ate_results(
    connection_name: str, confirmed: bool
) -> dict[str, object]:
    """Recreate public PH_DB from the private link so it connects as ATE_RESULTS."""
    return public_database_link.create_public_link_with_source_verifier(
        connection_name,
        "TRANSFER_USER",
        "PH_DB.SP.ESSENCESECURITY.COM",
        "PH_DB",
        confirmed,
        _connect_saved_oracle,
    )


@mcp.tool()
def retarget_philippines_public_database_link(
    connection_name: str, confirmed: bool
) -> dict[str, object]:
    """Point public PH_DB at the Philippines listener. Requires confirmed=true."""
    return public_database_link.retarget_public_philippines_link(
        connection_name, confirmed, _connect_saved_oracle
    )


@mcp.tool()
def align_saved_public_database_link_flag(
    connection_name: str, public_link: str, confirmed: bool
) -> dict[str, object]:
    """Give a copied public database link the flag Oracle uses for public links."""
    return public_database_link.align_public_link_flag(
        connection_name, public_link, confirmed, _connect_saved_oracle
    )


@mcp.tool()
def inspect_saved_object_privileges(
    connection_name: str, grantee: str, object_name: str | None = None
) -> dict[str, object]:
    """List direct object grants for one grantee on a saved Oracle connection.

    The result is read-only. It returns privilege names only, never credentials
    or row data. When object_name is omitted, every direct grant to the grantee
    is returned.
    """
    safe_grantee = grantee.strip().upper()
    safe_object = object_name.strip().upper() if object_name and object_name.strip() else None
    identifier = r"[A-Z][A-Z0-9_$#]{0,127}"
    if not re.fullmatch(identifier, safe_grantee):
        raise ValueError("grantee must be a simple Oracle identifier.")
    if safe_object is not None and not re.fullmatch(identifier, safe_object):
        raise ValueError("object_name must be a simple Oracle identifier.")
    connection = _connect_saved_oracle(connection_name)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select owner, table_name, privilege, grantable from dba_tab_privs "
                "where grantee = :grantee and (:object_name is null or table_name = :object_name) "
                "order by owner, table_name, privilege",
                {"grantee": safe_grantee, "object_name": safe_object},
            )
            grants = [
                {
                    "owner": str(owner),
                    "object_name": str(name),
                    "privilege": str(privilege),
                    "grantable": str(grantable),
                }
                for owner, name, privilege, grantable in cursor
            ]
        return {
            "connection": connection_name,
            "grantee": safe_grantee,
            "object_name": safe_object,
            "grants": grants,
        }
    finally:
        connection.close()


@mcp.tool()
def create_philippines_public_database_link(confirmed: bool) -> dict[str, object]:
    """Create a public database link from Spain Repair Center to the Philippines database.

    The remote account is PH_DBLINK and is created for this link. The password
    is generated, stored only in the database link, and is not returned. This
    is persistent DDL and requires confirmed=true.
    """
    return public_database_link.create_philippines_public_link(confirmed, _connect_saved_oracle)


def _probe_database_link(cursor, db_link: str, owner: str | None) -> dict[str, object]:
    """Select from DUAL through a link, using the link owner when it is private."""
    if owner is None:
        try:
            cursor.execute(f"select 1 from dual@{db_link}")
            row = cursor.fetchone()
            return {
                "as_user": "CURRENT",
                "ok": row is not None and int(row[0]) == 1,
                "error": None,
            }
        except Exception as exc:
            return {"as_user": "CURRENT", "ok": False, "error": str(exc).splitlines()[0][:500]}

    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_$#]{0,127}", owner):
        raise ValueError("link owner must be a simple Oracle identifier.")
    procedure = "MCP_PROBE_DB_LINK"
    cursor.execute(
        f"create or replace procedure {owner}.{procedure} authid definer as "
        "n number; begin select 1 into n from dual@"
        f"{db_link}; end;"
    )
    try:
        cursor.execute(
            "select text from dba_errors where owner = :owner and name = :name order by sequence",
            {"owner": owner, "name": procedure},
        )
        compile_errors = [str(text).strip() for (text,) in cursor if text]
        if compile_errors:
            return {"as_user": owner, "ok": False, "error": compile_errors[0][:500]}
        cursor.execute(f"begin {owner}.{procedure}; end;")
        return {"as_user": owner, "ok": True, "error": None}
    except Exception as exc:
        return {"as_user": owner, "ok": False, "error": str(exc).splitlines()[0][:500]}
    finally:
        cursor.execute(f"drop procedure {owner}.{procedure}")


@mcp.tool()
def check_ephemeral_oracle_connectivity(
    base_connection_name: str, host: str, port: int | None = None
) -> dict[str, object]:
    """Open and close one Oracle connection reusing a saved connection template.

    Every saved detail (user, privilege mode, service/SID, credentials) comes
    from ``base_connection_name``; only ``host`` (and optionally ``port``) is
    overridden. Nothing is persisted to ``connections.json``.
    """
    connection = _read_connection(base_connection_name)
    return ephemeral_oracle.check_host(
        base_connection_name, connection, host, port, _connect
    )


@mcp.tool()
def check_saved_last_scn_date(
    connection_name: str, host: str | None = None, port: int | None = None
) -> dict[str, object]:
    """Return the current SCN and the timestamp Oracle maps it to.

    Defaults to the saved host of ``connection_name``. When ``host`` (and
    optionally ``port``) is provided, every other saved detail (user,
    privilege mode, service/SID, credentials) is reused and the override is
    not persisted to ``connections.json``.
    """
    connection = _read_connection(connection_name)
    return ephemeral_oracle.last_scn_date(connection_name, connection, host, port, _connect)


@mcp.tool()
def list_saved_table_timestamp_ranges(
    connection_name: str,
    host: str | None = None,
    port: int | None = None,
    max_tables: int | None = None,
) -> dict[str, object]:
    """List MIN/MAX timestamps for every non-Oracle-maintained table with DATE or TIMESTAMP columns.

    Reports owner, table name, timestamp columns, segment size in MB, and the
    overall latest and earliest timestamp value across those columns, ordered
    by segment size, largest first. Each table is read with one aggregate
    query. Tables are limited to ``max_tables`` when provided. Uses the saved
    host unless ``host`` (and optionally ``port``) is overridden; the override
    is not persisted to ``connections.json``.
    """
    connection = _read_connection(connection_name)
    return table_timestamps.list_timestamp_ranges(
        connection_name, connection, host, port, _connect, max_tables
    )


@mcp.tool()
def check_saved_clone_and_start_time(
    connection_name: str, host: str | None = None, port: int | None = None
) -> dict[str, object]:
    """Return the clone snapshot time and the instance start time.

    The snapshot time is the frozen ``checkpoint_time`` in the datafile headers
    (the last checkpoint of the source database before a VM snapshot was
    taken) while those headers still predate this instance's startup. Once
    this instance has overwritten the headers with its own checkpoints, the
    snapshot window is derived from this clone's own ``v$archived_log``
    instead: the last log fully archived before startup and this instance's
    startup bound the snapshot moment. The start time is
    ``v$instance.startup_time``. Useful right after starting a database cloned
    from a VM snapshot. Uses the saved host unless ``host`` (and optionally
    ``port``) is overridden; the override is not persisted to
    ``connections.json``.
    """
    connection = _read_connection(connection_name)
    return clone_time.clone_and_start_time(connection_name, connection, host, port, _connect)


@mcp.tool()
def run_saved_oracle_query(
    connection_name: str,
    sql: str,
    max_rows: int = 500,
    host: str | None = None,
    port: int | None = None,
    service_name: str | None = None,
    sid: str | None = None,
) -> dict[str, object]:
    """Run one read-only SELECT/WITH statement on a saved Oracle connection.

    Returns columns and up to ``max_rows`` rows (1-5000). The statement is
    rejected unless it starts with SELECT or WITH and contains no DML, DDL,
    or ``FOR UPDATE``. Uses the saved host unless ``host`` (and optionally
    ``port``) is overridden. Pass ``service_name`` to override the saved
    service (empty string connects by SID), or ``sid`` to override the saved
    SID; the override is not persisted to ``connections.json``.
    """
    connection = _read_connection(connection_name)
    return saved_query.run_saved_query(
        connection_name, connection, sql, max_rows, _connect, host, port, service_name, sid
    )


@mcp.tool()
def create_saved_readonly_user(
    connection_name: str,
    username: str,
    password: str,
    confirmed: bool = False,
    with_dictionary_access: bool = False,
) -> dict[str, object]:
    """Create (or reset) a read-only user that can select any table.

    Grants CREATE SESSION plus SELECT ANY TABLE (and SELECT ANY DICTIONARY
    when with_dictionary_access is true). An existing user keeps its objects:
    the password is replaced and the account is unlocked. The password is
    never returned. This is persistent DDL and requires confirmed=true.
    """
    return readonly_user.create_readonly_user(
        connection_name,
        username,
        password,
        confirmed,
        _connect_saved_oracle,
        with_dictionary_access,
    )


@mcp.tool()
def generate_saved_oracle_performance_review(
    connection_name: str,
    sample_seconds: int = 10,
    top_n: int = 10,
    sql_ids: list[str] | None = None,
    validate_rewrites: bool = False,
    run_docker_lab: bool = False,
    use_local_pair: bool = False,
) -> dict:
    """Write recommendations.md and queries.md for a saved Oracle target without using AWR/ASH.

    Optional validation runs bounded read-only MGLSP NFF templates and aggregate profiles.
    The optional benchmark uses a disposable Oracle Free container. With use_local_pair=true
    it creates and removes a test schema on the existing local dbcare-oracle-pair primary.
    No SQL text, credentials, client-provided scripts or target DDL are accepted.
    """
    return performance_review.run(_connect_saved_oracle, connection_name, sample_seconds,
                                  top_n, sql_ids or [], validate_rewrites, run_docker_lab, use_local_pair)


@mcp.tool()
def benchmark_oracle_tuning_lab(use_local_pair: bool = False) -> dict:
    """Benchmark generated ATE data in disposable Oracle Free or a temporary schema in the local Docker pair."""
    return performance_lab.run(use_local_pair)


if __name__ == "__main__":
    mcp.run(transport="stdio")
