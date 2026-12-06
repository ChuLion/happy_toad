"""M7a: answer policies, the cascade and cost per verified answer (docs/SPEC.md, M7a)."""

import json

import pytest
from test_evals_grade import CASES, RUN_V2_1000, TRUTH, RateLimited, Script, v2_1000_report
from typer.testing import CliRunner

import happy_toad.cli as cli
from happy_toad.agent.config import SMOKE
from happy_toad.data.files import write_inputs
from happy_toad.evals.grade import Grade
from happy_toad.evals.policies import (
    Answer,
    cascade,
    escalates,
    metrics,
    pays_off,
    single,
)
from happy_toad.evals.runner import report, run_round


@pytest.fixture(scope="module")
def inputs(tmp_path_factory):
    folder = tmp_path_factory.mktemp("inputs")
    write_inputs(42, folder)
    return folder


@pytest.fixture
def dirs(inputs, tmp_path):
    return dict(inputs_dir=inputs, runs_dir=tmp_path / "runs", transcripts_dir=tmp_path / "t")


def g(label="CHECKED", passed=True, cost=0.01, seconds=2.0, infra=False, case_id=12) -> Grade:
    return Grade(
        case_id=case_id, transcript_id=f"t{label}{cost}", label=label, runs_ok=passed,
        numbers_ok=True, behaviour_ok=True, first_pass=True, allows_checked=True, review=[],
        problems=[], cost=cost, seconds=seconds, turns=2, providers=["p"], infrastructure=infra,
    )  # fmt: skip


# --- the escalation decision -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("label", "infra", "expected"),
    [
        ("CHECKED", False, False),
        ("NO NUMBERS TO CHECK", False, False),
        ("NOT CHECKED", False, True),
        (None, False, True),  # turn cap, no report, an error in our code
        (None, True, False),  # a provider error is excluded, not escalated
    ],
)
def test_only_a_missing_or_not_checked_live_label_escalates(label, infra, expected) -> None:
    assert escalates(g(label, infra=infra)) is expected


def test_the_evaluation_result_never_decides_escalation() -> None:
    assert not escalates(g("CHECKED", passed=False))
    assert escalates(g("NOT CHECKED", passed=True))


def test_cascade_escalates_with_a_fresh_strong_answer_and_keeps_the_rest() -> None:
    asked = []

    def strong(case_id):
        asked.append(case_id)
        return g("CHECKED", cost=0.5, seconds=7.0, case_id=case_id)

    answers = cascade([g("CHECKED"), g("NOT CHECKED", case_id=9)], strong)
    assert asked == [9]
    assert [len(a.stages) for a in answers] == [1, 2]
    assert answers[1].final.cost == 0.5
    assert answers[1].cost == pytest.approx(0.51) and answers[1].seconds == 9.0


# --- metrics -----------------------------------------------------------------------------------


def test_metrics_on_a_hand_built_set() -> None:
    answers = [
        Answer([g("CHECKED", cost=0.01, seconds=1.0)]),
        Answer([g("CHECKED", passed=False, cost=0.01, seconds=2.0)]),  # verified, not correct
        Answer([g("NO NUMBERS TO CHECK", cost=0.02, seconds=3.0)]),
        Answer([g("NOT CHECKED", cost=0.02), g("CHECKED", cost=0.5, seconds=8.0)]),
        Answer([g(None, cost=0.01, seconds=1.0), g("NOT CHECKED", passed=False, cost=0.4)]),
        Answer([g(None, cost=None, infra=True)]),  # excluded
    ]
    m = metrics(answers)
    assert (m["n"], m["excluded"], m["passed"], m["verified"]) == (5, 1, 3, 4)
    assert m["pass_rate"] == pytest.approx(0.6)
    assert m["labels"] == {"CHECKED": 3, "NO NUMBERS TO CHECK": 1, "NOT CHECKED": 1, "none": 0}
    assert (m["escalations"], m["escalation_rate"]) == (2, pytest.approx(0.4))
    assert m["cost_total"] == pytest.approx(0.97)
    assert m["cost_per_verified"] == pytest.approx(0.97 / 4)
    assert m["cost_per_passed"] == pytest.approx(0.97 / 3)
    assert m["median_seconds"] == 3.0  # 1, 2, 3, 10, 3
    assert (m["checked_but_failed"], m["verified_but_failed"]) == (1, 1)


def test_an_unknown_cost_makes_the_cost_metrics_unknown() -> None:
    m = metrics(single([g(cost=None), g()]))
    assert m["cost_total"] is None and m["cost_per_passed"] is None


def test_a_provider_error_in_the_escalation_excludes_the_conversation() -> None:
    m = metrics([Answer([g("NOT CHECKED"), g(None, infra=True)]), Answer([g()])])
    assert (m["n"], m["excluded"], m["escalations"]) == (1, 1, 0)


# --- the pre-registered rule -------------------------------------------------------------------


def rates(pass_rate, cost_per_passed) -> dict:
    return {"pass_rate": pass_rate, "cost_per_passed": cost_per_passed}


