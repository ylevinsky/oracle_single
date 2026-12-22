"""Evidence-based, read-only reviews of a saved Oracle instance."""
from __future__ import annotations

import hashlib
import re
import time
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import oracle_interval
import performance_lab
import performance_sql as sql

ROOT = Path(__file__).resolve().parents[1] / "performance_reports"
IDENT = re.compile(r"[A-Z][A-Z0-9_$#]{0,127}")
EXTERNAL = ("ATE_RESULTS", "EXTERNAL_UUT_ATTRUBUTES")
BLOCKED = ("ATE_QA", "BLOCKED_SERIALS")
SITE = ("ATE_RESULTS", "SITE_UUT_RESULT")
PACKED = ("SHIPPING", "PACKED_ITEMS")
NFF = ("ATE_REPORTS", "TBL_NFF_PROPERTY")


def error_code(exc):
    match = re.search(r"\b(?:ORA|DPI|DPY)-\d+", str(exc))
    return match[0] if match else type(exc).__name__


def cell(value):
    if value is None:
        return "—"
    return re.sub(r"\s+", " ", str(value)).replace("|", "\\|").replace("<", "&lt;").replace("`", "'")


def table(rows):
    if not rows:
        return "_No rows returned._"
    keys = list(rows[0])
    lines = [keys, ["---"] * len(keys), *[[r.get(k) for k in keys] for r in rows]]
    return "\n".join("| " + " | ".join(map(cell, row)) + " |" for row in lines)


def fence(statement):
    return "\n```sql\n" + statement.strip().rstrip(";") + ";\n```\n"


class Review:
    """Record the exact statements without parameter values, results of private reads or error text."""

    def __init__(self, cursor):
        self.cursor = cursor
        self.log = ["# Oracle review query log", "Target SQL in execution order. Bind values, cached application text "
                    "and returned business records are excluded. An optional synthetic lab is separate."]
        self.sections = []
        self.errors = []
        self.count = 0

    def execute(self, statement, binds=None):
        self.count += 1
        self.log.append(f"### Q{self.count:03d} · {self.label}\n" + fence(statement))
        # Only record public dictionary identifiers and numeric limits, never application values.
        if binds and all(re.fullmatch(r"(?:[sot]\d+|ix\d+|id\d+|limit_n|sql_id|phv|marker)", key)
                         and re.fullmatch(r"[a-zA-Z0-9_$#]{1,128}", str(value))
                         for key, value in binds.items()):
            self.log.append("Metadata parameters " + ", ".join(f"`{k}={v}`" for k, v in binds.items()))
        self.cursor.execute(statement, binds or {})

    def __iter__(self):
        return iter(self.cursor)

    def fetchone(self):
        return self.cursor.fetchone()

    def issue(self, label, exc):
        reason = f"{label} ({error_code(exc)})"
        self.errors.append(reason)
        self.log.append("Unavailable — " + reason)

    def read(self, label, statement, binds=None, *, publish=True):
        self.label = label
        try:
            self.execute(statement, binds)
            keys = [desc[0].lower() for desc in self.cursor.description]
            rows = [dict(zip(keys, row)) for row in self.cursor]
        except Exception as exc:
            self.issue(label, exc)
            return None
        if publish:
            self.sections.append(f"### Q{self.count:03d} · {label}\n\n{table(rows)}")
        return rows


def report_inputs(text, now):
    """Extract only typed values for our own fixed SELECTs. Never run cached text."""
    if not text or len(text) >= 1000:
        return None
    normalized = " ".join(text.upper().split())
    if normalized.count("MGLSP.UUT_RESULT ") != 2 or not all(token in normalized for token in (
        "ATE_RESULTS.SITE_UUT_RESULT ", "MAX(RES1.RUN_ID)", "TBL_NFF_PROPERTY",
        "ORDER BY X.UUT_SERIAL_NUMBER", "RES1.FULL_TEST LIKE", "RES1.SCHEMA_NAME=",
    )):
        return None
    args = re.findall(r"'([^']*)'", text)
    if len(args) != 6 or args[4] != "MGLSP" or args[3] not in ("0", "1"):
        return None
    params = dict(zip(("product", "sn_excl", "status_excl", "full_pattern", "site_schema", "wanted"), args))
    for key, prefix in (("mm", r"EXTRACT\(MONTH[^)]+\)\s*>="), ("dd", r"EXTRACT\(DAY[^)]+\)\s*>="),
                        ("yyyy", r"EXTRACT\(YEAR[^)]+\)\s*>="), ("site_floor", r"\.ID\s*>")):
        match = re.search(prefix + r"\s*(\d{1,20})\b", normalized)
        if not match:
            return None
        params[key] = int(match[1])
    try:
        day = datetime(params["yyyy"], params["mm"], params["dd"])
    except (ValueError, OverflowError):
        return None
    if not 0 <= (now - day).days <= 31:
        return None
    return dict(params, from_day=day, full_number=int(args[3]))


