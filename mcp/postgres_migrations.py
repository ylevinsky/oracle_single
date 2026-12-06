from __future__ import annotations

import re
from typing import Any, Callable

import psycopg2
from psycopg2 import sql


_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_$]{0,62}$")
_RISK_RULES = (
    (re.compile(r"\bDROP\s+(TABLE|SCHEMA|DATABASE|COLUMN)\b", re.I), "destructive_drop"),
    (re.compile(r"\bTRUNCATE\b", re.I), "data_truncation"),
    (re.compile(r"\bALTER\s+TABLE\b", re.I), "table_lock_or_rewrite"),
    (re.compile(r"\bCREATE\s+INDEX\b(?!\s+CONCURRENTLY)", re.I), "index_build_may_block_writes"),
    (re.compile(r"\bCREATE\s+INDEX\s+CONCURRENTLY\b", re.I), "concurrent_index_build_cannot_run_in_transaction"),
    (re.compile(r"\bUPDATE\b|\bDELETE\b", re.I), "data_modification"),
    (re.compile(r"\bSET\s+NOT\s+NULL\b", re.I), "table_scan_or_lock"),
)


def _schema(value: Any) -> str:
    name = str(value or "public")
    if not _IDENT.fullmatch(name):
        raise ValueError("schema must be a simple PostgreSQL identifier")
    return name


def _table(schema: str):
    return sql.SQL("{}.{}").format(sql.Identifier(schema), sql.Identifier("_mcp_schema_versions"))


def _migration_risks(statement: str) -> dict[str, Any]:
    if not statement.strip():
        raise ValueError("migration_sql must not be empty")
    risks = []
    for pattern, code in _RISK_RULES:
        if pattern.search(statement):
            risks.append(code)
    if re.search(r"\bCREATE\s+INDEX\s+CONCURRENTLY\b", statement, re.I):
        transaction_compatible = False
    else:
        transaction_compatible = True
    if re.search(r"\bCASCADE\b", statement, re.I):
        risks.append("cascade_may_affect_dependent_objects")
    if re.search(r"\b(SECURITY\s+DEFINER|COPY\s+.*PROGRAM|\bDO\s+\$)", statement, re.I):
        risks.append("review_privileged_or_dynamic_code")
    return {"risks": sorted(set(risks)), "transaction_compatible": transaction_compatible,
            "statement_count_hint": statement.count(";") + (0 if statement.rstrip().endswith(";") else 1),
            "note": "Static text checks only; inspect the migration and test it against a representative database before applying."}


def _ensure_table(cursor, schema: str) -> None:
    cursor.execute(sql.SQL("CREATE TABLE IF NOT EXISTS {} ("
        "id bigserial PRIMARY KEY, version text NOT NULL UNIQUE, migration_sql text NOT NULL,"
        "description text, applied_by text, source_system text, rollback_sql text,"
        "status text NOT NULL DEFAULT 'applied' CHECK (status IN ('applied','rolled_back'))," 
        "applied_at timestamptz NOT NULL DEFAULT now(), rolled_back_at timestamptz)"
        ).format(_table(schema)))


