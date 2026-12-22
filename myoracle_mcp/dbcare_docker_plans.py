"""Run analyzer-generated SQL in a disposable local Oracle Free database."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
import uuid

ORACLE_FREE_IMAGE = "container-registry.oracle.com/database/free:latest-lite"
_STARTUP_TIMEOUT_SECONDS = 720
_SQL_TIMEOUT_SECONDS = 120
_REPOSITORY = ORACLE_FREE_IMAGE.rsplit(":", 1)[0]
_SHA = r"sha256:[0-9a-f]{64}"
_ID = re.compile(r"[0-9a-f]{64}")
_IMAGE_REF = re.compile(
    rf"(?:{re.escape(_REPOSITORY)}(?::[A-Za-z0-9_][A-Za-z0-9_.-]{{0,127}}|@{_SHA})?|{_SHA})"
)
_LOCAL_ENDPOINT = re.compile(r"(?:unix:///[^\s]+|npipe:////\./pipe/[A-Za-z0-9_.-]+)")
_LABEL = "com.dbcare.oracle-plan.run"
_GATEWAY_MODE = "com.docker.network.bridge.gateway_mode_ipv4"
_SQLPLUS = (
    'unset TWO_TASK LOCAL SQLPATH ORACLE_PATH; '
    'export ORACLE_SID=FREE NLS_LANG=.AL32UTF8; '
    'exec "$ORACLE_HOME/bin/sqlplus" -R 3 -L -S / as sysdba'
)
_SQL_CODE = re.compile(r"(?m)^\s*((?:ORA|SP2|PLS|TNS|LRM|CPY|NLS)-[0-9]{4,5})(?=[:\s]|$)")
_SQL_ERROR = re.compile(r"(?m)^\s*(?:ERROR(?: at line \d+)?:|Warning:.*compilation errors)")
_PHASE_MARKER = re.compile(r"DBCARE_PHASE_(CONNECT|PDB|TABLESPACE|SCHEMA|STATS|BASELINE|CREATE_INDEX|CANDIDATE|READ_PLANS)")



class OracleDockerError(RuntimeError):
    """A sanitized error suitable for a report; no subprocess output is included."""


class _DockerTimeout(OracleDockerError):
    """A transient timeout in a Docker command."""


def _run(
    command: list[str],
    args: list[str],
    *,
    phase: str,
    timeout: float,
    input_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    # The validated --host below must not be overridden by Docker environment vars.
    for key in ("DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_TLS", "DOCKER_TLS_VERIFY"):
        env.pop(key, None)
    try:
        return subprocess.run(
            [*command, *args],
            env=env,
            shell=False,
            capture_output=True,
            input=input_text,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise _DockerTimeout(f"Docker timed out during {phase}.") from None
    except OSError:
        raise OracleDockerError(f"Docker could not start during {phase}.") from None


def _json_object(result: subprocess.CompletedProcess[str], error: str) -> dict:
    if result.returncode == 0:
        try:
            value = json.loads(result.stdout)
            if isinstance(value, dict):
                return value
        except ValueError:
            pass
    raise OracleDockerError(error)


def _remaining(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise OracleDockerError("Oracle Free plan validation timed out.")
    return remaining


def _local_command(deadline: float) -> list[str]:
    executable = shutil.which("docker.exe" if os.name == "nt" else "docker")
    if not executable:
        raise OracleDockerError("Docker is not installed or not on PATH.")
    result = _run(
        [executable],
        ["context", "inspect", "--format", "{{json .Endpoints.docker.Host}}"],
        phase="local context discovery",
        timeout=min(10, _remaining(deadline)),
    )
    try:
        host = json.loads(result.stdout) if result.returncode == 0 else None
    except ValueError:
        host = None
    if not isinstance(host, str) or not _LOCAL_ENDPOINT.fullmatch(host):
        raise OracleDockerError("A local Docker socket or named pipe is required.")
    return [executable, "--host", host]


def _resolve_image(command: list[str], image: str, deadline: float) -> str:
    info = _json_object(
        _run(
            command,
            ["image", "inspect", "--format", "{{json .}}", image],
            phase="local image inspection",
            timeout=min(10, _remaining(deadline)),
        ),
        "The requested Oracle Free image is not present locally; no image was pulled.",
    )
    image_id = info.get("Id")
    digests = info.get("RepoDigests")
    config = info.get("Config")
    if (
        not isinstance(image_id, str)
        or not re.fullmatch(_SHA, image_id)
        or not isinstance(digests, list)
        or not any(
            isinstance(digest, str) and re.fullmatch(rf"{re.escape(_REPOSITORY)}@{_SHA}", digest)
            for digest in digests
        )
        or (image.startswith("sha256:") and image_id != image)
        or ("@" in image and image not in digests)
        or info.get("Os") != "linux"
        or not isinstance(config, dict)
        or config.get("Volumes") not in (None, {})
        or not isinstance(config.get("Healthcheck"), dict)
        or not config["Healthcheck"].get("Test")
        or config["Healthcheck"]["Test"] == ["NONE"]
        or config.get("User") not in {"oracle", "54321", "54321:54321"}
    ):
        raise OracleDockerError("The local image is not a verified, mount-free Oracle Free image.")
    return image_id


def _has_owner(info: dict, ident: str, name: str, token: str, image_id: str) -> bool:
    config = info.get("Config") or {}
    labels = config.get("Labels") or {}
    return (
        info.get("Id") == ident
        and info.get("Name") == "/" + name
        and info.get("Image") == image_id
        and labels.get(_LABEL) == token
    )


def _inspect(command: list[str], ident: str, timeout: float) -> subprocess.CompletedProcess[str]:
    return _run(
        command,
        ["container", "inspect", "--format", "{{json .}}", ident],
        phase="container inspection",
        timeout=timeout,
    )


def _inspect_network(command, identifier, timeout):
    return _json_object(
        _run(command, ["network", "inspect", "--format", "{{json .}}", identifier],
             phase="isolated network inspection", timeout=timeout),
        "The isolated Oracle Free bridge could not be inspected.",
    )


def _verified_network(info, ident, name, token, members):
    return (
        info.get("Id") == ident
        and info.get("Name") == name
        and info.get("Driver") == "bridge"
        and info.get("Scope") == "local"
        and info.get("Internal") is True
        and info.get("EnableIPv6") is False
        and (info.get("Options") or {}).get(_GATEWAY_MODE) == "isolated"
        and (info.get("Labels") or {}).get(_LABEL) == token
        and set((info.get("Containers") or {}).keys()) == members
    )


def _create_network(command, name, token, deadline):
    result = _run(
        command,
        ["network", "create", "--driver=bridge", "--internal", "--ipv6=false",
         "--opt", f"{_GATEWAY_MODE}=isolated", "--label", f"{_LABEL}={token}", name],
        phase="isolated network creation", timeout=min(30, _remaining(deadline)),
    )
    ident = result.stdout.strip()
    if result.returncode or not _ID.fullmatch(ident):
        raise OracleDockerError("Docker could not create a private internal Oracle Free bridge.")
    info = _inspect_network(command, ident, min(30, _remaining(deadline)))
    if not _verified_network(info, ident, name, token, set()):
        raise OracleDockerError("Oracle Free bridge isolation could not be verified.")
    return ident


def _remove_network(command, name, token):
    for attempt in range(2):
        try:
            result = _run(command, ["network", "ls", "--quiet", "--no-trunc",
                                    "--filter", f"label={_LABEL}={token}"],
                          phase="owned network discovery", timeout=10)
            if not result.returncode:
                matches = result.stdout.split()
                if not matches:
                    return
                if len(matches) != 1 or not _ID.fullmatch(matches[0]):
                    break
                ident = matches[0]
                if not _verified_network(_inspect_network(command, ident, 10), ident, name, token, set()):
                    break
                removed = _run(command, ["network", "rm", ident], phase="owned network removal", timeout=10)
                if not removed.returncode:
                    return
        except _DockerTimeout:
            pass
        if attempt == 0:
            time.sleep(1)
    raise OracleDockerError("Oracle Free network cleanup could not be verified.")


def _wait_ready(
    command: list[str], ident: str, name: str, token: str, image_id: str, deadline: float,
    network_id: str, network_name: str,
) -> None:
    health = "unavailable"
    failures = 0
    inspect_timeouts = 0
    while deadline - time.monotonic() > 0.1:
        try:
            info = _json_object(
                _inspect(command, ident, min(30, _remaining(deadline))),
                "Oracle Free stopped before it was ready.",
            )
        except _DockerTimeout:
            # Under cold-start disk load even inspecting the container can
            # stall briefly. A failed probe supplies no readiness evidence.
            inspect_timeouts += 1
            time.sleep(min(2, max(0, deadline - time.monotonic())))
            continue
        host = info.get("HostConfig") or {}
        network = info.get("NetworkSettings") or {}
        if (
            not _has_owner(info, ident, name, token, image_id)
            or host.get("NetworkMode") not in {network_id, network_name}
            or host.get("Dns") != ["127.0.0.1"]
            or host.get("PortBindings")
            or host.get("PublishAllPorts")
            or host.get("Privileged")
            or host.get("Binds")
            or host.get("VolumesFrom")
            or info.get("Mounts")
            or set((network.get("Networks") or {}).keys()) != {network_name}
            or (network["Networks"][network_name] or {}).get("NetworkID") != network_id
            or any((network.get("Ports") or {}).values())
        ):
            raise OracleDockerError("Oracle Free container isolation could not be verified.")
        state = info.get("State") or {}
        health_info = state.get("Health") or {}
        health = health_info.get("Status")
        failures = health_info.get("FailingStreak")
        failures = failures if type(failures) is int else 0
        if not state.get("Running"):
            if state.get("OOMKilled") is True:
                raise OracleDockerError("Oracle Free stopped because Docker ran out of memory.")
            code = state.get("ExitCode")
            suffix = f" (exit code {code})" if type(code) is int else ""
            raise OracleDockerError(f"The Oracle Free container stopped during startup{suffix}.")
        if health == "healthy":
            try:
                bridge = _inspect_network(command, network_id, min(30, _remaining(deadline)))
            except _DockerTimeout:
                inspect_timeouts += 1
                continue
            if not _verified_network(bridge, network_id, network_name, token, {ident}):
                raise OracleDockerError("Oracle Free bridge isolation could not be verified.")
            return
        if health not in {"starting", "unhealthy"}:
            raise OracleDockerError("The Oracle Free container health check is unavailable.")
        # On first boot the official image expands a multiple-GiB prebuilt database.
        # The image health check may fail while this is still progressing and recover
        # later; never issue SQL until the actual container is positively healthy.
        time.sleep(min(2, max(0, deadline - time.monotonic())))
    raise OracleDockerError(
        f"Oracle Free did not become healthy within the startup deadline "
        f"(health={health}, failed checks={failures}, inspection timeouts={inspect_timeouts})."
    )


def _cleanup(
    command: list[str], name: str, token: str, image_id: str, ident: str | None
) -> None:
    # A failed/timed-out run may still have created a container. Find it using only
    # its one-use ownership label, then require an exact name, label and image match.
    for attempt in range(3):
        try:
            found = _run(
                command,
                ["container", "ls", "-aq", "--no-trunc", "--filter", f"label={_LABEL}={token}"],
                phase="owned container discovery",
                timeout=15,
            )
            if found.returncode == 0:
                matches = found.stdout.split()
                if len(matches) == 1 and _ID.fullmatch(matches[0]) and (ident is None or ident == matches[0]):
                    owned_id = matches[0]
                    detail = _inspect(command, owned_id, 10)
                    if detail.returncode == 0:
                        info = _json_object(detail, "Oracle Free container cleanup could not be verified.")
                        if not _has_owner(info, owned_id, name, token, image_id):
                            break
                        removed = _run(
                            command,
                            ["container", "rm", "--force", owned_id],
                            phase="owned container removal",
                            timeout=15,
                        )
                        if removed.returncode == 0:
                            return
                elif matches:
                    break
                elif ident is not None or attempt == 2:
                    return  # Docker --rm may already have removed it.
        except _DockerTimeout:
            pass
        if attempt < 2:
            time.sleep(1)
    raise OracleDockerError("Oracle Free container cleanup could not be verified.")


def _run_sql_script(script: str, *, image: str, startup_timeout_seconds: int = _STARTUP_TIMEOUT_SECONDS,
                    execution_timeout_seconds: int = _SQL_TIMEOUT_SECONDS) -> str:
    """Run trusted analyzer-generated SQL, not arbitrary archive SQL or user scripts.

    The caller must first switch to FREEPDB1 in its script and must SQL-validate all
    material embedded into it. SQL*Plus returns its stdout, excluding the completion
    token. The requested image must be an already-present official Oracle Free
    image reference or image ID. The instance uses its own local internal bridge
    with no address on the host bridge, peer containers or published listener.
    """
    if not isinstance(script, str) or not script.strip() or "\x00" in script:
        raise OracleDockerError("A nonempty Oracle Free validation script is required.")
    if not isinstance(image, str) or not _IMAGE_REF.fullmatch(image):
        raise OracleDockerError("Specify a trusted local Oracle Free image reference or image ID.")
    if any(type(seconds) is not int or seconds <= 0 for seconds in (startup_timeout_seconds, execution_timeout_seconds)):
        raise OracleDockerError("Oracle Free phase timeouts must be positive integers.")

    deadline = time.monotonic() + startup_timeout_seconds
    command = _local_command(deadline)
    image_id = _resolve_image(command, image, deadline)
    token = uuid.uuid4().hex
    name = f"dbcare-oracle-plan-{token}"
    network_name = f"dbcare-oracle-plan-net-{token}"
    ident = None
    failed: BaseException | None = None
    try:
        network_id = _create_network(command, network_name, token, deadline)
        started = _run(
            command,
            [
                "run", "--detach", "--pull=never", "--rm", f"--network={network_id}", "--dns=127.0.0.1",
                "--ipc=private", "--security-opt=no-new-privileges",
                "--shm-size=1g", "--health-interval=15s", "--health-start-period=180s",
                "--health-start-interval=15s",
                "--log-driver=none", "--name", name, "--label", f"{_LABEL}={token}", image_id,
            ],
            phase="isolated container startup",
            timeout=min(30, _remaining(deadline)),
        )
        if started.returncode != 0 or not _ID.fullmatch(started.stdout.strip()):
            raise OracleDockerError("The isolated Oracle Free container could not start.")
        ident = started.stdout.strip()
        _wait_ready(command, ident, name, token, image_id, deadline, network_id, network_name)

        done = f"DBCARE_PLAN_DONE_{token}"
        execution_deadline = time.monotonic() + execution_timeout_seconds
        while True:
            remaining = _remaining(execution_deadline)
            result = _run(
                command,
                ["exec", "-i", ident, "/bin/bash", "-c", _SQLPLUS],
                phase="local SQL*Plus execution",
                timeout=min(execution_timeout_seconds, max(1, round(remaining))),
                input_text=(
                    "WHENEVER OSERROR EXIT FAILURE ROLLBACK\n"
                    "WHENEVER SQLERROR EXIT FAILURE ROLLBACK\n"
                    "SET DEFINE OFF\n"
                    "SET SQLBLANKLINES ON\n"
                    "PROMPT DBCARE_PHASE_CONNECT\n"
                    f"{script.rstrip()}\nPROMPT {done}\nEXIT SUCCESS ROLLBACK\n"
                ),
            )
            lines = result.stdout.splitlines()
            completion = [index for index, line in enumerate(lines) if line.strip() == done]
            code = _SQL_CODE.search(result.stdout) or _SQL_CODE.search(result.stderr)
            phases = [match[1] for line in lines if (match := _PHASE_MARKER.fullmatch(line.strip()))]
            # The image health check can succeed while database recovery still
            # blocks the first DDL. Retry only that failed, unapplied operation.
            if not (result.returncode and not completion and phases and phases[-1] == "TABLESPACE"
                    and code and code[1] == "ORA-01155" and execution_deadline - time.monotonic() > 3):
                break
            time.sleep(2)
        failed_sql = _SQL_ERROR.search(result.stdout) or _SQL_ERROR.search(result.stderr)
        if result.returncode or code or failed_sql or len(completion) != 1:
            detail = f"phase={phases[-1] if phases else 'LOGIN'}, exit={result.returncode}"
            if code:
                detail += f", code={code[1]}"
            elif not completion:
                detail += ", completion marker missing"
            raise OracleDockerError(f"Oracle Free validation SQL did not complete successfully ({detail}).")
        return "\n".join(lines[:completion[0]])

    except BaseException as error:
        failed = error
        raise
    finally:
        cleanup_errors = []
        for cleanup, arguments in (
            (_cleanup, (command, name, token, image_id, ident)),
            (_remove_network, (command, network_name, token)),
        ):
            try:
                cleanup(*arguments)
            except OracleDockerError as cleanup_error:
                cleanup_errors.append(str(cleanup_error))
        if cleanup_errors:
            if failed is None:
                raise OracleDockerError(" ".join(cleanup_errors))
            for message in cleanup_errors:
                failed.add_note(message)

# The MCP endpoint receives dictionary values, never an executable SQL script.
_NAME = re.compile(r"[A-Z][A-Z0-9_$#]{0,127}")
_RELATION = re.compile(r"(?:\bFROM |\bJOIN |, )([A-Z][A-Z0-9_$#]*)\.([A-Z][A-Z0-9_$#]*) (T[1-9][0-9]*)\b")
_BIND = re.compile(r":value_[1-9][0-9]*\b")
_BIND_TOKEN = r":value_[1-9][0-9]*"
_DATE_BOUND = re.compile(
    rf"\b(T\d+)\.([A-Z][A-Z0-9_$#]*) (?:>=|<=|>|<|=) TO_DATE\(TO_CHAR\("
    rf"SYSDATE - ({_BIND_TOKEN}), ({_BIND_TOKEN})\), ({_BIND_TOKEN})\)"
)
_NVL_BOUND = re.compile(
    rf"\b(T\d+)\.([A-Z][A-Z0-9_$#]*) (?:=|<>|!=|>=|<=|<|>) "
    rf"NVL\(({_BIND_TOKEN}), ({_BIND_TOKEN})\)"
)
_WORDS = frozenset("""
    SELECT FROM JOIN INNER LEFT RIGHT FULL CROSS OUTER ON WHERE GROUP BY AND OR NOT AS IS NULL IN
    BETWEEN DISTINCT ALL LIKE HAVING ORDER DESC ASC NULLS FIRST LAST CASE WHEN THEN ELSE END
    SYSDATE CURRENT_DATE CURRENT_TIMESTAMP SYSTIMESTAMP COUNT MIN MAX SUM AVG UPPER LOWER NVL
    COALESCE TO_DATE TO_CHAR TO_NUMBER TRUNC ROUND LENGTH ABS SUBSTR INSTR CAST
