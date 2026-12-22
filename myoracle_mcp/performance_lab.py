"""Static synthetic Oracle benchmark. Never accept SQL, names or values from an MCP caller."""
import re
import time
import uuid

import dbcare_docker_plans as docker

SETUP = """SET ECHO OFF
SET FEEDBACK OFF
SET HEADING OFF
SET PAGESIZE 0
SET LINESIZE 2048
SET SERVEROUTPUT ON SIZE UNLIMITED
ALTER SESSION SET CONTAINER=FREEPDB1;
ALTER SESSION SET NLS_NUMERIC_CHARACTERS='.,';
PROMPT DBCARE_PHASE_TABLESPACE
CREATE USER REVIEW_LAB NO AUTHENTICATION DEFAULT TABLESPACE USERS QUOTA 250M ON USERS;
PROMPT DBCARE_PHASE_SCHEMA
ALTER SESSION SET CURRENT_SCHEMA=REVIEW_LAB;
ALTER SESSION SET OPTIMIZER_FEATURES_ENABLE='19.1.0';
ALTER SESSION DISABLE PARALLEL QUERY;
create table ext as select level id,'S'||level sn,'R'||level rf,rpad('X',110,'X') padding from dual connect by level<=120000;
create unique index ext_sn on ext(sn);
create unique index ext_rf on ext(rf);
create table blk as select level id,'S'||level sn,case when mod(level,20000)<>0 then 'R'||level end rf,'ACTIVE' status,rpad('B',90,'B') reason,'STA' station from dual connect by level<=120000;
create table site as select level id,'A'||mod(level,5) sch,'P'||mod(trunc(level/5),9) prod,
 date '2026-12-01'+(level-1)/7200 dt,'S'||mod(level,45000) sn,
 case when mod(level,13)=0 then 'FAIL' else 'OK' end status,1 full_test,rpad('X',95,'X') padding
 from dual connect by level<=151200;
create unique index site_id on site(id);
create index site_dt on site(dt);
create index site_sn on site(sn);
create table uut as select level id,level run_id,'S'||mod(level,45000) sn,
 date '2026-12-01'+(level-1)/7200 dt,case when mod(level,17)=0 then 'FAIL' else 'OK' end status,
 'P'||mod(trunc(level/5),9) prod from dual connect by level<=90000;
create unique index uut_run on uut(run_id);
create index uut_sn on uut(sn);
create table nff as select level*11 run1 from dual connect by level<=10000;
create table packed as select level id,'S'||mod(level,30000) sn,
 case when mod(level,23)<>0 then 'PROD' end prod,case when mod(level,7)=0 then 'B' else 'A' end typ,
 case when mod(level,13)=0 then 'GONE' else 'OK' end status,date '2026-01-01'+level/86400 dt,rpad('X',70,'X') padding from dual connect by level<=120000;
alter table packed add primary key(id);
create index packed_sn on packed(sn);
begin
 for t in (select table_name from all_tables where owner='REVIEW_LAB') loop
 dbms_stats.gather_table_stats('REVIEW_LAB',t.table_name,method_opt=>'FOR ALL COLUMNS SIZE 1',cascade=>true,degree=>1);
 end loop;
end;
/"""

HARNESS = """declare
procedure run_test(tag varchar2, stmt varchar2) is
 c integer; n integer; cols integer; d dbms_sql.desc_tab; v varchar2(4000);
 query_text varchar2(32767):='select /* REVIEW_'||tag||' */ '||stmt;
begin
 for rep in 1..3 loop
  c:=dbms_sql.open_cursor;
  dbms_sql.parse(c,query_text,dbms_sql.native);
  dbms_sql.describe_columns(c,cols,d);
  for k in 1..cols loop dbms_sql.define_column(c,k,v,4000); end loop;
  n:=dbms_sql.execute(c);
  while dbms_sql.fetch_rows(c)>0 loop null; end loop;
  dbms_sql.close_cursor(c);
 end loop;
end;"""

