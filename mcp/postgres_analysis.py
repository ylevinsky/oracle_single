from __future__ import annotations

import hashlib
import json
import re
import time
from collections import deque
from typing import Any, Callable


def _plan_nodes(plan: Any) -> list[dict[str, Any]]:
    if isinstance(plan, list):
        return [node for item in plan for node in _plan_nodes(item)]
    if not isinstance(plan, dict):
        return []
    if "Plan" in plan:
        return _plan_nodes(plan["Plan"])
    nodes = [plan]
    for child in plan.get("Plans", []):
        nodes.extend(_plan_nodes(child))
    return nodes


def _parse_plan(value: Any) -> Any:
    if isinstance(value, str):
        value = json.loads(value)
    if isinstance(value, (list, dict)):
        return value
    raise ValueError("plan_json must contain a PostgreSQL JSON plan")


def _plan_summary(plan: Any) -> dict[str, Any]:
    nodes = _plan_nodes(plan)
    details = []
    for node in nodes:
        actual = node.get("Actual Rows")
        estimate = node.get("Plan Rows")
        ratio = None
        if actual is not None and estimate not in (None, 0):
            ratio = round(float(actual) / float(estimate), 3)
        details.append({
            "node_type": node.get("Node Type"),
            "relation": node.get("Relation Name"),
            "schema": node.get("Schema"),
            "join_type": node.get("Join Type"),
            "plan_rows": estimate,
            "actual_rows": actual,
            "row_estimate_ratio": ratio,
            "total_cost": node.get("Total Cost"),
            "actual_total_time_ms": node.get("Actual Total Time"),
            "shared_read_blocks": node.get("Shared Read Blocks"),
            "workers_planned": node.get("Workers Planned"),
            "workers_launched": node.get("Workers Launched"),
            "filter": node.get("Filter"),
            "index_condition": node.get("Index Cond"),
        })
    return {
        "node_count": len(nodes),
        "sequential_scans": [x for x in details if x["node_type"] == "Seq Scan"],
        "joins": [x for x in details if x["join_type"]],
        "estimate_mismatches": [x for x in details if x["row_estimate_ratio"] is not None and (x["row_estimate_ratio"] >= 10 or x["row_estimate_ratio"] <= 0.1)],
        "nodes": details,
    }


def _explain(query: str, connect: Callable[[], Any], analyze: bool = False, buffers: bool = False, output_format: str = "json", timeout_ms: int | None = None) -> Any:
    from postgres_tools import _readonly, validate_readonly_sql

    statement = validate_readonly_sql(query)
    output_format = output_format.lower()
    if output_format not in {"json", "text"}:
        raise ValueError("format must be json or text")
    options = "FORMAT " + output_format.upper() + ", ANALYZE " + ("true" if analyze else "false")
    if buffers:
        options += ", BUFFERS true"
    with connect() as connection:
        _readonly(connection, timeout_ms or (30000 if analyze else 60000))
        with connection.cursor() as cursor:
            cursor.execute("EXPLAIN (" + options + ") " + statement)
            row = cursor.fetchone()
    return row[0] if row else None


def _query_list(value: Any, limit: int = 10) -> list[str]:
    if isinstance(value, str):
        queries = [value]
    elif isinstance(value, list) and all(isinstance(item, str) for item in value):
        queries = value
    else:
        raise ValueError("queries must be SQL text or an array of SQL strings")
    queries = [item.strip() for item in queries if item.strip()]
    if not queries:
        raise ValueError("provide at least one non-empty SQL query")
    if len(queries) > limit:
        raise ValueError(f"at most {limit} queries are supported per call")
    return queries


def _plan_total_cost(plan: Any) -> float:
    nodes = _plan_summary(plan)["nodes"]
    if not nodes or nodes[0].get("total_cost") is None:
        raise RuntimeError("EXPLAIN did not return a root plan cost")
    return float(nodes[0]["total_cost"])


def _simulate_index_candidates(
    query: str,
    candidates: list[str],
    connect: Callable[[], Any],
    min_improvement_pct: float,
    max_candidates: int,
    max_runtime_seconds: int = 30,
    max_index_size_mb: int | None = None,
) -> dict[str, Any]:
    from postgres_tools import _explain_with_hypopg

    query = query.strip()
    if not query:
        raise ValueError("sql is required to simulate candidate indexes")
    selected = candidates[: max(1, min(int(max_candidates), 100))]
    if not selected:
        raise ValueError("at least one candidate index definition is required")
    runtime_budget = max(1, min(int(max_runtime_seconds), 300))
    deadline = time.monotonic() + runtime_budget
    baseline = _plan_total_cost(_explain(query, connect, timeout_ms=runtime_budget * 1000))
    results = []
    for definition in selected:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        timeout_ms = max(1000, min(300000, int(remaining * 1000)))
        with connect() as connection:
            plan, names, sizes = _explain_with_hypopg(
                connection, query, [definition], False, False, "json", timeout_ms
            )
        estimated_size = sizes[0] if sizes else 0
        if max_index_size_mb is not None and estimated_size > max(0, max_index_size_mb) * 1024 * 1024:
            results.append({
                "definition": definition,
                "hypothetical_name": names[0] if names else None,
                "estimated_index_size_bytes": estimated_size,
                "baseline_cost": baseline,
                "estimated_cost": None,
                "estimated_improvement_pct": None,
                "meets_threshold": False,
                "meets_size_limit": False,
            })
            continue
        estimated_cost = _plan_total_cost(plan)
        improvement = 100.0 * (baseline - estimated_cost) / max(baseline, 0.000001)
        results.append({
            "definition": definition,
            "hypothetical_name": names[0] if names else None,
            "baseline_cost": baseline,
            "estimated_cost": estimated_cost,
            "estimated_index_size_bytes": estimated_size,
            "estimated_improvement_pct": round(improvement, 2),
            "meets_threshold": improvement >= min_improvement_pct,
            "meets_size_limit": True,
        })
    return {
        "method": "hypopg",
        "simulated": len(results),
        "returned": sum(item["meets_threshold"] for item in results),
        "skipped_due_to_time_budget": len(selected) - len(results),
        "min_improvement_pct": min_improvement_pct,
        "results": [item for item in results if item["meets_threshold"]],
        "evaluations": results,
        "note": "Each candidate was planned in isolation with a session-local HypoPG index; no index DDL was persisted.",
    }


def _candidate_indexes_from_scans(
    scans: list[dict[str, Any]], connect: Callable[[], Any], limit: int = 20
) -> list[str]:
    from psycopg2 import sql
    from postgres_tools import _readonly

    candidates: list[str] = []
    seen: set[tuple[str, str, str]] = set()
    with connect() as connection:
        _readonly(connection)
        with connection.cursor() as cursor:
            for scan in scans:
                schema = str(scan.get("schema") or "public")
                table = str(scan.get("relation") or "")
                expression = scan.get("filter")
                if not table or not isinstance(expression, str):
                    continue
                expression = re.sub(r"'(?:''|[^'])*'", " ", expression)
                mentioned = {first or second for first, second in re.findall(
                    r'"((?:[^"]|"")*)"|\b([A-Za-z_][A-Za-z0-9_$]*)\b', expression
                )}
                cursor.execute(
                    "SELECT a.attname FROM pg_attribute a "
                    "JOIN pg_class c ON c.oid=a.attrelid "
                    "JOIN pg_namespace n ON n.oid=c.relnamespace "
                    "WHERE n.nspname=%s AND c.relname=%s AND a.attnum>0 AND NOT a.attisdropped",
                    (schema, table),
                )
                columns = {str(row[0]) for row in cursor.fetchall()}
                matched = [column for column in columns if column.casefold() in {item.replace('"', '').casefold() for item in mentioned}]
                for column in sorted(matched):
                    key = (schema, table, column)
                    if key in seen:
                        continue
                    seen.add(key)
                    definition = sql.SQL("CREATE INDEX ON {}.{} ({})").format(
                        sql.Identifier(schema), sql.Identifier(table), sql.Identifier(column)
                    ).as_string(connection)
                    candidates.append(definition)
                    if len(candidates) >= limit:
                        return candidates
    return candidates


def _filter_large_table_scans(
    findings: list[dict[str, Any]], connect: Callable[[], Any], minimum_bytes: int
) -> list[dict[str, Any]]:
    from postgres_tools import _readonly

    minimum_bytes = max(0, int(minimum_bytes))
    with connect() as connection:
        _readonly(connection)
        with connection.cursor() as cursor:
            selected = []
            for item in findings:
                large_scans = []
                for scan in item.get("sequential_scans", []):
                    relation = scan.get("relation")
                    if not relation:
                        continue
                    schema = scan.get("schema") or "public"
                    cursor.execute(
                        "SELECT pg_total_relation_size(to_regclass(format('%I.%I',%s,%s)))",
                        (schema, relation),
                    )
                    row = cursor.fetchone()
                    size = int(row[0]) if row and row[0] is not None else 0
                    scan["table_bytes"] = size
                    if size >= minimum_bytes:
                        large_scans.append(scan)
                if large_scans:
                    item["sequential_scans"] = large_scans
                    selected.append(item)
    return selected


def _pg_statements_window(connect: Callable[[], Any], range_days: float) -> dict[str, Any]:
    from postgres_tools import _readonly

    try:
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT stats_reset,extract(epoch FROM (now()-stats_reset))/86400.0 "
                    "FROM pg_stat_statements_info"
                )
                row = cursor.fetchone()
        if not row:
            return {"available": False, "reason": "statistics reset metadata is empty"}
        reset_at = row[0]
        days = float(row[1]) if row[1] is not None else None
        return {
            "available": True,
            "stats_reset_at": reset_at.isoformat() if hasattr(reset_at, "isoformat") else str(reset_at),
            "days_since_reset": round(days, 2) if days is not None else None,
            "reset_within_requested_range": days is not None and days <= range_days,
            "exact_range_available": False,
        }
    except Exception as exc:
        return {"available": False, "reason": f"{type(exc).__name__}: statistics reset metadata unavailable"}


