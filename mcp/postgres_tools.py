from __future__ import annotations

import json
import itertools
import math
import re
import time
from typing import Any, Callable

import psycopg2
from psycopg2 import sql


_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|merge|copy|alter|drop|create|truncate|grant|revoke|call|do|vacuum|analyze|refresh|lock|set|reset|discard|reindex|cluster)\b|\binto\b|\bfor\s+(update|share|no\s+key\s+update|key\s+share)\b",
    re.IGNORECASE,
)
_DANGEROUS_FUNCTIONS = re.compile(
    r"\b(pg_terminate_backend|pg_cancel_backend|pg_reload_conf|pg_read_file|pg_read_binary_file|"
    r"pg_ls_dir|pg_stat_file|lo_import|lo_export|dblink|pg_notify|pg_create_physical_replication_slot|"
    r"pg_drop_replication_slot|pg_create_restore_point|nextval|setval|pg_advisory_[a-z_]+)\s*\(",
    re.IGNORECASE,
)


def _without_literals_and_comments(statement: str) -> str:
    """Blank quoted strings, identifiers and SQL comments for keyword checks."""
    result = list(statement)
    i = 0
    while i < len(statement):
        if statement.startswith("--", i):
            end = statement.find("\n", i + 2)
            end = len(statement) if end < 0 else end
            for j in range(i, end):
                result[j] = " "
            i = end
        elif statement.startswith("/*", i):
            depth, end = 1, i + 2
            while end < len(statement) and depth:
                if statement.startswith("/*", end):
                    depth += 1
                    end += 2
                elif statement.startswith("*/", end):
                    depth -= 1
                    end += 2
                else:
                    end += 1
            for j in range(i, end):
                result[j] = " "
            i = end
        elif statement[i] in ("'", '"'):
            quote = statement[i]
            start = i
            i += 1
            while i < len(statement):
                if statement[i] == quote:
                    if i + 1 < len(statement) and statement[i + 1] == quote:
                        i += 2
                        continue
                    i += 1
                    break
                if statement[i] == "\\" and quote == "'":
                    i += 2
                else:
                    i += 1
            for j in range(start, min(i, len(result))):
                result[j] = " "
        else:
            i += 1
    return "".join(result)


def validate_readonly_sql(statement: str) -> str:
    statement = statement.strip()
    if not statement:
        raise ValueError("sql must not be empty")
    stripped = _without_literals_and_comments(statement)
    if ";" in stripped.rstrip().rstrip(";") or stripped.count(";") > 1:
        raise ValueError("exactly one SQL statement is allowed")
    statement = statement.rstrip().removesuffix(";").strip()
    stripped = _without_literals_and_comments(statement)
    first = re.match(r"\s*([a-z]+)", stripped, re.IGNORECASE)
    if not first or first.group(1).lower() not in {"select", "with"}:
        raise ValueError("only SELECT or WITH queries are allowed")
    if _FORBIDDEN.search(stripped):
        raise ValueError("the query contains a write-capable or locking clause")
    if _DANGEROUS_FUNCTIONS.search(stripped):
        raise ValueError("the query calls a function with side effects or privileged file access")
    return statement


def _json_value(value: Any) -> Any:
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value).hex()
    if hasattr(value, "__float__") and value.__class__.__name__ == "Decimal":
        return float(value)
    return value


def _readonly(connection, timeout_ms: int = 60000) -> None:
    timeout_ms = max(100, min(int(timeout_ms), 300000))
    with connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION READ ONLY")
        cursor.execute("SELECT set_config('statement_timeout', %s, true)", (str(timeout_ms),))


def _rows(cursor, limit: int) -> tuple[list[dict[str, Any]], bool]:
    columns = [field.name for field in cursor.description or []]
    rows = cursor.fetchmany(limit + 1)
    truncated = len(rows) > limit
    rows = rows[:limit]
    return ([{key: _json_value(value) for key, value in zip(columns, row)} for row in rows], truncated)


def _configured_database() -> str:
    from postgres_mcp import _connection

    return str(_connection()["database"])


def _explain_with_hypopg(
    connection: Any,
    statement: str,
    index_definitions: list[str],
    analyze: bool,
    buffers: bool,
    output_format: str,
    timeout_ms: int,
) -> tuple[Any, list[str], list[int]]:
    """Explain a read-only query with session-local HypoPG indexes."""
    if not index_definitions:
        raise ValueError("at least one hypothetical index definition is required")
    normalized: list[str] = []
    for definition in index_definitions:
        candidate = str(definition).strip().rstrip(";").strip()
        if len(candidate) > 4000 or ";" in candidate or not re.match(
            r"^CREATE\s+(?:UNIQUE\s+)?INDEX\b", candidate, re.IGNORECASE
        ):
            raise ValueError("each hypothetical index must be one CREATE [UNIQUE] INDEX definition")
        normalized.append(candidate)

    plan = None
    names: list[str] = []
    sizes: list[int] = []
    extension_schema: str | None = None
    try:
        _readonly(connection, timeout_ms)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT n.nspname FROM pg_extension e JOIN pg_namespace n ON n.oid=e.extnamespace "
                "WHERE e.extname='hypopg'"
            )
            extension = cursor.fetchone()
            if not extension:
                raise RuntimeError("HypoPG is not installed in the selected database")
            extension_schema = str(extension[0])
            create_index = sql.SQL("SELECT indexrelid,indexname FROM {}.hypopg_create_index(%s)").format(
                sql.Identifier(extension_schema)
            )
            for definition in normalized:
                cursor.execute(create_index, (definition,))
                row = cursor.fetchone()
                if row is None:
                    raise RuntimeError("HypoPG did not accept a hypothetical index definition")
                sizes_query = sql.SQL("SELECT {}.hypopg_relation_size(%s)").format(
                    sql.Identifier(extension_schema)
                )
                cursor.execute(sizes_query, (row[0],))
                size_row = cursor.fetchone()
                names.append(str(row[1]))
                sizes.append(int(size_row[0] or 0) if size_row else 0)
            explain = "EXPLAIN (FORMAT " + ("JSON" if output_format == "json" else "TEXT")
            explain += ", ANALYZE " + ("true" if analyze else "false")
            explain += ", BUFFERS " + ("true" if buffers else "false") + ") " + statement
            cursor.execute(explain)
            row = cursor.fetchone()
            plan = _json_value(row[0]) if row else None
    finally:
        if extension_schema:
            try:
                connection.rollback()
                with connection.cursor() as cursor:
                    cursor.execute(
                        sql.SQL("SELECT {}.hypopg_reset()").format(sql.Identifier(extension_schema))
                    )
                connection.rollback()
            except Exception:
                connection.rollback()
    return plan, names, sizes


def _foreign_key_edges(connect: Callable[[], Any], schema: str | None = None,
                       include_row_counts: bool = True, exclude_extensions: bool = True,
                       limit: int = 1000) -> list[dict[str, Any]]:
    query = """SELECT pn.nspname AS parent_schema, pc.relname AS parent_table,
                      cn.nspname AS child_schema, cc.relname AS child_table,
                      con.conname AS constraint_name, con.confupdtype AS on_update_code,
                      con.confdeltype AS on_delete_code, con.confmatchtype AS match_code,
                      con.condeferrable AS deferrable, con.convalidated AS validated,
                      pg_get_constraintdef(con.oid, true) AS definition,
                      CASE WHEN %s THEN greatest(pc.reltuples,0)::bigint ELSE NULL END AS parent_estimated_rows,
                      CASE WHEN %s THEN greatest(cc.reltuples,0)::bigint ELSE NULL END AS child_estimated_rows
               FROM pg_constraint con
               JOIN pg_class cc ON cc.oid=con.conrelid
               JOIN pg_namespace cn ON cn.oid=cc.relnamespace
               JOIN pg_class pc ON pc.oid=con.confrelid
               JOIN pg_namespace pn ON pn.oid=pc.relnamespace
               WHERE con.contype='f' AND (%s IS NULL OR pn.nspname=%s OR cn.nspname=%s)
                 AND pn.nspname NOT IN ('pg_catalog','information_schema')
                 AND cn.nspname NOT IN ('pg_catalog','information_schema')
                 AND pn.nspname NOT LIKE 'pg_toast%%' AND cn.nspname NOT LIKE 'pg_toast%%'
                 AND (NOT %s OR (NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.classid='pg_class'::regclass AND d.objid=pc.oid AND d.refclassid='pg_extension'::regclass AND d.deptype='e')
                                 AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.classid='pg_class'::regclass AND d.objid=cc.oid AND d.refclassid='pg_extension'::regclass AND d.deptype='e')))
               ORDER BY pn.nspname,pc.relname,cn.nspname,cc.relname,con.conname LIMIT %s"""
    with connect() as connection:
        _readonly(connection)
        with connection.cursor() as cursor:
            cursor.execute(query, (include_row_counts, include_row_counts, schema, schema, schema,
                                   exclude_extensions, max(1, min(int(limit), 5000))))
            rows, _ = _rows(cursor, max(1, min(int(limit), 5000)))
    action_names = {"a":"NO ACTION", "r":"RESTRICT", "c":"CASCADE", "n":"SET NULL", "d":"SET DEFAULT"}
    match_names = {"f":"FULL", "p":"PARTIAL", "s":"SIMPLE"}
    for row in rows:
        row["on_update"] = action_names.get(row.pop("on_update_code"), "UNKNOWN")
        row["on_delete"] = action_names.get(row.pop("on_delete_code"), "UNKNOWN")
        row["match"] = match_names.get(row.pop("match_code"), "UNKNOWN")
    return rows


