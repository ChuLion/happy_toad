"""Reproductions of the Desktop round 2 problems: one server process shared by many chats.

These assert today's behaviour (DEVLOG 2026-11-29). A chosen fix will change what they assert.
"""

import pytest
from agent_helpers import toy_dirs

from happy_toad.mcp_server import McpSession

FAILING = {"summary": "The spend is 400.", "claims": []}


@pytest.fixture
def session(tmp_path):
    inputs, runs = toy_dirs(tmp_path)
    return McpSession(inputs, runs, tmp_path / "transcripts")


def run(s, **arguments) -> dict:
    return s.handle("run_scenario", {"input_version": "test", "budget": 12, **arguments})


def claim(r, metric, value, unit) -> dict:
    return {"metric": metric, "value": value, "unit": unit, "run_id": r["run_id"], "entity": "plan"}


def test_reproduces_1_a_rejected_run_from_a_finished_chat_must_be_claimed_in_the_next(
    session,
) -> None:
    blocked = run(session, force_in=["X1", "X2", "Y1"])  # chat 1
    assert blocked["outcome"] == "rejected" and blocked["required_minimum_budget"] == 17
    minimum = claim(blocked, "required_minimum_budget", 17, "cost_units")
    chat_1 = {"summary": "The budget must be at least 17.", "claims": [minimum]}
    assert session.handle("submit_report", chat_1)["label"] == "CHECKED"

    solved = run(session)  # chat 2, a different question
    chat_2 = {"summary": "The plan solved.", "claims": [claim(solved, "status", "Optimal", "none")]}
    result = session.handle("submit_report", chat_2)
    assert result["accepted"] is False
    assert any(blocked["run_id"] in e and "required_minimum_budget" in e for e in result["errors"])


def test_reproduces_2_parallel_chats_share_one_correction(session) -> None:
    first = session.handle("submit_report", FAILING)  # chat 1's first report
    assert first["instruction"] == "fix and resubmit once"
    second = session.handle("submit_report", FAILING)  # chat 2's first report
    assert second["label"] == "NOT CHECKED" and "instruction" not in second
    retry = session.handle("submit_report", FAILING)  # chat 1's correction, seen as fresh
    assert retry["instruction"] == "fix and resubmit once"


def test_reproduces_3_the_session_status_keeps_only_the_last_verdict(session) -> None:
    session.handle("submit_report", FAILING)
    session.handle("submit_report", FAILING)  # NOT CHECKED
    passing = {"summary": "No numbers here.", "claims": []}
    assert session.handle("submit_report", passing)["label"] == "NO NUMBERS TO CHECK"
    assert session.record.status == "checked" and len(session.record.checks) == 3
