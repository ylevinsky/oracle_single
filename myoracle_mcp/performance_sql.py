"""Read-only review catalog. No AWR, ASH, source-text dumps or captured bind values."""

HEALTH = {
    "Oracle release and edition": r"""select banner_full
    from v$version""",
    "Environment": r"""select name,value
    from v$parameter
    where name in ('control_management_pack_access','statistics_level','cpu_count','sga_target','pga_aggregate_target','memory_target','processes','sessions','db_block_size','optimizer_features_enable','cursor_sharing','open_cursors','db_cache_size','shared_pool_size','parallel_max_servers','undo_retention','pga_aggregate_limit','db_files','optimizer_mode')
    order by name""",
    "Capacity": r"""select resource_name,current_utilization,max_utilization,limit_value
    from v$resource_limit
    where resource_name in ('processes','sessions','transactions','parallel_max_servers','enqueue_locks')""",
    "Current metrics": r"""select begin_time,end_time,metric_name,round(value,3) val,metric_unit
    from v$sysmetric
    where group_id=2 and metric_name in ('Host CPU Utilization (%)','Average Active Sessions','CPU Usage Per Sec','Database CPU Time Ratio','Executions Per Sec','Hard Parse Count Per Sec','Physical Read Total Bytes Per Sec','Physical Write Total Bytes Per Sec','User Transaction Per Sec','SQL Service Response Time','I/O Megabytes per Second','Current Logons Count','Average Synchronous Single-Block Read Latency')
    order by metric_name""",
    "Cumulative wait profile": r"""select event,total_waits_fg waits,round(time_waited_micro_fg/1e6) seconds,round(time_waited_micro_fg/nullif(total_waits_fg,0)/1000,3) avg_ms
    from v$system_event
    where wait_class<>'Idle'
    order by time_waited_micro_fg desc fetch first 16 rows only""",
    "Redo and archive configuration": r"""select l.group#,l.thread#,l.bytes/1048576 mib,l.members,l.status,l.blocksize,regexp_substr(f.member,'^[[:alpha:]]:|^\+[^/]+|^/[^/]+') volume
    from v$log l join v$logfile f on l.group#=f.group#
    order by 1""",
    "Redo file I/O": r"""select filetype_name,small_write_reqs,small_write_megabytes,small_write_servicetime,round(small_write_servicetime/nullif(small_write_reqs,0),2) avg_small_wr_ms,large_write_reqs,round(large_write_servicetime/nullif(large_write_reqs,0),2) avg_large_wr_ms
    from v$iostat_file
    where filetype_name in ('Log File','Control File','Archive Log','Temp File')""",
    "Application statistics backlog": r"""select count(*) tables_n,sum(case when s.stale_stats='YES' then 1 else 0 end) stale,count(s.stattype_locked) locked,count(case when s.stale_stats='YES' and s.stattype_locked is not null then 1 end) stale_locked,count(case when s.stale_stats='YES' and s.blocks>=10000 then 1 end) stale_large,count(case when s.last_analyzed is null then 1 end) missing
    from dba_tab_statistics s join dba_users u on u.username=s.owner join dba_tables t on t.owner=s.owner and t.table_name=s.table_name
    where u.oracle_maintained='N' and s.object_type='TABLE' and t.temporary='N'""",
    "Large stale objects": r"""select owner,table_name,blocks,num_rows,last_analyzed,stattype_locked
    from dba_tab_statistics
    where owner in (select username
    from dba_users
    where oracle_maintained='N') and object_type='TABLE' and blocks>=10000 and stale_stats='YES'
    order by blocks desc fetch first 10 rows only""",
    "Tablespace headroom": r"""with f as (select tablespace_name,sum(bytes) allocated,sum(case when autoextensible='YES' then greatest(bytes,maxbytes) else bytes end) cap
    from dba_data_files
    group by tablespace_name),b as (select tablespace_name,sum(bytes) free
    from dba_free_space
    group by tablespace_name)
select tablespace_name,round(allocated/power(1024,3),2) alloc_gib,round(nvl(free,0)/power(1024,3),2) free_gib,round(cap/power(1024,3),2) file_cap_gib,round(100*(allocated-nvl(free,0))/cap,1) pct_file_cap
    from f left join b using (tablespace_name)
    order by 5 desc""",
    "Temporary space": r"""select tablespace_name,round(tablespace_size/1048576) total_mib,round(free_space/1048576) free_mib
    from dba_temp_free_space""",
    "Recovery area": r"""select round(space_limit/1048576) limit_mib,round(space_used/1048576) used_mib,round(space_reclaimable/1048576) reclaim_mib
    from v$recovery_file_dest""",
    "Undo pressure": r"""select min(begin_time),max(end_time),max(maxquerylen) max_query_s,min(tuned_undoretention) min_ret_s,sum(ssolderrcnt) snapshot_too_old,sum(nospaceerrcnt) no_space,sum(unxpstealcnt) unexpired_steals
    from v$undostat""",
    "PGA": r"""select name,value,unit
    from v$pgastat
    where name in ('total PGA allocated','maximum PGA allocated','aggregate PGA target parameter','over allocation count','cache hit percentage','extra bytes read/written','global memory bound')""",
    "SGA and cache advisory": r"""select sga_size,sga_size_factor,estd_db_time_factor,estd_physical_reads
    from v$sga_target_advice
    where sga_size_factor between .75 and 1.5
    order by sga_size""",
    "Application index health": r"""select status,visibility,count(*)
    from dba_indexes
    where owner in (select username
    from dba_users
    where oracle_maintained='N')
    group by status,visibility""",
    "Alert event counts": r"""select message_type,regexp_substr(message_text,'ORA-[0-9]{5}') code,count(*) n,max(originating_timestamp) last_seen
    from v$diag_alert_ext
    where originating_timestamp>=systimestamp-interval '7' day and (message_type in (2,3) or message_text like '%ORA-%')
    group by message_type,regexp_substr(message_text,'ORA-[0-9]{5}')
    order by n desc fetch first 14 rows only""",
    "ADR incidents": r"""select i.problem_id,count(*) incidents,min(i.create_time),max(i.create_time)
    from v$diag_incident i
    where i.create_time>=systimestamp-interval '7' day
    group by i.problem_id
    order by 2 desc fetch first 12 rows only""",
    "Recorded block corruption": r"""select count(*) corruption_ranges,nvl(sum(blocks),0) recorded_blocks
    from v$database_block_corruption""",
    "Invalid objects by owner": r"""select owner,object_type,count(*) invalid_n
    from dba_objects
    where status='INVALID' and (owner in (select username
    from dba_users
    where oracle_maintained='N') or object_name like '%FPY%')
    group by owner,object_type
    order by 3 desc fetch first 12 rows only""",
    "PGA advisory": r"""select round(pga_target_for_estimate/1048576) target_mib,pga_target_factor,estd_pga_cache_hit_percentage,estd_overalloc_count,round(estd_extra_bytes_rw/1073741824,1) extra_gib
    from v$pga_target_advice
    where pga_target_factor between .75 and 3
    order by 1""",
    "Workarea spills": r"""select sql_id,operation_type,sum(total_executions) execs,sum(onepass_executions) onepass,sum(multipasses_executions) multipass,round(max(max_tempseg_size)/1048576,1) max_temp_mib
    from v$sql_workarea
    where onepass_executions>0 or multipasses_executions>0
    group by sql_id,operation_type
    order by onepass desc fetch first 10 rows only""",
    "Segment activity": r"""select owner,object_name,object_type,sum(case when statistic_name='logical reads' then value end) gets,sum(case when statistic_name='physical reads' then value end) reads,sum(case when statistic_name='physical reads direct' then value end) direct_reads,sum(case when statistic_name='db block changes' then value end) changes
    from v$segment_statistics
    where statistic_name in ('logical reads','physical reads','physical reads direct','db block changes')
    group by owner,object_name,object_type
    order by gets desc nulls last fetch first 12 rows only""",
    "Host resources": r"""select stat_name,value
    from v$osstat
    where stat_name in ('PHYSICAL_MEMORY_BYTES','NUM_CPUS','NUM_CPU_CORES','VM_IN_BYTES','VM_OUT_BYTES','FREE_MEMORY_BYTES')""",
    "Current commit histogram": r"""select event,wait_time_milli,wait_count
    from v$event_histogram
    where event in ('log file sync','log file parallel write') and wait_count>0
    order by 1,2""",
    "Session limits and open transactions": r"""select count(*) open_txns,max(t.used_ublk) max_undo_blocks,min(t.start_time) oldest_start
    from v$transaction t join v$session s on s.taddr=t.addr
    where s.type='USER'""",
    "Switch warning breakdown": r"""select case when lower(message_text) like '%checkpoint not complete%' then 'checkpoint' when lower(message_text) like '%private strand flush not complete%' then 'private strand' when lower(message_text) like '%cannot allocate new log%' then 'allocation' end symptom,count(*) n,max(originating_timestamp) last_seen
    from v$diag_alert_ext
    where originating_timestamp>=systimestamp-interval '7' day
    group by case when lower(message_text) like '%checkpoint not complete%' then 'checkpoint' when lower(message_text) like '%private strand flush not complete%' then 'private strand' when lower(message_text) like '%cannot allocate new log%' then 'allocation' end
    order by 2 desc""",
    "Switch and log buffer wait totals": r"""select event,total_waits,round(time_waited_micro/1e6,3) seconds
    from v$system_event
    where event like 'log file switch%' or event='log buffer space'""",
    "Active archive destination type": r"""select dest_id,status,type,database_mode,recovery_mode
    from v$archive_dest_status
    where status<>'INACTIVE'""",
    "Failed jobs over seven days": """select owner, case when job_name like 'ORA$AT_SQ_SQL_SW%'
        then 'AUTO_SQL' else job_name end job_group, error#, count(*) failures,
        to_char(max(log_date),'YYYY-MM-DD HH24:MI:SS TZH:TZM') last_failure
        from dba_scheduler_job_run_details
        where log_date >= systimestamp - interval '7' day and status='FAILED'
        group by owner, case when job_name like 'ORA$AT_SQ_SQL_SW%' then 'AUTO_SQL' else job_name end,error#
        order by failures desc fetch first 20 rows only""",
    "Refresh inventory": """select owner,last_refresh_type,staleness,compile_state,
        count(*) views_n,min(last_refresh_date) oldest_refresh
        from dba_mviews where owner in (select username from dba_users where oracle_maintained='N')
        group by owner,last_refresh_type,staleness,compile_state order by views_n desc fetch first 20 rows only""",
}

