"""No network, credentials, Docker daemon or production data required."""
import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

import performance_review as pr
import performance_lab as lab
import performance_sql as sql


class ReviewTests(unittest.TestCase):
    def test_invalid_input_never_opens_connection(self):
        connect = MagicMock()
        for seconds, n, ids in [(0, 1, []), (61, 1, []), (1, 21, []), (1, 2, ["';drop"])]:
            with self.assertRaises(ValueError):
                pr.run(connect, "demo", seconds, n, ids, False, False)
        connect.assert_not_called()

    def test_no_pack_calls_or_live_ddl(self):
        for statement in list(sql.HEALTH.values()) + [v for v in vars(sql).values() if isinstance(v, str) and
                                                       v.lstrip().lower().startswith(("select ", "with "))]:
            self.assertRegex(statement.lower(), r"^\s*(select|with)\s")
            self.assertNotRegex(statement.lower(), r"dba_hist_|active_session_history|dbms_workload|;")

    def test_saved_arguments_are_data_only(self):
        text = """select x.run_id from MGLSP.UUT_RESULT x where run_id in
        (select max(res1.run_id) from MGLSP.UUT_RESULT res1 where res1.sn in
        (select sn from ATE_RESULTS.SITE_UUT_RESULT res1 where res1.uut_name='private'
        and res1.ID>20 and sn not like 'A%' and status not like 'B'
        and res1.full_test like ('1') and res1.schema_name='MGLSP'
        and extract(month from res1.dt)>=12 and extract(day from res1.dt)>=18
        and extract(year from res1.dt)>=2026) and status='ok')
        and x.run_id not in (select run_id_1 from tbl_nff_property) order by x.uut_serial_number"""
        now = datetime(2026, 12, 22)
        values = pr.report_inputs(text, now)
        self.assertEqual(values["from_day"], datetime(2026, 12, 18))
        self.assertIsNone(pr.report_inputs(text, datetime(2027, 2, 1)))
        self.assertIsNone(pr.report_inputs(text.replace(">=18", ">=32"), now))
        self.assertIsNone(pr.report_inputs(text.replace("'1'", "'%'"), now))
        self.assertIsNone(pr.report_inputs(text.replace("MGLSP.", "OTHER."), now))
        cur = MagicMock()
        cur.fetchmany.side_effect = [[("private",), ("private",)], [("private",)], [], []]
        review = pr.Review(cur)
        with patch.object(review, "read", return_value=[]):
            result = pr.trial(review, [("0123456789abc", values)])
        self.assertFalse(result[0]["equal_multisets"])
        self.assertNotIn("private", str(review.log) + str(result))
        self.assertEqual(cur.execute.call_count, 4)
        for call in cur.execute.call_args_list:
            self.assertNotIn("private", call.args[0])
            self.assertNotIn(";", call.args[0])

    def test_leading_key_suppression_and_metadata_failure(self):
        scan = dict(object_owner="APP", object_name="ORDERS", operation="TABLE ACCESS",
                    options="FULL", sql_id="123456789abcd", filter_predicates='"T"."CUST"=:B1')
        stats = [dict(owner="APP", table_name="ORDERS", blocks=400, stale_stats="NO")]
        cols = [dict(owner="APP", table_name="ORDERS", column_name="CUST",
                     data_type="NUMBER", num_distinct=500, num_nulls=0)]
        for position, expected in ((1, 0), (2, 1), (None, 0)):
            indexes = [dict(table_owner="APP", table_name="ORDERS", column_name="CUST",
                            column_position=position)] if position else None
            review = MagicMock()
            review.read.side_effect = [[], [scan], indexes, cols, stats, []]
            _, proposals, _ = pr.access_paths(review, [scan["sql_id"]], {})
            self.assertEqual(len(proposals), expected)
            if proposals:
                self.assertIn("ON APP.ORDERS (CUST) INVISIBLE", proposals[0])

    def test_failure_is_sanitized(self):
        cur = MagicMock()
        cur.execute.side_effect = RuntimeError("ORA-00942: private-value")
        review = pr.Review(cur)
        self.assertIsNone(review.read("metadata", "select 1 from dual"))
        self.assertIn("ORA-00942", str(review.errors))
        self.assertNotIn("private-value", str(review.errors) + str(review.log))

    def test_new_directories_and_rollback(self):
        connect = MagicMock()
        db = connect.return_value.__enter__.return_value
        cur = db.cursor.return_value.__enter__.return_value
        cur.description = [("NAME",), ("DBID",), ("DB_CLOCK",)]
        cur.__iter__.return_value = [("DEMO", 123, datetime(2026, 1, 1))]
        with TemporaryDirectory() as tmp, patch.object(pr, "ROOT", Path(tmp)), \
                patch.object(pr, "pick_workload", return_value=([], {}, [])), \
                patch.object(pr, "snapshot", return_value=[]), patch.object(pr, "health", return_value=[]), \
                patch.object(lab, "run") as docker:
            first, second = [pr.run(connect, "demo", 1, 1, [], False, False) for _ in range(2)]
            self.assertNotEqual(first["queries"], second["queries"])
            self.assertIn("set transaction read only", Path(first["queries"]).read_text(encoding="utf-8"))
            self.assertIn("DBID 123", Path(first["recommendations"]).read_text(encoding="utf-8"))
            self.assertEqual(db.rollback.call_count, 2)
            docker.assert_not_called()

    def test_lab_requires_all_controls(self):
        rows = [f"MEASURE|{phase}_{case}|3|42|3|100|5" for phase in ("BASE", "TEST") for case in lab.CASES]
        rows += ["CHECK|" + name + "|1|1|0|0" for name in ("BLK_EDGE", "SAFE", "RANGE", "PACKED", "SAFE_JAN")]
        rows += ["CHECK|NULL_NFF|0|0|0|0", "CHECK|RANGE_JAN|1|2|0|1"]
        self.assertTrue(lab.parse("\n".join(rows))["ok"])
        with self.assertRaises(ValueError):
            lab.parse("\n".join(rows[:-1]))
        self.assertFalse(lab.parse("\n".join(rows).replace("SAFE|1|1|0|0", "SAFE|1|1|0|1"))["ok"])

    def test_pair_rejects_other_containers_before_sql(self):
        with patch.object(lab.docker, "_local_command", return_value=["docker"]), \
                patch.object(lab.docker, "_inspect"), patch.object(lab.docker, "_run") as execute, \
                patch.object(lab.docker, "_json_object", return_value={"Name": "/other"}):
            result = lab.run(True)
        self.assertFalse(result["ok"])
        execute.assert_not_called()

    def test_pair_always_removes_only_its_test_schema(self):
        info = {"Id": "a"*64, "Name": "/dbcare-oracle-pair-oracle-primary-1",
                "Config": {"Image": lab.docker.ORACLE_FREE_IMAGE, "Labels": {
                    "com.docker.compose.project": "dbcare-oracle-pair",
                    "com.docker.compose.service": "oracle-primary"}},
                "State": {"Health": {"Status": "healthy"}}}
        with patch.object(lab.docker, "_local_command", return_value=["docker"]), \
                patch.object(lab.docker, "_inspect"), patch.object(lab.docker, "_run") as execute, \
                patch.object(lab.docker, "_json_object", return_value=info):
            execute.return_value.returncode = 1
            execute.return_value.stdout = execute.return_value.stderr = ""
            result = lab.run(True)
        self.assertTrue(result["cleanup_unverified"])
        self.assertEqual(execute.call_count, 2)
        create, cleanup = [c.kwargs["input_text"] for c in execute.call_args_list]
        owner = create.split("CREATE USER ")[1].split()[0]
        self.assertRegex(owner, "^RV_[0-9A-F]{24}$")
        self.assertIn("drop user " + owner + " cascade", cleanup)
        self.assertNotIn("REVIEW_LAB", create)