def trial(review, examples):
    """Fetch bounded results in one read-only snapshot. Report only multiset equality and counters."""
    tag = uuid.uuid4().hex[:12]
    results = []
    for source, params in examples:
        expected = None
        equal = True
        counts = []
        for name, template in (("SAFE", sql.SAFE), ("RANGE", sql.RANGE),
                               ("RANGE", sql.RANGE), ("SAFE", sql.SAFE)):
            statement = template.format(tag=tag)
            review.label = f"{name} trial using {source} parameters"
            binds = {k: params[k] for k in set(re.findall(r":(\w+)", statement))}
            review.execute(statement, binds)
            rows = review.cursor.fetchmany(5001)
            if len(rows) > 5000:
                raise ValueError("Result limit")
            actual = Counter(rows)
            counts.append(len(rows))
            if expected is None:
                expected = actual
            equal &= actual == expected
        results.append({"input_sql_id": source, "rows_per_fetch": str(counts), "equal_multisets": equal})
    for variant in ("SAFE", "RANGE"):
        counters = review.read(variant + " measured cursors", sql.TRIAL_COUNTERS,
                               {"marker": "REVIEW_" + variant + "_" + tag})
        if not counters or sum(r["executions"] for r in counters) != 2 * len(examples):
            review.errors.append(variant + " trial counters incomplete")
            continue
        for sid, phv in {(r["sql_id"], r["plan_hash_value"]) for r in counters}:
            review.read(variant + " index path", sql.TRIAL_INDEXES, {"sql_id": sid, "phv": phv})
        n = sum(r["executions"] for r in counters)
        gets = sum(r["buffer_gets"] for r in counters)
        ms = sum(r["elapsed_ms"] for r in counters)
        review.sections.append(f"**{variant}** averaged {gets/n:,.1f} buffer gets and {ms/n:,.2f} ms "
                               f"over {n} executions. Cache state affects timing.")
    return results


def snapshot(review, seconds, ids):
    review.label = "Live interval"
    try:
        first = oracle_interval.snapshot(review, ids)
        time.sleep(seconds)
        sample = oracle_interval.summarize(first, oracle_interval.snapshot(review, ids), ids)
    except Exception as exc:
        review.issue("Live interval", exc)
        return []
    review.sections.extend(["### Foreground wait deltas", table(sample["foreground_waits"]),
                            "### SQL deltas", table(sample["sql"]), table(sample["user_sessions"])])
    notes = [f'Over {sample["interval_s"]:.1f} s the instance accumulated {sample["db_time_s"]:.2f} DB seconds '
             f'and {sample["db_cpu_s"]:.2f} CPU seconds ({sample["average_active_sessions"]:.2f} average active sessions).']
    redo = sample["log_file_parallel_write_all"]
    if redo and redo["waits"]:
        notes.append(f'Redo writes averaged {redo["avg_ms"]:.2f} ms across {redo["waits"]} waits.')
    if sample["unavailable_sql_ids"] or sample["skipped_events"]:
        notes.append(f'{len(sample["unavailable_sql_ids"])} SQL IDs and {sample["skipped_events"]} wait events '
                     'had unavailable or reset counters. No rate was inferred for them.')
    return notes


def health(review):
    data = {key: review.read(key, q) or [] for key, q in sql.HEALTH.items()}
    notes = []
    for r in data["Cumulative wait profile"]:
        if r["event"] == "log file sync" and (r["avg_ms"] or 0) >= 10:
            notes.append(f'Foreground commits averaged {r["avg_ms"]} ms since startup over {r["waits"]:,} waits. '
                         'Correlate redo-write latency with durable storage and commit frequency before resizing logs.')
        if r["event"] == "direct path read" and r["seconds"]:
            notes.append(f'Direct reads consumed {r["seconds"]:,} foreground seconds since startup. '
                         'Compare the high-read plans below before increasing cache size.')
    for r in data["Tablespace headroom"]:
        if (r["pct_file_cap"] or 0) >= 85:
            notes.append(f'{cell(r["tablespace_name"])} uses {r["pct_file_cap"]}% of configured file capacity. '
                         'Verify disk headroom before building indexes.')
    for r in data["Application statistics backlog"]:
        if r["stale_locked"]:
            notes.append(f'{r["stale_locked"]} stale application tables have locked statistics. '
                         'Save the current statistics and test changes on affected objects individually.')
    for r in data["Alert event counts"]:
        if r["code"] == "ORA-00600" and r["message_type"] == 2:
            notes.append(f'{r["n"]} internal error alerts in seven days. Preserve ADR traces and investigate before tuning.')
    if data["Failed jobs over seven days"]:
        notes.append("Review failed scheduled jobs below and verify missed output after correcting the cause.")
    if data["Workarea spills"]:
        notes.append("Check the listed one-pass workareas for repeated sorts or hash aggregation before raising PGA.")
    return notes


