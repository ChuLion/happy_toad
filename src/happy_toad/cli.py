"""Command-line interface for happy_toad."""

import json
from pathlib import Path
from typing import Annotated

import anyio
import typer
from pydantic import ValidationError
from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from happy_toad.agent.config import PROFILES
from happy_toad.agent.label import NO_FIGURES, verdict
from happy_toad.agent.loop import ask as run_ask
from happy_toad.agent.transcript import redact
from happy_toad.data.checks import InputError
from happy_toad.data.files import write_inputs
from happy_toad.data.loader import load_input_set
from happy_toad.engine.sweep import default_budgets, parse_budgets, run_sweep
from happy_toad.mcp_server import McpSession, serve
from happy_toad.reasons import ReasonCode
from happy_toad.services.runs import read_run
from happy_toad.services.target import TargetBudgetRequest, run_target
from happy_toad.tables import cause_lines, sweep_table

app = typer.Typer(help="happy_toad: budget-constrained capital-allocation optimizer.")


@app.callback()
def main() -> None:
    """Entry point; subcommands are added as milestones land."""


@app.command()
def generate(
    seed: Annotated[int, typer.Option(help="Random seed; same seed gives identical files.")] = 42,
    out_dir: Annotated[Path, typer.Option(help="Where to write the files.")] = Path("data/inputs"),
) -> None:
    """Generate synthetic v1 (plan of record), v2 (refreshed forecast) and the change list."""
    write_inputs(seed, out_dir)
    typer.echo(f"Wrote v1.json, v2.json and changes_v1_to_v2.json to {out_dir}")


@app.command()
def sweep(
    input_path: Annotated[Path, typer.Argument(help="Input set JSON (from `generate`).")],
    budgets: Annotated[
        str | None,
        typer.Option(help="Comma-separated TOTAL budgets (incl. must-fund). Default: 5%-100%."),
    ] = None,
    market_floor_mult: Annotated[
        float | None,
        typer.Option(
            help="Per-market spend floor as a multiple of fair share x avail. Off if unset."
        ),
    ] = None,
    market_cap_mult: Annotated[
        float | None,
        typer.Option(
            help="Per-market spend cap as a multiple of fair share x avail. Off if unset."
        ),
    ] = None,
) -> None:
    """Solve at several budgets and print spend vs weighted relief."""
    try:
        data = load_input_set(input_path)
    except InputError as err:
        typer.echo(f"Invalid input: {err}", err=True)
        raise typer.Exit(1) from err
    total_cost = data.candidate_total
    must_fund = data.must_fund_total
    try:
        budget_list = parse_budgets(budgets) if budgets else default_budgets(total_cost, must_fund)
    except ValueError as err:
        raise typer.BadParameter(f"not a comma-separated list of numbers: {budgets!r}") from err

    console = Console()
    console.print(
        f"{data.version_id}: total candidate cost {total_cost:.2f} | must-fund {must_fund:.2f}"
    )
    options = dict(market_floor_mult=market_floor_mult, market_cap_mult=market_cap_mult)
    results = run_sweep(data, budget_list, **options)
    console.print(sweep_table(results, data))
    for line in cause_lines(results):
        console.print(f"Infeasible {line}")


def make_client(profile):
    """The live OpenRouter client; tests replace this with a fake."""
    from happy_toad.agent.client import OpenRouterClient

    return OpenRouterClient(profile)


def _show_event(kind: str, payload: dict) -> None:
    result = json.dumps(payload["result"], default=str)
    shown = result if len(result) <= 300 else result[:300] + " ..."
    typer.echo(f"-> {payload['name']}({payload['arguments']})\n   {shown}")


def _show_outcome(t) -> None:
    typer.echo(f"\nStatus: {t.status}" + (f" ({t.error})" if t.error else ""))
    if t.report is not None and t.status in ("checked", "unverified"):
        typer.echo(f"\nReport:\n{t.report.summary}")
    for check in t.checks[-1:]:
        for c in check.claims:
            typer.echo(
                f"  {'ok  ' if c.ok else 'FAIL'} {c.claim.metric} = {c.claim.value}: {c.message}"
            )
        for n in check.numbers:
            typer.echo(f"  {'ok  ' if n.ok else 'FAIL'} number {n.text}: {n.message}")
    if t.status == "unverified":
        typer.echo("UNVERIFIED: the numbers above did not all match the stored runs.")
    if label := verdict(t):
        typer.echo(f"\nVerdict: {label}")
    cost = "cost: not configured" if t.cost is None else f"cost: ${t.cost:.4f}"
    providers = t.providers
    tokens = t.total_tokens
    typer.echo(
        f"\n{len(t.turns)} turns, tokens {tokens['prompt']} in / {tokens['completion']} out, "
        f"{cost}, {t.elapsed_seconds:.1f}s, model {t.model}, provider {', '.join(providers)}"
    )


