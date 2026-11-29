"""One server process shared by many chats: the Desktop round 2 fixes (SPEC M6, A1 amendment)."""

import pytest
from agent_helpers import toy_dirs

from happy_toad.mcp_server import McpSession

FAILING = {"summary": "The spend is 400.", "claims": []}
PASSING = {"summary": "No numbers here.", "claims": []}


@pytest.fixture
def session(tmp_path):
    inputs, runs = toy_dirs(tmp_path)
    return McpSession(inputs, runs, tmp_path / "transcripts")


def run(s, **arguments) -> dict:
    return s.handle("run_scenario", {"input_version": "test", "budget": 12, **arguments})


def claim(r, metric, value, unit) -> dict:
    return {"metric": metric, "value": value, "unit": unit, "run_id": r["run_id"], "entity": "plan"}


def blocked_chat(s) -> dict:
    """A chat whose rejected run is claimed and CHECKED; returns that run."""
    blocked = run(s, force_in=["X1", "X2", "Y1"])
    assert blocked["outcome"] == "rejected" and blocked["required_minimum_budget"] == 17
    minimum = claim(blocked, "required_minimum_budget", 17, "cost_units")
    report = {"summary": "The budget must be at least 17.", "claims": [minimum]}
    assert s.handle("submit_report", report)["label"] == "CHECKED"
    return blocked


def solved_report(s) -> dict:
    solved = run(s)
    return {"summary": "The plan solved.", "claims": [claim(solved, "status", "Optimal", "none")]}


def test_a_rejected_run_from_a_finished_chat_is_not_required_in_the_next(session) -> None:
    blocked_chat(session)
    result = session.handle("submit_report", solved_report(session))
    assert result["label"] == "CHECKED"


def test_re_reading_an_older_rejected_run_brings_it_back_into_scope(session) -> None:
    blocked = blocked_chat(session)
    report = solved_report(session)
    session.handle("get_run", {"run_id": blocked["run_id"]})
    result = session.handle("submit_report", report)
    assert any(blocked["run_id"] in e for e in result["errors"])


def test_a_chat_after_a_final_verdict_gets_its_own_correction(session) -> None:
    session.handle("submit_report", FAILING)  # chat 1
    assert session.handle("submit_report", FAILING)["label"] == "NOT CHECKED"  # its correction
    assert session.handle("submit_report", FAILING)["instruction"] == "fix and resubmit once"


def test_every_checked_report_has_a_verdict_record_and_status_is_the_last(session) -> None:
    session.handle("submit_report", {"summary": 3})  # schema failure: no check, no record
    session.handle("submit_report", FAILING)
    session.handle("submit_report", FAILING)
    report = solved_report(session)
    session.handle("submit_report", report)
    v = session.record.verdicts
    assert [(x["label"], x["attempt"]) for x in v] == [
        (None, "first"),
        ("NOT CHECKED", "correction"),
        ("CHECKED", "first"),
    ]
    assert [x["call"] for x in v] == [1, 2, 4]  # index into tool_calls
    assert v[2]["run_ids"] == [report["claims"][0]["run_id"]]
    assert v[2]["summary"] == "The plan solved."
    assert session.record.status == "checked"


def test_limit_6_overlapping_chats_still_share_runs_and_the_correction(session) -> None:
    """Documents what the fix cannot do: the server has no chat id (SPEC M6, A1 limit 6)."""
    blocked = run(session, force_in=["X1", "X2", "Y1"])  # chat 1, still open
    assert session.handle("submit_report", FAILING)["instruction"]  # chat 2's first report
    result = session.handle("submit_report", solved_report(session))  # chat 2's correction
    assert result["label"] == "NOT CHECKED"  # chat 1's rejected run counted against chat 2
    assert any(blocked["run_id"] in e for e in result["errors"])
    retry = session.handle("submit_report", FAILING)  # a resubmission after NOT CHECKED
    assert retry["instruction"] == "fix and resubmit once"