def _quote_ident(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def _schema_info(args: dict[str, Any], connect: Callable[[], Any]) -> dict[str, Any]:
    from postgres_tools import _readonly, _rows

    schema = args.get("schema_name")
    table = args.get("table_name")
    vector_only = bool(args.get("vector_tables_only", False))
    compact = bool(args.get("compact", False))
    with connect() as connection:
        _readonly(connection)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT n.nspname AS schema,c.relname AS table,c.relkind AS kind, "
                "pg_get_userbyid(c.relowner) AS owner,pg_total_relation_size(c.oid) AS total_bytes, "
                "obj_description(c.oid,'pg_class') AS description "
                "FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                "WHERE c.relkind IN ('r','p','v','m','f') AND n.nspname NOT IN ('pg_catalog','information_schema') "
                "AND (%s IS NULL OR n.nspname=%s) AND (%s IS NULL OR c.relname=%s) "
                "AND (NOT %s OR EXISTS (SELECT 1 FROM pg_attribute a WHERE a.attrelid=c.oid AND a.attnum>0 "
                "AND NOT a.attisdropped AND a.atttypid IN (SELECT oid FROM pg_type WHERE typname='vector'))) "
                "ORDER BY n.nspname,c.relname LIMIT 2000",
                (schema, schema, table, table, vector_only),
            )
            relations, _ = _rows(cursor, 2000)
            if not compact:
                cursor.execute(
                    "SELECT n.nspname AS schema,c.relname AS table,a.attname AS column, "
                    "format_type(a.atttypid,a.atttypmod) AS data_type,NOT a.attnotnull AS nullable, "
                    "pg_get_expr(d.adbin,d.adrelid) AS default "
                    "FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid JOIN pg_namespace n ON n.oid=c.relnamespace "
                    "LEFT JOIN pg_attrdef d ON d.adrelid=a.attrelid AND d.adnum=a.attnum "
                    "WHERE a.attnum>0 AND NOT a.attisdropped AND (%s IS NULL OR n.nspname=%s) "
                    "AND (%s IS NULL OR c.relname=%s) AND c.relkind IN ('r','p','v','m','f') "
                    "AND n.nspname NOT IN ('pg_catalog','information_schema') ORDER BY n.nspname,c.relname,a.attnum LIMIT 20000",
                    (schema, schema, table, table),
                )
                columns, columns_truncated = _rows(cursor, 20000)
            else:
                columns, columns_truncated = [], False
            cursor.execute(
                "SELECT n.nspname AS schema,c.relname AS table,con.conname AS constraint,con.contype AS type, "
                "pg_get_constraintdef(con.oid,true) AS definition FROM pg_constraint con "
                "JOIN pg_class c ON c.oid=con.conrelid JOIN pg_namespace n ON n.oid=c.relnamespace "
                "WHERE (%s IS NULL OR n.nspname=%s) AND (%s IS NULL OR c.relname=%s) "
                "AND n.nspname NOT IN ('pg_catalog','information_schema') ORDER BY n.nspname,c.relname,con.conname LIMIT 10000",
                (schema, schema, table, table),
            )
            constraints, constraints_truncated = _rows(cursor, 10000)
    return {"relations": relations, "columns": columns, "constraints": constraints, "compact": compact,
            "truncated": {"columns": columns_truncated, "constraints": constraints_truncated}}


def _schema_diagram(schema: str, connect: Callable[[], Any]) -> dict[str, Any]:
    from postgres_tools import _readonly, _rows

    with connect() as connection:
        _readonly(connection)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT c.relname AS table, con.conname AS constraint, p.relname AS referenced_table "
                "FROM pg_constraint con JOIN pg_class c ON c.oid=con.conrelid "
                "JOIN pg_namespace n ON n.oid=c.relnamespace JOIN pg_class p ON p.oid=con.confrelid "
                "WHERE con.contype='f' AND n.nspname=%s ORDER BY c.relname,con.conname LIMIT 5000",
                (schema,),
            )
            edges, edge_truncated = _rows(cursor, 5000)
            cursor.execute(
                "SELECT c.relname AS table FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                "WHERE c.relkind IN ('r','p','v','m') AND n.nspname=%s ORDER BY c.relname LIMIT 5000",
                (schema,),
            )
            relations, relation_truncated = _rows(cursor, 5000)
    ids = {}
    lines = ["erDiagram"]
    for relation in relations:
        table = str(relation["table"])
        safe = re.sub(r"[^A-Za-z0-9_]", "_", table)
        if not safe or safe[0].isdigit():
            safe = "t_" + safe
        ids[table] = safe
        lines.append(f"    %% {safe} = {_quote_ident(schema)}.{_quote_ident(table)}")
    for edge in edges:
        child, parent = edge["table"], edge["referenced_table"]
        if child in ids and parent in ids:
            label = re.sub(r"[^A-Za-z0-9_ ]", "_", str(edge["constraint"]))[:60]
            lines.append(f'    {ids[parent]} ||--o{{ {ids[child]} : "{label}"')
    return {"schema": schema, "format": "mermaid-er", "diagram": "\n".join(lines),
            "relation_count": len(relations), "foreign_key_count": len(edges),
            "truncated": edge_truncated or relation_truncated}


def _schema_snapshot(args: dict[str, Any], connect: Callable[[], Any]) -> dict[str, Any]:
    from postgres_tools import _readonly, _rows

    schema = args.get("schema")
    compact = bool(args.get("compact", True))
    limit = max(1, min(int(args.get("limit", 100)), 1000))
    with connect() as connection:
        _readonly(connection)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT n.nspname AS schema,c.relname AS table,c.relkind AS kind, "
                "pg_total_relation_size(c.oid) AS total_bytes "
                "FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                "WHERE c.relkind IN ('r','p','v','m','f') AND n.nspname NOT IN ('pg_catalog','information_schema') "
                "AND (%s IS NULL OR n.nspname=%s) ORDER BY n.nspname,c.relname LIMIT %s",
                (schema, schema, limit),
            )
            relations, relations_truncated = _rows(cursor, limit)
            cursor.execute(
                "SELECT schemaname AS schema,tablename AS table,indexname AS index,indexdef AS definition "
                "FROM pg_indexes WHERE schemaname NOT IN ('pg_catalog','information_schema') "
                "AND (%s IS NULL OR schemaname=%s) ORDER BY schemaname,tablename,indexname LIMIT %s",
                (schema, schema, limit * 10),
            )
            indexes, indexes_truncated = _rows(cursor, limit * 10)
            cursor.execute(
                "SELECT n.nspname AS schema,c.relname AS table,k.conname AS constraint,k.contype AS type, "
                "pg_get_constraintdef(k.oid,true) AS definition FROM pg_constraint k "
                "JOIN pg_class c ON c.oid=k.conrelid JOIN pg_namespace n ON n.oid=c.relnamespace "
                "WHERE n.nspname NOT IN ('pg_catalog','information_schema') AND (%s IS NULL OR n.nspname=%s) "
                "ORDER BY n.nspname,c.relname,k.conname LIMIT %s",
                (schema, schema, limit * 10),
            )
            constraints, constraints_truncated = _rows(cursor, limit * 10)
            cursor.execute("SELECT extname AS extension,extversion AS version FROM pg_extension ORDER BY extname")
            extensions, _ = _rows(cursor, 1000)
    result = {"schema": schema, "relations": relations, "extensions": extensions,
              "truncated": {"relations": relations_truncated, "indexes": indexes_truncated, "constraints": constraints_truncated}}
    if compact:
        result["indexes"] = [{key: value for key, value in row.items() if key != "definition"} for row in indexes]
        result["constraints"] = [{key: value for key, value in row.items() if key != "definition"} for row in constraints]
    else:
        result["indexes"] = indexes
        result["constraints"] = constraints
    return result


def _find_seq_scan_queries(args: dict[str, Any], connect: Callable[[], Any]) -> dict[str, Any]:
    from postgres_tools import _simple_query

    limit = max(1, min(int(args.get("limit", 20)), 100))
    candidate_limit = max(limit, min(int(args.get("candidates", limit * 3)), 300))
    min_calls = max(0, int(args.get("min_calls", 0)))
    order_sql = {"total": "total_exec_time", "mean": "mean_exec_time",
                 "resources": "shared_blks_read+shared_blks_hit+temp_blks_read+temp_blks_written"}.get(args.get("sort_by", "total"))
    if not order_sql:
        raise ValueError("sort_by must be total, mean, or resources")
    query = """SELECT queryid,calls,total_exec_time,mean_exec_time,shared_blks_read,shared_blks_hit,
                      temp_blks_read,temp_blks_written,left(query,4000) AS query
               FROM pg_stat_statements WHERE calls >= %s AND
                 (lower(ltrim(query)) LIKE 'select%%' OR lower(ltrim(query)) LIKE 'with%%')
                 AND (%s IS NULL OR queryid=ANY(%s))
               ORDER BY """ + order_sql + " DESC LIMIT %s"
    queryids = args.get("queryids") or None
    result = _simple_query(query, (min_calls, queryids, queryids, candidate_limit), connect, candidate_limit, "candidates", optional=True)
    if not result.get("candidates"):
        return {**result, "sequential_scan_queries": [], "note": result.get("reason", "No statement candidates were available.")}
    if not args.get("explain_queries", True):
        return {"candidates": result["candidates"][:limit], "sequential_scan_queries": [],
                "plans_analyzed": False, "note": "Query-level scan types require EXPLAIN; pg_stat_statements alone does not retain plans."}
    schema = args.get("schema")
    max_runtime = max(1, min(int(args.get("max_runtime_seconds", 30)), 300))
    deadline = time.monotonic() + max_runtime
    findings = []
    skipped = []
    for item in result["candidates"]:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            skipped.append({"reason": "analysis time budget reached"})
            break
        statement = item["query"]
        try:
            timeout_ms = max(1000, min(60000, int(remaining * 1000)))
            parameter_bindings = None
            if re.search(r"\$\d+", statement):
                plan, parameter_bindings = _explain_with_pg_stats_parameters(statement, connect, timeout_ms)
            else:
                plan = _explain(statement, connect, timeout_ms=timeout_ms)
            summary = _plan_summary(plan)
            scans = [row for row in summary["sequential_scans"] if not schema or row.get("schema") == schema]
            if scans:
                if parameter_bindings:
                    for scan in scans:
                        if isinstance(scan.get("filter"), str):
                            filter_text = re.sub(r"'(?:''|[^'])*'", "'[sampled parameter]'", scan["filter"])
                            scan["filter"] = re.sub(
                                r"(?<![\w.])[-+]?\d+(?:\.\d+)?(?![\w.])",
                                "[sampled parameter]", filter_text,
                            )
                findings.append({**item, "sequential_scans": scans,
                                 **({"parameter_bindings": parameter_bindings} if parameter_bindings else {})})
                if len(findings) >= limit:
                    break
        except Exception as exc:
            skipped.append({"queryid": item["queryid"], "reason": type(exc).__name__})
    return {"sequential_scan_queries": findings, "skipped": skipped, "candidate_count": len(result["candidates"]),
            "plans_analyzed": True, "truncated": result.get("truncated", False)}