def pick_workload(review, limit, requested, now):
    ids = list(requested)
    ate = review.read("ATE templates, text kept in memory only", sql.ATE, publish=False) or []
    examples, shapes = {}, {}
    for row in ate:
        text, sid = row["sql_text"], row["sql_id"]
        upper = text.upper()
        if "EXTERNAL_UUT_ATTRUBUTES" in upper and "MAX(ID)" in upper:
            shapes.setdefault(EXTERNAL, sid)
        if "BLOCKED_SERIALS" in upper and "RF_NUMBER" in upper and "UUT_SERIAL_NUMBER" in upper:
            shapes.setdefault(BLOCKED, sid)
        if "PACKED_ITEMS" in upper and "MAX(ID)" in upper:
            shapes.setdefault(PACKED, sid)
        if "SITE_UUT_RESULT" in upper and "TBL_NFF_PROPERTY" in upper:
            shapes.setdefault(SITE, sid)
            params = report_inputs(text, now)
            if params and len(examples) < 3:
                examples.setdefault(sid, params)
    ids.extend(examples)
    ids.extend(shapes.values())
    variants = review.read("SQL with multiple plans", sql.VARIANTS, {"limit_n": limit}) or []
    ids.extend(r["sql_id"] for r in variants)
    families = review.read("Application plan families", sql.FAMILIES, {"limit_n": limit}) or []
    ids.extend(r["example_id"] for r in families)
    for metric in ("elapsed_time", "buffer_gets", "disk_reads"):
        rows = review.read("Top SQL by " + metric, sql.TOP.format(metric=metric), {"limit_n": limit}) or []
        ids.extend(r["sql_id"] for r in rows)
    if examples:
        shapes[SITE] = next(iter(examples))
    return list(dict.fromkeys(ids)), shapes, list(examples.items())