def _foreign_key_graph(edges: list[dict[str, Any]]) -> dict[str, Any]:
    adjacency: dict[str, set[str]] = {}
    nodes: set[str] = set()
    for edge in edges:
        parent=f"{edge['parent_schema']}.{edge['parent_table']}"
        child=f"{edge['child_schema']}.{edge['child_table']}"
        nodes.update((parent,child)); adjacency.setdefault(parent,set()).add(child); adjacency.setdefault(child,set())
    indegree={node:0 for node in nodes}
    for children in adjacency.values():
        for child in children: indegree[child]+=1
    ready=sorted(node for node,degree in indegree.items() if degree==0)
    order=[]
    while ready:
        node=ready.pop(0); order.append(node)
        for child in sorted(adjacency[node]):
            indegree[child]-=1
            if indegree[child]==0:
                ready.append(child); ready.sort()
    cyclic=sorted(node for node,degree in indegree.items() if degree>0)
    index=0; stack:list[str]=[]; on_stack:set[str]=set(); indices:dict[str,int]={}; low:dict[str,int]={}; components:list[list[str]]=[]
    def strong_connect(node:str)->None:
        nonlocal index
        indices[node]=index; low[node]=index; index+=1; stack.append(node); on_stack.add(node)
        for child in adjacency[node]:
            if child not in indices:
                strong_connect(child); low[node]=min(low[node],low[child])
            elif child in on_stack:
                low[node]=min(low[node],indices[child])
        if low[node]==indices[node]:
            component=[]
            while True:
                child=stack.pop(); on_stack.remove(child); component.append(child)
                if child==node: break
            if len(component)>1 or node in adjacency[node]: components.append(sorted(component))
    for node in sorted(nodes):
        if node not in indices: strong_connect(node)
    return {"nodes":sorted(nodes),"edges":len(edges),"topological_order":order,
            "cycle_nodes":sorted({node for component in components for node in component}),
            "cycle_components":components,"cycle_affected_nodes":cyclic,"has_cycles":bool(components)}


