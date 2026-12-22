"""The MCP plan fixture must accept only verified metadata and placeholder SQL."""
import json
from subprocess import CompletedProcess
from unittest.mock import patch

import pytest

import dbcare_docker_plans as plans


def _request():
    return {
        "template": "SELECT T1.ID FROM APP.ORDERS T1 WHERE T1.KEY_ID = :value_1",
        "tables": [dict(owner="APP", name="ORDERS", rows=20000, blocks=500, width=29,
                        columns=[dict(name="KEY_ID", type="NUMBER", nullable=True, ndv=5000, nulls=0),
                                 dict(name="ID", type="NUMBER", nullable=False)],
                        indexes=[dict(name="ORDERS_PK", keys=["ID"], unique=True)])],
        "candidate": dict(owner="APP", table="ORDERS", keys=["KEY_ID"], name="DBC_TRIAL"),
    }


def test_explains_one_template_before_and_after():
    output = """DBCARE_STEP|DBCB|0||SELECT STATEMENT||||100
DBCARE_STEP|DBCB|1|0|TABLE ACCESS|FULL|APP|ORDERS|100
DBCARE_STEP|DBCA|0||SELECT STATEMENT||||8
DBCARE_STEP|DBCA|1|0|INDEX|RANGE SCAN|APP|DBC_TRIAL|8"""
    with patch.object(plans, "_run_sql_script", return_value=output) as run:
        result = plans.compare(_request())
    assert result["ok"] and result["before"][0]["cost"] == 100
    assert result["after"][1]["object_name"] == "DBC_TRIAL"
    script = run.call_args.args[0]
    assert script.count(_request()["template"]) == 2
    assert script.index("ORDERS_PK") < script.index("STATEMENT_ID='DBCB'") < script.index("DBC_TRIAL") < script.index("STATEMENT_ID='DBCA'")
    assert "VARIABLE value_1 NUMBER" in script
    assert "DBMS_STATS.SET_COLUMN_STATS" in script
    assert script.index("CREATE TABLESPACE DBC_PLAN_DATA") < script.index("CREATE USER")
    assert "DEFAULT TABLESPACE DBC_PLAN_DATA QUOTA 64M ON DBC_PLAN_DATA" in script


def test_unverified_sql_and_unknown_metadata_never_reach_docker():
    bad = _request()
    bad["tables"][0]["columns"][0]["bind_value"] = "example"
    with patch.object(plans, "_run_sql_script") as run:
        assert not plans.compare(bad)["ok"]
        for replacement in ("1", "'example'", ":unverified", "NULL; DELETE FROM APP.ORDERS", "/*hint*/1"):
            payload = _request()
            payload["template"] = payload["template"].replace(":value_1", replacement)
            assert not plans.compare(payload)["ok"]
        run.assert_not_called()


def test_nested_placeholder_types_and_two_indexes_share_one_trial_plan():
    request = _request()
    request["tables"][0]["columns"].append(dict(name="STARTED", type="DATE", nullable=False))
    request["template"] = (
        "SELECT T1.ID FROM APP.ORDERS T1 WHERE T1.KEY_ID = NVL(:value_1, :value_2) "
        "OR T1.STARTED >= TO_DATE(TO_CHAR(SYSDATE - :value_3, :value_4), :value_5)"
    )
    request["candidates"] = [request.pop("candidate"), dict(
        owner="APP", table="ORDERS", keys=["STARTED"], name="DBC_TRIAL_DATE")]
    script = plans._script(request)
    for number in (1, 2, 3):
        assert f"VARIABLE value_{number} NUMBER" in script
    for number in (4, 5):
        assert f"VARIABLE value_{number} VARCHAR2(4000)" in script
    baseline = script.index("STATEMENT_ID='DBCB'")
    trial = script.index("STATEMENT_ID='DBCA'")
    assert baseline < script.index('"DBC_TRIAL"') < script.index('"DBC_TRIAL_DATE"') < trial
    request["template"] = request["template"].replace(":value_5", ":value_1")
    with pytest.raises(ValueError):
        plans._script(request)


def _owned_info(health, **status):
    return {
        "Id": "container", "Name": "/owned", "Image": "image",
        "Config": {"Labels": {plans._LABEL: "token"}},
        "HostConfig": {"NetworkMode": "bridge-id", "Dns": ["127.0.0.1"]},
        "NetworkSettings": {"Networks": {"bridge-name": {"NetworkID": "bridge-id"}}},
        "State": {"Running": True, "Health": {"Status": health, **status}},
    }


def _network_info(members=("container",)):
    return {
        "Id": "bridge-id", "Name": "bridge-name", "Driver": "bridge", "Scope": "local",
        "Internal": True, "EnableIPv6": False, "Labels": {plans._LABEL: "token"},
        "Options": {plans._GATEWAY_MODE: "isolated"},
        "Containers": {member: {} for member in members},
    }


