from __future__ import annotations

import re
from typing import Any


_FORBIDDEN = re.compile(r"\b(INSERT|UPDATE|DELETE|MERGE|CALL|COPY|CREATE|ALTER|DROP|TRUNCATE|GRANT|REVOKE|VACUUM|ANALYZE|REFRESH|SET|RESET|DO|DISCARD|LOCK|PREPARE|EXECUTE)\b",re.I)
_SIDE_EFFECT_FUNCTIONS = re.compile(r"\b(nextval|setval|pg_terminate_backend|pg_cancel_backend|dblink_exec|lo_import|lo_export|pg_read_file|pg_write_file)\s*\(",re.I)


def _readonly_sql(value: str) -> str:
    sql=value.strip()
    if not sql or len(sql)>100_000 or "\x00" in sql:
        raise ValueError("sql must contain 1 to 100000 characters without NUL bytes")
    if sql.endswith(";"):
        sql=sql[:-1].rstrip()
    if ";" in sql or "--" in sql or "/*" in sql or "*/" in sql:
        raise ValueError("sql must be one statement without comments or embedded semicolons")
    scrubbed=re.sub(r"'(?:''|[^'])*'","''",sql)
    scrubbed=re.sub(r"\$([A-Za-z_][A-Za-z0-9_]*)?\$.*?\$\1?\$","''",scrubbed,flags=re.S)
    if not re.match(r"(?is)^\s*(SELECT|WITH|SHOW|EXPLAIN)\b",scrubbed):
        raise ValueError("Only SELECT, WITH, SHOW, and EXPLAIN statements are allowed")
    if _FORBIDDEN.search(scrubbed) or _SIDE_EFFECT_FUNCTIONS.search(scrubbed):
        raise ValueError("sql contains a write operation or known side-effect function")
    return sql


def sdm_readonly_query(args: dict[str,Any]) -> dict[str,Any]:
    resource=str(args.get("resource") or "").strip()
    if not resource or len(resource)>128 or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_. -]{0,127}",resource):
        raise ValueError("resource must be a simple StrongDM resource name")
    max_rows=args.get("max_rows",200)
    if isinstance(max_rows,bool) or not isinstance(max_rows,int) or not 1<=max_rows<=5000:
        raise ValueError("max_rows must be an integer from 1 to 5000")
    timeout=args.get("statement_timeout_ms",60000)
    if isinstance(timeout,bool) or not isinstance(timeout,int) or not 100<=timeout<=300000:
        raise ValueError("statement_timeout_ms must be an integer from 100 to 300000")
    try:
        from sdm_pool_hotspots_tools import _connection_map
        config_path,resources=_connection_map()
    except (RuntimeError,ValueError) as exc:
        return {"available":False,"resource":resource,"reason":str(exc)}
    metadata=resources.get(resource)
    if metadata is None:
        return {"available":False,"resource":resource,"reason":"StrongDM resource is not present in the configured connection map"}
    sql_text=""
    if bool(args.get("list_databases",False)):
        sql_text="SELECT datname FROM pg_database WHERE datallowconn AND NOT datistemplate ORDER BY datname"
    elif args.get("sql") is not None:
        sql_text=_readonly_sql(str(args.get("sql")))
    else:
        raise ValueError("sql is required unless list_databases=true")
    dbname=str(args.get("dbname") or "").strip()
    if dbname and (len(dbname)>128 or not re.fullmatch(r"[A-Za-z0-9_.-]+",dbname)):
        raise ValueError("dbname must be a simple PostgreSQL database name")
    plan={"resource":resource,"connection":metadata["connection"],"dbname":dbname or None,
          "list_databases":bool(args.get("list_databases",False)),
          "sql_length":len(sql_text),"max_rows":max_rows,"statement_timeout_ms":timeout}
    if not bool(args.get("connect",True)):
        return {"available":True,"connected":False,"plan":plan}
    try:
        import json
        registry=json.loads(config_path.read_text(encoding="utf-8"))
        record=dict(registry["connections"][metadata["connection"]])
        if dbname: record["database"]=dbname
        required=("engine","host","port","database","username","password")
        if any(record.get(key) in (None,"") for key in required):
            return {"available":False,"connected":False,"resource":resource,"reason":"Saved PostgreSQL connection is incomplete"}
        if str(record["engine"]).casefold() not in {"postgres","postgresql"}:
            return {"available":False,"connected":False,"resource":resource,"reason":"Saved connection is not PostgreSQL"}
        from analyze_parallel_remote_tools import _connect
        with _connect(record,30) as connection:
            connection.set_session(readonly=True,autocommit=False)
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config('statement_timeout', %s, true)",(f"{timeout}ms",))
                cursor.execute(sql_text)
                columns=[item.name for item in cursor.description] if cursor.description else []
                rows=cursor.fetchmany(max_rows+1) if cursor.description else []
                truncated=len(rows)>max_rows
                rows=rows[:max_rows]
        return {"available":True,"connected":True,"resource":resource,
                "database":record["database"],"columns":columns,
                "rows":[{column:value for column,value in zip(columns,row)} for row in rows],
                "row_count":len(rows),"truncated":truncated}
    except Exception as exc:
        return {"available":False,"connected":False,"resource":resource,
                "reason":f"Read-only PostgreSQL query failed ({type(exc).__name__})"}