def _scenario_args(args: dict) -> str:
    parts = [str(args.get("input_version", "?")), f"budget {args.get('budget')}"]
    for key, value in args.items():
        if key in ("input_version", "budget", "label") or value in (None, []):
            continue
        shown = ", ".join(map(str, value)) if isinstance(value, list) else value
        parts.append(f"{key.replace('_', ' ')} {shown}")
    return ", ".join(parts)


def _target_args(args: dict) -> str:
    pct = args.get("target_pct_resolved")
    shown = f"{pct:g}" if isinstance(pct, int | float) else pct
    parts = [str(args.get("input_version", "?")), f"target {shown}%"]
    for key in ("force_in", "force_out"):
        if args.get(key):
            parts.append(f"{key.replace('_', ' ')} {', '.join(map(str, args[key]))}")
    return ", ".join(parts)


def _target_outcome(result: dict) -> str:
    r, run_id = result.get("result") or {}, result.get("run_id")
    if result.get("follow_up_run_id"):
        budget, follow = r["target_budget"], result["follow_up"]
        head = f"target budget {budget:.2f} [{run_id}]; optimizer at {budget:.2f}"
        if (follow.get("result") or {}).get("resolved") is None:  # rejected or no plan
            return f"{head}: {_run_outcome(follow)}"
        plan = follow["result"]
        return (
            f"{head} resolves {plan['resolved']} of {plan['total_sectors']} "
            f"[{result['follow_up_run_id']}]"
        )
    if r.get("status") == "Infeasible" and r.get("max_resolvable") is not None:
        return (
            f"unreachable: at most {r['max_resolvable']} of {r['total_sectors']} sectors "
            f"({r['max_pct_resolvable']:.1f}%) [{run_id}]"
        )
    return _run_outcome(result)


def _revision_args(args: dict) -> str:
    a, b = args.get("plan_of_record", "v1"), args.get("refreshed_forecast", "v2")
    return f"{a} -> {b}, budget {args.get('budget')}"


def _revision_outcome(result: dict) -> str:
    rev, run_id = result.get("revision"), result.get("run_id")
    if rev is None:
        return _run_outcome(result)
    head = f"order {rev['order_text']}"
    if not rev["complete"]:
        return f"{head}: attribution incomplete [{run_id}]"
    effects = ", ".join(
        f"{s['name']} {s['effect_relief']:+.2f}"
        for s in rev["steps"]
        if s["name"] != "plan_of_record"
    )
    return f"{head}: relief effects {effects}; total {rev['total_relief']:+.2f} [{run_id}]"


def _call_args(name: str, raw: str) -> str:
    try:
        args = json.loads(raw or "{}")
    except json.JSONDecodeError:
        return "(unreadable arguments)"
    if not isinstance(args, dict):
        return "(unreadable arguments)"
    if name == "run_scenario":
        return _scenario_args(args)
    if name == "find_target_budget":
        return _target_args(args)
    if name == "explain_revision":
        return _revision_args(args)
    if name == "submit_report":
        return f"{len(args.get('claims') or [])} claims"
    return " ".join(f"{v}" for v in args.values())


def _run_outcome(result: dict) -> str:
    r = result.get("result")
    if result.get("outcome") == "completed" and r is not None and r.get("spend") is not None:
        text = f"{r['status']}, spend {r['spend']:.2f}, weighted relief {r['objective']:.2f}"
    else:
        codes = " ".join(x["code"] for x in result.get("reasons") or [])
        status = r["status"] if r else result.get("outcome")
        text = " ".join(filter(None, [status, codes, result.get("error")]))
    if result.get("required_minimum_budget") is not None:
        text += f", minimum budget {result['required_minimum_budget']}"
    return f"{text} [{result.get('run_id')}]"


def _compare_outcome(result: dict) -> str:
    fields = result.get("fields", {})
    diffs = [
        f"{name.replace('_', ' ')} {f['difference']:+.2f}"
        for name, f in fields.items()
        if name in ("spend", "weighted_relief") and f.get("difference") is not None
    ]
    return "compared: " + (", ".join(diffs) or "no plan differences")