# Read cursor counters after the PL/SQL call returns, before DDL invalidates the baseline.
MEASURE = """with c as (
  select substr(sql_text,18,instr(sql_text,' */')-18) tag,
         sql_id,child_number,executions,buffer_gets,rows_processed,elapsed_time,optimizer_cost
    from v$sql where parsing_schema_name='REVIEW_LAB' and sql_text like 'select /* REVIEW_{phase}_%'
)
select 'MEASURE|'||tag||'|'||sum(executions)||'|'||sum(buffer_gets)||'|'||
       sum(rows_processed)||'|'||sum(elapsed_time)||'|'||max(optimizer_cost)
from c group by tag
union all
select distinct 'ACCESS|'||c.tag||'|'||p.object_name
from c join v$sql_plan p on p.sql_id=c.sql_id and p.child_number=c.child_number
where p.operation like 'INDEX%' and p.object_name like 'IX_%';"""

HIT = """sn,rf from ext where id in
 (select max(id) from ext where rf in ('R81234',nvl('R4234','?')) and sn not in ('R81234'))"""

MISS = """sn,rf from ext where id in
 (select max(id) from ext where rf in ('R900001',nvl('R900002','?')) and sn not in ('R900001'))"""

BLOCK = """sn,rf,status,reason,station from blk where status not in ('CLEAR') and (sn='S81234' or rf='R81234')"""

SPLIT = """sn,rf,status,reason,station from blk where status <> 'CLEAR' and sn='S81234'
union all
select sn,rf,status,reason,station from blk where status <> 'CLEAR' and rf='R81234' and lnnvl(sn='S81234')"""

ORIGINAL = """x.run_id,x.dt,x.sn,x.status,x.id from uut x where x.run_id in (
 select max(u.run_id) from uut u where u.sn in (
  select distinct s.sn from site s where s.sch='A1' and s.prod='P2' and s.id>20000
  and upper(s.sn) not like 'ZZ%' and s.status not like 'FAIL' and s.full_test like '1'
  and extract(month from s.dt)>=12 and extract(day from s.dt)>=21 and extract(year from s.dt)>=2026)
 and u.status='OK' group by u.sn)
 and x.run_id not in (select run1 from nff) order by x.sn,x.dt"""

GUARDED = """x.run_id,x.dt,x.sn,x.status,x.id from uut x where x.run_id in (
 select max(u.run_id) from uut u where u.sn in (
  select s.sn from site s where s.sch='A1' and s.prod='P2' and s.id>20000
  and upper(s.sn) not like 'ZZ%' and s.status not like 'FAIL' and s.full_test like '1'
  and s.dt>=date '2026-12-21' and extract(month from s.dt)>=12 and extract(day from s.dt)>=21 and extract(year from s.dt)>=2026)
 and u.status='OK' group by u.sn)
 and x.run_id not in (select run1 from nff) order by x.sn,x.dt"""

RANGE = """x.run_id,x.dt,x.sn,x.status,x.id from uut x where x.run_id in (
 select max(u.run_id) from uut u where u.sn in (
  select s.sn from site s where s.sch='A1' and s.prod='P2' and s.id>20000
  and upper(s.sn) not like 'ZZ%' and s.status not like 'FAIL' and s.full_test=1
  and s.dt>=date '2026-12-21')
 and u.status='OK' group by u.sn)
 and x.run_id not in (select run1 from nff) order by x.sn,x.dt"""

PACK = """sn,typ,prod,status,dt from packed where id in
 (select max(id) from packed where sn not like 'ZZ%' and prod is not null group by sn)
 and typ='A' and status not like 'GONE'"""

RANK = """sn,typ,prod,status,dt from
 (select sn,typ,prod,status,dt,row_number() over(partition by sn order by id desc) rn from packed
 where sn not like 'ZZ%' and prod is not null)
 where rn=1 and typ='A' and status not like 'GONE'"""