def test_the_cascade_pays_off_when_close_enough_and_cheaper_per_passed_answer() -> None:
    assert pays_off(rates(0.90, 0.01), rates(0.95, 0.04))["pays_off"] is True
    assert pays_off(rates(0.85, 0.01), rates(0.95, 0.04))["pays_off"] is True  # exactly 10 below


def test_rule_1_is_one_sided_a_higher_pass_rate_never_fails_it() -> None:
    assert pays_off(rates(1.00, 0.01), rates(0.80, 0.04))["not_10_below"] is True


@pytest.mark.parametrize(
    ("cascade_rates", "strong_rates", "reason"),
    [
        (rates(0.84, 0.01), rates(0.95, 0.04), "not_10_below"),  # 11 points below
        (rates(0.95, 0.04), rates(0.95, 0.04), "cheaper_per_passed"),  # equal is not lower
    ],
)
def test_the_cascade_does_not_pay_off_otherwise(cascade_rates, strong_rates, reason) -> None:
    verdict = pays_off(cascade_rates, strong_rates)
    assert verdict["pays_off"] is False and verdict[reason] is False


# --- the cascade command -----------------------------------------------------------------------


def write_round(path, grades, profile, prompt="p" * 64):
    prov = {"git_sha": "x", "git_dirty": False, "prompt_sha256": prompt}
    path.write_text(json.dumps(report(grades, path.stem, True, prov, profile), default=str))


@pytest.fixture
def rounds(dirs, tmp_path, monkeypatch):
    """A cheap round (one passing, one turn-cap, one rate-limited answer), a strong round of two
    passing answers, and the current prompt hash patched to match theirs."""
    from happy_toad.agent import provenance as prov_module
    from happy_toad.agent.config import PROFILES

    def ok(case):
        return Script(dirs["runs_dir"], [RUN_V2_1000], v2_1000_report)

    def no_report(case):
        return Script(dirs["runs_dir"], [RUN_V2_1000] * 12, v2_1000_report)  # hits the turn cap

    cheap = run_round([CASES[12]], ok, SMOKE, repeats=1, truth=TRUTH, **dirs)
    cheap += run_round([CASES[12]], no_report, SMOKE, repeats=1, truth=TRUTH, **dirs)
    cheap += run_round([CASES[12]], lambda c: RateLimited(), SMOKE, repeats=1, truth=TRUTH, **dirs)
    strong = run_round([CASES[12]], ok, SMOKE, repeats=2, truth=TRUTH, **dirs)
    write_round(tmp_path / "cheap.json", cheap, PROFILES["demo"])
    write_round(tmp_path / "strong.json", strong, PROFILES["sonnet_reference"])
    monkeypatch.setattr(prov_module, "prompt_sha256", lambda tools: "p" * 64)
    monkeypatch.setattr(cli, "make_eval_client", lambda profile: ok(None))
    return tmp_path


def invoke(dirs, rounds, *extra):
    args = [
        "cascade", "--cheap", str(rounds / "cheap.json"), "--strong", str(rounds / "strong.json"),
        "--round", "c", "--unofficial", "--out-dir", str(rounds / "out"), *extra,
        *(f"--{k.replace('_', '-')}={v}" for k, v in dirs.items()),
    ]  # fmt: skip
    return CliRunner().invoke(cli.app, args)


def test_the_cascade_command_escalates_and_writes_the_comparison(dirs, rounds) -> None:
    result = invoke(dirs, rounds)
    assert result.exit_code == 0, result.output
    r = json.loads((rounds / "out" / "c.unofficial.json").read_text())
    a, b, c = (r["policies"][k] for k in ("A", "B", "C"))
    assert (a["n"], a["excluded"], a["passed"]) == (2, 1, 1)
    assert (c["n"], c["escalations"], c["passed"]) == (2, 1, 2)
    assert b["n"] == 2 and set(r["rule"]) == {"not_10_below", "cheaper_per_passed", "pays_off"}
    assert [e["case_id"] for e in r["escalations"]] == [12]
    assert r["escalations"][0]["cheap_label"] is None and r["escalations"][0]["strong"]["passed"]
    text = (rounds / "out" / "c.unofficial.md").read_text()
    assert text.startswith("# Policies c (UNOFFICIAL)") and "pays off" in text


def test_the_cascade_command_refuses_a_different_prompt_hash(dirs, rounds, monkeypatch) -> None:
    from happy_toad.agent import provenance as prov_module

    monkeypatch.setattr(prov_module, "prompt_sha256", lambda tools: "q" * 64)
    result = invoke(dirs, rounds)
    assert result.exit_code == 2 and "prompt" in result.output


def test_the_cascade_command_refuses_a_strong_round_of_another_profile(dirs, rounds) -> None:
    from happy_toad.agent.config import PROFILES

    stored = json.loads((rounds / "cheap.json").read_text())
    (rounds / "strong.json").write_text(json.dumps(stored))  # the demo profile, not the strong one
    result = invoke(dirs, rounds)
    assert result.exit_code == 2 and PROFILES["sonnet_reference"].name in result.output