def run(name: str, args: dict[str, Any], connect: Callable[[], Any]) -> dict[str, Any]:
    if name == "diff_designated_db_catalog":
        from designated_db_tools import diff_designated_db_catalog

        return diff_designated_db_catalog(args)
    if name == "copy_designated_db_roles":
        from designated_db_tools import copy_designated_db_roles

        return copy_designated_db_roles(args)
    if name == "copy_designated_db_indexes":
        from designated_db_tools import copy_designated_db_indexes

        return copy_designated_db_indexes(args)
    if name == "copy_designated_db_constraints":
        from designated_db_tools import copy_designated_db_constraints

        return copy_designated_db_constraints(args)
    if name == "copy_designated_db_constraints_status":
        from designated_db_tools import copy_designated_db_constraints_status

        return copy_designated_db_constraints_status(args)
    if name == "copy_designated_db_table_data":
        from designated_db_tools import copy_designated_db_table_data

        return copy_designated_db_table_data(args)
    if name == "copy_designated_db_database":
        from designated_db_tools import copy_designated_db_database

        return copy_designated_db_database(args)
    if name == "partition_strategy_suggest":
        schema=str(args.get("schema","public")); table=str(args["table"])
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                cursor.execute("SELECT c.oid,c.relkind,greatest(c.reltuples,0)::bigint AS estimated_rows,pg_total_relation_size(c.oid) AS total_bytes,pg_get_partkeydef(c.oid) AS partition_key FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname=%s AND c.relname=%s AND c.relkind IN ('r','p')",(schema,table))
                relation=cursor.fetchone()
                if not relation: raise ValueError(f"table {schema}.{table} was not found")
                relation_oid,relkind,row_estimate,total_bytes,partition_key=relation
                cursor.execute("SELECT a.attname AS column,format_type(a.atttypid,a.atttypmod) AS data_type,s.n_distinct,s.null_frac FROM pg_attribute a LEFT JOIN pg_stats s ON s.schemaname=%s AND s.tablename=%s AND s.attname=a.attname WHERE a.attrelid=%s AND a.attnum>0 AND NOT a.attisdropped ORDER BY a.attnum",(schema,table,relation_oid))
                columns=[{"column":row[0],"data_type":row[1],"n_distinct":row[2],"null_fraction":row[3]} for row in cursor.fetchall()]
        if relkind=="p":
            return {"schema":schema,"table":table,"already_partitioned":True,"partition_key":partition_key,
                    "estimated_rows":row_estimate,"total_bytes":total_bytes,"recommendation":"retain_or_review_existing_partitioning","candidates":columns}
        time_columns=[item for item in columns if any(kind in item["data_type"].lower() for kind in ("date","timestamp"))]
        preferred_names={"created_at":0,"event_time":1,"occurred_at":2,"timestamp":3,"date":4,"updated_at":5}
        time_columns.sort(key=lambda item:(preferred_names.get(item["column"].lower(),20),item["null_fraction"] or 0,item["column"]))
        tenant_columns=[item for item in columns if item["column"].lower() in {"tenant_id","account_id","organization_id","org_id","customer_id"}]
        tenant_columns.sort(key=lambda item:(item["null_fraction"] or 0,item["column"]))
        large=row_estimate>=1_000_000 or total_bytes>=1_000_000_000
        if not large:
            method="none"; key=None; reason="The table is below the default size threshold; partitioning would add maintenance overhead without workload evidence."
        elif time_columns:
            method="range"; key=time_columns[0]["column"]; reason="A date/time column supports range pruning and retention windows; validate query predicates and retention policy first."
        elif tenant_columns:
            method="hash"; key=tenant_columns[0]["column"]; reason="A tenant key is a candidate for hash partitioning when queries commonly filter by tenant and volume is high."
        else:
            candidates=[item for item in columns if item["n_distinct"] is not None and (item["n_distinct"]<0 or item["n_distinct"]>=1000)]
            candidates.sort(key=lambda item:(item["null_fraction"] or 0,item["column"]))
            method="hash_candidate" if candidates else "none"; key=candidates[0]["column"] if candidates else None
            reason="No workload-independent partition key is clear; review query filters, write distribution, and retention before partitioning."
        return {"schema":schema,"table":table,"already_partitioned":False,"estimated_rows":row_estimate,
                "total_bytes":total_bytes,"size_threshold_met":large,"method":method,"partition_key_candidate":key,
                "reason":reason,"columns":columns,"mutated":False,
                "note":"Catalog estimates and column types do not reveal actual workload predicates or skew; treat this as a candidate, not a migration plan."}

    if name == "performance_baseline":
        from postgres_mcp import _tenant
        tenant=_tenant(args); baseline_name=str(args.get("name","default")).strip() or "default"
        if len(baseline_name)>200: raise ValueError("name is limited to 200 characters")
        with connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT to_regclass('public.performance_baselines')")
                if cursor.fetchone()[0] is None: raise RuntimeError("Apply mcp/sql/005_performance_baselines.sql before recording baselines")
                cursor.execute("SELECT d.datname AS database,pg_database_size(d.datname) AS database_size_bytes,pg_stat_database.xact_commit,pg_stat_database.xact_rollback,pg_stat_database.blks_read,pg_stat_database.blks_hit,pg_stat_database.tup_returned,pg_stat_database.tup_fetched,pg_stat_database.tup_inserted,pg_stat_database.tup_updated,pg_stat_database.tup_deleted,pg_stat_database.temp_bytes,pg_stat_database.deadlocks,pg_stat_database.stats_reset,current_setting('max_connections')::integer AS max_connections FROM pg_stat_database JOIN pg_database d ON d.datname=pg_stat_database.datname WHERE d.datname=current_database()")
                database_row=cursor.fetchone(); database_columns=[d.name for d in cursor.description]
                database_metrics=dict(zip(database_columns,database_row))
                cursor.execute("SELECT state,count(*)::bigint AS connections FROM pg_stat_activity WHERE datname=current_database() GROUP BY state ORDER BY state")
                connections=[{"state":row[0],"count":row[1]} for row in cursor.fetchall()]
                cursor.execute("SELECT count(*)::bigint AS user_tables,coalesce(sum(n_live_tup),0)::bigint AS estimated_live_rows,coalesce(sum(n_dead_tup),0)::bigint AS estimated_dead_rows,coalesce(sum(seq_scan),0)::bigint AS seq_scans,coalesce(sum(idx_scan),0)::bigint AS index_scans FROM pg_stat_user_tables")
                table_metrics=dict(zip([d.name for d in cursor.description],cursor.fetchone()))
                snapshot={"database":database_metrics,"connections_by_state":connections,"user_tables":table_metrics}
                cursor.execute("INSERT INTO public.performance_baselines(tenant_id,database_name,name,metrics) VALUES(%s::uuid,%s,%s,%s::jsonb) RETURNING id::text,captured_at",(tenant,database_metrics["database"],baseline_name,json.dumps(snapshot,default=str)))
                baseline_id,captured_at=cursor.fetchone()
        return {"baseline_id":baseline_id,"name":baseline_name,"database":database_metrics["database"],
                "captured_at":captured_at.isoformat(),"metrics":snapshot,
                "note":"Counters are PostgreSQL cumulative statistics at capture time; compare only snapshots from the same database and account for stats_reset."}

    if name == "why_is_this_slow":
        from postgres_analysis import _explain, _plan_summary
        analyze=bool(args.get("analyze",True))
        plan=_explain(str(args["sql"]),connect,analyze=analyze,buffers=analyze,output_format="json",timeout_ms=30000)
        plan_data=plan[0] if isinstance(plan,list) and plan else plan
        summary=_plan_summary(plan); findings=[]
        for node in summary["nodes"]:
            if node["node_type"]=="Seq Scan" and ((node["actual_rows"] or node["plan_rows"] or 0)>=100_000):
                findings.append({"kind":"large_sequential_scan","relation":node["relation"],"rows":node["actual_rows"] if analyze else node["plan_rows"],"suggestion":"Check filter selectivity, current statistics, and whether a suitable index matches the predicate."})
            if node["row_estimate_ratio"] is not None and (node["row_estimate_ratio"]>=10 or node["row_estimate_ratio"]<=0.1):
                findings.append({"kind":"row_estimate_mismatch","relation":node["relation"],"ratio":node["row_estimate_ratio"],"suggestion":"Consider refreshing statistics and checking correlated predicates or skew."})
            if node["node_type"]=="Nested Loop" and analyze and (node["actual_rows"] or 0)>=100_000:
                findings.append({"kind":"large_nested_loop","relation":node["relation"],"rows":node["actual_rows"],"suggestion":"Inspect join cardinality and indexes on the inner side of the join."})
        return {"analyze_executed":analyze,"plan_summary":summary,"findings":findings,
                "execution_time_ms":plan_data.get("Execution Time") if isinstance(plan_data,dict) else None,
                "planning_time_ms":plan_data.get("Planning Time") if isinstance(plan_data,dict) else None,
                "note":"This is a rule-based reading of a read-only EXPLAIN plan, not an LLM diagnosis."}

    if name == "dependency_graph":
        limit=max(1,min(int(args.get("limit",100)),1000))
        counts=bool(args.get("includeRowCounts",True))
        edges=_foreign_key_edges(connect,args.get("schema"),counts,
                                 bool(args.get("excludeExtensionSchemas",True)),limit)
        graph=_foreign_key_graph(edges)
        if args.get("compact"):
            edges=[{key:edge[key] for key in ("parent_schema","parent_table","child_schema","child_table","constraint_name","on_delete","on_update")} for edge in edges]
        return {"edges":edges,"graph":graph,"edge_count":len(edges),"truncated":len(edges)>=limit,
                "row_counts_are_estimates":counts}
    if name == "cascade_simulator":
        schema=str(args.get("schema","public")); table=str(args["table"])
        operation=str(args.get("operation","DELETE")).upper()
        if operation not in {"DELETE","DROP","TRUNCATE"}:
            raise ValueError("operation must be DELETE, DROP, or TRUNCATE")
        edges=_foreign_key_edges(connect,None,True,False,5000)
        root=f"{schema}.{table}"
        if not any(f"{edge['parent_schema']}.{edge['parent_table']}"==root for edge in edges):
            with connect() as connection:
                _readonly(connection)
                with connection.cursor() as cursor:
                    cursor.execute("SELECT greatest(c.reltuples,0)::bigint FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname=%s AND c.relname=%s AND c.relkind IN ('r','p')",(schema,table))
                    row=cursor.fetchone()
                    if row is None: raise ValueError(f"table {root!r} was not found")
                    root_rows=row[0]
        else:
            root_rows=next(edge["parent_estimated_rows"] for edge in edges if f"{edge['parent_schema']}.{edge['parent_table']}"==root)
        eligible=[]
        for edge in edges:
            if operation=="DELETE" and edge["on_delete"] not in {"CASCADE","SET NULL","SET DEFAULT"}: continue
            eligible.append(edge)
        adjacency:dict[str,list[dict[str,Any]]]={}
        for edge in eligible:
            parent=f"{edge['parent_schema']}.{edge['parent_table']}"
            adjacency.setdefault(parent,[]).append(edge)
        reached={root}; pending=[root]; effects=[]
        while pending:
            parent=pending.pop(0)
            for edge in adjacency.get(parent,[]):
                child=f"{edge['child_schema']}.{edge['child_table']}"
                effects.append({"table":child,"via_constraint":edge["constraint_name"],"parent":parent,
                                "on_delete":edge["on_delete"],"estimated_rows":edge["child_estimated_rows"] if operation=="TRUNCATE" else None})
                if child not in reached:
                    reached.add(child)
                    if operation!="DELETE" or edge["on_delete"]=="CASCADE": pending.append(child)
        affected=[root] if operation=="DROP" else [root,*sorted(reached-{root})]
        return {"operation":operation,"root_table":root,"root_estimated_rows":root_rows,
                "affected_tables":affected,"cascade_paths":effects,
                "cascade_path_count":len(effects),"complete":len(edges)<5000,
                "note":("TRUNCATE CASCADE follows all referencing foreign keys; row counts are planner estimates." if operation=="TRUNCATE" else
                        "DELETE includes ON DELETE CASCADE, SET NULL, and SET DEFAULT paths; descendant row counts depend on key values and cannot be inferred from catalog statistics." if operation=="DELETE" else
                        "DROP CASCADE removes dependent constraints and objects, not the referencing tables; this report lists referencing foreign-key constraints only.")}
    if name in {"cancel_query", "terminate_backend", "reset_query_stats", "pg_cluster_backup_status", "check_pg_dumpall_url_file", "run_pg_dumpall", "run_pg_cluster_backup", "ensure_local_postgres",
                "vacuum_parallel", "initialize_join_analysis_schema", "track_query_execution"}:
        from postgres_local_ops import run as run_local_ops

        return run_local_ops(name, args, connect)
    if name.startswith("migration_"):
        from postgres_migrations import run as run_migrations

        return run_migrations(name, args, connect)
    if name in {"enable_extension", "ensure_perf_extensions", "run_maintenance", "fix_bloat", "fix_performance"}:
        from postgres_maintenance import run as run_maintenance_tools

        return run_maintenance_tools(name, args, connect)
    if name == "constraint_analysis":
        return _constraint_analysis(args, connect)
    if name == "pg_vector_performance":
        return _vector_performance(args, connect)
    if name in {"check_replica_lag", "find_sensitive_columns", "find_unused_objects", "get_async_io_status", "get_user_functions_stats", "get_enums",
                "get_comments", "get_functions", "get_heavy_queries_by_cpu", "get_heavy_queries_by_io", "get_object_details",
                "get_per_backend_io_stats", "get_rls_policies", "get_top_queries", "get_triggers", "get_user_list",
                "get_wait_events", "get_wal_status", "get_wal_summarizer_status", "list_active_queries",
                "list_objects", "search_objects", "server_version", "show_settings", "recovery_status"}:
        from postgres_catalog_tools import run as run_catalog

        return run_catalog(name, args, connect)
    if name == "query":
        return run("execute_sql", args, connect)
    if name == "get_table_size_info":
        return run("table_sizes", args, connect)
    if name == "detect_bloat_risk":
        return _bloat_risk(args, connect)
    if name == "analyze_index_usage":
        return _index_usage(args, connect)
    if name == "analyze_parallel_waits":
        return _parallel_waits(args, connect)
    if name == "analyze_performance":
        return _performance(args, connect)
    if name == "detect_connection_spike":
        return _connection_spike(args, connect)
    if name == "detect_query_anomalies":
        return _query_stats("anomalies", args, connect)
    if name == "detect_n_plus_one":
        return _query_stats("n_plus_one", args, connect)
    if name == "query_plan_stats":
        return _query_stats("planning", args, connect)
    if name == "read_pg_stat_io":
        return _stat_io(args, connect)
    if name in {"analyze_bloat", "bloat_check", "vacuum_stats", "get_vacuum_effectiveness_analysis"}:
        return _vacuum_and_bloat(name, args, connect)
    if name in {"cache_hit_ratio", "get_current_database_info", "get_database_conflicts_stats", "get_index_io_stats",
                "get_lock_monitoring", "get_running_vacuum_operations", "get_autovacuum_activity", "get_autovacuum_status",
                "find_duplicate_indexes", "find_unindexed_foreign_keys", "index_stats", "list_blockers", "list_locks",
                "monitor_database", "replication_status", "unused_indexes", "audit_database", "pg_kcache_database_stats"}:
        return _database_diagnostics(name, args, connect)
    if name in {"analyze_explain_plan", "analyze_join_cardinality", "analyze_query_joins", "analyze_query_indexes", "analyze_view_hierarchy",
                "analyze_write_amplification", "capacity_planning", "connection_pool_optimize", "execute_explain",
                "analyze_workload_indexes", "diagnose_database_performance", "find_seq_scan_queries",
                "debug_database", "explain_view_flattened",
                "generate_schema_diagram", "get_schema_info", "identify_missing_indexes", "index_recommendations",
                "index_tuning_report",
                "get_join_graph", "get_join_summary", "get_table_interactions", "parallel_query_snapshot",
                "parallel_query_history", "pg_kcache_query_stats", "pg_partman_analyze_partition_health",
                "pg_partman_show_config", "query_plan_compare", "recommend_index_types",
                "postgres_performance_advisor", "recommend_indexes", "schema_snapshot", "statement_scan_audit",
                "system_health", "topological_sort", "uptime"}:
        from postgres_analysis import run as run_analysis

        return run_analysis(name, args, connect)
    if name in {"execute_sql", "designated_db_readonly_query"}:
        if args.get("list_databases"):
            return run("list_databases", {"include_system": True}, connect)
        database = args.get("dbname")
        if database and database != _configured_database():
            raise ValueError("dbname must match the database in the selected saved connection")
        statement = validate_readonly_sql(str(args.get("sql", "")))
        limit = max(1, min(int(args.get("max_rows", args.get("maxRows", 200))), 5000))
        try:
            with connect() as connection:
                _readonly(connection, int(args.get("statement_timeout_ms", 60000)))
                with connection.cursor() as cursor:
                    cursor.execute(statement)
                    rows, truncated = _rows(cursor, limit)
                    columns = [field.name for field in cursor.description or []]
            return {"columns": columns, "rows": rows, "row_count": len(rows), "truncated": truncated}
        except Exception as exc:
            if name == "designated_db_readonly_query" and not args.get("include_error_text", False):
                return {"error": "query failed; set include_error_text=true to return database error details"}
            raise exc

    if name == "explain_query":
        statement = validate_readonly_sql(str(args.get("sql", "")))
        fmt = args.get("format", "json")
        analyze = bool(args.get("analyze", False))
        buffers = bool(args.get("buffers", False))
        timeout = 30000 if analyze else 60000
        with connect() as connection:
            hypothetical_indexes = args.get("hypothetical_indexes") or []
            if hypothetical_indexes:
                plan, index_names, index_sizes = _explain_with_hypopg(
                    connection, statement, hypothetical_indexes, analyze, buffers, fmt, timeout
                )
                return {"plan": plan, "analyze": analyze, "format": fmt,
                        "hypothetical_indexes": [{"name": index_name, "estimated_size_bytes": size}
                                                   for index_name, size in zip(index_names, index_sizes, strict=True)]}
            _readonly(connection, timeout)
            with connection.cursor() as cursor:
                cursor.execute(
                    "EXPLAIN (FORMAT " + ("JSON" if fmt == "json" else "TEXT") +
                    (", ANALYZE true" if analyze else ", ANALYZE false") +
                    (", BUFFERS true" if buffers else "") + ") " + statement
                )
                row = cursor.fetchone()
        return {"plan": _json_value(row[0]) if row else None, "analyze": analyze, "format": fmt}

    if name == "export_query":
        statement = validate_readonly_sql(str(args.get("sql", "")))
        limit = max(1, min(int(args.get("max_rows", 1000)), 10000))
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                cursor.execute(statement)
                columns = [field.name for field in cursor.description or []]
                rows, truncated = _rows(cursor, limit)
        if args.get("format", "json") == "csv":
            import csv
            import io
            output = io.StringIO()
            writer = csv.DictWriter(output, fieldnames=columns)
            writer.writeheader()
            writer.writerows(rows)
            payload = output.getvalue()
        else:
            payload = json.dumps(rows, ensure_ascii=False, default=str)
        return {"format": args.get("format", "json"), "data": payload, "row_count": len(rows), "truncated": truncated}

    if name == "export_table":
        schema_name = str(args.get("schema", "public"))
        table_name = str(args["name"])
        limit = max(1, min(int(args.get("max_rows", 1000)), 10000))
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL("SELECT * FROM {}.{} LIMIT %s").format(
                    sql.Identifier(schema_name), sql.Identifier(table_name)), (limit + 1,))
                columns = [field.name for field in cursor.description or []]
                rows, truncated = _rows(cursor, limit)
        if args.get("format", "json") == "csv":
            import csv
            import io
            output = io.StringIO()
            writer = csv.DictWriter(output, fieldnames=columns)
            writer.writeheader()
            writer.writerows(rows)
            payload = output.getvalue()
        else:
            payload = json.dumps(rows, ensure_ascii=False, default=str)
        return {"format": args.get("format", "json"), "data": payload, "row_count": len(rows), "truncated": truncated}

    if name == "list_databases":
        include_system = bool(args.get("include_system", True))
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT datname, pg_get_userbyid(datdba) AS owner, pg_encoding_to_char(encoding) AS encoding, "
                    "datallowconn, pg_database_size(datname) AS size_bytes FROM pg_database "
                    "WHERE datallowconn AND (%s OR datistemplate=false) ORDER BY datname",
                    (include_system,),
                )
                rows, _ = _rows(cursor, 1000)
        return {"databases": rows}

    if name == "list_schemas":
        include_system = bool(args.get("include_system", False))
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT n.nspname AS schema_name, pg_get_userbyid(n.nspowner) AS owner, "
                    "CASE WHEN left(n.nspname,3)='pg_' OR n.nspname='information_schema' THEN 'system' ELSE 'user' END AS schema_type "
                    "FROM pg_namespace n WHERE (%s OR (left(n.nspname,3)<>'pg_' AND n.nspname <> 'information_schema')) ORDER BY 1",
                    (include_system,),
                )
                rows, _ = _rows(cursor, 2000)
        return {"schemas": rows}

    if name == "list_tables":
        schema_name = str(args.get("schema", "public"))
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT table_name, table_type FROM information_schema.tables WHERE table_schema=%s ORDER BY table_name",
                    (schema_name,),
                )
                rows, _ = _rows(cursor, 5000)
        return {"schema": schema_name, "tables": rows}

    if name in {"get_table_schema_info", "get_database_schema_info"}:
        schema_name = args.get("schema_name")
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                if name == "get_table_schema_info":
                    cursor.execute(
                        "SELECT column_name, data_type, is_nullable, column_default, ordinal_position "
                        "FROM information_schema.columns WHERE table_schema=%s AND table_name=%s ORDER BY ordinal_position",
                        (schema_name or "public", args["table_name"]),
                    )
                    rows, _ = _rows(cursor, 1000)
                    return {"schema": schema_name or "public", "table": args["table_name"], "columns": rows}
                if schema_name:
                    cursor.execute(
                        "SELECT table_name, table_type FROM information_schema.tables WHERE table_schema=%s ORDER BY table_name",
                        (schema_name,),
                    )
                    rows, _ = _rows(cursor, 5000)
                    return {"schema": schema_name, "objects": rows}
                cursor.execute(
                    "SELECT n.nspname AS schema_name, pg_get_userbyid(n.nspowner) AS owner "
                    "FROM pg_namespace n WHERE left(n.nspname,3)<>'pg_' "
                    "AND n.nspname <> 'information_schema' ORDER BY 1"
                )
                rows, _ = _rows(cursor, 2000)
        return {"schemas": rows}

    if name == "database_size":
        database = args.get("database") or _configured_database()
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_database_size(%s), pg_size_pretty(pg_database_size(%s))", (database, database))
                size, pretty = cursor.fetchone()
        return {"database": database, "size_bytes": size, "size_pretty": pretty}

    if name == "table_sizes":
        schema_name = args.get("schema")
        pattern = args.get("pattern")
        limit = max(1, min(int(args.get("limit", 10)), 500))
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT schemaname AS schema, relname AS table, pg_total_relation_size(relid) AS total_bytes, "
                    "pg_relation_size(relid) AS table_bytes, pg_indexes_size(relid) AS index_bytes "
                    "FROM pg_stat_user_tables WHERE (%s IS NULL OR schemaname=%s) AND (%s IS NULL OR relname ILIKE %s) "
                    "ORDER BY pg_total_relation_size(relid) DESC LIMIT %s",
                    (schema_name, schema_name, pattern, pattern, limit),
                )
                rows, _ = _rows(cursor, limit)
        return {"tables": rows}

    if name == "table_stats":
        schema_name, table_name = args.get("schema"), args.get("table")
        limit = max(1, min(int(args.get("limit", 10)), 500))
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT schemaname AS schema, relname AS table, seq_scan, seq_tup_read, idx_scan, idx_tup_fetch, "
                    "n_tup_ins, n_tup_upd, n_tup_del, n_live_tup, n_dead_tup, last_vacuum, last_autovacuum, "
                    "last_analyze, last_autoanalyze FROM pg_stat_user_tables "
                    "WHERE (%s IS NULL OR schemaname=%s) AND (%s IS NULL OR relname=%s) "
                    "ORDER BY seq_scan DESC LIMIT %s",
                    (schema_name, schema_name, table_name, table_name, limit),
                )
                rows, _ = _rows(cursor, limit)
        return {"tables": rows}

    if name == "seq_scan_tables":
        schema_name = args.get("schema")
        min_scans = max(0, int(args.get("minScans", 10)))
        limit = max(1, min(int(args.get("limit", 20)), 500))
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT schemaname AS schema, relname AS table, seq_scan, seq_tup_read, idx_scan, "
                    "n_live_tup, n_dead_tup FROM pg_stat_user_tables "
                    "WHERE seq_scan >= %s AND (%s IS NULL OR schemaname=%s) ORDER BY seq_scan DESC LIMIT %s",
                    (min_scans, schema_name, schema_name, limit),
                )
                rows, _ = _rows(cursor, limit)
        return {"tables": rows}

    if name == "get_table_io_stats":
        schema_name = str(args.get("schema_name", "public"))
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT s.schemaname AS schema, s.relname AS table, s.heap_blks_read, s.heap_blks_hit, "
                    "s.idx_blks_read, s.idx_blks_hit, s.toast_blks_read, s.toast_blks_hit, "
                    "s.tidx_blks_read, s.tidx_blks_hit FROM pg_statio_user_tables s "
                    "WHERE s.schemaname=%s ORDER BY (s.heap_blks_read+s.idx_blks_read) DESC, s.relname",
                    (schema_name,),
                )
                rows, _ = _rows(cursor, 5000)
        return {"schema": schema_name, "tables": rows}

    if name == "summarize_table":
        schema_name, table_name = str(args.get("schema", "public")), str(args["name"])
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT column_name, data_type, is_nullable, column_default, ordinal_position "
                    "FROM information_schema.columns WHERE table_schema=%s AND table_name=%s ORDER BY ordinal_position",
                    (schema_name, table_name),
                )
                columns, _ = _rows(cursor, 1000)
                if not columns:
                    raise ValueError(f"Table {schema_name}.{table_name} was not found or is not visible")
                cursor.execute(
                    "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname=%s AND tablename=%s ORDER BY indexname",
                    (schema_name, table_name),
                )
                indexes, _ = _rows(cursor, 1000)
                cursor.execute(
                    sql.SQL("SELECT * FROM {}.{} LIMIT 5").format(sql.Identifier(schema_name), sql.Identifier(table_name))
                )
                samples, _ = _rows(cursor, 5)
                cursor.execute(
                    "SELECT n_live_tup, n_dead_tup, seq_scan, idx_scan, last_vacuum, last_autovacuum, last_analyze, last_autoanalyze "
                    "FROM pg_stat_user_tables WHERE schemaname=%s AND relname=%s",
                    (schema_name, table_name),
                )
                stats, _ = _rows(cursor, 1)
        return {"schema": schema_name, "table": table_name, "columns": columns, "statistics": stats[0] if stats else None, "indexes": indexes, "sample_rows": samples}

    if name == "get_table_interactions":
        min_joins = max(0, int(args.get("min_joins", 0)))
        # pg_stat_statements is optional; report its absence as a capability state.
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                try:
                    cursor.execute("SELECT query, calls FROM pg_stat_statements WHERE dbid=(SELECT oid FROM pg_database WHERE datname=current_database()) ORDER BY calls DESC LIMIT 10000")
                    statements = cursor.fetchall()
                except psycopg2.Error as exc:
                    connection.rollback()
                    return {"available": False, "reason": "pg_stat_statements is not installed or accessible", "detail": str(exc).splitlines()[0][:300]}
        table_pattern = re.compile(r"\b(?:from|join)\s+((?:\"[^\"]+\"|[a-zA-Z_][\w$]*)(?:\.(?:\"[^\"]+\"|[a-zA-Z_][\w$]*))?)", re.IGNORECASE)
        counts: dict[tuple[str, str], int] = {}
        examples: dict[tuple[str, str], str] = {}
        for statement, calls in statements:
            visible = _without_literals_and_comments(str(statement))
            tables = list(dict.fromkeys(match.group(1).strip('"').lower() for match in table_pattern.finditer(visible)))
            for pair in itertools.combinations(sorted(tables), 2):
                counts[pair] = counts.get(pair, 0) + int(calls)
                examples.setdefault(pair, str(statement)[:500])
        interactions = [
            {"table_a": pair[0], "table_b": pair[1], "join_query_calls": count, "example_query": examples[pair]}
            for pair, count in sorted(counts.items(), key=lambda item: item[1], reverse=True)
            if count >= min_joins
        ]
        return {"available": True, "interactions": interactions[:200]}

    if name == "connection_stats":
        database = args.get("database")
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT datname AS database, state, count(*) AS connections "
                    "FROM pg_stat_activity WHERE (%s IS NULL OR datname=%s) GROUP BY datname, state ORDER BY datname, state",
                    (database, database),
                )
                rows, _ = _rows(cursor, 1000)
        return {"connections": rows}

    if name == "list_connections":
        from postgres_mcp import _connection
        record = _connection()
        return {"default": {key: record.get(key) for key in ("engine", "host", "port", "database", "username", "sslmode")}}

    if name == "analyze_db_health":
        mode = str(args.get("health_type", "all")).lower()
        allowed = {"all", "indexes", "connections", "vacuum", "sequences", "replication", "buffers", "limits"}
        if mode not in allowed:
            raise ValueError(f"health_type must be one of {', '.join(sorted(allowed))}")
        sections: dict[str, Any] = {}
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                if mode in {"all", "indexes"}:
                    cursor.execute("SELECT schemaname, tablename, indexname FROM pg_indexes i JOIN pg_index x ON x.indexrelid=(quote_ident(i.schemaname)||'.'||quote_ident(i.indexname))::regclass WHERE NOT x.indisvalid OR NOT x.indisready ORDER BY 1,2,3")
                    sections["invalid_indexes"], _ = _rows(cursor, 1000)
                if mode in {"all", "connections"}:
                    cursor.execute("SELECT state, count(*) AS connections FROM pg_stat_activity GROUP BY state ORDER BY state")
                    sections["connections"], _ = _rows(cursor, 100)
                if mode in {"all", "vacuum"}:
                    cursor.execute("SELECT schemaname, relname AS table, n_dead_tup, n_live_tup, last_autovacuum FROM pg_stat_user_tables WHERE n_dead_tup > 1000 ORDER BY n_dead_tup DESC LIMIT 100")
                    sections["vacuum_candidates"], _ = _rows(cursor, 100)
                if mode in {"all", "sequences"}:
                    cursor.execute(
                        "SELECT schemaname AS schema,sequencename AS sequence,data_type,last_value,min_value,max_value,"
                        "increment_by,cycle,CASE WHEN last_value IS NULL OR max_value=min_value THEN NULL "
                        "WHEN increment_by>0 THEN round(100.0*(last_value::numeric-min_value::numeric)/(max_value::numeric-min_value::numeric),2) "
                        "ELSE round(100.0*(max_value::numeric-last_value::numeric)/(max_value::numeric-min_value::numeric),2) END AS range_used_percent "
                        "FROM pg_sequences WHERE NOT cycle AND max_value<>min_value "
                        "AND CASE WHEN last_value IS NULL THEN false "
                        "WHEN increment_by>0 THEN 100.0*(last_value::numeric-min_value::numeric)/(max_value::numeric-min_value::numeric)>=80 "
                        "ELSE 100.0*(max_value::numeric-last_value::numeric)/(max_value::numeric-min_value::numeric)>=80 END "
                        "ORDER BY range_used_percent DESC,schemaname,sequencename LIMIT 100"
                    )
                    sections["sequences_near_exhaustion"], _ = _rows(cursor, 100)
                if mode in {"all", "replication"}:
                    cursor.execute("SELECT application_name, state, sync_state, write_lag, flush_lag, replay_lag FROM pg_stat_replication ORDER BY application_name")
                    sections["replication"], _ = _rows(cursor, 100)
                if mode in {"all", "buffers"}:
                    cursor.execute(
                        "SELECT d.datname AS database,d.blks_hit,d.blks_read,"
                        "round(100.0*d.blks_hit/nullif(d.blks_hit+d.blks_read,0),2) AS cache_hit_percent,"
                        "d.temp_files,d.temp_bytes,pg_size_bytes(s.setting||CASE WHEN s.unit IS NULL THEN '' ELSE ' '||s.unit END) AS shared_buffers_bytes "
                        "FROM pg_stat_database d CROSS JOIN pg_settings s "
                        "WHERE d.datname=current_database() AND s.name='shared_buffers'"
                    )
                    row, _ = _rows(cursor, 1)
                    sections["buffer_health"] = row[0] if row else {}
                if mode in {"all", "limits"}:
                    cursor.execute("SELECT current_setting('max_connections')::integer AS max_connections, count(*) AS current_connections, round(100.0*count(*)/nullif(current_setting('max_connections')::integer,0),1) AS percent_used FROM pg_stat_activity")
                    row, _ = _rows(cursor, 1)
                    sections["connection_capacity"] = row[0] if row else {}
        return {"health_type": mode, "checks": sections}

    raise NotImplementedError(f"{name} is not implemented")