def access_paths(review, ids, shapes):
    if not ids:
        return [], [], set()
    values = {f"s{i}": sid for i, sid in enumerate(ids)}
    slots = ",".join(":" + key for key in values)
    children = review.read("Child plans and package locations", sql.CHILDREN.format(ids=slots), values) or []
    plans = review.read("Plan access paths (predicates private)", sql.PLANS.format(ids=slots),
                        values, publish=False)
    if plans is None:
        return [], [], set()
    safe_rows = [{k: v for k, v in row.items() if not k.endswith("_predicates")} for row in plans]
    review.sections.append("### Application plan operations\n\n" + table(safe_rows))
    notes = []
    if len(plans) == 500 or len(children) == 150:
        notes.append("Plan detail reached its report limit. Recheck a narrower SQL ID set before deployment.")
    for sid in ids:
        choices = sorted((r for r in children if r["sql_id"] == sid and r["ms_per_call"] is not None),
                         key=lambda r: r["ms_per_call"])
        if len({r["plan_hash_value"] for r in choices}) > 1:
            best = choices[0]
            worst = next(r for r in reversed(choices) if r["plan_hash_value"] != best["plan_hash_value"])
            notes.append(f'{sid} averaged {best["ms_per_call"]} ms on plan {best["plan_hash_value"]} '
                         f'({best["executions"]} executions) versus {worst["ms_per_call"]} ms on '
                         f'{worst["plan_hash_value"]} ({worst["executions"]} executions). '
                         'Check bind selectivity and returned rows before preferring either plan.')
    scans = [p for p in plans if p["operation"] == "TABLE ACCESS" and p["options"] == "FULL"]
    tables = list(dict.fromkeys([*shapes, *((NFF,) if SITE in shapes else ()),
                                 *((p["object_owner"], p["object_name"]) for p in scans)]))[:30]
    if not tables:
        return notes, [], set()
    binds = {}
    for i, (owner, name) in enumerate(tables):
        binds[f"o{i}"], binds[f"t{i}"] = owner, name
    pairs = ",".join(f"(:o{i},:t{i})" for i in range(len(tables)))
    indexes = review.read("Existing index keys", sql.INDEXES.format(pairs=pairs), binds)
    columns = review.read("Column types and selectivity", sql.COLUMNS.format(pairs=pairs), binds, publish=False)
    stats = review.read("Table statistics", sql.STATS.format(pairs=pairs), binds)
    if any(x is None for x in (indexes, columns, stats)):
        notes.append("Index DDL withheld because the dictionary checks were incomplete.")
        return notes, [], set()
    stats = {(r["owner"], r["table_name"]): r for r in stats}
    cols = {(r["owner"], r["table_name"], r["column_name"]): r for r in columns}
    leading = {(r["table_owner"], r["table_name"], r["column_name"])
               for r in indexes if r["column_position"] == 1}
    candidates = {}
    for p in scans:
        owner, name = key = (p["object_owner"], p["object_name"])
        if key not in stats or not all(IDENT.fullmatch(x) for x in key):
            continue
        pred = p["filter_predicates"] or ""
        if key == EXTERNAL and key in shapes and '"ID"=' in pred:
            possible = {"ID": "IX_EXT_UUT_ID"}
        elif key == BLOCKED and key in shapes and all(f'"{c}"=' in pred for c in ("UUT_SERIAL_NUMBER", "RF_NUMBER")):
            possible = {"UUT_SERIAL_NUMBER": "IX_BS_SN", "RF_NUMBER": "IX_BS_RF"}
        else:
            # Only a simple, whole, single-column equality to a bind. No OR, expressions or literal payloads.
            m = re.fullmatch(r'\s*\(?(?:"[A-Z0-9_$#]+"\.)?"([A-Z][A-Z0-9_$#]*)"\s*=\s*:[A-Za-z0-9_]+\)?\s*', pred)
            if not m or key in (SITE, NFF, PACKED):
                continue
            suffix = hashlib.sha256(f"{owner}.{name}.{m[1]}".encode()).hexdigest()[:12].upper()
            possible = {m[1]: "IX_REVIEW_" + suffix}
        for col, ix in possible.items():
            data = cols.get((*key, col))
            if not data or (*key, col) in leading or data["data_type"] not in (
                "VARCHAR2", "NVARCHAR2", "NUMBER", "DATE", "CHAR", "TIMESTAMP(6)"
            ):
                continue
            if ix.startswith("IX_REVIEW_") and ((data["num_distinct"] or 0) < 100
                                                or (stats[key]["blocks"] or 0) < 128):
                continue
            candidates.setdefault((owner, ix), (name, col, p["sql_id"], data))
    proposals = []
    if candidates:
        params = {f"ix{i}": ix for i, (_, ix) in enumerate(candidates)}
        existing = review.read("Candidate name collisions",
                               "select owner,object_name from dba_objects where object_name in ("
                               + ",".join(":" + x for x in params) + ")", params)
        if existing is not None:
            taken = {(r["owner"], r["object_name"]) for r in existing}
            for (owner, ix), (name, col, sid, data) in candidates.items():
                if (owner, ix) in taken:
                    notes.append(f"Withheld {owner}.{ix} because the object name already exists.")
                    continue
                proposals.append(
                    f"### {owner}.{name} ({col}) · {sid}\n\nFull scan with no matching leading key. "
                    f'Dictionary NDV {data["num_distinct"]}, nulls {data["num_nulls"]}. '
                    f'Stale statistics flag {stats[owner, name]["stale_stats"]}. Test nonunique access in a copy.'
                    + fence(f"CREATE INDEX {owner}.{ix} ON {owner}.{name} ({col}) INVISIBLE")
                    + "After testing, promote only on acceptance. To reverse promotion, restore invisibility."
                    + fence(f"-- ALTER INDEX {owner}.{ix} VISIBLE;\n-- ALTER INDEX {owner}.{ix} INVISIBLE;\n"
                            f"-- DROP INDEX {owner}.{ix}"))
    return notes, proposals, set(stats)


