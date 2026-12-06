from __future__ import annotations

from typing import Any, Callable

from psycopg2 import sql


_PERFORMANCE_EXTENSIONS={"pg_stat_statements","pg_stat_kcache","pgstattuple"}
_OPTIONAL_EXTENSIONS={"pg_stat_kcache","pgstattuple"}


def run(name: str,args: dict[str,Any],connect:Callable[[],Any])->dict[str,Any]:
    from postgres_tools import _readonly,_rows,_simple_query
    from postgres_local_ops import run as run_local

    if name=="enable_extension":
        extension=str(args["name"])
        if not extension.replace("_", "a").isalnum() or len(extension)>63:
            raise ValueError("name must be a PostgreSQL extension identifier")
        with connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT default_version FROM pg_available_extensions WHERE name=%s",(extension,))
                row=cursor.fetchone()
                if not row: raise ValueError(f"extension {extension!r} is not available on this server")
                cursor.execute(sql.SQL("CREATE EXTENSION IF NOT EXISTS {}").format(sql.Identifier(extension)))
        return {"enabled":True,"name":extension,"available_version":row[0]}

    if name=="ensure_perf_extensions":
        requested=args.get("extensions")
        targets=set(requested or (_PERFORMANCE_EXTENSIONS if args.get("include_optional") else _PERFORMANCE_EXTENSIONS-_OPTIONAL_EXTENSIONS))
        unknown=targets-_PERFORMANCE_EXTENSIONS
        if unknown: raise ValueError("unsupported performance extensions: "+", ".join(sorted(unknown)))
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                cursor.execute("SELECT name,default_version,installed_version FROM pg_available_extensions WHERE name=ANY(%s)",(sorted(targets),))
                available={name:{"default_version":version,"installed_version":installed} for name,version,installed in cursor.fetchall()}
        actions=[]
        for ext in sorted(targets):
            item=available.get(ext)
            if not item:
                actions.append({"name":ext,"available":False,"action":"unavailable"})
            elif not item["installed_version"]:
                actions.append({"name":ext,"available":True,"installed":False,"action":"install"})
            elif args.get("update_outdated",True) and item["default_version"] and item["installed_version"]!=item["default_version"]:
                actions.append({"name":ext,"available":True,"installed":True,"installed_version":item["installed_version"],"target_version":item["default_version"],"action":"update"})
            else:
                actions.append({"name":ext,"available":True,"installed":True,"installed_version":item["installed_version"],"action":"none"})
        if args.get("dry_run",True) or not args.get("confirm",False):
            return {"dry_run":bool(args.get("dry_run",True)),"requires_confirm":not bool(args.get("confirm",False)),"extensions":actions,"changes_applied":False}
        changed=[]
        with connect() as connection:
            with connection.cursor() as cursor:
                for action in actions:
                    if action["action"]=="install":
                        cursor.execute(sql.SQL("CREATE EXTENSION IF NOT EXISTS {}").format(sql.Identifier(action["name"])))
                        changed.append({"name":action["name"],"action":"installed"})
                    elif action["action"]=="update":
                        cursor.execute(sql.SQL("ALTER EXTENSION {} UPDATE").format(sql.Identifier(action["name"])))
                        changed.append({"name":action["name"],"action":"updated"})
        return {"changes_applied":True,"changes":changed,"extensions":actions}

    if name=="run_maintenance":
        operation=args.get("operation","vacuum_analyze")
        if operation not in {"analyze","vacuum","vacuum_analyze"}: raise ValueError("unsupported operation")
        dry=bool(args.get("dry_run",False))
        return run_local("vacuum_parallel",{"schema":args.get("schema","public"),"tables":[args["table"]] if args.get("table") else [],
            "all_tables":not bool(args.get("table")),"analyze_only":operation=="analyze","analyze":operation in {"analyze","vacuum_analyze"},
            "dry_run":dry,"confirm":True},connect)

    if name=="fix_bloat":
        action=args.get("action","report")
        schema=args.get("schema","public"); table=args.get("table")
        if action=="report" or action=="auto":
            result=_simple_query("SELECT schemaname AS schema,relname AS table,n_live_tup,n_dead_tup,round(100.0*n_dead_tup/nullif(n_live_tup+n_dead_tup,0),2) AS dead_percent,pg_total_relation_size(relid) AS total_bytes FROM pg_stat_user_tables WHERE (%s IS NULL OR schemaname=%s) AND (%s IS NULL OR relname=%s) ORDER BY n_dead_tup DESC LIMIT 500",(schema,schema,table,table),connect,500,"tables")
            result["action_requested"]=action
            result["note"]="Dead-tuple ratios are estimates; automatic remediation is not selected without operator review."
            return result
        dry=bool(args.get("dry_run",True)); confirm=bool(args.get("confirm",False))
        if not table: raise ValueError("table is required for bloat remediation")
        if action in {"vacuum","vacuum_full"}:
            return run_local("vacuum_parallel",{"schema":schema,"tables":[table],"full":action=="vacuum_full","dry_run":dry,"confirm":confirm,"analyze":True},connect)
        if action=="reindex":
            index=args.get("index")
            if not index: raise ValueError("index is required for reindex")
            relation=_simple_query("SELECT tn.nspname AS schema,t.relname AS table FROM pg_index i JOIN pg_class ix ON ix.oid=i.indexrelid JOIN pg_namespace ns ON ns.oid=ix.relnamespace JOIN pg_class t ON t.oid=i.indrelid JOIN pg_namespace tn ON tn.oid=t.relnamespace WHERE ns.nspname=%s AND ix.relname=%s",(schema,index),connect,1,"indexes")
            if not relation.get("indexes") or relation["indexes"][0]["schema"]!=schema or relation["indexes"][0]["table"]!=table:
                raise ValueError("index was not found on the selected table in the selected schema")
            if dry or not confirm:
                return {"dry_run":dry,"requires_confirm":not confirm,"schema":schema,"table":table,"index":index,"action":"reindex","changes_applied":False}
            with connect() as connection:
                connection.autocommit=True
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL("REINDEX INDEX CONCURRENTLY {}.{}").format(sql.Identifier(schema),sql.Identifier(index)))
            return {"changes_applied":True,"schema":schema,"table":table,"index":index,"action":"reindex_concurrently"}
        raise ValueError("unsupported action")

    if name=="fix_performance":
        action=args.get("action","report")
        if action=="report":
            minimum=max(0,float(args.get("min_wait_seconds",0)))
            return _simple_query("SELECT pid,usename,datname AS database,state,wait_event_type,wait_event,extract(epoch FROM now()-query_start) AS elapsed_seconds,pg_blocking_pids(pid) AS blocked_by,left(query,2000) AS query FROM pg_stat_activity WHERE pid<>pg_backend_pid() AND query_start IS NOT NULL AND extract(epoch FROM now()-query_start)>=%s ORDER BY query_start LIMIT 500",(minimum,),connect,500,"sessions")
        if action in {"cancel_backend","terminate_backend"}:
            if args.get("pid") is None: raise ValueError("pid is required for the selected action")
            if action=="cancel_backend":
                dry=bool(args.get("dry_run",True)); confirm=bool(args.get("confirm",False))
                if dry or not confirm: return {"dry_run":dry,"requires_confirm":not confirm,"pid":int(args["pid"]),"cancel_requested":False}
                return run_local("cancel_query",{"pid":args["pid"]},connect)
            return run_local("terminate_backend",{"pid":args["pid"],"confirm":bool(args.get("confirm",False))},connect)
        if action=="cancel_blockers":
            dry=bool(args.get("dry_run",True)); confirm=bool(args.get("confirm",False))
            with connect() as connection:
                _readonly(connection)
                with connection.cursor() as cursor:
                    cursor.execute("SELECT DISTINCT p.blocker_pid FROM pg_stat_activity a CROSS JOIN LATERAL unnest(pg_blocking_pids(a.pid)) AS p(blocker_pid) WHERE a.pid<>pg_backend_pid() ORDER BY p.blocker_pid")
                    pids=[row[0] for row in cursor.fetchall()]
                    cursor.execute("SELECT pg_backend_pid()"); own=cursor.fetchone()[0]
            pids=[pid for pid in pids if pid!=own]
            if dry or not confirm: return {"dry_run":dry,"requires_confirm":not confirm,"blocker_pids":pids,"cancelled":[]}
            cancelled=[]
            with connect() as connection:
                with connection.cursor() as cursor:
                    for pid in pids:
                        cursor.execute("SELECT pg_cancel_backend(%s)",(pid,))
                        if cursor.fetchone()[0]: cancelled.append(pid)
            return {"cancelled":cancelled,"blocker_pids":pids}
        raise ValueError("unsupported action")

    raise NotImplementedError(name)