def _bloat_risk(args: dict[str, Any], connect: Callable[[], Any]) -> dict[str, Any]:
    schema_name = args.get("schema")
    min_rows = max(0, int(args.get("min_rows", 1000)))
    with connect() as connection:
        _readonly(connection)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT schemaname AS schema, relname AS table, n_live_tup, n_dead_tup, "
                "round(100.0*n_dead_tup/nullif(n_live_tup+n_dead_tup,0),2) AS dead_tuple_percent, "
                "pg_total_relation_size(relid) AS total_bytes, last_autovacuum, "
                "now()-last_autovacuum AS since_autovacuum "
                "FROM pg_stat_user_tables WHERE n_live_tup >= %s AND n_dead_tup > 0 "
                "AND (%s IS NULL OR schemaname=%s) "
                "ORDER BY (n_dead_tup::numeric/nullif(n_live_tup+n_dead_tup,0)) DESC, n_dead_tup DESC LIMIT 500",
                (min_rows, schema_name, schema_name),
            )
            rows, _ = _rows(cursor, 500)
    return {"risk_estimates": rows, "method": "dead tuple ratio and vacuum recency; this is a risk estimate, not a physical bloat measurement"}


def _index_usage(args: dict[str, Any], connect: Callable[[], Any]) -> dict[str, Any]:
    schema_name = str(args.get("schema", "public"))
    table_name = args.get("tableName") or args.get("table")
    min_size = max(0, int(args.get("minSizeBytes", 0)))
    show_unused = bool(args.get("showUnused", True))
    show_duplicates = bool(args.get("showDuplicates", True))
    with connect() as connection:
        _readonly(connection)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT s.schemaname AS schema, s.relname AS table, s.indexrelname AS index, "
                "s.idx_scan, s.idx_tup_read, s.idx_tup_fetch, pg_relation_size(s.indexrelid) AS size_bytes, "
                "i.indisunique AS is_unique, i.indisprimary AS is_primary, am.amname AS access_method, "
                "pg_get_expr(i.indpred,i.indrelid) AS predicate, "
                "(SELECT array_agg(pg_get_indexdef(i.indexrelid,n,true) ORDER BY n)::text "
                "FROM generate_series(1,i.indnatts) n) AS indexed_keys "
                "FROM pg_stat_user_indexes s JOIN pg_index i ON i.indexrelid=s.indexrelid "
                "JOIN pg_class ic ON ic.oid=s.indexrelid JOIN pg_am am ON am.oid=ic.relam "
                "WHERE s.schemaname=%s AND (%s IS NULL OR s.relname=%s) AND pg_relation_size(s.indexrelid)>=%s "
                "ORDER BY pg_relation_size(s.indexrelid) DESC",
                (schema_name, table_name, table_name, min_size),
            )
            indexes, _ = _rows(cursor, 5000)
    unused = [row for row in indexes if row["idx_scan"] == 0 and not row["is_unique"] and not row["is_primary"]] if show_unused else []
    groups: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
    if show_duplicates:
        for row in indexes:
            signature = (row["schema"], row["table"], row["access_method"], row["indexed_keys"], row["predicate"])
            groups.setdefault(signature, []).append(row)
    duplicates = [group for group in groups.values() if len(group) > 1]
    return {"schema": schema_name, "unused_indexes": unused, "duplicate_index_groups": duplicates}