def rewrites(shapes):
    sections = []
    if SITE in shapes:
        sections.append(f"### NFF · {shapes[SITE]} · MGLSP example\n\n"
                        "First add a DATE lower bound at midnight from the same valid calendar components. "
                        "Keep the original EXTRACT tests, nullable NOT IN and per-serial maximum. "
                        "Check date-index access before adding a composite. Use the matching schema template."
                        + fence(sql.SAFE.format(tag="example"))
                        + "Only use the next version for a continuous interval and a numeric full-test flag. "
                        "January after a December cutoff can change results. Do not use it for wildcard input."
                        + fence(sql.RANGE.format(tag="example")))
    if EXTERNAL in shapes:
        sections.append(f"### Outer ID lookup · {shapes[EXTERNAL]}\n\n"
                        "Prefer testing the index with the existing SQL first. Preserve the original NVL default "
                        "in :rf_key and all outer rows sharing the maximum ID. Avoid a first-row shortcut."
                        + fence("""with candidate as (
  select max(id) max_id from ate_results.external_uut_attrubutes
  where rf_number in (:uut_sn,:rf_key) and uut_serial_number <> :uut_sn
)
select a.uut_serial_number,a.rf_number from ate_results.external_uut_attrubutes a
join candidate c on c.max_id=a.id"""))
    if BLOCKED in shapes:
        sections.append(f"### Blocked serial lookup · {shapes[BLOCKED]}\n\n"
                        "Test the original OR with both leading keys. Use this fallback only if it still scans. "
                        "Pass original NVL defaults as resolved inputs. The guard retains nulls and prevents double "
                        "counting a physical row without collapsing duplicate rows."
                        + fence("""select uut_serial_number,rf_number,status,block_reason,must_return_to_station_code
from ate_qa.blocked_serials where status<>:excluded and uut_serial_number=:sn_key
union all
select uut_serial_number,rf_number,status,block_reason,must_return_to_station_code
from ate_qa.blocked_serials where status<>:excluded and rf_number=:rf_key
  and lnnvl(uut_serial_number=:sn_key)"""))
    if PACKED in shapes:
        sections.append(f"### Latest eligible item · {shapes[PACKED]}\n\n"
                        "Confirm a unique non-null ID. Compare sort spills, CPU and elapsed time. "
                        "Keep type/status after ranking to avoid selecting an obsolete row."
                        + fence("""with ranked as (
  select p.serial_number,p.type,p.product_name,p.status,p.update_date_time,
         row_number() over(partition by p.serial_number order by p.id desc) rn
  from shipping.packed_items p
  where p.serial_number not like :serial_exclusion and p.product_name is not null
)
select serial_number,type,product_name,status,update_date_time from ranked
where rn=1 and type=:wanted_type and status not like :status_exclusion"""))
    return sections



def lab_report(review, use_local_pair):
    result = performance_lab.run(use_local_pair)
    if use_local_pair:
        review.log.append("Local Docker pair selected. REVIEW_LAB stands for a random no-login owner "
                          "removed in the cleanup step. The lab uses generated data only.")
    review.log.append("## Disposable local Oracle Free only · DDL and synthetic data\n"
                      "No production input. SQL submitted for the lab, subject to Docker startup.\n"
                      "\n```sql\n" + performance_lab.script() + "\n```")
    if not result["ok"]:
        review.errors.append("Synthetic lab failed. " + result.get("error", "Equivalence controls failed.")
                             + (" Check Docker cleanup." if result.get("cleanup_unverified") else ""))
    lines = ["## Synthetic index trials", "Three full fetches per case on generated data. "
             "BASE uses existing keys. TEST adds the candidate indexes. Costs are maximum child estimates. "
             "Index names indicate observed plan use, not a production benefit."]
    rows = []
    for c in result.get("comparisons", []):
        a, b = c["before"], c["after"]
        if not result["ok"]:
            decision = "Withhold (controls failed)"
        elif not c["indexes"]:
            decision = "No candidate used"
        elif b["gets"] < a["gets"] and b["cost"] < a["cost"]:
            decision = "Retest in representative copy"
        else:
            decision = "Withhold (cost or reads)"
        rows.append(dict(case=c["case"], base_gets=a["gets"], test_gets=b["gets"],
                         base_ms=a["elapsed_ms"], test_ms=b["elapsed_ms"],
                         base_cost=a["cost"], test_cost=b["cost"], keys=", ".join(c["indexes"]),
                         assessment=decision))
    if rows:
        lines += [table(rows), "The retest label requires candidate access in a cached plan, lower reads "
                  "and lower estimated cost. Review all child plans before drawing a conclusion. "
                  "HIT/MISS test the external lookup. BLOCK/SPLIT compare OR and UNION ALL. "
                  "ORIGINAL/GUARDED/RANGE compare NFF filters. PACK/RANK compare latest-item selection.",
                  "The January range control should add one row. Other pairs should have identical multiplicities.",
                  table([dict(test=k, old=v[0], new=v[1], removed=v[2], added=v[3])
                         for k, v in result["checks"].items()])]
    return lines