def _explain_with_pg_stats_parameters(
    statement: str, connect: Callable[[], Any], timeout_ms: int
) -> tuple[Any, list[dict[str, Any]]]:
    from postgres_tools import _readonly, _without_literals_and_comments, validate_readonly_sql

    statement = validate_readonly_sql(statement)
    masked = _without_literals_and_comments(statement)
    columns_by_parameter: dict[int, list[tuple[str, str]]] = {}
    predicate = re.compile(
        r'(?P<column>"(?:[^"]|"")*"|[A-Za-z_][A-Za-z0-9_$]*)\s*'
        r'(?P<operator><=|>=|<>|=|<|>|ILIKE|LIKE)\s*\$(?P<position>[1-9][0-9]*)',
        re.IGNORECASE,
    )
    for match in predicate.finditer(masked):
        column = match.group("column").strip('"').replace('""', '"')
        position = int(match.group("position"))
        columns_by_parameter.setdefault(position, []).append((column, match.group("operator").upper()))
    highest_parameter = max((int(value) for value in re.findall(r"\$(\d+)", masked)), default=0)
    if highest_parameter < 1:
        raise ValueError("parameterized query did not contain a bind parameter")

    with connect() as connection:
        _readonly(connection, timeout_ms)
        with connection.cursor() as cursor:
            cursor.execute("PREPARE codex_stats_scan AS " + statement)
            try:
                cursor.execute("SELECT parameter_types FROM pg_prepared_statements WHERE name=%s", ("codex_stats_scan",))
                prepared = cursor.fetchone()
                if not prepared:
                    raise RuntimeError("PostgreSQL did not expose the prepared query parameter types")
                parameter_types = [str(value) for value in prepared[0]]
                if len(parameter_types) < highest_parameter:
                    raise RuntimeError("PostgreSQL inferred fewer parameter types than the query references")
                literals: list[str] = []
                binding_info: list[dict[str, Any]] = []
                for position, parameter_type in enumerate(parameter_types, start=1):
                    references = columns_by_parameter.get(position, [])
                    use_common_value = any(operator in {"=", "<>", "LIKE", "ILIKE"} for _, operator in references)
                    literal = None
                    source = "no matching pg_stats sample; NULL used"
                    if references:
                        column_names = list(dict.fromkeys(column for column, _ in references))
                        if use_common_value:
                            sample_sql = (
                                "SELECT quote_nullable(most_common_vals[1]) FROM pg_stats "
                                "WHERE attname=ANY(%s::text[]) AND data_type=%s AND most_common_vals IS NOT NULL "
                                "ORDER BY schemaname, tablename LIMIT 1"
                            )
                            sample_source = "most_common_value"
                        else:
                            sample_sql = (
                                "SELECT quote_nullable(histogram_bounds[(array_lower(histogram_bounds,1)+"
                                "array_upper(histogram_bounds,1))/2]) FROM pg_stats "
                                "WHERE attname=ANY(%s::text[]) AND data_type=%s AND histogram_bounds IS NOT NULL "
                                "ORDER BY schemaname, tablename LIMIT 1"
                            )
                            sample_source = "histogram_midpoint"
                        cursor.execute(sample_sql, (column_names, parameter_type))
                        sample = cursor.fetchone()
                        if sample and sample[0] is not None:
                            literal = str(sample[0])
                            source = f"pg_stats_{sample_source}"
                    literals.append(literal or "NULL")
                    binding_info.append({"position": position, "type": parameter_type, "source": source})
                cursor.execute(
                    "EXPLAIN (FORMAT JSON) EXECUTE codex_stats_scan(" + ",".join(literals) + ")"
                )
                row = cursor.fetchone()
                plan = row[0] if row else None
            finally:
                try:
                    cursor.execute("DEALLOCATE codex_stats_scan")
                except Exception:
                    connection.rollback()
    return plan, binding_info


def _database_performance_report(args: dict[str, Any], connect: Callable[[], Any]) -> dict[str, Any]:
    from postgres_tools import run as run_postgres_tool

    schema = args.get("schema", "public")
    top_n = max(1, min(int(args.get("topN", 5)), 50))
    sections = {
        "health": run_postgres_tool("system_health", {}, connect),
        "performance": run_postgres_tool("analyze_performance", {"limit": top_n}, connect),
        "bloat": run_postgres_tool("detect_bloat_risk", {"schema": schema}, connect),
        "indexes": run_postgres_tool("analyze_index_usage", {"schema": schema, "showUnused": True, "showDuplicates": True}, connect),
        "vacuum": run_postgres_tool("get_autovacuum_status", {"schema_name": schema, "limit": top_n * 5}, connect),
    }
    return {"schema": schema, "sections": sections, "top_n": top_n}


def _performance_advisor(args: dict[str, Any], connect: Callable[[], Any]) -> dict[str, Any]:
    from postgres_tools import run as run_postgres_tool

    requested = args.get("sections")
    if requested is None:
        requested = ["health", "system", "performance", "extensions", "activity", "vacuum", "bloat", "indexes"]
    if not isinstance(requested, list) or any(not isinstance(section, str) for section in requested):
        raise ValueError("sections must be an array of section names")
    allowed_sections = {"health", "system", "performance", "extensions", "activity", "vacuum", "bloat", "indexes"}
    unsupported = sorted(set(requested) - allowed_sections)
    if unsupported:
        raise ValueError(f"unsupported section(s): {', '.join(unsupported)}; choose from {', '.join(sorted(allowed_sections))}")
    requested = list(dict.fromkeys(requested))
    top_n = max(1, min(int(args.get("topN", 5)), 50))
    schema = args.get("schema", "public")
    handlers = {
        "health": lambda: run_postgres_tool("system_health", {}, connect),
        "system": lambda: {"database": run_postgres_tool("get_current_database_info", {}, connect), "pool": run_postgres_tool("connection_pool_optimize", {}, connect)},
        "performance": lambda: run_postgres_tool("analyze_performance", {"limit": top_n}, connect),
        "activity": lambda: run_postgres_tool("monitor_database", {"includeQueries": True, "includeLocks": True}, connect),
        "vacuum": lambda: run_postgres_tool("get_autovacuum_status", {"schema_name": schema, "limit": top_n * 5}, connect),
        "bloat": lambda: run_postgres_tool("bloat_check", {"schema": schema, "limit": top_n * 5}, connect),
        "indexes": lambda: run_postgres_tool("analyze_index_usage", {"schema": schema, "showUnused": True, "showDuplicates": True}, connect),
    }
    sections = {}
    if "extensions" in requested:
        sections["extensions"] = _simple_query("SELECT extname AS extension,extversion AS version FROM pg_extension ORDER BY extname", (), connect, 100, "extensions")
    for section in requested:
        if section in handlers:
            sections[section] = handlers[section]()
    return {"sections": sections, "requested_sections": requested, "target": "configured PostgreSQL connection"}


def _join_workload(min_executions: int, connect: Callable[[], Any]) -> dict[str, Any]:
    from postgres_tools import _simple_query

    query = """SELECT queryid,calls,total_exec_time,mean_exec_time,left(query,4000) AS query
               FROM pg_stat_statements WHERE calls >= %s AND query ~* '\\mjoin\\M'
               ORDER BY calls DESC,total_exec_time DESC LIMIT 1000"""
    source = _simple_query(query, (min_executions,), connect, 1000, "statements", optional=True)
    if not source.get("statements"):
        return {**source, "join_queries": [], "table_pairs": [], "note": source.get("reason", "No join statements were available.")}
    identifier = r'(?:(?:"(?:[^"]|"")+")|[A-Za-z_][\w$]*)(?:\.(?:"(?:[^"]|"")+")|[A-Za-z_][\w$]*)?'
    table_pattern = re.compile(r"\b(?:from|join)\s+(" + identifier + r")", re.IGNORECASE)

    def normalize_identifier(value: str) -> str:
        parts = []
        current = []
        quoted = False
        i = 0
        while i < len(value):
            char = value[i]
            if char == '"':
                if quoted and i + 1 < len(value) and value[i + 1] == '"':
                    current.extend(('"', '"'))
                    i += 2
                    continue
                quoted = not quoted
            if char == "." and not quoted:
                parts.append("".join(current))
                current = []
            else:
                current.append(char)
            i += 1
        parts.append("".join(current))
        clean = [part[1:-1].replace('""', '"') if part.startswith('"') and part.endswith('"') else part for part in parts]
        return ".".join(clean)

    statements = []
    pair_stats: dict[tuple[str, str], dict[str, Any]] = {}
    for row in source["statements"]:
        tables = list(dict.fromkeys(normalize_identifier(match.group(1)) for match in table_pattern.finditer(row["query"])))
        if len(tables) < 2:
            continue
        statements.append({**row, "tables": tables, "join_type_tokens": re.findall(r"\b(left|right|full|inner|cross)\s+join\b|\bjoin\b", row["query"], re.IGNORECASE)})
        for left_index, left in enumerate(tables):
            for right in tables[left_index + 1:]:
                pair = tuple(sorted((left, right)))
                entry = pair_stats.setdefault(pair, {"tables": list(pair), "query_count": 0, "executions": 0, "total_exec_time_ms": 0.0, "queryids": []})
                entry["query_count"] += 1
                entry["executions"] += int(row["calls"])
                entry["total_exec_time_ms"] += float(row["total_exec_time"] or 0)
                entry["queryids"].append(row["queryid"])
    pairs = sorted(pair_stats.values(), key=lambda item: (item["executions"], item["total_exec_time_ms"]), reverse=True)
    for item in pairs:
        item["mean_exec_time_ms"] = round(item["total_exec_time_ms"] / max(1, item["executions"]), 3)
        item["queryids"] = sorted(set(item["queryids"]))
    return {"join_queries": statements, "table_pairs": pairs, "query_count": len(statements),
            "pair_count": len(pairs), "source": "pg_stat_statements query-text heuristic",
            "note": "Table pairs indicate co-occurrence in the same JOIN query; exact join predicates and join cardinalities require plan analysis."}