def test_startup_timeout_reports_health_without_raw_docker_text():
    info = _owned_info("unhealthy", FailingStreak=4, Log=[{"Output": "private startup log"}])
    inspect = CompletedProcess([], 0, json.dumps(info), "")
    with patch.object(plans, "_inspect", return_value=inspect), \
            patch.object(plans.time, "monotonic", side_effect=[0, 0, 1, 2]), \
            patch.object(plans.time, "sleep"):
        with pytest.raises(plans.OracleDockerError, match=r"health=unhealthy, failed checks=4") as error:
            plans._wait_ready([], "container", "owned", "token", "image", 2, "bridge-id", "bridge-name")
    assert "private startup log" not in str(error.value)


def test_sql_execution_budget_is_independent_of_startup():
    ident = "a" * 64

    def run(command, args, *, phase, timeout, input_text=None):
        if phase == "isolated container startup":
            assert timeout <= 30 and "--network=bridge-id" in args and not any(arg == "-p" for arg in args)
            return CompletedProcess(args, 0, ident, "")
        assert phase == "local SQL*Plus execution"
        assert timeout == 95
        done = next(line.removeprefix("PROMPT ") for line in input_text.splitlines() if line.startswith("PROMPT DBCARE_PLAN_DONE_"))
        return CompletedProcess(args, 0, "plan output\n" + done + "\nDisconnected.", "")

    with patch.object(plans, "_local_command", return_value=["docker"]), \
            patch.object(plans, "_resolve_image", return_value="image"), \
            patch.object(plans, "_run", side_effect=run), \
            patch.object(plans, "_create_network", return_value="bridge-id"), \
            patch.object(plans, "_remove_network") as remove, \
            patch.object(plans, "_wait_ready") as wait, patch.object(plans, "_cleanup") as cleanup:
        assert plans._run_sql_script("SELECT 1 FROM dual;", image=plans.ORACLE_FREE_IMAGE,
                                     startup_timeout_seconds=5, execution_timeout_seconds=95) == "plan output"
        wait.assert_called_once()
        cleanup.assert_called_once()
        remove.assert_called_once()


def test_local_lite_unavailable_falls_back_to_locally_present_free():
    with patch.object(plans, "_run_sql_script", side_effect=[
        plans.OracleDockerError("The requested Oracle Free image is not present locally; no image was pulled."),
        "DBCARE_STEP|DBCB|0||SELECT STATEMENT||||10\nDBCARE_STEP|DBCA|0||SELECT STATEMENT||||1",
    ]) as run:
        result = plans.compare(_request())
    assert result["ok"]
    assert [call.kwargs["image"].rsplit(":", 1)[1] for call in run.call_args_list] == ["latest-lite", "latest"]


def test_transient_inspect_timeout_does_not_skip_readiness_verification():
    info = _owned_info("healthy")
    result = CompletedProcess([], 0, json.dumps(info), "")
    with patch.object(plans, "_inspect", side_effect=[
        plans._DockerTimeout("Docker timed out during container inspection."), result,
    ]) as inspect, patch.object(plans.time, "sleep"), \
            patch.object(plans, "_inspect_network", return_value=_network_info()):
        plans._wait_ready([], "container", "owned", "token", "image", plans.time.monotonic() + 60,
                          "bridge-id", "bridge-name")
    assert inspect.call_count == 2


@pytest.mark.parametrize("change", [
    {"Internal": False}, {"EnableIPv6": True}, {"Options": {}}, {"Containers": {"unrelated": {}, "container": {}}},
])
def test_network_must_be_internal_addressless_on_host_and_empty_except_for_owned_container(change):
    info = {**_network_info(), **change}
    assert not plans._verified_network(info, "bridge-id", "bridge-name", "token", {"container"})


def test_network_cleanup_does_not_remove_network_with_other_endpoints():
    ident = "a" * 64
    available = CompletedProcess([], 0, ident, "")
    info = {**_network_info(("foreign",)), "Id": ident}
    with patch.object(plans, "_run", return_value=available) as run, \
            patch.object(plans, "_inspect_network", return_value=info):
        with pytest.raises(plans.OracleDockerError, match="network cleanup"):
            plans._remove_network([], "bridge-name", "token")
    assert run.call_count == 1


def test_sql_error_number_and_phase_survive_sqlplus_error_heading():
    result = CompletedProcess([], 1, "DBCARE_PHASE_STATS\nERROR at line 1:\nORA-20001: private log detail", "")
    with patch.object(plans, "_local_command", return_value=["docker"]), \
            patch.object(plans, "_resolve_image", return_value="image"), \
            patch.object(plans, "_create_network", return_value="bridge-id"), \
            patch.object(plans, "_wait_ready"), patch.object(plans, "_cleanup"), patch.object(plans, "_remove_network"), \
            patch.object(plans, "_run", side_effect=[CompletedProcess([], 0, "a" * 64, ""), result]):
        with pytest.raises(plans.OracleDockerError, match="phase=STATS, exit=1, code=ORA-20001") as error:
            plans._run_sql_script("SELECT 1 FROM dual;", image=plans.ORACLE_FREE_IMAGE)
    assert "private log detail" not in str(error.value)