def _parallel_waits(args: dict[str, Any], connect: Callable[[], Any]) -> dict[str, Any]:
    samples = max(1, min(int(args.get("samples", 3)), 20))
    interval = max(0.0, min(float(args.get("interval_seconds", 1)), 5.0))
    minimum_elapsed = max(0.0, float(args.get("min_elapsed_seconds", 0)))
    pattern = args.get("query_pattern")
    observations: dict[int, dict[str, Any]] = {}
    for sample in range(samples):
        with connect() as connection:
            _readonly(connection, 10000)
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT leader_pid, pid, state, wait_event_type, wait_event, query, "
                    "extract(epoch FROM (now()-query_start)) AS elapsed_seconds "
                    "FROM pg_stat_activity WHERE leader_pid IS NOT NULL "
                    "AND state='active' AND (%s IS NULL OR query ILIKE %s) "
                    "AND extract(epoch FROM (now()-query_start)) >= %s ORDER BY leader_pid,pid",
                    (pattern, f"%{pattern}%" if pattern else None, minimum_elapsed),
                )
                rows = cursor.fetchall()
        for leader, pid, state, wait_type, wait_event, query_text, elapsed in rows:
            item = observations.setdefault(int(leader), {"leader_pid": int(leader), "workers_seen": set(), "waiting_samples": 0, "active_samples": 0, "query": str(query_text)[:500], "elapsed_seconds": float(elapsed)})
            item["workers_seen"].add(int(pid))
            item["active_samples"] += 1
            if wait_type:
                item["waiting_samples"] += 1
        if sample + 1 < samples and interval:
            time.sleep(interval)
    result = [{**item, "workers_seen": sorted(item["workers_seen"])} for item in observations.values()]
    return {"samples": samples, "interval_seconds": interval, "parallel_queries": sorted(result, key=lambda row: row["leader_pid"])}