IDENTITY = """select d.name,d.dbid,d.database_role,i.instance_name,i.version_full,i.startup_time,
    sys_context('USERENV','CON_NAME') container_name,sysdate db_clock
    from v$database d cross join v$instance i"""

TOP = """select * from (
    select sql_id,plan_hash_value,executions,round(elapsed_time/1e6,3) elapsed_s,
           round(cpu_time/1e6,3) cpu_s,buffer_gets,disk_reads,rows_processed,last_active_time
    from v$sqlstats where executions>0 and sql_id is not null
    order by {metric} desc nulls last, sql_id
) where rownum<=:limit_n"""

FAMILIES = """select * from (
    select parsing_schema_name,plan_hash_value,count(distinct sql_id) ids,
           min(sql_id) keep(dense_rank first order by elapsed_time desc) example_id,
           sum(executions) execs,round(sum(elapsed_time)/1e6,2) elapsed_s,
           sum(buffer_gets) gets,sum(disk_reads) reads
    from v$sql where executions>0 and plan_hash_value<>0
    and parsing_schema_name in (select username from dba_users where oracle_maintained='N')
    group by parsing_schema_name,plan_hash_value order by elapsed_s desc
) where rownum<=:limit_n"""

VARIANTS = """select sql_id from (
    select sql_id from v$sql where executions>0 and plan_hash_value<>0
    and parsing_schema_name in (select username from dba_users where oracle_maintained='N')
    group by sql_id having count(distinct plan_hash_value)>1 order by sum(elapsed_time) desc
) where rownum<=:limit_n"""