def run(name: str, args: dict[str, Any], connect: Callable[[], Any]) -> dict[str, Any]:
    schema = _schema(args.get("schema", "public"))
    table = _table(schema)

    if name == "migration_risks":
        return _migration_risks(str(args.get("migration_sql", args.get("sql", ""))))

    if name == "migration_init":
        with connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(schema)))
                _ensure_table(cursor, schema)
        return {"initialized": True, "schema": schema, "table": "_mcp_schema_versions"}

    if name == "migration_apply":
        version = str(args["version"])
        statement = str(args["migration_sql"])
        risk = _migration_risks(statement)
        if not risk["transaction_compatible"]:
            raise ValueError("migration contains CREATE INDEX CONCURRENTLY, which cannot run in this transaction")
        with connect() as connection:
            with connection.cursor() as cursor:
                _ensure_table(cursor, schema)
                cursor.execute(sql.SQL("SELECT id FROM {} WHERE version=%s").format(table), (version,))
                if cursor.fetchone():
                    raise ValueError(f"migration version {version!r} is already registered")
                cursor.execute(statement)
                cursor.execute(sql.SQL("INSERT INTO {} (version,migration_sql,description,applied_by,source_system,rollback_sql) "
                    "VALUES (%s,%s,%s,%s,%s,%s) RETURNING id").format(table),
                    (version, statement, args.get("description"), args.get("applied_by"), args.get("source_system"), args.get("rollback_sql")))
                migration_id = cursor.fetchone()[0]
        return {"applied": True, "id": migration_id, "version": version, "risk_assessment": risk}

    if name == "migration_record":
        with connect() as connection:
            with connection.cursor() as cursor:
                _ensure_table(cursor, schema)
                cursor.execute(sql.SQL("INSERT INTO {} (version,migration_sql,description,applied_by,source_system,rollback_sql) "
                    "VALUES (%s,%s,%s,%s,%s,%s) RETURNING id").format(table),
                    (str(args["version"]), str(args["migration_sql"]), args.get("description"), args.get("applied_by"),
                     args.get("source_system"), args.get("rollback_sql")))
                migration_id = cursor.fetchone()[0]
        return {"recorded": True, "id": migration_id, "version": str(args["version"]), "sql_executed": False}

    if name == "migration_history":
        limit = max(1, min(int(args.get("limit", 50)), 500))
        offset = max(0, int(args.get("offset", 0)))
        filters = []
        params: list[Any] = []
        if args.get("status"):
            filters.append("status=%s"); params.append(str(args["status"]))
        if args.get("source_system"):
            filters.append("source_system=%s"); params.append(str(args["source_system"]))
        where = sql.SQL(" WHERE ") + sql.SQL(" AND ").join(map(sql.SQL, filters)) if filters else sql.SQL("")
        with connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL("SELECT id,version,description,applied_by,source_system,status,applied_at,rolled_back_at "
                    "FROM {}{}").format(table, where) + sql.SQL(" ORDER BY id DESC LIMIT %s OFFSET %s"), (*params, limit, offset))
                columns = [d.name for d in cursor.description]
                rows = [dict(zip(columns,row)) for row in cursor.fetchall()]
                cursor.execute(sql.SQL("SELECT count(*) FROM {}{}").format(table, where), params)
                total = cursor.fetchone()[0]
        return {"schema": schema, "migrations": rows, "total": total, "limit": limit, "offset": offset}

    if name == "migration_status":
        with connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT EXISTS(SELECT 1 FROM information_schema.tables WHERE table_schema=%s AND table_name='_mcp_schema_versions')", (schema,))
                if not cursor.fetchone()[0]:
                    return {"initialized": False, "schema": schema, "counts": {}}
                cursor.execute(sql.SQL("SELECT status,count(*) FROM {} GROUP BY status ORDER BY status").format(table))
                counts = {status: count for status, count in cursor.fetchall()}
                cursor.execute(sql.SQL("SELECT count(*) FROM {}").format(table))
                total = cursor.fetchone()[0]
        return {"initialized": True, "schema": schema, "counts": counts, "total": total}

    if name == "migration_rollback":
        if args.get("id") is None and not args.get("version"):
            raise ValueError("id or version is required")
        with connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL("SELECT id,version,rollback_sql,status FROM {} WHERE "
                    "(%s IS NULL OR id=%s) AND (%s IS NULL OR version=%s) ORDER BY id DESC LIMIT 1").format(table),
                    (args.get("id"), args.get("id"), args.get("version"), args.get("version")))
                row = cursor.fetchone()
                if not row:
                    raise ValueError("registered migration was not found")
                migration_id, version, rollback_sql, status = row
                if status != "applied":
                    raise ValueError("migration is not currently applied")
                if not rollback_sql:
                    raise ValueError("migration has no registered rollback_sql")
                if args.get("dry_run", True):
                    return {"dry_run": True, "id": migration_id, "version": version,
                            "risk_assessment": _migration_risks(rollback_sql), "rollback_sql_returned": False}
                risk = _migration_risks(rollback_sql)
                if not risk["transaction_compatible"]:
                    raise ValueError("rollback contains CREATE INDEX CONCURRENTLY and cannot run in this transaction")
                cursor.execute(rollback_sql)
                cursor.execute(sql.SQL("UPDATE {} SET status='rolled_back',rolled_back_at=now() WHERE id=%s").format(table), (migration_id,))
        return {"rolled_back": True, "id": migration_id, "version": version, "risk_assessment": risk}

    raise NotImplementedError(name)
