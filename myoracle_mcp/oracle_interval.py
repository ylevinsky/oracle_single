"""Read-only, single-instance Oracle interval measurements."""
import re
import time


def snapshot(cursor, ids):
    cursor.execute("select instance_name, startup_time, systimestamp from v$instance")
    instance, startup, stamp = cursor.fetchone()
    cursor.execute("select stat_name, value from v$sys_time_model where stat_name in ('DB time','DB CPU')")
    model = {name: value for name, value in cursor}
    tick = time.monotonic()
    cursor.execute("""
        select event, total_waits_fg, time_waited_micro_fg, total_waits, time_waited_micro
        from v$system_event where wait_class <> 'Idle'
    """)
    waits = {name: values for name, *values in cursor}
    cursor.execute("""
        select count(*), count(blocking_session) from v$session
        where type='USER' and status='ACTIVE' and sid <> to_number(sys_context('USERENV','SID'))
    """)
    active, blocked = cursor.fetchone()
    sql = {}
    if ids:
        binds = {f"id{i}": value for i, value in enumerate(ids)}
        placeholders = ",".join(":" + key for key in binds)
        cursor.execute(f"""
            select con_id, sql_id, plan_hash_value, executions, elapsed_time,
                   cpu_time, buffer_gets, disk_reads, rows_processed
            from v$sqlstats where sql_id in ({placeholders})
        """, binds)
        sql = {(con, key, plan): values for con, key, plan, *values in cursor}
    return dict(instance=instance, startup=startup, stamp=stamp.isoformat(), tick=tick,
                model=model, waits=waits, active=active, blocked=blocked, sql=sql)


def differences(before, after):
    for key in before.keys() & after.keys():
        pairs = list(zip(before[key], after[key], strict=True))
        if all(a is not None and b is not None and b >= a for a, b in pairs):
            yield key, [b - a for a, b in pairs]


def summarize(first, last, ids):
    for field in ('instance', 'startup'):
        if first[field] != last[field]:
            raise ValueError("Instance changed during sampling")
    seconds = last['tick'] - first['tick']
    model = {k: (last['model'][k] - first['model'][k]) / 1e6 for k in ('DB time', 'DB CPU')}
    if seconds <= 0 or min(model.values()) < 0:
        raise ValueError("Invalid time interval or time model reset")
    events = []
    redo = None
    valid = 0
    for name, (count, us, total, total_us) in differences(first['waits'], last['waits']):
        valid += 1
        if name == 'log file parallel write':
            redo = dict(waits=total, seconds=total_us/1e6, avg_ms=total_us/1000/total if total else None)
        if count or us:
            events.append(dict(event=name, waits=count, seconds=us/1e6,
                               avg_ms=us/1000/count if count else None))
    sql = []
    for (con, key, plan), (n, elapsed, cpu, gets, reads, rows) in differences(first['sql'], last['sql']):
        sql.append(dict(con_id=con, sql_id=key, plan_hash=plan, executions=n,
                        elapsed_s=elapsed/1e6, cpu_s=cpu/1e6, buffer_gets=gets,
                        disk_reads=reads, rows_processed=rows, gets_per_exec=gets/n if n else None))
    return dict(instance=last['instance'], start=first['stamp'], end=last['stamp'],
                interval_s=seconds, db_time_s=model['DB time'], db_cpu_s=model['DB CPU'],
                average_active_sessions=model['DB time']/seconds,
                user_sessions=[dict(active=s['active'], blocked=s['blocked']) for s in (first, last)],
                foreground_waits=sorted(events, key=lambda r: (-r['seconds'], r['event']))[:10],
                skipped_events=len(first['waits'].keys() | last['waits'].keys()) - valid,
                log_file_parallel_write_all=redo,
                sql=sorted(sql, key=lambda r: -r['elapsed_s']),
                unavailable_sql_ids=sorted(set(ids) - {r['sql_id'] for r in sql}))


def sample(connect, name, seconds, sql_ids):
    ids = sorted(set(sql_ids or []))
    if not 1 <= seconds <= 60 or len(ids) > 30 or any(
        not re.fullmatch('[0-9a-z]{13}', key) for key in ids
    ):
        raise ValueError("Use 1-60 seconds and up to 30 lowercase 13-character SQL IDs")
    with connect(name) as connection, connection.cursor() as cursor:
        cursor.arraysize = 256
        first = snapshot(cursor, ids)
        time.sleep(seconds)
        return summarize(first, snapshot(cursor, ids), ids)