CHECKS = """savepoint orig_rows;
insert into blk values (200001,null,'R81234','ACTIVE','null sn','x');
insert into blk values (200002,'S81234',null,'ACTIVE','null rf','y');
insert into blk values (200003,'S81234','R81234','ACTIVE','double','z');
insert into blk values (200004,'S81234','R81234','ACTIVE','double','z');
insert into blk values (200005,'S81234','R81234','CLEAR','excluded','z');
with old_q as (select sn,rf,status,reason,station from blk where status not in ('CLEAR') and (sn='S81234' or rf='R81234')),
new_q as (select sn,rf,status,reason,station from blk where status <> 'CLEAR' and sn='S81234'
union all
select sn,rf,status,reason,station from blk where status <> 'CLEAR' and rf='R81234' and lnnvl(sn='S81234')),
old_g as (select o.*,count(*) n from old_q o group by sn,rf,status,reason,station),
new_g as (select z.*,count(*) n from new_q z group by sn,rf,status,reason,station)
select 'CHECK|BLK_EDGE|'||(select count(*) from old_q)||'|'||(select count(*) from new_q)||'|'||
 (select count(*) from (select * from old_g minus select * from new_g))||'|'||
 (select count(*) from (select * from new_g minus select * from old_g)) from dual;
with old_q as (select x.run_id,x.dt,x.sn,x.status,x.id from uut x where x.run_id in (
 select max(u.run_id) from uut u where u.sn in (
  select distinct s.sn from site s where s.sch='A1' and s.prod='P2' and s.id>20000
  and upper(s.sn) not like 'ZZ%' and s.status not like 'FAIL' and s.full_test like '1'
  and extract(month from s.dt)>=12 and extract(day from s.dt)>=21 and extract(year from s.dt)>=2026)
 and u.status='OK' group by u.sn)
 and x.run_id not in (select run1 from nff)),
new_q as (select x.run_id,x.dt,x.sn,x.status,x.id from uut x where x.run_id in (
 select max(u.run_id) from uut u where u.sn in (
  select s.sn from site s where s.sch='A1' and s.prod='P2' and s.id>20000
  and upper(s.sn) not like 'ZZ%' and s.status not like 'FAIL' and s.full_test like '1'
  and s.dt>=date '2026-12-21' and extract(month from s.dt)>=12 and extract(day from s.dt)>=21 and extract(year from s.dt)>=2026)
 and u.status='OK' group by u.sn)
 and x.run_id not in (select run1 from nff)),
old_g as (select o.*,count(*) n from old_q o group by run_id,dt,sn,status,id),
new_g as (select z.*,count(*) n from new_q z group by run_id,dt,sn,status,id)
select 'CHECK|SAFE|'||(select count(*) from old_q)||'|'||(select count(*) from new_q)||'|'||
 (select count(*) from (select * from old_g minus select * from new_g))||'|'||
 (select count(*) from (select * from new_g minus select * from old_g)) from dual;
with old_q as (select x.run_id,x.dt,x.sn,x.status,x.id from uut x where x.run_id in (
 select max(u.run_id) from uut u where u.sn in (
  select distinct s.sn from site s where s.sch='A1' and s.prod='P2' and s.id>20000
  and upper(s.sn) not like 'ZZ%' and s.status not like 'FAIL' and s.full_test like '1'
  and extract(month from s.dt)>=12 and extract(day from s.dt)>=21 and extract(year from s.dt)>=2026)
 and u.status='OK' group by u.sn)
 and x.run_id not in (select run1 from nff)),
new_q as (select x.run_id,x.dt,x.sn,x.status,x.id from uut x where x.run_id in (
 select max(u.run_id) from uut u where u.sn in (
  select s.sn from site s where s.sch='A1' and s.prod='P2' and s.id>20000
  and upper(s.sn) not like 'ZZ%' and s.status not like 'FAIL' and s.full_test=1
  and s.dt>=date '2026-12-21')
 and u.status='OK' group by u.sn)
 and x.run_id not in (select run1 from nff)),
old_g as (select o.*,count(*) n from old_q o group by run_id,dt,sn,status,id),
new_g as (select z.*,count(*) n from new_q z group by run_id,dt,sn,status,id)
select 'CHECK|RANGE|'||(select count(*) from old_q)||'|'||(select count(*) from new_q)||'|'||
 (select count(*) from (select * from old_g minus select * from new_g))||'|'||
 (select count(*) from (select * from new_g minus select * from old_g)) from dual;
with old_q as (select sn,typ,prod,status,dt from packed where id in
 (select max(id) from packed where sn not like 'ZZ%' and prod is not null group by sn)
 and typ='A' and status not like 'GONE'),
new_q as (select sn,typ,prod,status,dt from
 (select sn,typ,prod,status,dt,row_number() over(partition by sn order by id desc) rn from packed
 where sn not like 'ZZ%' and prod is not null)
 where rn=1 and typ='A' and status not like 'GONE'),
old_g as (select o.*,count(*) n from old_q o group by sn,typ,prod,status,dt),
new_g as (select z.*,count(*) n from new_q z group by sn,typ,prod,status,dt)
select 'CHECK|PACKED|'||(select count(*) from old_q)||'|'||(select count(*) from new_q)||'|'||
 (select count(*) from (select * from old_g minus select * from new_g))||'|'||
 (select count(*) from (select * from new_g minus select * from old_g)) from dual;
insert into site values(200000,'A1','P2',date '2027-01-01','S2','OK',1,'extra');
with old_q as (select x.run_id,x.dt,x.sn,x.status,x.id from uut x where x.run_id in (
 select max(u.run_id) from uut u where u.sn in (
  select distinct s.sn from site s where s.sch='A1' and s.prod='P2' and s.id>20000
  and upper(s.sn) not like 'ZZ%' and s.status not like 'FAIL' and s.full_test like '1'
  and extract(month from s.dt)>=12 and extract(day from s.dt)>=21 and extract(year from s.dt)>=2026)
 and u.status='OK' group by u.sn)
 and x.run_id not in (select run1 from nff)),
new_q as (select x.run_id,x.dt,x.sn,x.status,x.id from uut x where x.run_id in (
 select max(u.run_id) from uut u where u.sn in (
  select s.sn from site s where s.sch='A1' and s.prod='P2' and s.id>20000
  and upper(s.sn) not like 'ZZ%' and s.status not like 'FAIL' and s.full_test like '1'
  and s.dt>=date '2026-12-21' and extract(month from s.dt)>=12 and extract(day from s.dt)>=21 and extract(year from s.dt)>=2026)
 and u.status='OK' group by u.sn)
 and x.run_id not in (select run1 from nff)),
old_g as (select o.*,count(*) n from old_q o group by run_id,dt,sn,status,id),
new_g as (select z.*,count(*) n from new_q z group by run_id,dt,sn,status,id)
select 'CHECK|SAFE_JAN|'||(select count(*) from old_q)||'|'||(select count(*) from new_q)||'|'||
 (select count(*) from (select * from old_g minus select * from new_g))||'|'||
 (select count(*) from (select * from new_g minus select * from old_g)) from dual;
with old_q as (select x.run_id,x.dt,x.sn,x.status,x.id from uut x where x.run_id in (
 select max(u.run_id) from uut u where u.sn in (
  select distinct s.sn from site s where s.sch='A1' and s.prod='P2' and s.id>20000
  and upper(s.sn) not like 'ZZ%' and s.status not like 'FAIL' and s.full_test like '1'
  and extract(month from s.dt)>=12 and extract(day from s.dt)>=21 and extract(year from s.dt)>=2026)
 and u.status='OK' group by u.sn)
 and x.run_id not in (select run1 from nff)),
new_q as (select x.run_id,x.dt,x.sn,x.status,x.id from uut x where x.run_id in (
 select max(u.run_id) from uut u where u.sn in (
  select s.sn from site s where s.sch='A1' and s.prod='P2' and s.id>20000
  and upper(s.sn) not like 'ZZ%' and s.status not like 'FAIL' and s.full_test=1
  and s.dt>=date '2026-12-21')
 and u.status='OK' group by u.sn)
 and x.run_id not in (select run1 from nff)),
old_g as (select o.*,count(*) n from old_q o group by run_id,dt,sn,status,id),
new_g as (select z.*,count(*) n from new_q z group by run_id,dt,sn,status,id)
select 'CHECK|RANGE_JAN|'||(select count(*) from old_q)||'|'||(select count(*) from new_q)||'|'||
 (select count(*) from (select * from old_g minus select * from new_g))||'|'||
 (select count(*) from (select * from new_g minus select * from old_g)) from dual;
insert into nff values(null);
with old_q as (select x.run_id,x.dt,x.sn,x.status,x.id from uut x where x.run_id in (
 select max(u.run_id) from uut u where u.sn in (
  select distinct s.sn from site s where s.sch='A1' and s.prod='P2' and s.id>20000
  and upper(s.sn) not like 'ZZ%' and s.status not like 'FAIL' and s.full_test like '1'
  and extract(month from s.dt)>=12 and extract(day from s.dt)>=21 and extract(year from s.dt)>=2026)
 and u.status='OK' group by u.sn)
 and x.run_id not in (select run1 from nff)),
new_q as (select x.run_id,x.dt,x.sn,x.status,x.id from uut x where x.run_id in (
 select max(u.run_id) from uut u where u.sn in (
  select s.sn from site s where s.sch='A1' and s.prod='P2' and s.id>20000
  and upper(s.sn) not like 'ZZ%' and s.status not like 'FAIL' and s.full_test like '1'
  and s.dt>=date '2026-12-21' and extract(month from s.dt)>=12 and extract(day from s.dt)>=21 and extract(year from s.dt)>=2026)
 and u.status='OK' group by u.sn)
 and x.run_id not in (select run1 from nff)),
old_g as (select o.*,count(*) n from old_q o group by run_id,dt,sn,status,id),
new_g as (select z.*,count(*) n from new_q z group by run_id,dt,sn,status,id)
select 'CHECK|NULL_NFF|'||(select count(*) from old_q)||'|'||(select count(*) from new_q)||'|'||
 (select count(*) from (select * from old_g minus select * from new_g))||'|'||
 (select count(*) from (select * from new_g minus select * from old_g)) from dual;
rollback to orig_rows;"""

