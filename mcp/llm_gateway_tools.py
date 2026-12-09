from __future__ import annotations

import json
import os
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def llm_gateway_models(args: dict[str, Any]) -> dict[str, Any]:
    """List model metadata from the configured OpenAI-compatible gateway."""
    base_url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/")
    if not base_url or len(base_url) > 2048 or any(ord(ch) < 32 for ch in base_url):
        raise ValueError("OPENAI_BASE_URL must be a valid gateway base URL")
    endpoint = base_url + "/models"
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    headers = {"Accept": "application/json", "User-Agent": "postgres-common-mcp/1"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = Request(endpoint, headers=headers, method="GET")
    try:
        with urlopen(request, timeout=20) as response:
            raw = response.read(4 * 1024 * 1024 + 1)
    except HTTPError as exc:
        return {"available": False, "status_code": exc.code,
                "reason": "Model gateway rejected the model-list request"}
    except (URLError, TimeoutError, OSError) as exc:
        return {"available": False,
                "reason": f"Model gateway request failed ({type(exc).__name__})"}
    if len(raw) > 4 * 1024 * 1024:
        return {"available": False, "reason": "Model gateway response exceeded 4 MiB"}
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError):
        return {"available": False, "reason": "Model gateway returned invalid JSON"}
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        return {"available": False, "reason": "Model gateway response did not contain a data list"}

    contains = args.get("contains")
    owned_by = args.get("owned_by")
    checks = args.get("check") or []
    include_pricing = args.get("include_pricing", True)
    if contains is not None and not isinstance(contains, str):
        raise ValueError("contains must be a string")
    if owned_by is not None and not isinstance(owned_by, str):
        raise ValueError("owned_by must be a string")
    if not isinstance(checks, list) or any(not isinstance(item, str) for item in checks):
        raise ValueError("check must be an array of model identifiers")
    if not isinstance(include_pricing, bool):
        raise ValueError("include_pricing must be a boolean")

    models = []
    available_ids: set[str] = set()
    for item in payload["data"]:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            continue
        model_id = item["id"]
        available_ids.add(model_id)
        owner = item.get("owned_by")
        if contains and contains.casefold() not in model_id.casefold():
            continue
        if owned_by and (not isinstance(owner, str) or owned_by.casefold() != owner.casefold()):
            continue
        row: dict[str, Any] = {"id": model_id}
        if isinstance(owner, str):
            row["owned_by"] = owner
        # Preserve only safe scalar gateway metadata; do not echo arbitrary objects.
        for key in ("created", "object"):
            value = item.get(key)
            if isinstance(value, (str, int, float, bool)):
                row[key] = value
        if include_pricing:
            pricing = item.get("pricing")
            if isinstance(pricing, dict):
                safe_pricing = {str(key)[:80]: value for key, value in pricing.items()
                                if isinstance(value, (int, float)) and not isinstance(value, bool)}
                if safe_pricing:
                    row["pricing"] = safe_pricing
        models.append(row)
    models.sort(key=lambda row: row["id"].casefold())
    checked = {name: name in available_ids for name in checks}
    return {"available": True, "base_url": base_url, "count": len(models),
            "models": models[:1000], "truncated": len(models) > 1000,
            "checked": checked,
            "pricing_requested": include_pricing,
            "pricing_returned": any("pricing" in row for row in models)}


def llm_gateway_probe_model(args: dict[str, Any]) -> dict[str, Any]:
    models = args.get("models")
    if not isinstance(models, list) or not models or len(models) > 10 or any(
        not isinstance(model, str) or not model.strip() or len(model) > 256 for model in models
    ):
        raise ValueError("models must contain between 1 and 10 model identifiers")
    endpoint_kind = str(args.get("endpoint") or "anthropic").casefold()
    if endpoint_kind not in {"anthropic", "openai", "both"}:
        raise ValueError("endpoint must be anthropic, openai, or both")
    max_tokens = args.get("max_tokens", 5)
    if not isinstance(max_tokens, int) or isinstance(max_tokens, bool) or not 1 <= max_tokens <= 256:
        raise ValueError("max_tokens must be between 1 and 256")
    prompt = args.get("prompt", "Reply with the single word: OK")
    if not isinstance(prompt, str) or not prompt or len(prompt) > 2000:
        raise ValueError("prompt must contain 1 to 2000 characters")

    base_url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/")
    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()
    anthropic_base = os.environ.get("ANTHROPIC_BASE_URL", base_url).strip().rstrip("/")
    anthropic_key = os.environ.get("ANTHROPIC_API_KEY", openai_key).strip()
    results: list[dict[str, Any]] = []
    for model in models:
        for protocol in (["anthropic", "openai"] if endpoint_kind == "both" else [endpoint_kind]):
            if protocol == "anthropic":
                url = anthropic_base + "/messages"
                body = {"model": model, "max_tokens": max_tokens,
                        "messages": [{"role": "user", "content": prompt}]}
                headers = {"x-api-key": anthropic_key,
                           "anthropic-version": "2023-06-01"}
            else:
                url = base_url + "/chat/completions"
                body = {"model": model, "max_tokens": max_tokens,
                        "messages": [{"role": "user", "content": prompt}]}
                headers = {"Authorization": f"Bearer {openai_key}"} if openai_key else {}
            headers["Content-Type"] = "application/json"
            request = Request(url, data=json.dumps(body).encode("utf-8"),
                              headers=headers, method="POST")
            started = time.monotonic()
            try:
                with urlopen(request, timeout=45) as response:
                    raw = response.read(256 * 1024 + 1)
                    status = response.status
                if len(raw) > 256 * 1024:
                    results.append({"model": model, "endpoint": protocol, "ok": False,
                                    "reason": "Gateway response exceeded 256 KiB"})
                    continue
                data = json.loads(raw.decode("utf-8"))
                results.append({"model": model, "endpoint": protocol, "ok": 200 <= status < 300,
                                "status_code": status,
                                "elapsed_ms": round((time.monotonic() - started) * 1000),
                                "response_preview": _response_preview(data, protocol)})
            except HTTPError as exc:
                results.append({"model": model, "endpoint": protocol, "ok": False,
                                "status_code": exc.code,
                                "reason": "Gateway rejected the model probe"})
            except (URLError, TimeoutError, OSError, UnicodeError, json.JSONDecodeError) as exc:
                results.append({"model": model, "endpoint": protocol, "ok": False,
                                "elapsed_ms": round((time.monotonic() - started) * 1000),
                                "reason": f"Model probe failed ({type(exc).__name__})"})
    return {"available": True, "results": results}


def _response_preview(data: Any, protocol: str) -> str | None:
    if not isinstance(data, dict):
        return None
    if protocol == "anthropic":
        blocks = data.get("content")
        if isinstance(blocks, list):
            text = " ".join(block.get("text", "") for block in blocks
                            if isinstance(block, dict) and isinstance(block.get("text"), str))
            return text[:500] or None
    choices = data.get("choices")
    if isinstance(choices, list) and choices and isinstance(choices[0], dict):
        message = choices[0].get("message")
        if isinstance(message, dict) and isinstance(message.get("content"), str):
            return message["content"][:500]
    return None