def _call_outcome(name: str, result: dict) -> str:
    if name == "submit_report":
        n = len(result.get("errors") or []) or 1
        problems = "1 problem" if n == 1 else f"{n} problems"
        return "accepted" if result.get("accepted") else f"refused ({problems})"
    if name == "find_target_budget" and "run_id" in result:
        return _target_outcome(result)
    if name == "explain_revision" and "run_id" in result:
        return _revision_outcome(result)
    if name in ("run_scenario", "get_run") and "run_id" in result:
        return _run_outcome(result)
    if result.get("error"):
        return f"error: {result['error']}"
    if name == "list_input_versions":
        text = ", ".join(result.get("versions", []))
        lists = result.get("change_lists")
        return f"{text}; change lists: {', '.join(lists)}" if lists else text
    if name == "compare_runs":
        return _compare_outcome(result)
    return "ok"


def _say(console: Console, text: str, **style) -> None:
    """Print plain text (no rich markup), with account ids redacted."""
    console.print(redact(text), markup=False, highlight=False, soft_wrap=True, **style)


def compact_tool_call(call: dict, console: Console) -> None:
    """One line per tool call: name, key arguments, outcome."""
    name = call["name"]
    parts = [name, _call_args(name, call["arguments"]), "->", _call_outcome(name, call["result"])]
    _say(console, " ".join(filter(None, parts)))


def _correction(t) -> str | None:
    """How a checked answer got there when earlier reports were refused.

    A failed check uses the one correction; a report that did not fit the schema does not.
    """
    submits = [c for turn in t.turns for c in turn.tool_calls if c["name"] == "submit_report"]
    if t.status != "checked" or len(submits) < 2 or submits[0]["result"].get("accepted"):
        return None
    parts = []
    if len(t.checks) > 1:
        first = t.checks[0]
        problems = []
        if numbers := [n.text for n in first.numbers if not n.ok]:
            problems.append("unmatched numbers " + ", ".join(numbers))
        if claims := [f"{c.claim.metric} {c.claim.value}" for c in first.claims if not c.ok]:
            problems.append("mismatched claims " + ", ".join(claims))
        if first.missing:
            problems.append(f"{len(first.missing)} missing minimum-budget claims")
        parts.append("Failed the check once, then corrected: " + "; ".join(problems))
    schema = sum(
        str(c["result"].get("error", "")).startswith("report does not fit the schema")
        for c in submits
    )
    if schema:
        reports = "1 report" if schema == 1 else f"{schema} reports"
        parts.append(
            f"{reports} did not fit the schema and {'was' if schema == 1 else 'were'} "
            "resent (no correction used)"
        )
    return "; ".join(parts) or None


def _counts(check) -> list[str]:
    errors = check.errors()
    matched = sum(n.ok for n in check.numbers)
    mismatches = "1 mismatch" if len(errors) == 1 else f"{len(errors)} mismatches"
    claims = "1 claim" if len(check.claims) == 1 else f"{len(check.claims)} claims"
    head = f"{claims} | {matched} numbers checked | {mismatches}"
    return [head] + [f"  {e}" for e in errors]


BADGE_STYLE = {
    "CHECKED": "bold reverse green",
    "NOT CHECKED": "bold reverse red",
    NO_FIGURES: "bold reverse",
}
EXIT_CODE = {"CHECKED": 0, NO_FIGURES: 3}  # anything else: 1


def exit_code(t) -> int:
    """0 CHECKED, 3 NO NUMBERS TO CHECK, 1 otherwise (SPEC, M3 decision 10)."""
    return EXIT_CODE.get(verdict(t), 1)


def _footer(t) -> str:
    providers = ", ".join(t.providers) or "no provider"
    cost = "cost not configured" if t.cost is None else f"${t.cost:.4f}"
    return f"{t.model} | {providers} | {len(t.turns)} turns | {cost} | {t.elapsed_seconds:.1f} s"


def compact_outcome(t, console: Console) -> None:
    """Summary panel with a badge (CHECKED, NOT CHECKED or NO NUMBERS TO CHECK), counts, footer."""
    if label := verdict(t):
        badge = Text(f" {label} ", style=BADGE_STYLE[label])
        console.print(Panel(Text(redact(t.report.summary)), title=badge, title_align="left"))
        if note := _correction(t):
            _say(console, note)
        no_figures = label == NO_FIGURES
        lines = ["No checkable figures in this answer"] if no_figures else _counts(t.checks[-1])
        for line in lines:
            _say(console, line)
    else:
        detail = t.error or (f"HTTP {t.api_error['status']}" if t.api_error else None)
        _say(console, f"Status: {t.status}" + (f" ({detail})" if detail else ""))
    _say(console, _footer(t), style="dim")