CASES = {"HIT": HIT, "MISS": MISS, "BLOCK": BLOCK, "SPLIT": SPLIT,
         "ORIGINAL": ORIGINAL, "GUARDED": GUARDED, "RANGE": RANGE, "PACK": PACK, "RANK": RANK}
INDEXES = """create index ix_ext_uut_id on ext(id);
create index ix_bs_sn on blk(sn);
create index ix_bs_rf on blk(rf);
create index ix_site_nff_dt on site(sch,prod,dt);
create index ix_pack_sn_id on packed(sn,id desc);"""


def _phase(label):
    calls = [f" run_test('{label}_{name}',q'~{sql}~');" for name, sql in CASES.items()]
    return "\n".join([HARNESS, "begin", *calls, "end;", "/", MEASURE.format(phase=label)])


def script():
    return "\n".join([SETUP, "PROMPT DBCARE_PHASE_BASELINE", _phase("BASE"),
                      "PROMPT DBCARE_PHASE_CREATE_INDEX", INDEXES,
                      "PROMPT DBCARE_PHASE_CANDIDATE", _phase("TEST"), CHECKS])


def parse(output):
    metrics, indexes, checks = {}, {}, {}
    for raw in output.splitlines():
        row = raw.strip().split("|")
        if row[0] == "MEASURE":
            _, tag, n, gets, rows, micros, cost = row
            if int(n) != 3 or tag in metrics:
                raise ValueError("Unexpected execution count")
            metrics[tag] = dict(gets=round(int(gets)/3, 1), rows=int(rows)/3,
                                elapsed_ms=round(int(micros)/3000, 2), cost=int(cost))
        elif row[0] == "ACCESS" and re.fullmatch(r"IX_[A-Z_0-9]+", row[-1]):
            indexes.setdefault(row[1], []).append(row[2])
        elif row[0] == "CHECK":
            _, name, old, new, removed, added = row
            checks[name] = list(map(int, (old, new, removed, added)))
    comparisons = []
    for name in CASES:
        before, after = metrics["BASE_"+name], metrics["TEST_"+name]
        used = sorted(indexes.get("TEST_"+name, []))
        comparisons.append(dict(case=name, before=before, after=after, indexes=used))
    expected = {"BLK_EDGE", "SAFE", "RANGE", "PACKED", "SAFE_JAN", "RANGE_JAN", "NULL_NFF"}
    if set(checks) != expected:
        raise ValueError("Missing equivalence check")
    passed = all(old == new and not removed and not added
                 for name, (old, new, removed, added) in checks.items() if name != "RANGE_JAN")
    passed &= checks["RANGE_JAN"][2:] == [0, 1] and checks["NULL_NFF"][:2] == [0, 0]
    passed &= all(c["before"]["rows"] == c["after"]["rows"] for c in comparisons)
    return {"ok": passed, "comparisons": comparisons, "checks": checks}