CHILDREN = """select s.sql_id,s.child_number,s.plan_hash_value,s.optimizer_cost,s.executions,
    round(s.elapsed_time/1000/nullif(s.executions,0),2) ms_per_call,
    round(s.buffer_gets/nullif(s.executions,0)) gets_per_call,
    round(s.disk_reads/nullif(s.executions,0)) reads_per_call,
    s.rows_processed, o.owner, o.object_name, s.program_line#
    from v$sql s left join dba_objects o on s.program_id=o.object_id
    where s.sql_id in ({ids}) and s.executions>0
    order by s.elapsed_time desc fetch first 150 rows only"""

PLANS = """select p.sql_id,p.child_number,p.plan_hash_value,p.id,p.operation,p.options,
    p.object_owner,p.object_name,p.cardinality,p.cost,p.filter_predicates,p.access_predicates
    from v$sql_plan p join dba_users u on u.username=p.object_owner
    where p.sql_id in ({ids}) and u.oracle_maintained='N'
    and (p.operation like 'INDEX%' or p.operation='TABLE ACCESS')
    order by p.sql_id,p.child_number,p.id fetch first 500 rows only"""

INDEXES = """select i.table_owner,i.table_name,i.index_name,i.status,i.visibility,
    c.column_position,c.column_name,c.descend
    from dba_indexes i join dba_ind_columns c on c.index_owner=i.owner and c.index_name=i.index_name
    where (i.table_owner,i.table_name) in ({pairs})
    order by i.table_owner,i.table_name,i.index_name,c.column_position"""