EXIT_REJECTED, EXIT_SCHEMA, EXIT_TIME_LIMIT = 1, 2, 3  # docs/SPEC.md, M2B


def _show_search(record, runs_dir: Path) -> None:
    """Print a target-budget search: the cheapest plan and the optimizer at its budget."""
    r = record.result
    n = r.total_sectors
    typer.echo(f"target {r.target_pct_resolved:g}% = at least {r.target_sectors} of {n} sectors")
    if r.target_budget is None:
        if r.cause is not None and r.cause.code == ReasonCode.TARGET_UNREACHABLE:
            typer.echo(
                f"unreachable: at most {r.max_resolvable} of {n} sectors "
                f"({r.max_pct_resolvable:.1f}%) can be resolved [{record.run_id}]"
            )
        else:
            typer.echo(f"{r.status}: no proven cheapest plan [{record.run_id}]")
        return
    typer.echo(
        f"target budget {r.target_budget:.2f} (total, including must-fund) [{record.run_id}]"
    )
    typer.echo(
        f"cheapest plan: {len(r.selected)} candidates, spend {r.spend:.2f}, "
        f"resolves {r.resolved} of {n}"
    )
    follow = read_run(record.follow_up_run_id, runs_dir)
    if follow.result is None or follow.result.resolved is None:  # rejected, error or no plan
        problems = " ".join(x.code for x in follow.reasons) or follow.error or ""
        status = follow.result.status if follow.result else follow.outcome
        typer.echo(f"optimizer at {r.target_budget:.2f}: {status} {problems} [{follow.run_id}]")
    else:
        typer.echo(
            f"optimizer at {r.target_budget:.2f} resolves {follow.result.resolved} of {n} "
            f"[{follow.run_id}]; it maximizes weighted relief, so it can resolve fewer"
        )
    typer.echo("a higher budget does not guarantee more resolved sectors")


def _exit_code(record) -> int:
    if record.outcome != "completed":
        return EXIT_REJECTED
    found = record.result.target_budget is not None
    unreachable = record.result.cause is not None and not found
    return 0 if found or unreachable else EXIT_TIME_LIMIT


@app.command("target-budget")
def target_budget(
    input_path: Annotated[
        Path, typer.Argument(help="An input version file, e.g. data/inputs/v1.json")
    ],
    target: Annotated[float, typer.Option(help="Target percent of sectors resolved, 0-100.")],
    force_in: Annotated[
        list[str] | None, typer.Option(help="Candidate id to fund (repeat).")
    ] = None,
    force_out: Annotated[
        list[str] | None, typer.Option(help="Candidate id not to fund (repeat).")
    ] = None,
    runs_dir: Annotated[Path, typer.Option(help="Where run records are written.")] = Path("runs"),
) -> None:
    """Cheapest plan that resolves at least the target percent of sectors, and its total budget.

    Exit codes: 0 found or unreachable; 1 rejected by the gate (or an input error); 2 invalid
    request; 3 time limit (or solver error) before a proven cheapest plan.
    """
    try:
        request = TargetBudgetRequest(
            input_version=input_path.stem,
            target_pct_resolved=target,
            force_in=force_in or [],
            force_out=force_out or [],
        )
    except ValidationError as err:
        typer.echo(f"Invalid request: {err}", err=True)
        raise typer.Exit(EXIT_SCHEMA) from err
    record = run_target(request, input_path.parent, runs_dir)
    if record.outcome != "completed":
        problems = [f"{x.code}: {x.message}" for x in record.reasons] or [record.error]
        typer.echo(f"{record.outcome} [{record.run_id}]: " + "; ".join(problems))
    else:
        _show_search(record, runs_dir)
    raise typer.Exit(_exit_code(record))


make_eval_client = make_client  # replaced in tests