def run(connect, name, seconds, limit, requested, validate, docker_lab, use_local_pair=False):
    if use_local_pair and not docker_lab:
        raise ValueError("use_local_pair requires run_docker_lab=true")
    if not name.strip() or not 1 <= seconds <= 60 or not 1 <= limit <= 20:
        raise ValueError("Provide a saved connection, 1–60 sample seconds and a top_n of 1–20.")
    if len(requested) > 20 or any(not re.fullmatch("[a-z0-9]{13}", sid) for sid in requested):
        raise ValueError("Provide at most 20 lowercase 13-character SQL IDs.")
    with connect(name) as db, db.cursor() as cursor:
        db.call_timeout = 35000
        cursor.arraysize = 256
        review = Review(cursor)
        review.label = "Read-only target transaction"
        review.execute("set transaction read only")
        identity = review.read("Database identity", sql.IDENTITY)
        if not identity:
            raise RuntimeError("Cannot verify target identity. " + " ".join(review.errors))
        target = identity[0]
        ids, shapes, examples = pick_workload(review, limit, requested, target["db_clock"])
        notes = snapshot(review, seconds, ids[:30])
        notes += health(review)
        plan_notes, proposals, tables = access_paths(review, ids, shapes)
        notes += plan_notes
        trials = []
        if validate:
            if BLOCKED in shapes and BLOCKED in tables:
                review.read("Actual blocked-key selectivity", sql.BLOCK_PROFILE)
            if NFF in tables:
                review.read("Actual exclusion nulls", sql.EXCLUSIONS)
            if examples and {SITE, NFF} <= tables:
                try:
                    trials = trial(review, examples)
                except Exception as exc:
                    review.issue("NFF trial interrupted or exceeded 5,000 rows", exc)
                if any(not r["equal_multisets"] for r in trials):
                    notes.insert(0, "Result mismatch. Withhold the continuous-date rewrite.")
            else:
                review.errors.append("Live rewrite trial unavailable. No eligible recent MGLSP template or metadata.")
            review.read("Grouped space poll", sql.SPACE_POLL)
        db.rollback()
    lab = lab_report(review, use_local_pair) if docker_lab else []
    sections = [f'# Oracle performance review · {cell(target["name"])} · DBID {target["dbid"]}',
                f'Database clock {target["db_clock"]}. [Executed SQL](queries.md). '
                "Target access was read-only. Active cursor totals span different cache lifetimes. "
                "Do not add parent and nested work. No AWR or ASH was queried.",
                "## Findings", "\n".join("- " + s for s in notes) or "No supported findings.",
                "## Coverage", "\n".join("- " + s for s in review.errors) or "All requested checks completed.",
                f"Live rewrite checks requested = {validate}. Synthetic lab requested = {docker_lab}. "
                "Only recognized ATE patterns have application-specific rewrite templates. "
                "Review details cover up to 30 tables, 150 children and 500 plan operations.",
                "## Index candidates for a test copy",
                "Proposed DDL only. Compare baseline with and without optimizer_use_invisible_indexes "
                "in isolated sessions using representative hits, misses and concurrent writes. "
                "Check plans, actual rows, p95 and redo. Invisible indexes still incur write cost. "
                "Preserve statistics and lock state. Do not publish on a result change or write regression.",
                *(proposals or ["No uncovered supported key with sufficient dictionary evidence."]),
                "## Query rewrites", *(rewrites(shapes) or ["No matching rewrite templates."]),
                "## Live comparison", table(trials) if trials else "No completed live comparisons.",
                "The comparison checks duplicate-aware equality between two rewrites on one snapshot. "
                "It does not rerun the expensive original. Measure any change against the original in a copy.",
                *lab, "## Evidence", *review.sections]
    path = ROOT / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ_") + uuid.uuid4().hex[:10])
    path.mkdir(parents=True, exist_ok=False)
    for filename, content in (("queries.md", review.log), ("recommendations.md", sections)):
        (path / filename).write_text("\n\n".join(content) + "\n", encoding="utf-8")
    return dict(status="partial" if review.errors else "complete", dbid=target["dbid"],
                recommendations=str(path / "recommendations.md"), queries=str(path / "queries.md"),
                target_statements=review.count, index_candidates=len(proposals), comparisons=trials,
                limitations=review.errors)