COLUMNS = """select owner,table_name,column_name,data_type,num_distinct,num_nulls,nullable
    from dba_tab_columns where (owner,table_name) in ({pairs})"""

STATS = """select owner,table_name,num_rows,blocks,last_analyzed,stale_stats,stattype_locked
    from dba_tab_statistics where object_type='TABLE' and (owner,table_name) in ({pairs})
    order by blocks desc nulls last"""

# Detect the application from the active plan inventory, not from connection aliases or fixed SQL IDs.
ATE = """select * from (
    select sql_id,child_number,plan_hash_value,executions,buffer_gets,sql_text
    from v$sql where executions>0 and command_type=3 and
    (upper(sql_text) like '%ATE_RESULTS.SITE_UUT_RESULT %' and upper(sql_text) like '%TBL_NFF_PROPERTY%'
     or upper(sql_text) like '%ATE_RESULTS.EXTERNAL_UUT_ATTRUBUTES %'
     or upper(sql_text) like '%ATE_QA.BLOCKED_SERIALS %'
     or upper(sql_text) like '%SHIPPING.PACKED_ITEMS %')
    and parsing_schema_name in ('ATE_RESULTS','ATE_REPORTS','SHIPPING')
    order by buffer_gets desc
) where rownum<=250"""

SAFE = """select /* REVIEW_SAFE_{tag} */ x.run_id, x.start_date_time, x.uut_serial_number,
       x.uut_status, x.id as result_id, 0 as ind
from mglsp.uut_result x
where x.run_id in (
  select max(u.run_id)
  from mglsp.uut_result u
  where u.uut_serial_number in (
    select distinct s.uut_serial_number
    from ate_results.site_uut_result s
    where s.uut_name = :product
      and s.id > :site_floor
      and upper(s.uut_serial_number) not like :sn_excl
      and s.uut_status not like :status_excl
      and s.full_test like :full_pattern
      and s.schema_name = :site_schema
      and s.start_date_time >= :from_day
      and extract(month from s.start_date_time) >= :mm
      and extract(day from s.start_date_time) >= :dd
      and extract(year from s.start_date_time) >= :yyyy
  )
  and u.uut_status = :wanted
  group by u.uut_serial_number
)
and x.run_id not in (select run_id_1 from ate_reports.tbl_nff_property)
order by x.uut_serial_number, x.start_date_time"""
RANGE = """with eligible as (
  select distinct s.uut_serial_number
  from ate_results.site_uut_result s
  where s.schema_name = :site_schema
    and s.uut_name = :product
    and s.start_date_time >= :from_day
    and s.id > :site_floor
    and s.full_test = :full_number
    and upper(s.uut_serial_number) not like :sn_excl
    and s.uut_status not like :status_excl
), latest as (
  select max(u.run_id) as run_id
  from mglsp.uut_result u
  join eligible e on e.uut_serial_number = u.uut_serial_number
  where u.uut_status = :wanted
  group by u.uut_serial_number
)
select /* REVIEW_RANGE_{tag} */ x.run_id, x.start_date_time, x.uut_serial_number,
       x.uut_status, x.id as result_id, 0 as ind
from mglsp.uut_result x
where x.run_id in (select run_id from latest)
  and x.run_id not in (select run_id_1 from ate_reports.tbl_nff_property)
order by x.uut_serial_number, x.start_date_time"""
TRIAL_COUNTERS = """select sql_id,plan_hash_value,executions,buffer_gets,disk_reads,
    rows_processed,round(elapsed_time/1000,2) elapsed_ms
    from v$sql where instr(sql_text,:marker)>0 and parsing_schema_id=sys_context('USERENV','CURRENT_SCHEMAID')"""
