from __future__ import annotations

import os
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable

from psycopg2 import sql


def run(name: str, args: dict[str, Any], connect: Callable[[], Any]) -> dict[str, Any]:
    if name == "ensure_local_postgres":
        from postgres_mcp import _connection, _sanitize_error
        record=_connection()
        host=str(record["host"]).strip()
        local_hosts={"localhost","127.0.0.1","::1",os.environ.get("COMPUTERNAME","").casefold()}
        if host.casefold() not in local_hosts:
            return {"available":False,"recoverable":False,"host":host,
                    "reason":"The selected saved connection is not a local PostgreSQL endpoint."}
        try:
            with connect() as connection:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1")
                    cursor.fetchone()
            return {"available":True,"recovered":False,"host":host,"port":int(record["port"]),
                    "database":str(record["database"]),"connection_name":os.environ.get("POSTGRES_COMMON_CONNECTION","local_rag")}
        except Exception as exc:
            connection_error=_sanitize_error(f"{type(exc).__name__}: {exc}")[:1000]

        isready=shutil.which("pg_isready.exe") or shutil.which("pg_isready")
        if isready:
            probe=subprocess.run([isready,"--host",host,"--port",str(record["port"]),"--dbname",str(record["database"]),
                                 "--username",str(record["username"]),"--timeout","3"],
                                capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=8,check=False)
            if probe.returncode==0:
                return {"available":True,"recovered":False,"host":host,"port":int(record["port"]),
                        "connection_succeeded":False,"reason":connection_error,
                        "note":"PostgreSQL accepts connections; the saved connection probe failed, so no service start was attempted."}

        pg_ctl=shutil.which("pg_ctl.exe") or shutil.which("pg_ctl")
        data_dir=os.environ.get("PGDATA")
        if not pg_ctl or not data_dir or not Path(data_dir).is_dir():
            return {"available":False,"recovered":False,"host":host,"connection_error":connection_error,
                    "recovery_available":False,"reason":"pg_ctl and a valid PGDATA directory are required for local recovery."}
        resolved_data=Path(data_dir).resolve()
        status=subprocess.run([pg_ctl,"-D",str(resolved_data),"status"],capture_output=True,text=True,
                              encoding="utf-8",errors="replace",timeout=15,check=False)
        if status.returncode==0:
            return {"available":False,"recovered":False,"host":host,"connection_error":connection_error,
                    "recovery_available":False,"reason":"pg_ctl reports a running cluster; no restart was attempted."}
        if args.get("dry_run",True) or not args.get("confirm",False):
            return {"available":False,"recovered":False,"host":host,"connection_error":connection_error,
                    "recovery_available":True,"start_command_preview":["pg_ctl","-D",str(resolved_data),"start"],
                    "requires_confirm":not bool(args.get("confirm",False))}
        log_path=resolved_data/"postgres_mcp_startup.log"
        started=subprocess.run([pg_ctl,"-D",str(resolved_data),"-l",str(log_path),"start","-w","-t","60"],
                               capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=75,check=False)
        if started.returncode:
            return {"available":False,"recovered":False,"host":host,"recovery_available":True,
                    "start_exit_code":started.returncode,"error":_sanitize_error((started.stderr or started.stdout).strip())[:1500]}
        try:
            with connect() as connection:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1")
                    cursor.fetchone()
            return {"available":True,"recovered":True,"host":host,"port":int(record["port"]),
                    "database":str(record["database"]),"connection_name":os.environ.get("POSTGRES_COMMON_CONNECTION","local_rag")}
        except Exception as exc:
            return {"available":False,"recovered":True,"host":host,
                    "connection_error":_sanitize_error(f"{type(exc).__name__}: {exc}")[:1000],
                    "note":"pg_ctl started the local cluster, but the saved connection probe still fails."}

    if name in {"run_pg_dumpall", "run_pg_cluster_backup"}:
        # Read the saved connection record locally; never put its password into
        # argv, diagnostics, or the returned result.
        repo_root=Path(__file__).resolve().parent.parent
        connections_path=repo_root/".db"/"connections.json"
        if not connections_path.is_file():
            raise RuntimeError("The repository database connection registry is missing.")
        try:
            registry=json.loads(connections_path.read_text(encoding="utf-8"))
            connection_name=os.environ.get("POSTGRES_COMMON_CONNECTION","local_rag")
            entry=registry.get("connections",{}).get(connection_name)
        except (OSError,ValueError,AttributeError):
            raise RuntimeError("The repository database connection registry is invalid.") from None
        if not isinstance(entry,dict):
            raise RuntimeError("The selected PostgreSQL connection is not present in the repository registry.")
        engine=str(entry.get("engine","")).casefold()
        if "postgres" not in engine:
            raise ValueError("run_pg_dumpall requires a PostgreSQL connection.")
        host=str(entry.get("host","")).strip()
        username=str(entry.get("username","")).strip()
        database=str(entry.get("database","")).strip()
        password=entry.get("password")
        if not host or not username or not database or not isinstance(password,str) or not password:
            raise RuntimeError("The selected PostgreSQL connection lacks required host, username, database, or password fields.")
        try:
            port=int(entry.get("port",5432))
        except (TypeError,ValueError):
            raise RuntimeError("The selected PostgreSQL connection has an invalid port.") from None
        if not 1<=port<=65535: raise RuntimeError("The selected PostgreSQL connection has an invalid port.")
        backup_root=(args.get("resume_dir") if name == "run_pg_cluster_backup" and args.get("resume_dir")
                     else os.environ.get("POSTGRES_COMMON_BACKUP_DIR"))
        if not backup_root:
            raise RuntimeError("Set POSTGRES_COMMON_BACKUP_DIR to enable cluster backups.")
        root=Path(backup_root).expanduser().resolve()
        root.mkdir(parents=True,exist_ok=True)
        if not root.is_dir(): raise ValueError("POSTGRES_COMMON_BACKUP_DIR must identify a directory.")
        executable=shutil.which("pg_dumpall.exe") or shutil.which("pg_dumpall")
        if not executable: raise RuntimeError("pg_dumpall was not found on PATH.")
        from datetime import datetime,timezone
        stamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        output=root/f"pg_dumpall_{stamp}.sql"
        command=[executable,"--host",host,"--port",str(port),"--username",username,"--dbname",database]
        if args.get("no_role_passwords") is False:
            raise ValueError("Role password hashes are excluded from backups by workstation policy.")
        if args.get("globals_only"): command.append("--globals-only")
        command.append("--no-role-passwords")
        child_env=os.environ.copy()
        child_env.update({"PGHOST":host,"PGPORT":str(port),"PGUSER":username,"PGDATABASE":database})
        child_env["PGPASSWORD"]=password
        if entry.get("sslmode"): child_env["PGSSLMODE"]=str(entry["sslmode"])
        timeout=max(1,min(int(args.get("timeout_seconds",3600)),86400))
        from postgres_mcp import _sanitize_error
        timed_out=False
        try:
            with output.open("xb") as handle:
                try:
                    completed=subprocess.run(command,stdout=handle,stderr=subprocess.PIPE,env=child_env,
                                              timeout=timeout,check=False)
                except subprocess.TimeoutExpired:
                    timed_out=True
            if timed_out:
                output.unlink(missing_ok=True)
                return {"ok":False,"timed_out":True,"timeout_seconds":timeout,"backup_file":str(output)}
            stderr=completed.stderr.decode("utf-8",errors="replace") if completed.stderr else ""
            if completed.returncode:
                output.unlink(missing_ok=True)
                result={"ok":False,"exit_code":completed.returncode,"backup_file":None}
                if args.get("include_error_text"): result["error"]=_sanitize_error(stderr.strip())[:2000]
                else: result["error"]="pg_dumpall failed; set include_error_text=true for sanitized diagnostics."
                return result
            size=output.stat().st_size
            return {"ok":True,"backup_file":str(output),"size_bytes":size,"globals_only":bool(args.get("globals_only")),
                    "no_role_passwords":True,"connection_name":connection_name}
        except FileExistsError:
            raise RuntimeError("A backup file with the generated name already exists; retry the operation.") from None
        except OSError:
            output.unlink(missing_ok=True)
            raise RuntimeError("Could not create the PostgreSQL backup file or start pg_dumpall.") from None

    if name == "pg_cluster_backup_status":
        configured=args.get("out_dir") or os.environ.get("POSTGRES_COMMON_BACKUP_DIR")
        if not configured:
            return {"available":False,"reason":"Pass out_dir or set POSTGRES_COMMON_BACKUP_DIR."}
        root=Path(configured).expanduser().resolve()
        if not root.exists(): return {"available":True,"directory":str(root),"exists":False,"files":[]}
        if not root.is_dir(): raise ValueError("out_dir must be a directory")
        files=[]
        for path in root.iterdir():
            try:
                if path.is_file():
                    stat=path.stat()
                    files.append({"name":path.name,"size_bytes":stat.st_size,"modified_at":stat.st_mtime})
            except OSError:
                continue
        files.sort(key=lambda row:row["modified_at"],reverse=True)
        return {"available":True,"directory":str(root),"exists":True,"files":files[:200],"file_count":len(files),"latest":files[0] if files else None}

    if name == "check_pg_dumpall_url_file":
        configured=os.environ.get("POSTGRES_COMMON_PGDUMPALL_URL_FILE")
        if not configured: return {"available":False,"reason":"POSTGRES_COMMON_PGDUMPALL_URL_FILE is not configured."}
        path=Path(configured).expanduser().resolve()
        try: info=path.stat()
        except OSError as exc: return {"available":True,"path":str(path),"exists":False,"error":str(exc)}
        if not path.is_file(): return {"available":True,"path":str(path),"exists":False,"error":"Configured path is not a regular file."}
        result={"available":True,"path":str(path),"exists":True,"size_bytes":info.st_size,"permissions_fixed":False}
        if os.name=="nt":
            result["permission_check"]="Windows ACL inspection is not performed by this portable server."
            if args.get("fix_permissions"):
                result["permission_fix"]="Not applied: use the workstation's approved ACL tooling to restrict this file to its owner."
        else:
            mode=info.st_mode&0o777
            result["mode_octal"]=oct(mode)
            result["permissions_secure"]=(mode&0o077)==0
            if args.get("fix_permissions") and not result["permissions_secure"]:
                os.chmod(path,0o600)
                result["mode_octal"]=oct(path.stat().st_mode&0o777)
                result["permissions_secure"]=True
                result["permissions_fixed"]=True
        return result

    if name == "cancel_query":
        pid=int(args["pid"])
        if pid<=0: raise ValueError("pid must be positive")
        with connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                own_pid=cursor.fetchone()[0]
                if pid==own_pid: raise ValueError("cannot cancel the MCP server's own backend")
                cursor.execute("SELECT pg_cancel_backend(%s)",(pid,))
                cancelled=cursor.fetchone()[0]
        return {"pid":pid,"cancel_requested":bool(cancelled)}

    if name == "terminate_backend":
        pid=int(args["pid"])
        if pid<=0: raise ValueError("pid must be positive")
        if not args.get("confirm",False): return {"pid":pid,"terminated":False,"requires_confirm":True}
        with connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                if pid==cursor.fetchone()[0]: raise ValueError("cannot terminate the MCP server's own backend")
                cursor.execute("SELECT pg_terminate_backend(%s)",(pid,))
                terminated=cursor.fetchone()[0]
        return {"pid":pid,"terminated":bool(terminated)}

    if name == "reset_query_stats":
        query_id=args.get("queryid")
        if query_id is not None:
            try: query_id=int(query_id)
            except (TypeError,ValueError) as exc: raise ValueError("queryid must be an integer") from exc
        if args.get("dry_run",True): return {"dry_run":True,"scope":"one query" if query_id is not None else "all queries","queryid":query_id}
        with connect() as connection:
            with connection.cursor() as cursor:
                if query_id is None:
                    cursor.execute("SELECT pg_stat_statements_reset()")
                else:
                    cursor.execute("SELECT pg_stat_statements_reset(0,0,%s)",(query_id,))
        return {"reset":True,"scope":"one query" if query_id is not None else "all queries","queryid":query_id}

    if name == "vacuum_parallel":
        if args.get("analyze_only"):
            action="ANALYZE"
        else:
            action="VACUUM"
        full=bool(args.get("full",False))
        if full and action=="ANALYZE": raise ValueError("full cannot be combined with analyze_only")
        schema=str(args.get("schema","public"))
        if not schema.replace("_", "a").replace("$", "a").isalnum() or len(schema)>63:
            raise ValueError("schema must be a simple PostgreSQL identifier")
        explicit=args.get("tables") or []
        tables=[]
        if explicit:
            for value in explicit:
                parts=str(value).split(".")
                if len(parts)==1: tables.append((schema,parts[0]))
                elif len(parts)==2: tables.append((parts[0],parts[1]))
                else: raise ValueError(f"invalid table name: {value!r}")
        elif args.get("all_tables") or args.get("min_dead_pct") is not None:
            with connect() as connection:
                with connection.cursor() as cursor:
                    cursor.execute("""SELECT schemaname,relname,
                            100.0*n_dead_tup/nullif(n_live_tup+n_dead_tup,0) AS dead_percent
                            FROM pg_stat_user_tables WHERE (%s OR schemaname=%s)
                            AND (%s IS NULL OR 100.0*n_dead_tup/nullif(n_live_tup+n_dead_tup,0)>=%s)
                            ORDER BY n_dead_tup DESC LIMIT 500""",
                            (bool(args.get("all_tables")),schema,args.get("min_dead_pct"),args.get("min_dead_pct")))
                    tables=[(a,b) for a,b,_ in cursor.fetchall()]
        else:
            raise ValueError("provide tables, all_tables=true, or min_dead_pct")
        # Remove duplicates while preserving caller order.
        tables=list(dict.fromkeys(tables))
        if not tables: return {"selected":[],"executed":False,"reason":"No tables matched."}
        options=[]
        if action=="VACUUM":
            if full: options.append(sql.SQL("FULL"))
            if args.get("analyze",True): options.append(sql.SQL("ANALYZE"))
            if args.get("freeze"): options.append(sql.SQL("FREEZE"))
            if args.get("skip_locked"): options.append(sql.SQL("SKIP_LOCKED"))
            if args.get("verbose"): options.append(sql.SQL("VERBOSE"))
            parallel=max(0,min(int(args.get("parallel",0)),32))
            if parallel and not full: options.append(sql.SQL("PARALLEL {}").format(sql.Literal(parallel)))
        commands=[sql.SQL("ANALYZE {}.{}").format(sql.Identifier(s,t)) if action=="ANALYZE" else
                  sql.SQL("VACUUM ({}) {}.{}").format(sql.SQL(",").join(options) if options else sql.SQL("ANALYZE"),sql.Identifier(s),sql.Identifier(t))
                  for s,t in tables]
        if args.get("dry_run",True) or not args.get("confirm",False):
            return {"selected":[f"{s}.{t}" for s,t in tables],"executed":False,"requires_confirm":not bool(args.get("dry_run",True)),"action":action,"full":full,"commands":[str(command) for command in commands]}
        completed=[]
        connection=connect()
        try:
            connection.autocommit=True
            timeout=max(1,min(int(args.get("timeout_seconds",300)),86400))
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config('statement_timeout',%s,false)",(str(timeout*1000),))
                for (schema_name,table_name),command in zip(tables,commands):
                    cursor.execute(command)
                    completed.append(f"{schema_name}.{table_name}")
        finally:
            connection.close()
        return {"executed":True,"action":action,"completed":completed,"parallel_workers_per_table":parallel if action=="VACUUM" and not full else 0,"note":"Tables were processed sequentially; jobs is not used to increase cross-table concurrency."}

    if name == "initialize_join_analysis_schema":
        with connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute("DROP TABLE IF EXISTS public._join_analysis_query_tables")
                cursor.execute("DROP TABLE IF EXISTS public._join_analysis_queries")
                cursor.execute("CREATE TABLE public._join_analysis_queries (query_hash text PRIMARY KEY,last_executed timestamptz NOT NULL DEFAULT now(),executions bigint NOT NULL DEFAULT 0)")
                cursor.execute("CREATE TABLE public._join_analysis_query_tables (query_hash text NOT NULL REFERENCES public._join_analysis_queries(query_hash) ON DELETE CASCADE,table_name text NOT NULL,PRIMARY KEY(query_hash,table_name))")
        return {"initialized":True,"tables":["public._join_analysis_queries","public._join_analysis_query_tables"],"reset":True}

    if name == "track_query_execution":
        query_hash=str(args["query_hash"]).strip()
        if not query_hash: raise ValueError("query_hash must not be empty")
        with connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute("INSERT INTO public._join_analysis_queries(query_hash,last_executed,executions) VALUES (%s,now(),1) ON CONFLICT(query_hash) DO UPDATE SET last_executed=excluded.last_executed,executions=public._join_analysis_queries.executions+1 RETURNING executions,last_executed",(query_hash,))
                count,last_executed=cursor.fetchone()
        return {"query_hash":query_hash,"executions":count,"last_executed":last_executed}

    raise NotImplementedError(name)