""".split())


def _require(condition):
    if not condition:
        raise ValueError("Invalid isolated Oracle plan metadata.")


def _name(value):
    _require(isinstance(value, str) and _NAME.fullmatch(value))
    return value


def _number(value, maximum=10**16):
    _require(type(value) is int and 0 <= value <= maximum)
    return value


def _column(column):
    _require(set(column) <= {"name", "type", "length", "nullable", "ndv", "nulls"})
    name = _name(column["name"])
    kind = column["type"]
    if kind in {"VARCHAR2", "CHAR", "RAW"}:
        size = _number(column.get("length"), 4000 if kind == "VARCHAR2" else 2000)
        _require(size > 0)
        kind = f"{kind}({size})"
    else:
        _require(re.fullmatch(r"NUMBER|FLOAT|INTEGER|DECIMAL|DATE|TIMESTAMP(?:\([0-9]\))?|CLOB|BLOB", kind))
    _require(isinstance(column["nullable"], bool))
    return f'"{name}" {kind}' + ("" if column["nullable"] else " NOT NULL")


def _index(owner, table, index, columns):
    name = _name(index["name"])
    keys = index["keys"]
    _require(isinstance(keys, list) and 1 <= len(keys) <= 32 and len(set(keys)) == len(keys))
    _require(set(keys) <= columns.keys())
    quoted = ", ".join(f'"{_name(key)}"' for key in keys)
    unique = "UNIQUE " if index.get("unique") is True else ""
    return f'CREATE {unique}INDEX "{owner}"."{name}" ON "{owner}"."{table}" ({quoted});'


def _template(text, tables):
    _require(isinstance(text, str) and 0 < len(text) <= 4000 and text.startswith("SELECT "))
    _require(re.fullmatch(r"[ A-Z0-9_$#.,:()=<>!+*/%|\-]+", _BIND.sub("", text)))
    _require(not any(tag in text for tag in ("--", "/*", "*/")))
    names = _RELATION.findall(text)
    aliases = {alias: (owner, table) for owner, table, alias in names}
    _require(len(names) == len(aliases) and set(aliases.values()) == tables.keys())
    # Restrict all references to the reconstructed schema. Quoted literals,
    # numeric literals, source bind names, comments and script delimiters fail.
    body = _RELATION.sub(" ", text)
    for alias, col in re.findall(r"\b(T\d+)\.([A-Z][A-Z0-9_$#]*|\*)", body):
        _require(alias in aliases and (col == "*" or col in tables[aliases[alias]]))
    body = re.sub(r"\bT\d+\.(?:[A-Z][A-Z0-9_$#]*|\*)", " ", _BIND.sub(" ", body))
    _require("." not in body and ":" not in body)
    words = re.findall(r"[A-Z0-9_$#]+", body)
    _require(words.count("SELECT") == 1 and all(w in _WORDS or re.fullmatch(r"A[1-9]\d*", w) for w in words))
    typed_positions = {}
    for date in _DATE_BOUND.finditer(text):
        kind = tables[aliases[date[1]]][date[2]]
        _require(kind == "DATE" or kind.startswith("TIMESTAMP"))
        for group, bind_type in ((3, "NUMBER"), (4, "VARCHAR2(4000)"), (5, "VARCHAR2(4000)")):
            typed_positions[date.start(group)] = bind_type
    for nvl in _NVL_BOUND.finditer(text):
        kind = tables[aliases[nvl[1]]][nvl[2]]
        _require(kind in {"NUMBER", "FLOAT", "INTEGER", "DECIMAL", "CHAR", "VARCHAR2"})
        bind_type = "VARCHAR2(4000)" if kind in {"CHAR", "VARCHAR2"} else "NUMBER"
        typed_positions[nvl.start(3)] = typed_positions[nvl.start(4)] = bind_type
    binds = {}
    for match in _BIND.finditer(text):
        # Oracle EXPLAIN receives unassigned typed placeholders only.
        if match.start() in typed_positions:
            bind_type = typed_positions[match.start()]
            _require(binds.setdefault(match[0], bind_type) == bind_type)
            continue
        context = re.search(r"\b(T\d+)\.([A-Z][A-Z0-9_$#]*) (?:=|<>|!=|>=|<=|<|>|LIKE|BETWEEN|IN) "
                            r"(?:\(?(?::value_\d+(?:, | AND ))*)?$", text[:match.start()])
        _require(context is not None)
        kind = tables[aliases[context[1]]][context[2]]
        if kind in {"NUMBER", "FLOAT", "INTEGER", "DECIMAL"}:
            bind_type = "NUMBER"
        elif kind in {"CHAR", "VARCHAR2"}:
            bind_type = "VARCHAR2(4000)"
        else:
            _require(kind == "DATE" or kind.startswith("TIMESTAMP"))
            bind_type = "VARCHAR2(4000)"
        _require(binds.setdefault(match[0], bind_type) == bind_type)
    return [f"VARIABLE {name[1:]} {kind}" for name, kind in binds.items()]


def _script(payload):
    _require(isinstance(payload, dict) and set(payload) in (
        {"template", "tables", "candidate"}, {"template", "tables", "candidates"}))
    _require(isinstance(payload["tables"], list) and 1 <= len(payload["tables"]) <= 12)
    candidates = payload.get("candidates", [payload.get("candidate")])
    _require(isinstance(candidates, list) and 1 <= len(candidates) <= 2)
    tables, owners, existing = {}, set(), set()
    setup = ["SET ECHO OFF", "SET FEEDBACK OFF", "SET HEADING OFF", "SET PAGESIZE 0",
             "SET LINESIZE 2048", "SET TAB OFF", "ALTER SESSION SET CONTAINER=FREEPDB1;",
             "PROMPT DBCARE_PHASE_PDB", "ALTER SESSION SET NLS_NUMERIC_CHARACTERS='.,';",
             "PROMPT DBCARE_PHASE_TABLESPACE",
             "CREATE TABLESPACE DBC_PLAN_DATA DATAFILE '/opt/oracle/oradata/dbc_plan_data.dbf' "
             "SIZE 16M AUTOEXTEND ON NEXT 16M MAXSIZE 256M;",
             "PROMPT DBCARE_PHASE_SCHEMA"]
    stats = []
    for spec in payload["tables"]:
        _require(set(spec) == {"owner", "name", "columns", "indexes", "rows", "blocks", "width"})
        owner, table = _name(spec["owner"]), _name(spec["name"])
        _require(owner not in {"SYS", "SYSTEM", "PUBLIC", "XDB", "PDBADMIN", "DBSNMP"})
        _require((owner, table) not in tables)
        if owner not in owners:
            setup.append(f'CREATE USER "{owner}" NO AUTHENTICATION DEFAULT TABLESPACE DBC_PLAN_DATA QUOTA 64M ON DBC_PLAN_DATA;')
            owners.add(owner)
        _require(isinstance(spec["columns"], list) and 1 <= len(spec["columns"]) <= 1000)
        declarations = [_column(c) for c in spec["columns"]]
        columns = {c["name"]: c["type"] for c in spec["columns"]}
        _require(len(columns) == len(declarations))
        tables[owner, table] = columns
        setup.append(f'CREATE TABLE "{owner}"."{table}" (' + ",\n".join(declarations) + ");")
        _require(isinstance(spec["indexes"], list) and len(spec["indexes"]) <= 128)
        for index in spec["indexes"]:
            _require(set(index) == {"name", "keys", "unique"})
            setup.append(_index(owner, table, index, columns))
            existing.add((owner, index["name"]))
        rows = _number(spec["rows"])
        blocks = _number(spec["blocks"])
        width = _number(spec["width"])
        _require(rows > 0 and blocks > 0 and width > 0)
        stats.append(f"BEGIN DBMS_STATS.SET_TABLE_STATS('{owner}','{table}',numrows=>{rows},"
                     f"numblks=>{blocks},avgrlen=>{width}); END;\n/")
        for col in spec["columns"]:
            if col.get("ndv") is None:
                continue
            ndv = _number(col["ndv"], rows)
            nulls = _number(col["nulls"], rows) if col.get("nulls") is not None else None
            supplied = "" if nulls is None else f",nullcnt=>{nulls}"
            if ndv:
                stats.append(f"BEGIN DBMS_STATS.SET_COLUMN_STATS('{owner}','{table}','{col['name']}',"
                             f"distcnt=>{ndv}{supplied}); END;\n/")
    create = []
    candidate_tables = set()
    for candidate in candidates:
        _require(set(candidate) == {"owner", "table", "name", "keys"})
        owner, table = candidate["owner"], candidate["table"]
        identity = owner, candidate["name"]
        _require(identity not in existing)
        create.append(_index(owner, table, candidate, tables[owner, table]))
        candidate_tables.add((owner, table))
        existing.add(identity)
    _require(len(candidate_tables) == 1)
    query = payload["template"]
    variables = _template(query, tables)
    statements = [*setup, "PROMPT DBCARE_PHASE_STATS", *stats, *variables,
                  "PROMPT DBCARE_PHASE_BASELINE", f"EXPLAIN PLAN SET STATEMENT_ID='DBCB' FOR {query};",
                  "PROMPT DBCARE_PHASE_CREATE_INDEX", *create,
                  "PROMPT DBCARE_PHASE_CANDIDATE", f"EXPLAIN PLAN SET STATEMENT_ID='DBCA' FOR {query};",
                  "PROMPT DBCARE_PHASE_READ_PLANS",
                  "SELECT 'DBCARE_STEP|' || statement_id || '|' || id || '|' || parent_id || '|' || operation ||"
                  " '|' || options || '|' || object_owner || '|' || object_name || '|' || cost "
                  "FROM PLAN_TABLE WHERE statement_id IN ('DBCB','DBCA') ORDER BY statement_id,id;"]
    script = "\n".join(statements)
    _require(len(script) <= 500000 and all(len(line) < 2400 for line in script.splitlines()))
    return script


def compare(payload: dict) -> dict:
    """Run two estimated plans in a fresh, local, network-isolated Oracle Free container."""
    try:
        script = _script(payload)
    except (ValueError, TypeError, KeyError, AttributeError, IndexError):
        return {"ok": False, "error": "Incomplete or unsafe Oracle plan evidence."}
    try:
        try:
            output = _run_sql_script(script, image=ORACLE_FREE_IMAGE)
        except OracleDockerError as error:
            if "image is not present locally" not in str(error):
                raise
            # Existing installations may have the full Free image only.
            output = _run_sql_script(script, image=f"{_REPOSITORY}:latest")
        result = {"ok": True, "before": [], "after": []}
        for line in output.splitlines():
            if not line.strip().startswith("DBCARE_STEP|"):
                continue
            _, tag, step, parent, op, options, owner, obj, cost = line.strip().split("|")
            phase = {"DBCB": "before", "DBCA": "after"}[tag]
            result[phase].append(dict(id=int(step), parent_id=int(parent) if parent else None,
                                      operation=op, options=options, object_owner=owner, object_name=obj,
                                      cost=int(cost) if cost else None))
        _require(result["before"] and result["after"])
        return result
    except OracleDockerError as error:
        message = str(error)
        if "startup deadline" in message:
            kind = "startup_timeout"
        elif "local SQL*Plus execution" in message and "timed out" in message:
            kind = "execution_timeout"
        elif "out of memory" in message:
            kind = "out_of_memory"
        elif "not present locally" in message:
            kind = "image_unavailable"
        elif "validation SQL did not complete" in message:
            kind = "sql_failed"
        else:
            kind = "docker_failed"
        result = {"ok": False, "error": message, "error_kind": kind}
        if getattr(error, "__notes__", ()):
            result["cleanup_unverified"] = True
        return result
    except (ValueError, KeyError):
        return {"ok": False, "error": "Incomplete Oracle comparison."}