def _parallel_query_history(args: dict[str, Any], connect: Callable[[], Any]) -> dict[str, Any]:
    from postgres_tools import _simple_query

    limit = max(1, min(int(args.get("limit", 20)), 100))
    min_calls = max(0, int(args.get("min_calls", 0)))
    min_workers = max(0, int(args.get("min_launched", 0)))
    query = """SELECT queryid,calls,total_exec_time,left(query,4000) AS query
               FROM pg_stat_statements WHERE calls >= %s AND
                 (lower(ltrim(query)) LIKE 'select%%' OR lower(ltrim(query)) LIKE 'with%%')
               ORDER BY total_exec_time DESC LIMIT %s"""
    source = _simple_query(query, (min_calls, min(500, limit * 5)), connect, min(500, limit * 5), "candidates", optional=True)
    if not source.get("candidates"):
        return {**source, "parallel_queries": [], "note": source.get("reason", "No statement candidates were available.")}
    findings = []
    skipped = []
    for item in source["candidates"]:
        if re.search(r"\$\d+", item["query"]):
            skipped.append({"queryid": item["queryid"], "reason": "normalized parameters need original values or type bindings"})
            continue
        try:
            plan = _explain(item["query"], connect)
            nodes = _plan_nodes(plan)
            workers = sum(int(node.get("Workers Planned") or 0) for node in nodes)
            parallel_nodes = [node for node in nodes if "parallel" in str(node.get("Node Type", "")).lower() or node.get("Node Type") in {"Gather", "Gather Merge"}]
            if parallel_nodes and workers >= min_workers:
                findings.append({**item, "workers_planned": workers, "parallel_nodes": _plan_summary(plan)["nodes"]})
            if len(findings) >= limit:
                break
        except Exception as exc:
            skipped.append({"queryid": item["queryid"], "reason": type(exc).__name__})
    return {"parallel_queries": findings, "skipped": skipped, "candidate_count": len(source["candidates"]),
            "actual_workers_observed": False,
            "note": "This is a current EXPLAIN plan estimate joined to cumulative statement counters, not a historical record of workers actually launched."}


def _pg_partman_config(args: dict[str, Any], connect: Callable[[], Any], health: bool) -> dict[str, Any]:
    from postgres_tools import _readonly, _rows

    parent = args.get("parentTable")
    limit = max(1, min(int(args.get("limit", 50)), 500))
    with connect() as connection:
        _readonly(connection)
        with connection.cursor() as cursor:
            cursor.execute("SELECT n.nspname FROM pg_extension e JOIN pg_namespace n ON n.oid=e.extnamespace WHERE e.extname='pg_partman'")
            row = cursor.fetchone()
            if not row:
                return {"available": False, "reason": "pg_partman is not installed"}
            relation = _quote_ident(str(row[0])) + "." + _quote_ident("part_config")
            if health:
                cursor.execute(
                    f"SELECT p.parent_table,p.partition_interval,p.premake,p.retention,p.automatic_maintenance, "
                    f"count(i.inhrelid)::integer AS child_partitions, "
                    f"(count(i.inhrelid)::integer < p.premake) AS below_premake_count "
                    f"FROM {relation} p LEFT JOIN pg_inherits i ON i.inhparent=to_regclass(p.parent_table) "
                    "WHERE (%s IS NULL OR p.parent_table=%s) GROUP BY p.parent_table,p.partition_interval,p.premake,p.retention,p.automatic_maintenance "
                    "ORDER BY p.parent_table LIMIT %s",
                    (parent, parent, limit),
                )
                rows, truncated = _rows(cursor, limit)
            else:
                cursor.execute(f"SELECT * FROM {relation} WHERE (%s IS NULL OR parent_table=%s) ORDER BY parent_table LIMIT %s", (parent, parent, limit))
                rows, truncated = _rows(cursor, limit)
    return {"available": True, "schema": str(row[0]), "configurations": rows, "truncated": truncated,
            "note": "Partition counts are current catalog counts. Falling below premake alone does not prove that a partition is missing." if health else None}


def _topological_sort(args: dict[str, Any], connect: Callable[[], Any]) -> dict[str, Any]:
    from postgres_tools import _readonly, _rows

    schema = args.get("schema", "public")
    direction = args.get("direction", "create")
    with connect() as connection:
        _readonly(connection)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT child.relname AS child, parent.relname AS parent "
                "FROM pg_constraint con JOIN pg_class child ON child.oid=con.conrelid "
                "JOIN pg_namespace ns ON ns.oid=child.relnamespace "
                "JOIN pg_class parent ON parent.oid=con.confrelid "
                "JOIN pg_namespace pns ON pns.oid=parent.relnamespace AND pns.nspname=ns.nspname "
                "WHERE con.contype='f' AND ns.nspname=%s ORDER BY child.relname,parent.relname",
                (schema,),
            )
            edges, _ = _rows(cursor, 10000)
            cursor.execute(
                "SELECT c.relname AS table FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                "WHERE n.nspname=%s AND c.relkind IN ('r','p') ORDER BY c.relname",
                (schema,),
            )
            tables, _ = _rows(cursor, 10000)
    nodes = {row["table"] for row in tables}
    children: dict[str, set[str]] = {node: set() for node in nodes}
    indegree = {node: 0 for node in nodes}
    for edge in edges:
        child, parent = edge["child"], edge["parent"]
        if child in nodes and parent in nodes and child not in children[parent]:
            children[parent].add(child)
            indegree[child] += 1
    ready = deque(sorted(node for node, degree in indegree.items() if degree == 0))
    ordered = []
    while ready:
        node = ready.popleft()
        ordered.append(node)
        for child in sorted(children[node]):
            indegree[child] -= 1
            if indegree[child] == 0:
                ready.append(child)
    cycle_tables = sorted(node for node, degree in indegree.items() if degree)
    if direction == "drop":
        ordered.reverse()
    return {"schema": schema, "direction": direction, "tables": ordered, "cycle_tables": cycle_tables, "count": len(ordered)}