def _performance(args: dict[str, Any], connect: Callable[[], Any]) -> dict[str, Any]:
    long_seconds = max(1.0, float(args.get("long_running_seconds", 30)))
    limit = max(1, min(int(args.get("limit", 20)), 200))
    sections: dict[str, Any] = {}
    with connect() as connection:
        _readonly(connection)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pid, usename, application_name, state, wait_event_type, wait_event, "
                "extract(epoch FROM (now()-query_start)) AS elapsed_seconds, left(query,1000) AS query "
                "FROM pg_stat_activity WHERE state='active' AND pid<>pg_backend_pid() "
                "AND query_start < now()-(%s * interval '1 second') ORDER BY query_start LIMIT %s",
                (long_seconds, limit),
            )
            sections["long_running_queries"], _ = _rows(cursor, limit)
            cursor.execute(
                "SELECT pid, pg_blocking_pids(pid) AS blocking_pids, usename, application_name, left(query,1000) AS query "
                "FROM pg_stat_activity WHERE cardinality(pg_blocking_pids(pid))>0 ORDER BY pid LIMIT %s", (limit,)
            )
            sections["blocked_queries"], _ = _rows(cursor, limit)
            cursor.execute(
                "SELECT datname AS database, blks_hit, blks_read, round(100.0*blks_hit/nullif(blks_hit+blks_read,0),2) AS cache_hit_percent "
                "FROM pg_stat_database WHERE datname=current_database()"
            )
            row, _ = _rows(cursor, 1)
            sections["cache_hit"] = row[0] if row else None
            cursor.execute(
                "SELECT schemaname AS schema, relname AS table, seq_scan, idx_scan, n_live_tup "
                "FROM pg_stat_user_tables ORDER BY seq_scan DESC LIMIT %s", (limit,)
            )
            sections["sequential_scan_tables"], _ = _rows(cursor, limit)
    return {"long_running_threshold_seconds": long_seconds, "checks": sections}


def _connection_spike(args: dict[str, Any], connect: Callable[[], Any]) -> dict[str, Any]:
    warning = max(1.0, min(float(args.get("warningPercent", 70)), 100.0))
    with connect() as connection:
        _readonly(connection)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT usename, application_name, state, count(*) AS connections, "
                "current_setting('max_connections')::integer AS max_connections, "
                "round(100.0*count(*)/nullif(current_setting('max_connections')::integer,0),2) AS percent_capacity "
                "FROM pg_stat_activity GROUP BY usename, application_name, state "
                "ORDER BY count(*) DESC, usename, application_name"
            )
            rows, _ = _rows(cursor, 1000)
    return {"warning_percent": warning, "concentrations": rows,
            "warnings": [row for row in rows if row["percent_capacity"] is not None and float(row["percent_capacity"]) >= warning]}


def _query_stats(mode: str, args: dict[str, Any], connect: Callable[[], Any]) -> dict[str, Any]:
    limit = max(1, min(int(args.get("limit", 20)), 200))
    min_calls = max(1, int(args.get("min_calls", 10)))
    with connect() as connection:
        _readonly(connection)
        with connection.cursor() as cursor:
            try:
                if mode == "planning":
                    truncate = max(20, min(int(args.get("truncateQuery", 100)), 1000))
                    cursor.execute(
                        "SELECT queryid, calls, total_plan_time, mean_plan_time, total_exec_time, mean_exec_time, "
                        "left(query,%s) AS query FROM pg_stat_statements ORDER BY total_plan_time DESC LIMIT %s",
                        (truncate, limit),
                    )
                elif mode == "anomalies":
                    threshold = max(1.0, float(args.get("threshold", 2.0)))
                    cursor.execute(
                        "SELECT queryid, calls, mean_exec_time, stddev_exec_time, max_exec_time, min_exec_time, "
                        "CASE WHEN mean_exec_time>0 THEN stddev_exec_time/mean_exec_time ELSE 0 END AS coefficient_of_variation, "
                        "left(query,1000) AS query FROM pg_stat_statements WHERE calls >= %s "
                        "AND mean_exec_time>0 AND stddev_exec_time/mean_exec_time >= %s "
                        "ORDER BY coefficient_of_variation DESC LIMIT %s",
                        (min_calls, threshold, limit),
                    )
                else:
                    cursor.execute(
                        "SELECT queryid, calls, rows, mean_exec_time, left(query,1000) AS query "
                        "FROM pg_stat_statements WHERE calls >= %s ORDER BY calls DESC LIMIT %s",
                        (min_calls, limit),
                    )
                rows, _ = _rows(cursor, limit)
            except psycopg2.Error as exc:
                connection.rollback()
                return {"available": False, "reason": "pg_stat_statements is not installed or accessible", "detail": str(exc).splitlines()[0][:300]}
    return {"available": True, "statistics": rows}


def _stat_io(args: dict[str, Any], connect: Callable[[], Any]) -> dict[str, Any]:
    limit = max(1, min(int(args.get("limit", 100)), 1000))
    with connect() as connection:
        _readonly(connection)
        with connection.cursor() as cursor:
            try:
                cursor.execute(
                    "SELECT backend_type, object, context, reads, read_time, writes, write_time, writebacks, "
                    "writeback_time, extends, extend_time, op_bytes, hits, evictions, reuses, fsyncs, fsync_time, stats_reset "
                    "FROM pg_stat_io ORDER BY reads+writes+hits DESC LIMIT %s", (limit,)
                )
                rows, _ = _rows(cursor, limit)
            except psycopg2.Error as exc:
                connection.rollback()
                return {"available": False, "reason": "pg_stat_io requires PostgreSQL 16 or later", "detail": str(exc).splitlines()[0][:300]}
    return {"available": True, "statistics": rows}


def _vacuum_and_bloat(name: str, args: dict[str, Any], connect: Callable[[], Any]) -> dict[str, Any]:
    schema_name = args.get("schema", args.get("schema_name"))
    table_name = args.get("table")
    limit = max(1, min(int(args.get("limit", 30)), 500))
    min_dead_pct = max(0.0, min(float(args.get("min_dead_pct", 0)), 100.0))
    use_pgstattuple = name == "analyze_bloat" and bool(args.get("use_pgstattuple", False))
    max_detail_bytes = max(0, int(args.get("max_detail_bytes", 268435456)))
    with connect() as connection:
        _readonly(connection)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT schemaname AS schema, relname AS table, n_live_tup, n_dead_tup, "
                "round(100.0*n_dead_tup/nullif(n_live_tup+n_dead_tup,0),2) AS dead_tuple_percent, "
                "pg_total_relation_size(relid) AS total_bytes, last_vacuum, last_autovacuum, "
                "last_analyze, last_autoanalyze, age(relfrozenxid) AS xid_age "
                "FROM pg_stat_user_tables s JOIN pg_class c ON c.oid=s.relid "
                "WHERE (%s IS NULL OR schemaname=%s) AND (%s IS NULL OR relname=%s) "
                "AND (%s IS NULL OR n_live_tup+n_dead_tup>0) "
                "ORDER BY n_dead_tup DESC LIMIT %s",
                (schema_name, schema_name, table_name, table_name, schema_name, limit),
            )
            rows, _ = _rows(cursor, limit)
    if name == "analyze_bloat":
        if use_pgstattuple:
            physical_budget_used = 0
            with connect() as connection:
                _readonly(connection)
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT n.nspname FROM pg_extension e JOIN pg_namespace n ON n.oid=e.extnamespace "
                        "WHERE e.extname='pgstattuple'"
                    )
                    extension = cursor.fetchone()
                    if extension:
                        extension_schema = str(extension[0])
                        scan_order = sorted(
                            enumerate(rows),
                            key=lambda pair: (int(pair[1].get("total_bytes") or 0), pair[0]),
                        )
                        for index, row in scan_order:
                            table_bytes = int(row.get("total_bytes") or 0)
                            if table_bytes > max_detail_bytes - physical_budget_used:
                                row["physical_measurement_status"] = "skipped_over_max_detail_bytes"
                                continue
                            relation = sql.SQL("{}.{}").format(
                                sql.Identifier(str(row["schema"])), sql.Identifier(str(row["table"]))
                            ).as_string(connection)
                            try:
                                cursor.execute("SAVEPOINT pgstattuple_measure")
                                cursor.execute(
                                    sql.SQL("SELECT * FROM {}.pgstattuple(%s::regclass)").format(
                                        sql.Identifier(extension_schema)
                                    ),
                                    (relation,),
                                )
                                values = cursor.fetchone()
                                columns = [item.name for item in cursor.description]
                                row["physical_bloat"] = dict(zip(columns, values)) if values else None
                                row["physical_measurement_status"] = "measured" if values else "no_result"
                                physical_budget_used += table_bytes
                                cursor.execute("RELEASE SAVEPOINT pgstattuple_measure")
                            except psycopg2.Error as exc:
                                cursor.execute("ROLLBACK TO SAVEPOINT pgstattuple_measure")
                                cursor.execute("RELEASE SAVEPOINT pgstattuple_measure")
                                row["physical_measurement_status"] = "measurement_error"
                                row["physical_measurement_error"] = str(exc).splitlines()[0][:300]
                    else:
                        for row in rows:
                            row["physical_measurement_status"] = "pgstattuple_not_installed"
            def dead_ratio(row: dict[str, Any]) -> float:
                value = (
                    (row.get("physical_bloat") or {}).get("dead_tuple_percent")
                    if row.get("physical_measurement_status") == "measured"
                    else row.get("dead_tuple_percent")
                )
                return float(value or 0)

            rows = [row for row in rows if dead_ratio(row) >= min_dead_pct]
            return {
                "tables": rows,
                "method": "pgstattuple where measured; catalog dead-tuple estimates for skipped tables",
                "pgstattuple_available": bool(extension),
                "physical_scan_budget_bytes": max_detail_bytes,
                "physical_scan_bytes": physical_budget_used,
                "note": "pgstattuple scans are bounded by max_detail_bytes across the selected tables; skipped or failed measurements retain catalog-based estimates.",
            }
        rows = [row for row in rows if row["dead_tuple_percent"] is not None and float(row["dead_tuple_percent"]) >= min_dead_pct]
        return {"tables": rows, "method": "catalog-based dead-tuple estimate; not a physical free-space measurement"}
    if name == "bloat_check":
        return {"tables": rows, "note": "dead tuple counts do not determine reclaimable bytes"}
    if name == "vacuum_stats":
        return {"tables": rows}
    return {"maintenance": rows}


