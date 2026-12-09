from __future__ import annotations

from typing import Any, Callable


def run(name: str, args: dict[str, Any], connect: Callable[[], Any]) -> dict[str, Any]:
    from postgres_tools import _readonly, _rows, _simple_query

    if name == "server_version":
        return _simple_query("SELECT version() AS version,current_setting('server_version_num')::integer AS version_num,current_database() AS database", (), connect, 1, "server")

    if name == "get_user_functions_stats":
        query="SELECT schemaname AS schema,funcname AS function,calls,total_time_ms,self_time_ms FROM (SELECT schemaname,funcname,calls,round(total_time::numeric,3) AS total_time_ms,round(self_time::numeric,3) AS self_time_ms FROM pg_stat_user_functions) f ORDER BY total_time_ms DESC,calls DESC LIMIT 500"
        return _simple_query(query,(),connect,500,"functions")

    if name == "show_settings":
        limit=max(1,min(int(args.get("limit",100)),1000))
        setting=args.get("setting",args.get("name"))
        pattern=args.get("pattern")
        query="SELECT name,setting,unit,category,short_desc,source,pending_restart FROM pg_settings WHERE (%s IS NULL OR name=%s) AND (%s IS NULL OR name ILIKE %s) ORDER BY name LIMIT %s"
        return _simple_query(query,(setting,setting,pattern,pattern,limit),connect,limit,"settings")

    if name == "get_enums":
        schema=args.get("schema","public")
        enum_name=args.get("enum_name",args.get("enumName"))
        query="""SELECT n.nspname AS schema,t.typname AS name,
                         array_agg(e.enumlabel ORDER BY e.enumsortorder) AS labels
                  FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace
                  JOIN pg_enum e ON e.enumtypid=t.oid
                  WHERE n.nspname=%s AND (%s IS NULL OR t.typname=%s)
                  GROUP BY n.nspname,t.typname ORDER BY t.typname"""
        return _simple_query(query,(schema,enum_name,enum_name),connect,1000,"enums")

    if name == "get_functions":
        schema=args.get("schema","public")
        function=args.get("name",args.get("functionName"))
        include=bool(args.get("include_definition",False))
        definition="pg_get_functiondef(p.oid)" if include else "NULL::text"
        query="SELECT n.nspname AS schema,p.proname AS name,pg_get_function_identity_arguments(p.oid) AS arguments,pg_get_function_result(p.oid) AS result,p.prokind,p.provolatile,p.proisstrict,"+definition+" AS definition FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname=%s AND p.prokind IN ('f','p','w') AND (%s IS NULL OR p.proname=%s) ORDER BY p.proname,arguments LIMIT 2000"
        return _simple_query(query,(schema,function,function),connect,2000,"functions")

    if name == "get_comments":
        schema=str(args.get("schema","public"))
        selected=[str(args[key]) for key in ("table","object_name","objectName") if args.get(key) is not None]
        if len(set(selected))>1: raise ValueError("table, object_name, and objectName must identify the same relation")
        table=selected[0] if selected else None
        table_query="""SELECT n.nspname AS schema,c.relname AS table,obj_description(c.oid,'pg_class') AS comment
                     FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                     WHERE n.nspname=%s AND c.relkind IN ('r','p','v','m','f')
                       AND obj_description(c.oid,'pg_class') IS NOT NULL
                       AND (%s IS NULL OR c.relname=%s)
                     ORDER BY c.relname LIMIT 5000"""
        column_query="""SELECT n.nspname AS schema,c.relname AS table,a.attname AS column,
                       col_description(c.oid,a.attnum) AS comment
                     FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                     JOIN pg_attribute a ON a.attrelid=c.oid
                     WHERE n.nspname=%s AND c.relkind IN ('r','p','v','m','f')
                       AND a.attnum>0 AND NOT a.attisdropped
                       AND col_description(c.oid,a.attnum) IS NOT NULL
                       AND (%s IS NULL OR c.relname=%s)
                     ORDER BY c.relname,a.attnum LIMIT 10000"""
        with connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(table_query,(schema,table,table))
                table_comments,truncated_tables=_rows(cursor,5000)
            with connection.cursor() as cursor:
                cursor.execute(column_query,(schema,table,table))
                column_comments,truncated_columns=_rows(cursor,10000)
        return {"schema":schema,"table":table,"table_comments":table_comments,
                "column_comments":column_comments,"truncated":{"tables":truncated_tables,"columns":truncated_columns}}

    if name == "get_rls_policies":
        schema=args.get("schema","public")
        table=args.get("table",args.get("tableName"))
        query="SELECT schemaname AS schema,tablename AS table,policyname AS name,permissive,roles,cmd AS command,qual AS using_expression,with_check AS check_expression FROM pg_policies WHERE schemaname=%s AND (%s IS NULL OR tablename=%s) ORDER BY tablename,policyname"
        return _simple_query(query,(schema,table,table),connect,2000,"policies")

    if name == "get_triggers":
        schema=args.get("schema","public")
        table=args.get("table",args.get("tableName"))
        query="""SELECT n.nspname AS schema,c.relname AS table,t.tgname AS name,
                         pg_get_triggerdef(t.oid,true) AS definition,t.tgenabled AS enabled
                  FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid
                  JOIN pg_namespace n ON n.oid=c.relnamespace
                  WHERE NOT t.tgisinternal AND n.nspname=%s AND (%s IS NULL OR c.relname=%s)
                  ORDER BY c.relname,t.tgname"""
        return _simple_query(query,(schema,table,table),connect,2000,"triggers")

    if name == "get_user_list":
        return _simple_query("SELECT rolname AS name,rolsuper AS superuser,rolcreatedb AS create_database,rolcreaterole AS create_role,rolreplication AS replication,rolbypassrls AS bypass_rls,rolconnlimit AS connection_limit FROM pg_roles WHERE rolcanlogin ORDER BY rolname",(),connect,2000,"roles")

    if name == "list_active_queries":
        minimum=max(0,float(args.get("min_seconds",0)))
        limit=max(1,min(int(args.get("limit",100)),1000))
        query="""SELECT pid,usename,application_name,datname AS database,client_addr,state,
                         wait_event_type,wait_event,extract(epoch FROM now()-query_start) AS elapsed_seconds,
                         left(query,4000) AS query
                  FROM pg_stat_activity WHERE state='active' AND pid<>pg_backend_pid()
                    AND query_start IS NOT NULL AND extract(epoch FROM now()-query_start)>=%s
                  ORDER BY query_start LIMIT %s"""
        return _simple_query(query,(minimum,limit),connect,limit,"queries")

    if name == "get_wal_status":
        query="""SELECT pg_is_in_recovery() AS in_recovery,
                         CASE WHEN pg_is_in_recovery() THEN pg_last_wal_receive_lsn() ELSE pg_current_wal_lsn() END AS current_lsn,
                         CASE WHEN pg_is_in_recovery() THEN pg_last_wal_receive_lsn() ELSE pg_current_wal_insert_lsn() END AS insert_or_receive_lsn,
                         CASE WHEN pg_is_in_recovery() THEN pg_last_wal_replay_lsn() ELSE pg_current_wal_flush_lsn() END AS flush_or_replay_lsn,
                         CASE WHEN pg_is_in_recovery() THEN pg_last_wal_receive_lsn()-pg_last_wal_replay_lsn()
                              ELSE pg_current_wal_lsn()-pg_current_wal_flush_lsn() END AS pending_bytes"""
        return _simple_query(query,(),connect,1,"wal")

    if name == "recovery_status":
        query="""SELECT pg_is_in_recovery() AS in_recovery,
                         CASE WHEN pg_is_in_recovery() THEN 'standby' ELSE 'primary' END AS server_role,
                         pg_postmaster_start_time() AS server_started_at,
                         current_setting('transaction_read_only')::boolean AS transaction_read_only,
                         pg_last_wal_receive_lsn()::text AS last_received_lsn,
                         pg_last_wal_replay_lsn()::text AS last_replayed_lsn,
                         pg_last_xact_replay_timestamp() AS last_replayed_transaction_at,
                         CASE WHEN pg_is_in_recovery()
                              THEN pg_last_wal_receive_lsn()-pg_last_wal_replay_lsn()
                              ELSE NULL END AS replay_pending_bytes,
                         CASE WHEN pg_is_in_recovery()
                              THEN pg_is_wal_replay_paused()
                              ELSE NULL END AS wal_replay_paused"""
        result=_simple_query(query,(),connect,1,"recovery")
        row=(result.get("recovery") or [{}])[0]
        if row:
            row["status"]="in_recovery" if row.get("in_recovery") else "not_in_recovery"
            row["recovery_complete"]=not bool(row.get("in_recovery"))
        return result

    if name == "check_replica_lag":
        warn_seconds=max(0,float(args.get("warn_seconds",30))); crit_seconds=max(warn_seconds,float(args.get("crit_seconds",60)))
        warn_bytes=max(0,int(args.get("warn_bytes",1_000_000_000))); crit_bytes=max(warn_bytes,int(args.get("crit_bytes",5_000_000_000)))
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_is_in_recovery()")
                in_recovery=bool(cursor.fetchone()[0])
                if in_recovery:
                    cursor.execute("SELECT pg_last_wal_receive_lsn() AS receive_lsn,pg_last_wal_replay_lsn() AS replay_lsn,pg_last_xact_replay_timestamp() AS last_replay_at,extract(epoch FROM now()-pg_last_xact_replay_timestamp()) AS replay_delay_seconds,pg_last_wal_receive_lsn()-pg_last_wal_replay_lsn() AS replay_lag_bytes")
                    row=cursor.fetchone(); columns=[d.name for d in cursor.description]; detail=dict(zip(columns,row))
                    seconds=detail["replay_delay_seconds"]; bytes_lag=detail["replay_lag_bytes"]
                    role="standby"
                else:
                    cursor.execute("SELECT application_name,client_addr,state,sync_state,write_lag,flush_lag,replay_lag,sent_lsn,write_lsn,flush_lsn,replay_lsn,pg_current_wal_lsn()-replay_lsn AS replay_lag_bytes FROM pg_stat_replication ORDER BY application_name")
                    columns=[d.name for d in cursor.description]; replicas=[dict(zip(columns,row)) for row in cursor.fetchall()]
                    for replica in replicas:
                        lags=[float(replica[key].total_seconds()) if replica.get(key) is not None else 0.0 for key in ("write_lag","flush_lag","replay_lag")]
                        replica["observed_lag_seconds"]=max(lags)
                        replica["status"]="critical" if replica["observed_lag_seconds"]>=crit_seconds or (replica.get("replay_lag_bytes") or 0)>=crit_bytes else "warning" if replica["observed_lag_seconds"]>=warn_seconds or (replica.get("replay_lag_bytes") or 0)>=warn_bytes else "ok"
                    detail=None; seconds=max((r["observed_lag_seconds"] for r in replicas),default=0); bytes_lag=max((r.get("replay_lag_bytes") or 0 for r in replicas),default=0); role="primary"
                slots=[]
                if args.get("include_slots"):
                    cursor.execute("SELECT slot_name,plugin,database,active,active_pid,restart_lsn,confirmed_flush_lsn FROM pg_replication_slots WHERE (%s OR slot_type='physical') ORDER BY slot_name",(bool(args.get("include_logical",False)),))
                    slots,truncated=_rows(cursor,1000)
                else: truncated=False
        if in_recovery:
            status="critical" if (seconds or 0)>=crit_seconds or (bytes_lag or 0)>=crit_bytes else "warning" if (seconds or 0)>=warn_seconds or (bytes_lag or 0)>=warn_bytes else "ok"
        else: status="critical" if any(r["status"]=="critical" for r in replicas) else "warning" if any(r["status"]=="warning" for r in replicas) else "ok"
        return {"status":status,"local_role":role,"in_recovery":in_recovery,"standby":detail,"replicas":[] if in_recovery else replicas,"slots":slots,"slots_truncated":truncated,
                "thresholds":{"warn_seconds":warn_seconds,"crit_seconds":crit_seconds,"warn_bytes":warn_bytes,"crit_bytes":crit_bytes},
                "note":"This reports the server selected by the saved connection. It cannot compare a separate primary and replica because the contract supplies no second connection selector."}

    if name == "get_wal_summarizer_status":
        query="""SELECT current_setting('summarize_wal',true) AS summarize_wal,
                         current_setting('wal_level') AS wal_level,summarized_tli,summarized_lsn,
                         pending_lsn,summarizer_pid,
                         (SELECT count(*) FROM pg_available_wal_summaries()) AS available_summary_files
                  FROM pg_get_wal_summarizer_state()"""
        return _simple_query(query,(),connect,1,"wal_summarizer",optional=True)

    if name == "get_async_io_status":
        query="SELECT current_setting('server_version_num')::integer AS server_version_num,"
        query+="(SELECT setting FROM pg_settings WHERE name='io_method') AS io_method,"
        query+="(SELECT setting FROM pg_settings WHERE name='io_workers') AS io_workers,"
        query+="(SELECT setting FROM pg_settings WHERE name='io_combine_limit') AS io_combine_limit"
        result=_simple_query(query,(),connect,1,"async_io",optional=True)
        if result.get("async_io"):
            result["supported"] = result["async_io"][0].get("io_method") is not None
        return result

    if name == "get_per_backend_io_stats":
        limit=max(1,min(int(args.get("limit",20)),500))
        return _simple_query("SELECT backend_type,object,context,reads,read_time,writes,write_time,writebacks,writeback_time,extends,op_bytes,evictions,reuses,fsyncs,fsync_time FROM pg_stat_io ORDER BY reads+ writes DESC LIMIT %s",(limit,),connect,limit,"io",optional=True)

    if name == "get_wait_events":
        event_type=args.get("wait_event_type")
        query="""SELECT wait_event_type,wait_event,count(*) AS active_sessions
                  FROM pg_stat_activity WHERE state='active' AND wait_event IS NOT NULL
                    AND (%s IS NULL OR wait_event_type=%s)
                  GROUP BY wait_event_type,wait_event ORDER BY active_sessions DESC,wait_event_type,wait_event"""
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                cursor.execute(query,(event_type,event_type)); active,truncated=_rows(cursor,1000)
                try:
                    cursor.execute("SELECT type AS wait_event_type,name AS wait_event,description FROM pg_wait_events WHERE (%s IS NULL OR type=%s) ORDER BY type,name",(event_type,event_type))
                    catalog,_=_rows(cursor,5000)
                except Exception:
                    connection.rollback()
                    catalog=[]
        return {"active_waits":active,"wait_event_catalog":catalog,"catalog_available":bool(catalog),"truncated":truncated}

    if name in {"get_heavy_queries_by_cpu","get_heavy_queries_by_io"}:
        order="cpu_time" if name.endswith("cpu") else ("reads" if args.get("sort_by","blocks")=="blocks" else "total_time")
        from postgres_analysis import run as run_analysis
        return run_analysis("pg_kcache_query_stats",{"orderBy":order,"limit":args.get("limit",20),"minCalls":args.get("min_calls",0)},connect)

    if name == "get_top_queries":
        sort=args.get("sort_by","total_time")
        order={"total":"s.total_exec_time","total_time":"s.total_exec_time","mean":"s.mean_exec_time","mean_time":"s.mean_exec_time","resources":"s.shared_blks_hit+s.shared_blks_read+s.temp_blks_read+s.temp_blks_written"}.get(sort)
        if not order: raise ValueError("unsupported sort_by")
        limit=max(1,min(int(args.get("limit",20)),500))
        threshold=max(0.0,min(float(args.get("frac_threshold",0.05)),1.0))
        query="SELECT queryid,calls,total_exec_time,mean_exec_time,max_exec_time,rows,shared_blks_hit,shared_blks_read,temp_blks_read,temp_blks_written,left(query,2000) AS query FROM pg_stat_statements WHERE calls>0 AND total_exec_time >= (SELECT coalesce(max(total_exec_time),0)*%s FROM pg_stat_statements) ORDER BY "+order+" DESC LIMIT %s"
        return _simple_query(query,(threshold,limit),connect,limit,"queries",optional=True)

    if name == "list_objects":
        kind=args.get("object_type",args.get("kind","table"))
        schema=args.get("schema","public")
        page=max(1,min(int(args.get("page_size",args.get("limit",100))),1000))
        pattern=args.get("name_filter")
        cursor=args.get("cursor")
        types={"table":"r","view":"v","materialized_view":"m","foreign_table":"f","sequence":"S"}
        if kind=="schema":
            return _simple_query("SELECT nspname AS name FROM pg_namespace WHERE (%s IS NULL OR nspname ILIKE %s) AND (%s IS NULL OR nspname>%s) ORDER BY nspname LIMIT %s",(pattern,"%"+pattern+"%" if pattern else None,cursor,cursor,page),connect,page,"objects")
        if kind=="extension":
            return _simple_query("SELECT e.extname AS name,n.nspname AS schema,e.extversion AS version FROM pg_extension e JOIN pg_namespace n ON n.oid=e.extnamespace WHERE n.nspname=%s AND (%s IS NULL OR e.extname ILIKE %s) ORDER BY e.extname LIMIT %s",(schema,pattern,"%"+pattern+"%" if pattern else None,page),connect,page,"objects")
        if kind in ("all",None): relkind="rvmfS"
        elif kind in types: relkind=types[kind]
        else: raise ValueError("unsupported object_type")
        query="SELECT c.relname AS name,n.nspname AS schema,c.relkind,pg_total_relation_size(c.oid) AS total_bytes FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname=%s AND c.relkind::text=ANY(%s) AND (%s IS NULL OR c.relname ILIKE %s) AND (%s IS NULL OR c.relname>%s) ORDER BY c.relname LIMIT %s"
        return _simple_query(query,(schema,list(relkind),pattern,"%"+pattern+"%" if pattern else None,cursor,cursor,page),connect,page,"objects")

    if name == "get_object_details":
        schema=args.get("schema_name",args.get("schema","public")); obj=args.get("object_name",args.get("name")); kind=args.get("object_type","table")
        if not obj: raise ValueError("name or object_name is required")
        if kind=="extension":
            return _simple_query("SELECT e.extname AS name,n.nspname AS schema,e.extversion AS version,pg_get_userbyid(e.extowner) AS owner FROM pg_extension e JOIN pg_namespace n ON n.oid=e.extnamespace WHERE n.nspname=%s AND e.extname=%s",(schema,obj),connect,1,"object")
        relkinds={"table":["r","p"],"partitioned_table":["p"],"view":["v"],"materialized_view":["m"],"foreign_table":["f"],"sequence":["S"]}
        if kind not in relkinds:
            raise ValueError("object_type must be table, partitioned_table, view, materialized_view, foreign_table, sequence, or extension")
        query="""SELECT c.oid::regclass::text AS qualified_name,c.relkind,pg_get_userbyid(c.relowner) AS owner,
                         pg_total_relation_size(c.oid) AS total_bytes,c.reltuples::bigint AS estimated_rows,
                         obj_description(c.oid,'pg_class') AS comment
                  FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                  WHERE n.nspname=%s AND c.relname=%s AND c.relkind=ANY(%s)"""
        details=_simple_query(query,(schema,obj,relkinds[kind]),connect,1,"object")
        if details.get("object"):
            details["columns"]=_simple_query("SELECT column_name,data_type,is_nullable,column_default,ordinal_position FROM information_schema.columns WHERE table_schema=%s AND table_name=%s ORDER BY ordinal_position",(schema,obj),connect,2000,"columns")["columns"]
        return details

    if name == "search_objects":
        kind=args["object_type"]; pattern=args.get("pattern","%"); pattern=pattern if any(x in pattern for x in ("%","_")) else "%"+pattern+"%"
        schema=args.get("schema"); limit=max(1,min(int(args.get("limit",100)),1000))
        queries={
            "schema":("SELECT nspname AS schema,nspname AS name FROM pg_namespace WHERE nspname ILIKE %s AND (%s IS NULL OR nspname=%s) ORDER BY nspname",(pattern,schema,schema)),
            "table":("SELECT n.nspname AS schema,c.relname AS name,c.relkind FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE c.relkind IN ('r','p','v','m','f') AND c.relname ILIKE %s AND (%s IS NULL OR n.nspname=%s) ORDER BY n.nspname,c.relname",(pattern,schema,schema)),
            "column":("SELECT table_schema AS schema,table_name AS table,column_name AS name,data_type FROM information_schema.columns WHERE column_name ILIKE %s AND (%s IS NULL OR table_schema=%s) ORDER BY table_schema,table_name,ordinal_position",(pattern,schema,schema)),
            "procedure":("SELECT n.nspname AS schema,p.proname AS name,p.prokind FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE p.prokind='p' AND p.proname ILIKE %s AND (%s IS NULL OR n.nspname=%s) ORDER BY n.nspname,p.proname",(pattern,schema,schema)),
            "function":("SELECT n.nspname AS schema,p.proname AS name,pg_get_function_identity_arguments(p.oid) AS arguments FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE p.prokind IN ('f','w') AND p.proname ILIKE %s AND (%s IS NULL OR n.nspname=%s) ORDER BY n.nspname,p.proname",(pattern,schema,schema)),
            "index":("SELECT schemaname AS schema,tablename AS table,indexname AS name,indexdef AS definition FROM pg_indexes WHERE indexname ILIKE %s AND (%s IS NULL OR schemaname=%s) ORDER BY schemaname,tablename,indexname",(pattern,schema,schema))}
        if kind not in queries: raise ValueError("unsupported object_type")
        query,params=queries[kind]
        return _simple_query(query,params,connect,limit,"objects")

    if name == "find_sensitive_columns":
        schema=args.get("schema")
        query="SELECT table_schema AS schema,table_name AS table,column_name AS column,data_type FROM information_schema.columns WHERE table_schema NOT IN ('pg_catalog','information_schema') AND (%s IS NULL OR table_schema=%s) AND column_name ~* '(password|passwd|secret|token|api.?key|credential|email|phone|ssn|social.?security)' ORDER BY table_schema,table_name,column_name LIMIT 2000"
        return _simple_query(query,(schema,schema),connect,2000,"columns")

    if name == "find_unused_objects":
        schema=args.get("schema")
        indexes=_simple_query("SELECT schemaname AS schema,relname AS table,indexrelname AS index,idx_scan FROM pg_stat_user_indexes WHERE (%s IS NULL OR schemaname=%s) AND idx_scan=0 AND NOT EXISTS(SELECT 1 FROM pg_constraint con WHERE con.conindid=indexrelid) ORDER BY schemaname,relname,indexrelname LIMIT 2000",(schema,schema),connect,2000,"indexes")
        tables=_simple_query("SELECT schemaname AS schema,relname AS table,n_live_tup,n_dead_tup,seq_scan,idx_scan FROM pg_stat_user_tables WHERE (%s IS NULL OR schemaname=%s) AND (n_live_tup=0 OR seq_scan+idx_scan=0) ORDER BY schemaname,relname LIMIT 2000",(schema,schema),connect,2000,"tables")
        return {"unused_indexes":indexes.get("indexes",[]),"empty_or_unscanned_tables":tables.get("tables",[]),"note":"Cumulative counters may reset on restart or statistics reset; zero use is not proof an object can be removed."}

    raise NotImplementedError(name)