def run(name: str, args: dict[str, Any], connect: Callable[[], Any]) -> dict[str, Any]:
    from postgres_tools import _readonly, _rows, _simple_query

    if name == "get_constraints":
        schema = str(args.get("schema", "public"))
        table = args.get("table", args.get("tableName"))
        if not table:
            raise ValueError("table or tableName is required")
        constraint_type = args.get("constraint_type")
        query = """SELECT con.conname AS name, CASE con.contype WHEN 'p' THEN 'PRIMARY KEY'
                         WHEN 'f' THEN 'FOREIGN KEY' WHEN 'u' THEN 'UNIQUE' WHEN 'c' THEN 'CHECK'
                         WHEN 'x' THEN 'EXCLUDE' END AS type, pg_get_constraintdef(con.oid,true) AS definition,
                         con.convalidated AS validated, con.condeferrable AS deferrable,
                         con.condeferred AS initially_deferred
                  FROM pg_constraint con JOIN pg_class c ON c.oid=con.conrelid
                  JOIN pg_namespace n ON n.oid=c.relnamespace
                  WHERE n.nspname=%s AND c.relname=%s AND (%s IS NULL OR
                    CASE con.contype WHEN 'p' THEN 'PRIMARY KEY' WHEN 'f' THEN 'FOREIGN KEY'
                    WHEN 'u' THEN 'UNIQUE' WHEN 'c' THEN 'CHECK' WHEN 'x' THEN 'EXCLUDE' END=%s)
                  ORDER BY con.conname"""
        return _simple_query(query, (schema, table, constraint_type, constraint_type), connect, 1000, "constraints")

    if name == "get_pg_stat_monitor_recent_queries":
        limit = max(1, min(int(args.get("limit", 20)), 500))
        query = """SELECT bucket,bucket_start_time,bucket_duration,queryid,userid::regrole::text AS username,
                         datname AS database,calls,total_exec_time,rows,left(query,2000) AS query
                  FROM pg_stat_monitor ORDER BY bucket_start_time DESC,total_exec_time DESC LIMIT %s"""
        return _simple_query(query, (limit,), connect, limit, "queries", optional=True)

    if name in {"pg_kcache_top_cpu", "pg_kcache_top_io", "pg_kcache_resource_analysis"}:
        order_by = "cpu_time" if name == "pg_kcache_top_cpu" else "reads"
        io_both = False
        if name == "pg_kcache_top_io":
            io_type = args.get("type", "both")
            order_by = {"read": "reads", "reads": "reads", "write": "writes", "writes": "writes", "both": "cpu_time"}.get(io_type)
            if not order_by:
                raise ValueError("type must be read, write, reads, writes, or both")
            io_both = io_type == "both"
        delegated = {"limit": args.get("limit", 5), "queryPreviewLength": args.get("queryPreviewLength", 100), "orderBy": order_by,
                     "minCalls": args.get("minCalls", 0)}
        # Share the extension-aware implementation and its capability response.
        from postgres_tools import run as run_tools
        if name == "pg_kcache_resource_analysis" and args.get("queryId"):
            delegated["queryid"] = args["queryId"]
        result = run_tools("pg_kcache_query_stats", delegated, connect)
        if io_both:
            writes = run_tools("pg_kcache_query_stats", {**delegated, "orderBy": "writes"}, connect)
            if result.get("available", True) and writes.get("available", True):
                by_id = {str(row.get("queryid")): row for row in result.get("queries", [])}
                for row in writes.get("queries", []):
                    by_id.setdefault(str(row.get("queryid")), row)
                result["queries"] = list(by_id.values())[:int(delegated["limit"])]
                result["sorts"] = ["reads", "writes"]
        result.pop("probe", None)
        result["analysis"] = name
        if name == "pg_kcache_resource_analysis":
            result["threshold"] = args.get("threshold", 0.5)
            result["note"] = "Resource shares and query-id-specific drilldown are limited to the supported pg_stat_kcache/pg_stat_statements view."
        return result

    if name in {"pg_partman_show_partitions", "pg_partman_check_default"}:
        parent = str(args["parentTable"])
        limit = max(1, min(int(args.get("limit", 50)), 1000))
        if name == "pg_partman_show_partitions":
            order = "DESC" if args.get("order", "asc").lower() == "desc" else "ASC"
            query = "SELECT %s AS parent_table,partition_schemaname AS schema,partition_tablename AS table " \
                    "FROM partman.show_partitions(%s,%s,%s) LIMIT %s"
            return _simple_query(query, (parent, parent, order, bool(args.get("includeDefault", False)), limit), connect, limit, "partitions", optional=True)
        partition_rows = _simple_query(
            "SELECT partition_schemaname,partition_tablename FROM partman.show_partitions(%s,'ASC',true)",
            (parent,), connect, 2000, "partitions", optional=True,
        )
        defaults = _simple_query("SELECT default_table,count FROM partman.check_default(false)", (), connect, 2000, "defaults", optional=True)
        if not partition_rows.get("available", True) or not defaults.get("available", True):
            return {"available": False, "reason": partition_rows.get("reason", defaults.get("reason", "pg_partman is unavailable"))}
        child_tables = {f"{row['partition_schemaname']}.{row['partition_tablename']}" for row in partition_rows.get("partitions", [])}
        return {"parent_table": parent, "default_partitions": [row for row in defaults.get("defaults", []) if row["default_table"] in child_tables]}

    if name == "get_schema_info":
        return _schema_info(args, connect)

    if name == "generate_schema_diagram":
        return _schema_diagram(str(args.get("schema", "public")), connect)

    if name == "schema_snapshot":
        return _schema_snapshot(args, connect)

    if name == "get_join_summary":
        return _join_workload(0, connect)

    if name == "get_table_interactions":
        minimum = max(0, int(args.get("min_joins", 0)))
        result = _join_workload(minimum, connect)
        result["table_pairs"] = [row for row in result.get("table_pairs", []) if row["executions"] >= minimum]
        return result

    if name == "get_join_graph":
        minimum = max(0, int(args.get("min_executions", 0)))
        result = _join_workload(minimum, connect)
        cardinalities = _simple_query(
            "SELECT n.nspname||'.'||c.relname AS relation,greatest(c.reltuples,0)::bigint AS estimated_rows "
            "FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
            "WHERE c.relkind IN ('r','p') AND n.nspname NOT IN ('pg_catalog','information_schema') LIMIT 20000",
            (), connect, 20000, "relations",
        )
        row_counts = {row["relation"]: row["estimated_rows"] for row in cardinalities.get("relations", [])}
        nodes = set()
        for pair in result.get("table_pairs", []):
            nodes.update(pair["tables"])
            pair["left_estimated_rows"] = row_counts.get(pair["tables"][0])
            pair["right_estimated_rows"] = row_counts.get(pair["tables"][1])
            pair["cartesian_upper_bound"] = (pair["left_estimated_rows"] or 0) * (pair["right_estimated_rows"] or 0)
        result["nodes"] = [{"table": table, "estimated_rows": row_counts.get(table)} for table in sorted(nodes)]
        result["edges"] = result.pop("table_pairs", [])
        return result

    if name == "find_seq_scan_queries":
        return _find_seq_scan_queries(args, connect)

    if name == "analyze_workload_indexes":
        limit = max(1, min(int(args.get("limit", 10)), 50))
        method = args.get("method", "heuristic")
        max_runtime = max(1, min(int(args.get("max_runtime_seconds", 30)), 300))
        deadline = time.monotonic() + max_runtime
        result = _find_seq_scan_queries({
            "limit": limit,
            "candidates": min(300, max(limit * 3, limit)),
            "min_calls": 0,
            "explain_queries": True,
            "sort_by": args.get("sort_by", "total"),
            "max_runtime_seconds": max(1, max_runtime // 2) if method != "heuristic" else max_runtime,
        }, connect)
        if method != "heuristic":
            evaluations = []
            dta_available = True
            for item in result.get("sequential_scan_queries", []):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    item["index_candidates"] = []
                    item["method"] = "hypopg"
                    item["note"] = "DTA time budget reached before this query could be simulated."
                    evaluations.append(item)
                    continue
                definitions = _candidate_indexes_from_scans(item.get("sequential_scans", []), connect, limit=10)
                if not definitions:
                    item["index_candidates"] = []
                    item["method"] = "hypopg"
                    evaluations.append(item)
                    continue
                try:
                    simulation = _simulate_index_candidates(
                        item["query"], definitions, connect, 0.0, len(definitions),
                        max(1, int(remaining)), max(0, int(args.get("max_index_size_mb", 10000))),
                    )
                except RuntimeError as exc:
                    if "HypoPG is not installed" not in str(exc):
                        raise
                    dta_available = False
                    break
                item["index_candidates"] = simulation["evaluations"]
                item["time_budget_skips"] = simulation["skipped_due_to_time_budget"]
                item["method"] = "hypopg"
                evaluations.append(item)
            if dta_available:
                result["sequential_scan_queries"] = evaluations
            else:
                result["method"] = "heuristic"
                result["dta_available"] = False
                result["note"] = "HypoPG is not installed; workload candidates are returned as EXPLAIN-based scan findings."
                return result
            result["method"] = "hypopg"
            result["dta_available"] = True
            result["note"] = "Candidate indexes were simulated one at a time with HypoPG; no DDL was persisted."
            return result
        result["method"] = "heuristic"
        result["dta_available"] = False
        result["note"] = "Workload statements are screened with EXPLAIN estimates; no hypothetical or real indexes are created."
        return result

    if name == "index_tuning_report":
        from postgres_tools import _simple_query, run as run_postgres_tool

        schema = args.get("schema", "public")
        statement_limit = max(1, min(int(args.get("statement_limit", 100)), 1000))
        recommendation_limit = max(0, min(int(args.get("recommendation_limit", 15)), 1000))
        range_days = max(1, int(args.get("range_days", 30)))
        min_bytes = max(0, int(args.get("min_table_bytes", 104857600)))
        index_use = run_postgres_tool("analyze_index_usage", {"schema": schema, "showUnused": True, "showDuplicates": True}, connect)
        query_candidates = _find_seq_scan_queries({"limit": min(statement_limit, 100), "candidates": min(statement_limit, 300), "min_calls": 0, "schema": schema, "explain_queries": True}, connect)
        suggestions = run("recommend_index_types", {"schema": schema, "min_table_bytes": min_bytes}, connect)
        known_indexes = [str(value).strip().casefold() for value in args.get("known_new_indexes", []) if str(value).strip()]
        recommendations = suggestions.get("recommendations", [])
        suggestions["known_indexes_excluded"] = sum(
            any(known in str(item.get("ddl", "")).casefold() for known in known_indexes)
            for item in recommendations
        )
        suggestions["recommendations"] = [
            item for item in recommendations
            if not any(known in str(item.get("ddl", "")).casefold() for known in known_indexes)
        ][:recommendation_limit]
        partitioning_strategies = []
        if recommendation_limit:
            table_inventory = _simple_query(
                "SELECT n.nspname AS schema,c.relname AS table,pg_total_relation_size(c.oid) AS table_bytes "
                "FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                "WHERE c.relkind IN ('r','p') AND n.nspname=%s AND pg_total_relation_size(c.oid)>=%s "
                "ORDER BY pg_total_relation_size(c.oid) DESC,greatest(c.reltuples,0) DESC LIMIT %s",
                (schema, min_bytes, min(30, recommendation_limit)), connect,
                min(30, recommendation_limit), "tables",
            )
            for table_row in table_inventory.get("tables", []):
                strategy = run_postgres_tool(
                    "partition_strategy_suggest",
                    {"schema": table_row["schema"], "table": table_row["table"]}, connect,
                )
                if strategy.get("size_threshold_met") or strategy.get("already_partitioned"):
                    partitioning_strategies.append(strategy)
        simulations = []
        dta_available: bool | None = None
        dta_deadline = time.monotonic() + 30
        for item in query_candidates.get("sequential_scan_queries", [])[:recommendation_limit]:
            remaining = dta_deadline - time.monotonic()
            if remaining <= 0:
                break
            definitions = _candidate_indexes_from_scans(item.get("sequential_scans", []), connect, limit=5)
            if not definitions:
                continue
            try:
                simulation = _simulate_index_candidates(
                    item["query"], definitions, connect, 0.0, len(definitions), max(1, int(remaining))
                )
            except RuntimeError as exc:
                if "HypoPG is not installed" not in str(exc):
                    raise
                dta_available = False
                break
            dta_available = True
            simulations.append({"queryid": item.get("queryid"), "query": item["query"], **simulation})
        return {"schema": schema, "index_usage": index_use, "sequential_scan_queries": query_candidates,
                "hypopg_simulations": simulations, "hypopg_available": dta_available,
                "partitioning_strategies": partitioning_strategies,
                "recommendations": suggestions, "known_new_indexes": args.get("known_new_indexes", []),
                "range_days": range_days, "target": args.get("target"),
                "note": "Catalog statistics are cumulative; pg_stat_statements has no per-query timestamps for a true historical range. HypoPG candidates are session-local and no index DDL is persisted."}

    if name == "diagnose_database_performance":
        return _database_performance_report(args, connect)

    if name == "postgres_performance_advisor":
        return _performance_advisor(args, connect)

    if name == "debug_database":
        issue = args.get("issue", "performance")
        from postgres_tools import run as run_postgres_tool

        if issue == "connection":
            return {"issue": issue, "connection": run_postgres_tool("list_connections", {}, connect), "health": run_postgres_tool("system_health", {}, connect)}
        if issue == "locks":
            return {"issue": issue, "locks": run_postgres_tool("list_locks", {"limit": 200}, connect), "blockers": run_postgres_tool("list_blockers", {}, connect)}
        if issue == "replication":
            return {"issue": issue, "replication": run_postgres_tool("replication_status", {}, connect)}
        return {"issue": issue, "diagnosis": _database_performance_report({"topN": 5}, connect)}

    if name == "explain_view_flattened":
        original = _explain(args["original_sql"], connect, bool(args.get("analyze", False)))
        flattened_sql = args.get("flattened_sql")
        flattened = _explain(flattened_sql, connect, bool(args.get("analyze", False))) if flattened_sql else None
        original_summary = _plan_summary(original)
        flattened_summary = _plan_summary(flattened) if flattened is not None else None
        return {"original": {"plan": original, "analysis": original_summary},
                "flattened": {"plan": flattened, "analysis": flattened_summary} if flattened is not None else None,
                "analyze": bool(args.get("analyze", False)),
                "node_count_delta": (flattened_summary["node_count"]-original_summary["node_count"]) if flattened_summary else None}

    if name == "parallel_query_history":
        return _parallel_query_history(args, connect)

    if name == "pg_partman_show_config":
        return _pg_partman_config(args, connect, False)

    if name == "pg_partman_analyze_partition_health":
        return _pg_partman_config(args, connect, True)

    if name == "statement_scan_audit":
        kinds = args.get("kinds") or ["read"]
        if "read" not in kinds:
            return {"sequential_scan_queries": [], "skipped_kinds": kinds, "note": "Write statements are not explained by this read-only implementation."}
        large_table_bytes = max(0, int(args.get("large_table_bytes", 104857600)))
        range_days = max(0.01, float(args["range_days"])) if args.get("range_days") is not None else None
        result = _find_seq_scan_queries({
            "limit": min(100, int(args.get("limit", 200))),
            "candidates": min(300, max(20, int(args.get("limit", 200)))),
            "min_calls": args.get("min_calls", 0),
            "queryids": args.get("queryids"),
            "schema": args.get("schema"),
            "explain_queries": True,
            "max_runtime_seconds": 30,
        }, connect)
        result["sequential_scan_queries"] = _filter_large_table_scans(
            result.get("sequential_scan_queries", []), connect, large_table_bytes
        )
        result["skipped_kinds"] = [kind for kind in kinds if kind != "read"]
        result["large_table_bytes"] = large_table_bytes
        result["range_days"] = range_days
        result["statistics_window"] = _pg_statements_window(connect, range_days) if range_days is not None else None
        result["note"] = "Parameterized plans use representative pg_stats values and redact sampled literals; EXPLAIN does not execute the statements. pg_stat_statements is cumulative since its last reset and has no per-query timestamps, so exact historical range filtering is unavailable."
        return result

    if name == "parallel_query_snapshot":
        leader_pid = args.get("leader_pid")
        minimum = max(0.0, float(args.get("min_elapsed_seconds", 0)))
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT pid,leader_pid,backend_type,usename,application_name,state,wait_event_type,wait_event, "
                    "extract(epoch FROM (now()-query_start)) AS elapsed_seconds,left(query,1000) AS query "
                    "FROM pg_stat_activity WHERE (leader_pid IS NOT NULL OR pid IN "
                    "(SELECT DISTINCT leader_pid FROM pg_stat_activity WHERE leader_pid IS NOT NULL)) "
                    "AND (%s IS NULL OR coalesce(leader_pid,pid)=%s) "
                    "AND extract(epoch FROM (now()-query_start)) >= %s ORDER BY coalesce(leader_pid,pid),pid",
                    (leader_pid, leader_pid, minimum),
                )
                rows, truncated = _rows(cursor, 2000)
        groups: dict[int, list[dict[str, Any]]] = {}
        for row in rows:
            groups.setdefault(int(row["leader_pid"] or row["pid"]), []).append(row)
        return {"groups": [{"leader_pid": pid, "processes": processes} for pid, processes in sorted(groups.items())],
                "process_count": len(rows), "truncated": truncated}

    if name == "pg_kcache_query_stats":
        limit = max(1, min(int(args.get("limit", 5)), 500))
        preview = max(20, min(int(args.get("queryPreviewLength", 100)), 1000))
        order_by = args.get("orderBy", "total_time")
        order_sql = {"total_time": "s.total_exec_time", "cpu_time": "k.exec_user_time+k.exec_system_time",
                     "reads": "k.exec_reads", "writes": "k.exec_writes"}.get(order_by)
        if not order_sql:
            raise ValueError("orderBy must be total_time, cpu_time, reads, or writes")
        min_calls = max(0, int(args.get("minCalls", 0)))
        query = (
            "SELECT s.queryid,d.datname AS database,r.rolname AS username,s.calls,s.total_exec_time,"
            "k.exec_user_time AS user_cpu_seconds,k.exec_system_time AS system_cpu_seconds,"
            "k.exec_reads AS reads,k.exec_writes AS writes,left(s.query,%s) AS query "
            "FROM pg_stat_kcache k JOIN pg_stat_statements s USING(userid,dbid,queryid) "
            "JOIN pg_database d ON d.oid=s.dbid JOIN pg_roles r ON r.oid=s.userid "
            "WHERE (%s IS NULL OR d.datname=%s) AND (%s IS NULL OR r.rolname=%s) AND s.calls >= %s "
            "AND (%s IS NULL OR s.queryid::text=%s) "
            "ORDER BY " + order_sql + " DESC LIMIT %s"
        )
        query_id = args.get("queryid", args.get("queryId"))
        return _simple_query(query, (preview, args.get("dbname"), args.get("dbname"), args.get("username"), args.get("username"), min_calls, query_id, query_id, limit), connect, limit, "queries", optional=True)

    if name == "identify_missing_indexes":
        min_uses = max(0, int(args.get("min_uses", 10)))
        query = """SELECT ns.nspname AS schema,rel.relname AS table,con.conname AS foreign_key,
                          array_agg(att.attname ORDER BY key.ordinality) AS columns,con.confrelid::regclass::text AS referenced_table
                   FROM pg_constraint con JOIN pg_class rel ON rel.oid=con.conrelid
                   JOIN pg_namespace ns ON ns.oid=rel.relnamespace
                   CROSS JOIN LATERAL unnest(con.conkey) WITH ORDINALITY AS key(attnum,ordinality)
                   JOIN pg_attribute att ON att.attrelid=rel.oid AND att.attnum=key.attnum
                   WHERE con.contype='f' AND ns.nspname NOT IN ('pg_catalog','information_schema')
                     AND NOT EXISTS (SELECT 1 FROM pg_index i WHERE i.indrelid=con.conrelid AND i.indisvalid
                                     AND i.indnkeyatts >= cardinality(con.conkey)
                                     AND NOT EXISTS (SELECT 1 FROM unnest(con.conkey) WITH ORDINALITY fk(attnum,ordinality)
                                                     WHERE i.indkey[fk.ordinality-1]::smallint <> fk.attnum))
                   GROUP BY ns.nspname,rel.relname,con.conname,con.confrelid ORDER BY ns.nspname,rel.relname,con.conname"""
        result = _simple_query(query, (), connect, 5000, "recommendations")
        result["min_uses"] = min_uses
        result["note"] = "The catalog identifies foreign-key columns lacking a supporting index; PostgreSQL does not expose per-column join frequency in these statistics."
        return result

    if name == "recommend_index_types":
        schema = args.get("schema", "public")
        min_bytes = max(0, int(args.get("min_table_bytes", 10 * 1024 * 1024)))
        query = """SELECT s.schemaname AS schema,s.relname AS table,c.reltuples::bigint AS estimated_rows,
                          pg_total_relation_size(s.relid) AS table_bytes,a.attname AS column,
                          format_type(a.atttypid,a.atttypmod) AS data_type,st.n_distinct,st.correlation,
                          EXISTS(SELECT 1 FROM pg_index i WHERE i.indrelid=s.relid AND i.indisvalid
                                 AND i.indkey::smallint[] @> ARRAY[a.attnum]::smallint[]) AS already_indexed
                   FROM pg_stat_user_tables s JOIN pg_class c ON c.oid=s.relid
                   JOIN pg_attribute a ON a.attrelid=s.relid AND a.attnum>0 AND NOT a.attisdropped
                   LEFT JOIN pg_stats st ON st.schemaname=s.schemaname AND st.tablename=s.relname AND st.attname=a.attname
                   WHERE s.schemaname=%s AND pg_total_relation_size(s.relid)>=%s
                   ORDER BY pg_total_relation_size(s.relid) DESC,s.relname,a.attnum LIMIT 10000"""
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                cursor.execute(query, (schema, min_bytes))
                rows, truncated = _rows(cursor, 10000)
        recommendations = []
        for row in rows:
            if row["already_indexed"]:
                continue
            data_type = str(row["data_type"]).lower()
            column = str(row["column"])
            method = None
            basis = None
            if data_type in {"jsonb", "tsvector"} or data_type.endswith("[]"):
                method, basis = "GIN", "type supports inverted-index searches"
            elif (data_type.endswith("timestamp without time zone") or data_type.endswith("timestamp with time zone")
                  or data_type == "date" or "int" in data_type or data_type in {"numeric", "bigint", "smallint"}) and float(row["correlation"] or 0) >= 0.85:
                method, basis = "BRIN", "large table column has strong physical correlation"
            elif (column == "id" or column.endswith("_id") or column.endswith("_at") or column.endswith("_date")) and row["n_distinct"] not in (None, 0):
                method, basis = "BTREE", "name and statistics suggest equality or range lookup"
            if method:
                idx_name = re.sub(r"[^A-Za-z0-9_]", "_", f"idx_{row['table']}_{column}_{method.lower()}")[:55]
                statement = f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {_quote_ident(idx_name)} ON {_quote_ident(str(row['schema']))}.{_quote_ident(str(row['table']))} USING {method} ({_quote_ident(column)})"
                recommendations.append({"schema": row["schema"], "table": row["table"], "column": column,
                                        "method": method, "basis": basis, "table_bytes": row["table_bytes"],
                                        "ddl": statement})
        return {"schema": schema, "recommendations": recommendations[:500], "count": min(len(recommendations), 500),
                "truncated": truncated or len(recommendations)>500,
                "note": "Heuristic DDL suggestions only; no index is created. Check workload predicates, write cost, and existing composite indexes first."}

    if name == "index_recommendations":
        if args.get("candidates"):
            if not args.get("sql"):
                raise ValueError("provide sql to simulate candidate index definitions")
            return _simulate_index_candidates(
                str(args["sql"]),
                [str(item) for item in args["candidates"]],
                connect,
                float(args.get("min_improvement_pct", 10.0)),
                int(args.get("max_candidates", 8)),
            )
        if args.get("sql"):
            return run("analyze_query_indexes", {"queries": args["sql"], "method": "heuristic"}, connect)
        if args.get("table"):
            result = run("recommend_index_types", {"schema": args.get("schema", "public")}, connect)
            result["recommendations"] = [row for row in result.get("recommendations", []) if row["table"] == args["table"]]
            return result
        return {"recommendations": [], "note": "Provide sql, table, or candidate index definitions for a bounded heuristic review."}

    if name == "analyze_explain_plan":
        plan = _parse_plan(args["plan_json"])
        analysis = _plan_summary(plan)
        result = {"query": args["query"], "analysis": analysis, "stored": False}
        if args.get("store_in_db", True):
            query = str(args["query"])
            query_hash = hashlib.sha256(query.encode("utf-8")).hexdigest()
            with connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO public.explain_plan_history "
                    "(query_hash,query_text,plan_json,analysis_json) "
                    "VALUES (%s,%s,%s::jsonb,%s::jsonb) RETURNING plan_id,captured_at",
                    (query_hash, query, json.dumps(plan, ensure_ascii=False),
                     json.dumps(analysis, ensure_ascii=False, default=str)),
                )
                plan_id, captured_at = cursor.fetchone()
            result.update({"stored": True, "plan_id": plan_id,
                           "captured_at": captured_at.isoformat() if hasattr(captured_at, "isoformat") else str(captured_at)})
        return result

    if name in {"analyze_query_joins", "execute_explain"}:
        query = args.get("query") or args.get("sql")
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query or sql is required")
        analyze = bool(args.get("analyze", True)) if name == "execute_explain" else bool(args.get("analyze", False))
        buffers = bool(args.get("buffers", True)) if name == "execute_explain" else bool(args.get("buffers", False))
        output_format = args.get("format", "text") if name == "execute_explain" else "json"
        plan = _explain(query, connect, analyze, buffers, output_format)
        analysis = _plan_summary(plan) if output_format.lower() == "json" else None
        return {"query": query, "plan": plan, "analysis": analysis, "analyze": analyze, "format": output_format}

    if name == "query_plan_compare":
        queries = [str(args[key]).strip() for key in ("query1", "query2")]
        if any(not query for query in queries):
            raise ValueError("query1 and query2 must not be empty")
        analyze = bool(args.get("analyze", False))
        plans = [_explain(query, connect, analyze) for query in queries]
        summaries = [_plan_summary(plan) for plan in plans]
        envelopes = [plan[0] if isinstance(plan, list) and plan else plan for plan in plans]
        plan_roots = [item.get("Plan", {}) if isinstance(item, dict) else {} for item in envelopes]
        metrics = []
        for envelope, root in zip(envelopes, plan_roots):
            metrics.append({
                "total_cost": root.get("Total Cost"),
                "estimated_rows": root.get("Plan Rows"),
                "execution_time_ms": envelope.get("Execution Time") if isinstance(envelope, dict) else None,
                "planning_time_ms": envelope.get("Planning Time") if isinstance(envelope, dict) else None,
            })
        metric_deltas = {}
        for key in ("total_cost", "estimated_rows", "execution_time_ms", "planning_time_ms"):
            before, after = metrics[0][key], metrics[1][key]
            delta = float(after) - float(before) if before is not None and after is not None else None
            metric_deltas[key] = {
                "query1": before,
                "query2": after,
                "delta_query2_minus_query1": round(delta, 3) if delta is not None else None,
                "percent_change": round(100 * delta / float(before), 2) if delta is not None and float(before) != 0 else None,
            }
        node_type_counts = {}
        for index, summary in enumerate(summaries):
            for node in summary["nodes"]:
                node_type_counts.setdefault(str(node["node_type"]), [0, 0])[index] += 1
        counts = {
            node_type: {"query1": values[0], "query2": values[1], "delta_query2_minus_query1": values[1] - values[0]}
            for node_type, values in sorted(node_type_counts.items())
        }
        node_types = [[node["node_type"] for node in summary["nodes"]] for summary in summaries]
        result = {
            "analyses": summaries,
            "metrics": metrics,
            "metric_comparison": metric_deltas,
            "node_type_counts": counts,
            "same_node_types": node_types[0] == node_types[1],
            "analyze": analyze,
        }
        if not args.get("compact", False):
            result["plans"] = plans
        return result

    if name in {"analyze_query_indexes", "recommend_indexes"}:
        queries = _query_list(args["queries"])
        method = args.get("method", "heuristic")
        allow_fallback = bool(args.get("fallback_heuristic", True))
        max_runtime = max(1, min(int(args.get("max_runtime_seconds", 30)), 300))
        results = []
        for query in queries:
            plan = _explain(query, connect)
            summary = _plan_summary(plan)
            scans = summary["sequential_scans"]
            if method not in {"heuristic", None}:
                definitions = _candidate_indexes_from_scans(scans, connect)
                if definitions:
                    try:
                        simulation = _simulate_index_candidates(
                            query, definitions, connect, 0.0, len(definitions), max_runtime,
                            max(0, int(args.get("max_index_size_mb", 10000))),
                        )
                    except RuntimeError as exc:
                        if not allow_fallback or "HypoPG is not installed" not in str(exc):
                            raise
                        simulation = None
                    if simulation is not None:
                        results.append({"query": query, "sequential_scans": scans,
                                        "candidate_indexes": simulation["evaluations"],
                                        "method": "hypopg", "time_budget_skips": simulation["skipped_due_to_time_budget"]})
                        continue
                elif not allow_fallback:
                    raise RuntimeError("No safe single-column index candidates could be derived from the query plan")
            candidates = [{"table": scan["relation"], "schema": scan.get("schema"),
                           "filter": scan["filter"],
                           "recommendation": "Review an index on the filtered columns; validate with the plan before creating it."}
                          for scan in scans if scan.get("relation") and scan.get("filter")]
            results.append({"query": query, "sequential_scans": scans,
                            "candidate_indexes": candidates, "method": "heuristic"})
        methods = sorted({item["method"] for item in results})
        return {"results": results, "methods_used": methods,
                "note": "HypoPG candidates are session-local simulations; heuristic fallback creates no indexes."}

    if name == "analyze_view_hierarchy":
        from postgres_tools import _readonly

        view = args["view"]
        max_depth = max(1, min(int(args.get("max_depth", 10)), 50))
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                cursor.execute(
                    "WITH RECURSIVE dep(depth, view_oid, source_oid, path) AS ("
                    "SELECT 1, v.oid, d.refobjid, ARRAY[v.oid,d.refobjid] FROM pg_class v "
                    "JOIN pg_rewrite r ON r.ev_class=v.oid JOIN pg_depend d ON d.classid='pg_rewrite'::regclass "
                    "AND d.objid=r.oid AND d.refclassid='pg_class'::regclass JOIN pg_class src ON src.oid=d.refobjid "
                    "WHERE v.oid=to_regclass(%s) AND v.relkind='v' AND d.refobjid<>v.oid "
                    "UNION ALL SELECT dep.depth+1, v.oid, d.refobjid, dep.path||d.refobjid FROM dep "
                    "JOIN pg_class v ON v.oid=dep.source_oid AND v.relkind='v' "
                    "JOIN pg_rewrite r ON r.ev_class=v.oid JOIN pg_depend d ON d.classid='pg_rewrite'::regclass "
                    "AND d.objid=r.oid AND d.refclassid='pg_class'::regclass WHERE dep.depth<%s "
                    "AND d.refobjid<>ALL(dep.path) AND d.refobjid<>v.oid) "
                    "SELECT dep.depth, dep.view_oid::regclass::text AS view, dep.source_oid::regclass::text AS dependency "
                    "FROM dep ORDER BY dep.depth,view,dependency",
                    (view, max_depth),
                )
                rows, truncated = _rows(cursor, 10000)
        return {"view": view, "max_depth": max_depth, "dependencies": rows, "truncated": truncated}

    if name == "analyze_write_amplification":
        schema = args.get("schema", "public")
        min_dml = max(0, int(args.get("min_dml", 1000)))
        query = """SELECT s.schemaname AS schema,s.relname AS table,s.n_tup_ins,s.n_tup_upd,s.n_tup_del,
                          s.n_tup_hot_upd,round(100.0*s.n_tup_hot_upd/nullif(s.n_tup_upd,0),2) AS hot_update_percent,
                          s.idx_tup_fetch,s.seq_tup_read,pg_total_relation_size(s.relid) AS total_bytes,
                          coalesce(ix.index_bytes,0) AS index_bytes,
                          round(coalesce(ix.index_bytes,0)::numeric/nullif(pg_relation_size(s.relid),0),2) AS index_to_heap_size
                   FROM pg_stat_user_tables s LEFT JOIN LATERAL (
                     SELECT sum(pg_relation_size(i.indexrelid))::bigint AS index_bytes FROM pg_index i WHERE i.indrelid=s.relid
                   ) ix ON true WHERE s.schemaname=%s AND s.n_tup_ins+s.n_tup_upd+s.n_tup_del >= %s
                   ORDER BY s.n_tup_ins+s.n_tup_upd+s.n_tup_del DESC LIMIT 1000"""
        return _simple_query(query, (schema, min_dml), connect, 1000, "tables")

    if name == "analyze_join_cardinality":
        threshold = max(1, int(args.get("threshold_rows", 1_000_000_000_000)))
        query = """SELECT n.nspname AS schema,c.relname AS table,greatest(c.reltuples,0)::bigint AS estimated_rows
                   FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                   WHERE c.relkind IN ('r','p') AND n.nspname NOT IN ('pg_catalog','information_schema')
                     AND n.nspname NOT LIKE 'pg_toast%' ORDER BY c.reltuples DESC LIMIT 250"""
        result = _simple_query(query, (), connect, 250, "tables")
        rows = result["tables"]
        candidates = []
        for index, left in enumerate(rows):
            for right in rows[index + 1:]:
                product = int(left["estimated_rows"]) * int(right["estimated_rows"])
                if product >= threshold:
                    candidates.append({"left": {"schema": left["schema"], "table": left["table"]}, "right": {"schema": right["schema"], "table": right["table"]}, "cartesian_row_estimate": product})
        candidates.sort(key=lambda item: item["cartesian_row_estimate"], reverse=True)
        return {"threshold_rows": threshold, "potential_pairs": candidates[:100], "pair_count": len(candidates), "note": "These are upper-bound Cartesian products from table row estimates, not evidence that the application joins each pair."}

    if name == "uptime":
        return _simple_query("SELECT pg_postmaster_start_time() AS postmaster_started_at, now()-pg_postmaster_start_time() AS uptime", (), connect, 1, "uptime")

    if name == "system_health":
        query = """SELECT current_database() AS database,pg_postmaster_start_time() AS started_at,
                          now()-pg_postmaster_start_time() AS uptime,
                          (SELECT count(*) FROM pg_stat_activity) AS connections,
                          current_setting('max_connections')::integer AS max_connections,
                          (SELECT count(*) FROM pg_stat_activity WHERE state='active' AND pid<>pg_backend_pid()) AS active_queries,
                          (SELECT sum(n_dead_tup) FROM pg_stat_user_tables) AS estimated_dead_tuples,
                          pg_database_size(current_database()) AS database_size_bytes,
                          (SELECT round(100.0*sum(blks_hit)/nullif(sum(blks_hit+blks_read),0),2) FROM pg_stat_database WHERE datname=current_database()) AS cache_hit_percent"""
        return _simple_query(query, (), connect, 1, "health")

    if name == "capacity_planning":
        projection_days = max(1, min(int(args.get("projection_days", 30)), 3650))
        with connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT current_database() AS database,pg_database_size(current_database()) AS current_size_bytes,"
                    "stats_reset,(to_regclass('public.database_size_history') IS NOT NULL) AS history_enabled "
                    "FROM pg_stat_database WHERE datname=current_database()"
                )
                current = cursor.fetchone()
                if not current:
                    return {"projection_days": projection_days, "projection_status": "database_stats_unavailable"}
                database, current_size, stats_reset, history_enabled = current
                result = {
                    "database": database,
                    "current_size_bytes": int(current_size),
                    "stats_reset": stats_reset,
                    "projection_days": projection_days,
                    "daily_growth_bytes": None,
                    "projected_size_bytes": None,
                    "growth_observation_start": None,
                    "growth_observation_end": None,
                    "projection_status": "history_migration_required" if not history_enabled else "insufficient_history",
                }
                if not history_enabled:
                    result["note"] = "Apply mcp/sql/007_database_size_history.sql; this tool records one database-size sample per day and projects after two distinct days are available."
                    return result
                cursor.execute(
                    "INSERT INTO public.database_size_history(database_name,sampled_on,size_bytes) "
                    "VALUES (%s,current_date,%s) ON CONFLICT (database_name,sampled_on) "
                    "DO UPDATE SET size_bytes=EXCLUDED.size_bytes,captured_at=now()",
                    (database, int(current_size)),
                )
                cursor.execute(
                    "SELECT sampled_on,size_bytes FROM public.database_size_history "
                    "WHERE database_name=%s ORDER BY sampled_on ASC LIMIT 1",
                    (database,),
                )
                first = cursor.fetchone()
                cursor.execute(
                    "SELECT sampled_on,size_bytes FROM public.database_size_history "
                    "WHERE database_name=%s ORDER BY sampled_on DESC LIMIT 1",
                    (database,),
                )
                latest = cursor.fetchone()
                if first and latest:
                    result["growth_observation_start"] = first[0]
                    result["growth_observation_end"] = latest[0]
                    elapsed_days = (latest[0] - first[0]).days
                    if elapsed_days > 0:
                        daily_growth = (int(latest[1]) - int(first[1])) / elapsed_days
                        projected_size = int(current_size) + daily_growth * projection_days
                        result["daily_growth_bytes"] = round(daily_growth, 2)
                        result["projected_size_bytes"] = max(0, int(round(projected_size)))
                        result["projection_status"] = "ok" if projected_size >= 0 else "net_shrinkage_exceeds_current_size"
                result["note"] = "Linear projection from the first and latest daily samples; database size can shrink, and the trend is not a capacity guarantee."
                return result

    if name == "topological_sort":
        return _topological_sort(args, connect)

    if name == "connection_pool_optimize":
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT current_setting('max_connections')::integer AS max_connections,"
                    "count(*) AS connections,count(*) FILTER (WHERE state='active') AS active,"
                    "count(*) FILTER (WHERE state='idle') AS idle,"
                    "count(*) FILTER (WHERE state='idle in transaction') AS idle_in_transaction,"
                    "count(*) FILTER (WHERE wait_event_type='Lock') AS waiting_on_lock "
                    "FROM pg_stat_activity"
                )
                current = _rows(cursor, 1)[0]
                cursor.execute("SELECT name,setting,unit,source FROM pg_settings WHERE name IN ('max_connections','superuser_reserved_connections','idle_in_transaction_session_timeout','statement_timeout') ORDER BY name")
                settings, _ = _rows(cursor, 10)
                cursor.execute(
                    "SELECT usename AS database_role,coalesce(nullif(application_name,''),'(unnamed)') AS application_name,"
                    "count(*) AS connections,count(*) FILTER (WHERE state='active') AS active,"
                    "count(*) FILTER (WHERE state='idle') AS idle,"
                    "count(*) FILTER (WHERE state='idle in transaction') AS idle_in_transaction "
                    "FROM pg_stat_activity WHERE pid<>pg_backend_pid() "
                    "GROUP BY usename,coalesce(nullif(application_name,''),'(unnamed)') "
                    "ORDER BY connections DESC,database_role,application_name LIMIT 100"
                )
                by_application, _ = _rows(cursor, 100)
        current["utilization_percent"] = round(100*current["connections"]/max(1,current["max_connections"]),2)
        current["idle_percent"] = round(100*current["idle"]/max(1,current["connections"]),2)
        current["active_percent"] = round(100*current["active"]/max(1,current["connections"]),2)
        high_pressure = current["utilization_percent"] >= 80
        oversized_idle_pool = current["connections"] >= 20 and current["idle_percent"] >= 50
        recommendations = []
        if high_pressure:
            recommendations.append("Connection capacity is under high pressure; identify the largest application pools and consolidate through an application pooler such as PgBouncer before increasing max_connections.")
        elif oversized_idle_pool:
            recommendations.append("Many sessions are idle; reduce per-process pool maxima or consolidate application pools, then consider PgBouncer if clients still require many connections.")
        else:
            recommendations.append("Current connection counts do not show clear pool saturation; size application pools from measured concurrent demand and recheck during peak load.")
        if current["idle_in_transaction"]:
            recommendations.append("Idle-in-transaction sessions are present; inspect transaction cleanup in the named applications and set an idle-in-transaction timeout only after reviewing application behavior.")
        if current["waiting_on_lock"]:
            recommendations.append("Sessions are waiting on locks; resolve transaction and lock contention before adding connections.")
        if current["active_percent"] >= 70:
            recommendations.append("Most sessions are active; tune query workload and database capacity before shrinking pools or adding more sessions.")
        return {"current": current, "settings": settings, "by_application": by_application,
                "pooler_recommended": high_pressure or oversized_idle_pool,
                "recommendations": recommendations, "changes_applied": False,
                "note": "Counts are an instantaneous snapshot across the instance; compare during peak workload before setting pool limits."}

    raise NotImplementedError(f"{name} is not implemented")