def _database_diagnostics(name: str, args: dict[str, Any], connect: Callable[[], Any]) -> dict[str, Any]:
    if name == "find_duplicate_indexes":
        return _index_usage({"schema": args.get("schema", "public"), "showUnused": False, "showDuplicates": True}, connect)
    if name == "get_lock_monitoring":
        return _database_diagnostics("list_locks", args, connect)
    if name == "find_unindexed_foreign_keys":
        schema_name = args.get("schema", "public")
        query = """SELECT ns.nspname AS schema, rel.relname AS table, con.conname AS foreign_key,
                          array_agg(att.attname ORDER BY key.ordinality) AS columns,
                          con.confrelid::regclass::text AS referenced_table
                   FROM pg_constraint con
                   JOIN pg_class rel ON rel.oid=con.conrelid
                   JOIN pg_namespace ns ON ns.oid=rel.relnamespace
                   CROSS JOIN LATERAL unnest(con.conkey) WITH ORDINALITY AS key(attnum,ordinality)
                   JOIN pg_attribute att ON att.attrelid=rel.oid AND att.attnum=key.attnum
                   WHERE con.contype='f' AND ns.nspname=%s
                     AND NOT EXISTS (
                       SELECT 1 FROM pg_index i WHERE i.indrelid=con.conrelid AND i.indisvalid
                         AND i.indnkeyatts >= cardinality(con.conkey)
                         AND NOT EXISTS (SELECT 1 FROM unnest(con.conkey) WITH ORDINALITY fk(attnum,ordinality)
                                         WHERE i.indkey[fk.ordinality-1]::smallint <> fk.attnum)
                     )
                   GROUP BY ns.nspname,rel.relname,con.conname,con.confrelid ORDER BY rel.relname,con.conname"""
        return _simple_query(query, (schema_name,), connect, 2000, "foreign_keys")

    if name == "cache_hit_ratio":
        query = """SELECT current_database() AS database,
                          sum(heap_blks_hit)::bigint AS heap_hits, sum(heap_blks_read)::bigint AS heap_reads,
                          round(100.0*sum(heap_blks_hit)/nullif(sum(heap_blks_hit+heap_blks_read),0),2) AS heap_hit_percent,
                          sum(idx_blks_hit)::bigint AS index_hits, sum(idx_blks_read)::bigint AS index_reads,
                          round(100.0*sum(idx_blks_hit)/nullif(sum(idx_blks_hit+idx_blks_read),0),2) AS index_hit_percent
                   FROM pg_statio_user_tables"""
        return _simple_query(query, (), connect, 1, "cache")

    if name == "get_current_database_info":
        query = """SELECT current_database() AS database, current_user AS user_name,
                          inet_server_addr()::text AS server_address, inet_server_port() AS server_port,
                          pg_encoding_to_char(d.encoding) AS encoding, pg_database_size(d.datname) AS size_bytes,
                          pg_size_pretty(pg_database_size(d.datname)) AS size_pretty,
                          current_setting('server_version') AS server_version
                   FROM pg_database d WHERE d.datname=current_database()"""
        return _simple_query(query, (), connect, 1, "database")

    if name == "get_database_conflicts_stats":
        return _simple_query("SELECT datname AS database, confl_tablespace, confl_lock, confl_snapshot, confl_bufferpin, confl_deadlock FROM pg_stat_database_conflicts WHERE datname=current_database()", (), connect, 1, "conflicts")

    if name == "get_index_io_stats":
        schema_name = args.get("schema_name", "public")
        query = """SELECT schemaname AS schema, relname AS table, indexrelname AS index,
                          idx_blks_read, idx_blks_hit,
                          round(100.0*idx_blks_hit/nullif(idx_blks_hit+idx_blks_read,0),2) AS hit_percent
                   FROM pg_statio_user_indexes WHERE schemaname=%s ORDER BY idx_blks_read DESC,indexrelname"""
        return _simple_query(query, (schema_name,), connect, 5000, "indexes")

    if name == "index_stats":
        return run("table_stats", {"schema": args.get("schema"), "table": args.get("table"), "limit": args.get("limit", 10)}, connect)

    if name == "unused_indexes":
        schema_name = args.get("schema")
        limit = max(1, min(int(args.get("limit", 20)), 500))
        query = """SELECT s.schemaname AS schema, s.relname AS table, s.indexrelname AS index,
                          s.idx_scan, pg_relation_size(s.indexrelid) AS size_bytes, i.indisunique AS is_unique,
                          i.indisprimary AS is_primary
                   FROM pg_stat_user_indexes s JOIN pg_index i ON i.indexrelid=s.indexrelid
                   WHERE s.idx_scan=0 AND (%s IS NULL OR s.schemaname=%s)
                   ORDER BY pg_relation_size(s.indexrelid) DESC LIMIT %s"""
        result = _simple_query(query, (schema_name, schema_name, limit), connect, limit, "indexes")
        if args.get("summary"):
            rows = result["indexes"]
            return {"count": len(rows), "total_bytes": sum(int(row["size_bytes"]) for row in rows), "indexes": rows}
        return result

    if name in {"list_locks", "get_lock_monitoring"}:
        granted = args.get("granted_only")
        limit = max(1, min(int(args.get("limit", 100)), 1000))
        query = """SELECT l.pid, a.usename, a.application_name, a.state, l.locktype,
                          l.mode, l.granted, l.relation::regclass::text AS relation,
                          l.transactionid, l.virtualxid, a.wait_event_type, a.wait_event,
                          extract(epoch FROM (now()-a.query_start)) AS query_seconds, left(a.query,1000) AS query
                   FROM pg_locks l LEFT JOIN pg_stat_activity a ON a.pid=l.pid
                   WHERE (%s IS NULL OR l.granted=%s) ORDER BY l.granted,l.pid LIMIT %s"""
        return _simple_query(query, (granted, granted, limit), connect, limit, "locks")

    if name == "list_blockers":
        min_wait = max(0.0, float(args.get("min_wait_seconds", 0)))
        include_granted = bool(args.get("include_granted", False))
        query = """SELECT blocked.pid AS blocked_pid, blocked.usename AS blocked_user,
                          blocked.application_name AS blocked_application, blockers.blocking_pid,
                          blocker.usename AS blocking_user, blocker.application_name AS blocking_application,
                          extract(epoch FROM (now()-blocked.query_start)) AS blocked_seconds,
                          left(blocked.query,1000) AS blocked_query, left(blocker.query,1000) AS blocking_query
                   FROM pg_stat_activity blocked
                   CROSS JOIN LATERAL unnest(pg_blocking_pids(blocked.pid)) blockers(blocking_pid)
                   JOIN pg_stat_activity blocker ON blocker.pid=blockers.blocking_pid
                   WHERE extract(epoch FROM (now()-blocked.query_start)) >= %s
                     AND (%s OR blocked.state='active') ORDER BY blocked.query_start"""
        return _simple_query(query, (min_wait, include_granted), connect, 1000, "blockers")

    if name == "get_running_vacuum_operations":
        query = """SELECT p.pid, a.usename, a.application_name, p.relid::regclass::text AS relation,
                          p.phase, p.heap_blks_total, p.heap_blks_scanned, p.heap_blks_vacuumed,
                          p.index_vacuum_count, p.num_dead_tuples, p.max_dead_tuples,
                          extract(epoch FROM (now()-a.query_start)) AS elapsed_seconds
                   FROM pg_stat_progress_vacuum p LEFT JOIN pg_stat_activity a USING (pid) ORDER BY p.pid"""
        return _simple_query(query, (), connect, 1000, "operations", optional=True)

    if name == "get_autovacuum_activity":
        schema_name = args.get("schema_name")
        hours_back = max(1, min(int(args.get("hours_back", 24)), 8760))
        limit = max(1, min(int(args.get("limit", 50)), 1000))
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                cursor.execute("SELECT pid, usename, application_name, state, wait_event_type, wait_event, query_start, left(query,1000) AS query FROM pg_stat_activity WHERE backend_type='autovacuum worker' ORDER BY query_start LIMIT %s", (limit,))
                active, _ = _rows(cursor, limit)
                cursor.execute("SELECT schemaname AS schema, relname AS table, n_live_tup, n_dead_tup, last_autovacuum, autovacuum_count, (n_dead_tup >= greatest(cfg.autovacuum_vacuum_threshold, floor(cfg.autovacuum_vacuum_scale_factor*n_live_tup))) AS vacuum_due FROM pg_stat_user_tables s JOIN pg_class c ON c.oid=s.relid CROSS JOIN LATERAL (SELECT current_setting('autovacuum_vacuum_threshold')::bigint AS autovacuum_vacuum_threshold, current_setting('autovacuum_vacuum_scale_factor')::numeric AS autovacuum_vacuum_scale_factor) cfg WHERE (%s IS NULL OR schemaname=%s) AND (last_autovacuum IS NULL OR last_autovacuum > now()-(%s*interval '1 hour') OR n_dead_tup>0) ORDER BY n_dead_tup DESC LIMIT %s", (schema_name, schema_name, hours_back, limit))
                tables, _ = _rows(cursor, limit)
        return {"active_autovacuum": active, "recent_or_due_tables": tables, "hours_back": hours_back}

    if name == "get_autovacuum_status":
        schema_name = args.get("schema_name")
        limit = max(1, min(int(args.get("limit", 50)), 1000))
        query = """SELECT schemaname AS schema, relname AS table, n_live_tup, n_dead_tup,
                          last_autovacuum, autovacuum_count, last_autoanalyze,
                          c.reloptions AS reloptions
                   FROM pg_stat_user_tables s JOIN pg_class c ON c.oid=s.relid
                   WHERE (%s IS NULL OR schemaname=%s) ORDER BY n_dead_tup DESC LIMIT %s"""
        return _simple_query(query, (schema_name, schema_name, limit), connect, limit, "tables")

    if name == "get_vacuum_effectiveness_analysis":
        return _vacuum_and_bloat("vacuum_stats", {"schema": args.get("schema_name"), "limit": args.get("limit", 30)}, connect)

    if name == "replication_status":
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_is_in_recovery() AS is_standby, current_setting('wal_level') AS wal_level")
                role = _rows(cursor, 1)[0]
                cursor.execute("SELECT application_name, client_addr::text AS client_address, state, sync_state, sent_lsn::text, write_lsn::text, flush_lsn::text, replay_lsn::text, write_lag, flush_lag, replay_lag FROM pg_stat_replication ORDER BY application_name")
                primary, _ = _rows(cursor, 100)
                cursor.execute("SELECT status, sender_host, sender_port, received_lsn::text, latest_end_lsn::text, latest_end_time, now()-latest_end_time AS replay_delay FROM pg_stat_wal_receiver")
                receiver, _ = _rows(cursor, 10)
        return {"role": "standby" if role["is_standby"] else "primary", "primary_replication": primary, "standby_receiver": receiver}

    if name == "monitor_database":
        include_tables = bool(args.get("includeTables", False))
        include_queries = bool(args.get("includeQueries", False))
        include_locks = bool(args.get("includeLocks", False))
        include_replication = bool(args.get("includeReplication", False))
        thresholds = args.get("alertThresholds") or {}
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                cursor.execute("SELECT current_database() AS database, (SELECT count(*) FROM pg_stat_activity) AS connections, current_setting('max_connections')::integer AS max_connections, (SELECT count(*) FROM pg_stat_activity WHERE state='active') AS active_queries, pg_database_size(current_database()) AS size_bytes")
                summary = _rows(cursor, 1)[0]
                sections: dict[str, Any] = {}
                if include_tables:
                    cursor.execute("SELECT schemaname AS schema, relname AS table,n_live_tup,n_dead_tup FROM pg_stat_user_tables ORDER BY n_dead_tup DESC LIMIT 20")
                    sections["tables"], _ = _rows(cursor, 20)
                if include_queries:
                    cursor.execute("SELECT pid, usename, application_name, state, wait_event_type, wait_event, left(query,1000) AS query FROM pg_stat_activity WHERE state='active' AND pid<>pg_backend_pid() ORDER BY query_start LIMIT 20")
                    sections["queries"], _ = _rows(cursor, 20)
                if include_locks:
                    cursor.execute("SELECT l.pid,l.locktype,l.mode,l.granted,l.relation::regclass::text AS relation,a.usename,left(a.query,500) AS query FROM pg_locks l LEFT JOIN pg_stat_activity a USING(pid) ORDER BY l.granted,l.pid LIMIT 100")
                    sections["locks"], _ = _rows(cursor, 100)
                if include_replication:
                    cursor.execute("SELECT application_name,state,sync_state,write_lag,flush_lag,replay_lag FROM pg_stat_replication ORDER BY application_name")
                    sections["replication"], _ = _rows(cursor, 50)
        alerts = []
        conn_pct = 100.0 * summary["connections"] / max(1, summary["max_connections"])
        if conn_pct >= float(thresholds.get("connection_percent", 80)):
            alerts.append({"type": "connections", "percent": round(conn_pct, 2)})
        return {"summary": summary, "sections": sections, "alerts": alerts}

    if name == "audit_database":
        schema_name = args.get("schema")
        unused = _database_diagnostics("unused_indexes", {"schema": schema_name, "limit": 100, "summary": True}, connect)
        bloat = _vacuum_and_bloat("bloat_check", {"schema": schema_name, "limit": 100}, connect)
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                cursor.execute("SELECT table_schema AS schema, table_name AS table, column_name AS column, data_type FROM information_schema.columns WHERE table_schema NOT IN ('pg_catalog','information_schema') AND column_name ~* '(password|passwd|secret|token|api.?key|credential)' ORDER BY table_schema,table_name,column_name LIMIT 500")
                columns, _ = _rows(cursor, 500)
                cursor.execute("SELECT count(*) AS blocking_pairs FROM pg_stat_activity a WHERE cardinality(pg_blocking_pids(a.pid))>0")
                blocking = _rows(cursor, 1)[0]
        return {"unused_indexes": unused, "dead_tuple_estimates": bloat["tables"], "potentially_sensitive_column_names": columns, "blocking": blocking}

    if name == "pg_kcache_database_stats":
        database = args.get("database")
        query = "SELECT d.datname AS database, k.exec_reads AS reads, k.exec_writes AS writes, k.exec_user_time AS user_time, k.exec_system_time AS system_time FROM pg_stat_kcache k JOIN pg_database d ON d.oid=k.dbid WHERE (%s IS NULL OR d.datname=%s) ORDER BY k.exec_user_time+k.exec_system_time DESC LIMIT 100"
        return _simple_query(query, (database, database), connect, 100, "statistics", optional=True)

    raise NotImplementedError(f"{name} is not implemented")


