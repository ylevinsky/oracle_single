from __future__ import annotations

import json
import urllib.error
import urllib.request
import uuid
from typing import Any


_ENDPOINT = "https://knowledge-mcp.global.api.aws"
_PROTOCOL_VERSION = "2025-03-26"
_TOOLS = {
    "aws___search_documentation",
    "aws___read_documentation",
    "aws___list_regions",
    "aws___get_regional_availability",
    "aws___retrieve_skill",
}


def _post(payload: dict[str, Any], session_id: str | None = None) -> tuple[dict[str, Any] | None, str | None]:
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
               "MCP-Protocol-Version": _PROTOCOL_VERSION}
    if session_id:
        headers["MCP-Session-Id"] = session_id
    request = urllib.request.Request(_ENDPOINT, data=json.dumps(payload).encode("utf-8"),
                                     headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=45) as response:
        body = response.read(2_000_001)
        if len(body) > 2_000_000:
            raise ValueError("AWS Knowledge response exceeded the 2 MB limit")
        content_type = response.headers.get("Content-Type", "")
        returned_session = response.headers.get("MCP-Session-Id")
    if not body:
        return None, returned_session
    text = body.decode("utf-8", "replace")
    if "text/event-stream" in content_type:
        events = [line[6:] for line in text.splitlines() if line.startswith("data: ")]
        text = next((item for item in reversed(events) if item.strip()), "")
    try:
        return json.loads(text), returned_session
    except json.JSONDecodeError:
        raise ValueError("AWS Knowledge returned an invalid MCP response") from None


def _delete_session(session_id: str) -> None:
    request = urllib.request.Request(_ENDPOINT, headers={"MCP-Session-Id": session_id,
                                      "MCP-Protocol-Version": _PROTOCOL_VERSION}, method="DELETE")
    try:
        with urllib.request.urlopen(request, timeout=5):
            pass
    except (OSError, urllib.error.URLError):
        pass


def aws_knowledge_call(tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
    remote_tool = tool if tool.startswith("aws___") else f"aws___{tool}"
    if remote_tool not in _TOOLS:
        raise ValueError("tool must name one of the supported AWS Knowledge operations")
    if not isinstance(arguments, dict):
        raise ValueError("arguments must be an object")
    session_id = None
    try:
        initialized, session_id = _post({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                         "params": {"protocolVersion": _PROTOCOL_VERSION,
                                                    "capabilities": {},
                                                    "clientInfo": {"name": "postgres-common", "version": "1.0"}}})
        if not initialized or "result" not in initialized:
            raise ValueError("AWS Knowledge initialization failed")
        _post({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}}, session_id)
        packet, _ = _post({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                           "params": {"name": remote_tool, "arguments": arguments}}, session_id)
        if not isinstance(packet, dict):
            raise ValueError("AWS Knowledge returned an empty MCP response")
        if packet.get("error"):
            error = packet["error"]
            return {"available": True, "isError": True,
                    "error": str(error.get("message", "remote tool call failed"))[:500]}
        result = packet.get("result")
        if not isinstance(result, dict):
            raise ValueError("AWS Knowledge response did not include a tool result")
        return result
    except (OSError, urllib.error.URLError, TimeoutError) as exc:
        return {"available": False, "error_type": type(exc).__name__,
                "reason": "AWS Knowledge endpoint could not be reached"}
    except ValueError as exc:
        return {"available": False, "reason": str(exc)[:500]}
    finally:
        if session_id:
            _delete_session(session_id)


def run(name: str, args: dict[str, Any]) -> dict[str, Any]:
    remote = {
        "aws_knowledge_search_documentation": "aws___search_documentation",
        "aws_knowledge_read_documentation": "aws___read_documentation",
        "aws_knowledge_list_regions": "aws___list_regions",
        "aws_knowledge_get_regional_availability": "aws___get_regional_availability",
        "aws_knowledge_retrieve_skill": "aws___retrieve_skill",
    }.get(name)
    if name == "aws_knowledge_call":
        arguments = args.get("arguments", {})
        if arguments is None:
            arguments = {}
        return aws_knowledge_call(str(args.get("tool", "")), arguments)
    if remote is None:
        raise ValueError("unknown AWS Knowledge operation")
    return aws_knowledge_call(remote, args)