@app.command("eval")
def eval_round(
    round_name: Annotated[str, typer.Option("--round", help="Name of the round.")] = "baseline",
    cases: Annotated[
        str | None, typer.Option(help="Comma-separated case ids (default all).")
    ] = None,
    repeats: Annotated[int, typer.Option(help="Runs per case.")] = 5,
    unofficial: Annotated[
        bool, typer.Option(help="Allow a dirty tree; marked UNOFFICIAL.")
    ] = False,
    profile: Annotated[str, typer.Option(help="Model profile.")] = "demo",
    inputs_dir: Annotated[Path, typer.Option()] = Path("data/inputs"),
    runs_dir: Annotated[Path, typer.Option()] = Path("runs"),
    transcripts_dir: Annotated[Path, typer.Option()] = Path("transcripts"),
    out_dir: Annotated[Path, typer.Option(help="Where round reports go.")] = Path("evals/rounds"),
    truth_path: Annotated[Path, typer.Option("--truth")] = Path("evals/truth.json"),
    regrade_path: Annotated[
        Path | None, typer.Option("--regrade", help="Grade a stored round again, no new runs.")
    ] = None,
    note: Annotated[list[str] | None, typer.Option(help="A note for the report (repeat).")] = None,
    revision: Annotated[
        bool, typer.Option(help="M5: the revision cases 101-104 against revision truth.")
    ] = False,
    via: Annotated[
        str, typer.Option(help="direct, or mcp: every tool call through `happy-toad mcp` (M6).")
    ] = "direct",
) -> None:
    """Run the evaluation cases, grade them against their truth and write the report.

    The M4 cases use evals/truth.json; with --revision, the M5 cases use evals/revision_truth.json.
    """
    from happy_toad.evals.cases import (  # here, not at the top: grade imports this module
        load_cases,
        load_revision_cases,
    )
    from happy_toad.evals.runner import (
        RoundRefused,
        check_round_allowed,
        markdown,
        regrade,
        report,
        run_round,
    )

    if via not in ("direct", "mcp"):
        raise typer.BadParameter(f"unknown route {via!r}; valid: direct, mcp", param_hint="--via")
    if revision and truth_path == Path("evals/truth.json"):
        truth_path = Path("evals/revision_truth.json")
    truth = json.loads(truth_path.read_text())
    if regrade_path is not None:
        stored = json.loads(regrade_path.read_text())
        result = regrade(stored, truth, runs_dir, transcripts_dir, note or [])
        regrade_path.write_text(json.dumps(result, indent=1, default=str) + "\n")
        regrade_path.with_suffix(".md").write_text(markdown(result))
        typer.echo(f"Regraded {regrade_path} and its .md")
        return
    try:
        prov = check_round_allowed(truth, inputs_dir, unofficial)
    except RoundRefused as err:
        typer.echo(f"Refused: {err}", err=True)
        raise typer.Exit(2) from err
    chosen = load_revision_cases() if revision else load_cases()
    if cases:
        wanted = {int(x) for x in cases.split(",")}
        chosen = [c for c in chosen if c.id in wanted]
    missing = [c.id for c in chosen if str(c.id) not in truth["cases"]]
    if missing:
        raise typer.BadParameter(
            f"cases {missing} are not in {truth_path}", param_hint="--truth or --revision"
        )
    model = PROFILES[profile]

    def show(g) -> None:
        mark = "pass" if g.passed else "FAIL"
        typer.echo(
            f"case {g.case_id:>2} {mark} {g.label} {g.transcript_id} {'; '.join(g.problems)}"
        )

    grades = run_round(
        chosen, lambda case: make_eval_client(model), model, repeats=repeats, truth=truth,
        inputs_dir=inputs_dir, runs_dir=runs_dir, transcripts_dir=transcripts_dir, on_grade=show,
        via=via,
    )  # fmt: skip
    result = report(grades, round_name, not unofficial, prov, model, via)
    result["header"]["notes"] = note or []
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = round_name if not unofficial else f"{round_name}.unofficial"
    (out_dir / f"{stem}.json").write_text(json.dumps(result, indent=1, default=str) + "\n")
    (out_dir / f"{stem}.md").write_text(markdown(result))
    typer.echo(f"Wrote {out_dir / stem}.json and .md")