def _vector_performance(args: dict[str, Any], connect: Callable[[], Any]) -> dict[str, Any]:
    schema = str(args.get("schema", "public"))
    table = str(args.get("table", "chunks"))
    column = args.get("column")
    with connect() as connection:
        _readonly(connection, 30000)
        with connection.cursor() as cursor:
            cursor.execute("""SELECT a.attname,format_type(a.atttypid,a.atttypmod) AS data_type,
                                     i.indexrelid::regclass::text AS index_name,am.amname AS index_method,
                                     pg_get_indexdef(i.indexrelid) AS index_definition
                              FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                              JOIN pg_attribute a ON a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped
                              JOIN pg_type t ON t.oid=a.atttypid
                              LEFT JOIN pg_index i ON i.indrelid=c.oid AND i.indkey[0]=a.attnum
                              LEFT JOIN pg_class ic ON ic.oid=i.indexrelid
                              LEFT JOIN pg_am am ON am.oid=ic.relam
                              WHERE n.nspname=%s AND c.relname=%s AND t.typname='vector'
                              ORDER BY a.attnum,index_name""", (schema, table))
            fields=cursor.fetchall()
            if not fields:
                return {"available": False, "reason": "No pgvector column was found for the selected relation; verify pgvector is installed and the table/column types."}
            vector_columns=sorted({row[0] for row in fields})
            if column is not None and column not in vector_columns:
                raise ValueError(f"column must be one of the pgvector columns: {', '.join(vector_columns)}")
            selected=column or vector_columns[0]
            indexes=[{"name":row[2],"method":row[3],"definition":row[4]} for row in fields if row[2]]
            if args.get("testVector") is None:
                return {"available": True,"schema":schema,"table":table,"vector_columns":vector_columns,
                        "selected_column":selected,"indexes":indexes,"benchmark":None,
                        "note":"Pass testVector to run a read-only EXPLAIN ANALYZE benchmark for the first 10 nearest neighbors."}
            vector=args["testVector"]
            if not vector or any(not math.isfinite(float(x)) for x in vector):
                raise ValueError("testVector must contain finite numeric values")
            literal="[" + ",".join(format(float(x),".9g") for x in vector) + "]"
            statement=sql.SQL("EXPLAIN (ANALYZE true,BUFFERS true,FORMAT JSON) SELECT 1 FROM {}.{} ORDER BY {} <=> %s::vector LIMIT 10").format(
                sql.Identifier(schema),sql.Identifier(table),sql.Identifier(selected))
            cursor.execute("SELECT set_config('statement_timeout','30000',true)")
            cursor.execute(statement,(literal,))
            plan=cursor.fetchone()[0]
    if isinstance(plan,list) and plan:
        plan=plan[0]
    root=plan.get("Plan",{}) if isinstance(plan,dict) else {}
    nodes=[]
    todo=[root]
    while todo:
        node=todo.pop(); nodes.append(node); todo.extend(node.get("Plans",[]))
    scans=[{"node_type":n.get("Node Type"),"index_name":n.get("Index Name"),"actual_rows":n.get("Actual Rows"),"actual_total_time_ms":n.get("Actual Total Time"),"shared_hit_blocks":n.get("Shared Hit Blocks"),"shared_read_blocks":n.get("Shared Read Blocks")} for n in nodes if n.get("Node Type") in {"Index Scan","Index Only Scan","Bitmap Index Scan","Seq Scan"}]
    return {"available":True,"schema":schema,"table":table,"column":selected,"indexes":indexes,
            "planning_and_execution_time_ms":plan.get("Planning Time",0)+plan.get("Execution Time",0) if isinstance(plan,dict) else None,
            "execution_time_ms":plan.get("Execution Time") if isinstance(plan,dict) else None,"scans":scans,
            "index_used":any("Index" in str(n.get("node_type")) for n in scans),"benchmark_rows":10,
            "note":"EXPLAIN ANALYZE executed a read-only nearest-neighbor SELECT with LIMIT 10; timings are workload- and cache-dependent."}


def _constraint_analysis(args: dict[str, Any], connect: Callable[[], Any]) -> dict[str, Any]:
    schema = args.get("schema")
    table = args.get("table")
    checks = args.get("checks") or ["missing_pk", "unindexed_fk", "missing_not_null"]
    allowed = {"missing_pk", "unindexed_fk", "missing_not_null"}
    invalid = sorted(set(checks) - allowed)
    if invalid:
        raise ValueError(f"Unsupported checks: {', '.join(invalid)}")
    result: dict[str, Any] = {"checks": checks}
    if "missing_pk" in checks:
        query = """SELECT n.nspname AS schema,c.relname AS table,greatest(c.reltuples,0)::bigint AS estimated_rows
                   FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                   WHERE c.relkind IN ('r','p') AND n.nspname NOT IN ('pg_catalog','information_schema')
                     AND n.nspname NOT LIKE 'pg_toast%'
                     AND NOT EXISTS(SELECT 1 FROM pg_constraint con WHERE con.conrelid=c.oid AND con.contype='p')
                     AND (%s IS NULL OR n.nspname=%s) AND (%s IS NULL OR c.relname=%s)
                   ORDER BY n.nspname,c.relname LIMIT 2000"""
        result["tables_without_primary_key"] = _simple_query(query, (schema, schema, table, table), connect, 2000, "tables")
    if "unindexed_fk" in checks:
        foreign_keys = _database_diagnostics("find_unindexed_foreign_keys", {}, connect).get("recommendations", [])
        foreign_keys = [row for row in foreign_keys if (schema is None or row.get("schema") == schema) and (table is None or row.get("table") == table)]
        result["foreign_keys_without_supporting_index"] = foreign_keys
    unsupported = [check for check in checks if check == "missing_not_null"]
    if unsupported:
        result["not_null_analysis"] = {"available": False, "reason": "PostgreSQL catalogs cannot determine which nullable business columns are mandatory without domain rules."}
    result["note"] = "Missing primary keys and unsupported foreign-key indexes are catalog facts. NOT NULL requirements need application-domain rules."
    return result


def _simple_query(query: str, params: tuple[Any, ...], connect: Callable[[], Any], limit: int, key: str, optional: bool = False) -> dict[str, Any]:
    try:
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                cursor.execute(query, params)
                rows, truncated = _rows(cursor, limit)
        return {key: rows, "truncated": truncated}
    except psycopg2.Error as exc:
        if optional:
            return {"available": False, "reason": str(exc).splitlines()[0][:300]}
        raise