def _warm_script():
    """Use only the dedicated local Compose fixture. Pin the container ID before any DDL."""
    command = docker._local_command(time.monotonic() + 20)
    name = "dbcare-oracle-pair-oracle-primary-1"
    info = docker._json_object(docker._inspect(command, name, 20), "Local Oracle pair is unavailable.")
    config = info.get("Config") or {}
    labels = config.get("Labels") or {}
    ident = info.get("Id", "")
    if not (docker._ID.fullmatch(ident) and info.get("Name") == "/" + name
            and config.get("Image") in (docker.ORACLE_FREE_IMAGE, docker._REPOSITORY + ":latest")
            and labels.get("com.docker.compose.project") == "dbcare-oracle-pair"
            and labels.get("com.docker.compose.service") == "oracle-primary"
            and info.get("State", {}).get("Health", {}).get("Status") == "healthy"):
        raise docker.OracleDockerError("Local Oracle pair identity or readiness check failed.")
    owner = "RV_" + uuid.uuid4().hex[:24].upper()

    def execute(body, timeout):
        token = "DONE_" + uuid.uuid4().hex
        result = docker._run(command, ["exec", "-i", ident, "/bin/bash", "-c", docker._SQLPLUS],
                             phase="local pair benchmark", timeout=timeout,
                             input_text="WHENEVER SQLERROR EXIT FAILURE ROLLBACK\nWHENEVER OSERROR EXIT FAILURE\n"
                             "SET DEFINE OFF\nSET SQLBLANKLINES ON\n" + body +
                             "\nPROMPT " + token + "\nEXIT SUCCESS ROLLBACK\n")
        code = docker._SQL_CODE.search(result.stdout + result.stderr)
        if result.returncode or token not in result.stdout.splitlines() or code or docker._SQL_ERROR.search(result.stdout):
            raise docker.OracleDockerError("Local pair benchmark failed " + (code[1] if code else "before completion"))
        return result.stdout

    try:
        return execute(script().replace("REVIEW_LAB", owner), 480)
    finally:
        try:
            execute(f"""ALTER SESSION SET CONTAINER=FREEPDB1;
declare
  n number;
begin
  select count(*) into n from dba_users where username='{owner}' and authentication_type='NONE';
  if n=1 then execute immediate 'drop user {owner} cascade'; end if;
  select count(*) into n from dba_users where username='{owner}';
  if n<>0 then raise_application_error(-20001,'Cleanup failed'); end if;
end;
/""", 90)
        except docker.OracleDockerError as exc:
            error = docker.OracleDockerError(f"Check disposable schema {owner} in the local pair.")
            error.add_note("Cleanup unverified.")
            raise error from exc


def run(use_local_pair=False):
    """Run only our embedded fixture. Reusing the local pair requires an explicit selection."""
    output = ""
    try:
        if use_local_pair:
            output = _warm_script()
            return parse(output)
        try:
            output = docker._run_sql_script(script(), image=docker.ORACLE_FREE_IMAGE,
                                            execution_timeout_seconds=480)
        except docker.OracleDockerError as error:
            if "not present locally" not in str(error):
                raise
            output = docker._run_sql_script(script(), image=docker.ORACLE_FREE_IMAGE.replace(":latest-lite", ":latest"),
                                            execution_timeout_seconds=480)
        return parse(output)
    except docker.OracleDockerError as error:
        return {"ok": False, "error": str(error), "cleanup_unverified": bool(getattr(error, "__notes__", ()))}
    except (KeyError, ValueError, IndexError) as exc:
        markers = [line.strip() for line in output.splitlines()
                   if re.fullmatch(r"(?:MEASURE|ACCESS|CHECK)\|[A-Z0-9_|.]+", line.strip())]
        return {"ok": False, "error": f"Incomplete synthetic benchmark measurements ({type(exc).__name__}).",
                "diagnostic_markers": markers[:50]}