@app.command("cascade")
def cascade_round(
    cheap: Annotated[Path, typer.Option(help="Policy A's round file (profile demo).")],
    strong: Annotated[Path, typer.Option(help="Policy B's round file (profile sonnet_reference).")],
    round_name: Annotated[str, typer.Option("--round", help="Name of the comparison.")] = (
        "m7a_cascade"
    ),
    unofficial: Annotated[
        bool, typer.Option(help="Allow a dirty tree; marked UNOFFICIAL.")
    ] = False,
    inputs_dir: Annotated[Path, typer.Option()] = Path("data/inputs"),
    runs_dir: Annotated[Path, typer.Option()] = Path("runs"),
    transcripts_dir: Annotated[Path, typer.Option()] = Path("transcripts"),
    out_dir: Annotated[Path, typer.Option(help="Where round reports go.")] = Path("evals/rounds"),
    truth_path: Annotated[Path, typer.Option("--truth")] = Path("evals/truth.json"),
) -> None:
    """M7a policy C: escalate A's answers whose live label is NOT CHECKED or missing to the
    strong model, then compare A, B and C (docs/SPEC.md, M7a)."""
    from happy_toad.evals.cases import load_cases
    from happy_toad.evals.policies import (
        STRONG,
        cascade,
        check_policy_rounds,
        comparison,
        load_grades,
    )
    from happy_toad.evals.policies import markdown as policies_markdown
    from happy_toad.evals.runner import RoundRefused, check_round_allowed, run_round

    truth = json.loads(truth_path.read_text())
    cheap_round, strong_round = (json.loads(x.read_text()) for x in (cheap, strong))
    try:
        prov = check_round_allowed(truth, inputs_dir, unofficial)
        check_policy_rounds(cheap_round, strong_round, prov)
    except RoundRefused as err:
        typer.echo(f"Refused: {err}", err=True)
        raise typer.Exit(2) from err
    cases = {c.id: c for c in load_cases()}
    model = PROFILES[STRONG]

    def escalate(case_id: int):
        g = run_round(
            [cases[case_id]], lambda case: make_eval_client(model), model, repeats=1,
            truth=truth, inputs_dir=inputs_dir, runs_dir=runs_dir,
            transcripts_dir=transcripts_dir,
        )[0]  # fmt: skip
        typer.echo(f"case {case_id:>2} escalated: {g.label} {g.transcript_id}")
        return g

    answers = cascade(load_grades(cheap_round), escalate)
    result = comparison(round_name, not unofficial, prov, cheap_round, strong_round, answers)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = round_name if not unofficial else f"{round_name}.unofficial"
    (out_dir / f"{stem}.json").write_text(json.dumps(result, indent=1, default=str) + "\n")
    (out_dir / f"{stem}.md").write_text(policies_markdown(result))
    typer.echo(f"Wrote {out_dir / stem}.json and .md")


@app.command()
def ask(
    question: Annotated[str, typer.Argument(help="A plain-English question about the scenarios.")],
    profile: Annotated[
        str, typer.Option(help="demo (default), smoke (free) or a round name.")
    ] = "demo",
    inputs_dir: Annotated[Path, typer.Option()] = Path("data/inputs"),
    runs_dir: Annotated[Path, typer.Option()] = Path("runs"),
    transcripts_dir: Annotated[Path, typer.Option()] = Path("transcripts"),
    verbose: Annotated[bool, typer.Option(help="Full tool results and every check.")] = False,
) -> None:
    """Ask the agent a question; shows its tool calls, the checked report and the check results."""
    if profile not in PROFILES:
        raise typer.BadParameter(
            f"unknown profile {profile!r}; valid: {', '.join(PROFILES)}", param_hint="--profile"
        )
    chosen = PROFILES[profile]
    console = Console()
    try:
        client = make_client(chosen)
    except RuntimeError as err:
        typer.echo(str(err))
        raise typer.Exit(2) from err
    t = run_ask(
        question,
        client,
        chosen,
        inputs_dir=inputs_dir,
        runs_dir=runs_dir,
        transcripts_dir=transcripts_dir,
        on_event=_show_event if verbose else lambda _kind, call: compact_tool_call(call, console),
        source="cli",
    )
    if verbose:
        _show_outcome(t)
    else:
        compact_outcome(t, console)
    raise typer.Exit(exit_code(t))


@app.command("mcp")
def mcp_serve(
    inputs_dir: Annotated[Path, typer.Option()] = Path("data/inputs"),
    runs_dir: Annotated[Path, typer.Option()] = Path("runs"),
    transcripts_dir: Annotated[Path, typer.Option()] = Path("transcripts"),
    transcript_id: Annotated[
        str | None, typer.Option(help="Eval path: the client's transcript id; no session log.")
    ] = None,
) -> None:
    """Serve the seven tools over MCP on stdio (Claude Desktop, `eval --via mcp`). Local only."""
    session = McpSession(inputs_dir, runs_dir, transcripts_dir, transcript_id)
    anyio.run(serve, session)