TRIAL_INDEXES = """select distinct object_owner,object_name,operation,options from v$sql_plan
    where sql_id=:sql_id and plan_hash_value=:phv and operation like 'INDEX%'"""
BLOCK_PROFILE = """select count(*) total_rows,count(uut_serial_number) sn_nonnull,count(rf_number) rf_nonnull,count(distinct uut_serial_number) sn_ndv,count(distinct rf_number) rf_ndv,count(distinct status) status_ndv,count(case when status is null then 1 end) null_status,count(case when uut_serial_number=rf_number then 1 end) same_key from ate_qa.blocked_serials"""
EXCLUSIONS = """select count(*) total_rows,count(*)-count(run_id_1) null_runs,count(distinct run_id_1) distinct_runs from ate_reports.tbl_nff_property"""
SPACE_POLL = """with free_by_file as (
  select file_id, sum(bytes) free_bytes, sum(blocks) free_blocks
  from dba_free_space group by file_id
), files as (
  select d.tablespace_name, d.bytes alloc_b,
         d.bytes - nvl(f.free_bytes,0) used_b,
         d.blocks - nvl(f.free_blocks,0) used_blk,
         case when d.autoextensible='YES' then greatest(d.bytes,d.maxbytes)
              else d.bytes end cap_b,
         case when d.autoextensible='YES' then greatest(d.blocks,d.maxblocks)
              else d.blocks end cap_blk,
         d.online_status, d.status
  from dba_data_files d left join free_by_file f on f.file_id=d.file_id
)
select /* SP22_SPACE */ tablespace_name,
       sum(cap_b)-sum(used_b) free,
       trunc(100*(sum(cap_b)-sum(used_b))/nullif(sum(cap_b),0),12) free_perc,
       sum(cap_blk)-sum(used_blk) blocks_free,
       trunc(100*(sum(cap_blk)-sum(used_blk))/nullif(sum(cap_blk),0),12) blocks_free_perc,
       sum(used_b) used, sum(alloc_b) disk_used,
       sum(alloc_b)-sum(used_b) allocated_free_bytes,
       sum(case when online_status not in ('ONLINE','SYSTEM')
                     or status<>'AVAILABLE' then 1 else 0 end) files_to_check
from files
group by tablespace_name order by tablespace_name"""
