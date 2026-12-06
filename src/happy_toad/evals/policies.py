"""Answer policies and cost per verified answer (docs/SPEC.md, M7a).

A: cheap model only. B: strong model only. C: cascade, the cheap model first and the strong model
from scratch when the live label is NOT CHECKED or missing.
"""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from statistics import median

from happy_toad.agent.label import NO_FIGURES
from happy_toad.evals.grade import Grade
from happy_toad.evals.runner import NOISE, RoundRefused

CHEAP, STRONG = "demo", "sonnet_reference"
VERIFIED = ("CHECKED", NO_FIGURES)
LABELS = ("CHECKED", NO_FIGURES, "NOT CHECKED")
NOISE_POINTS = 0.10


def escalates(g: Grade) -> bool:
    """The cascade's only runtime signal: the live label. A provider error is excluded instead."""
    return not g.infrastructure and g.label not in VERIFIED


@dataclass
class Answer:
    """One conversation of a policy: its stages, of which the last gives the answer."""

    stages: list[Grade]

    @property
    def final(self) -> Grade:
        return self.stages[-1]

    @property
    def excluded(self) -> bool:
        return any(s.infrastructure for s in self.stages)

    @property
    def cost(self) -> float | None:
        costs = [s.cost for s in self.stages]
        return None if any(c is None for c in costs) else sum(costs)

    @property
    def seconds(self) -> float:
        return sum(s.seconds for s in self.stages)


def single(grades: list[Grade]) -> list[Answer]:
    """A one-model policy (A or B): each conversation is its own answer."""
    return [Answer([g]) for g in grades]


def cascade(cheap: list[Grade], strong: Callable[[int], Grade]) -> list[Answer]:
    """Policy C on the cheap conversations; `strong(case_id)` asks the strong model afresh."""
    return [Answer([g, strong(g.case_id)]) if escalates(g) else Answer([g]) for g in cheap]


def _per(total: float | None, count: int) -> float | None:
    return None if total is None or not count else total / count


def metrics(answers: list[Answer]) -> dict:
    """The M7a metrics over the answers with no provider error."""
    kept = [a for a in answers if not a.excluded]
    finals = [a.final for a in kept]
    n = len(kept)
    passed = sum(f.passed for f in finals)
    verified = sum(f.label in VERIFIED for f in finals)
    costs = [a.cost for a in kept]
    total = None if any(c is None for c in costs) else sum(costs)
    escalations = sum(len(a.stages) > 1 for a in kept)
    counts = Counter(f.label for f in finals)
    return {
        "n": n,
        "excluded": len(answers) - n,
        "passed": passed,
        "pass_rate": passed / n if n else None,
        "labels": {label: counts[label] for label in LABELS} | {"none": counts[None]},
        "verified": verified,
        "escalations": escalations,
        "escalation_rate": escalations / n if n else None,
        "cost_total": total,
        "cost_per_verified": _per(total, verified),
        "cost_per_passed": _per(total, passed),
        "median_seconds": median(a.seconds for a in kept) if kept else None,
        "checked_but_failed": sum(f.label == "CHECKED" and not f.passed for f in finals),
        "verified_but_failed": sum(f.label in VERIFIED and not f.passed for f in finals),
    }


def pays_off(c: dict, b: dict) -> dict:
    """The pre-registered rule: pass rate no more than 10 points below B (one-sided), and lower
    cost per passed answer."""
    close = b["pass_rate"] - c["pass_rate"] <= NOISE_POINTS + 1e-9  # float slack at exactly 10
    cheaper = c["cost_per_passed"] < b["cost_per_passed"]
    return {"not_10_below": close, "cheaper_per_passed": cheaper, "pays_off": close and cheaper}


# --- the comparison round ----------------------------------------------------------------------


def load_grades(stored: dict) -> list[Grade]:
    return [Grade(**{k: v for k, v in row.items() if k != "passed"}) for row in stored["grades"]]


def check_policy_rounds(cheap: dict, strong: dict, prov: dict) -> None:
    """Refuse input rounds of another prompt hash, or of the wrong profiles."""
    for name, stored, profile in (("cheap", cheap, CHEAP), ("strong", strong, STRONG)):
        h = stored["header"]
        if h["provenance"]["prompt_sha256"] != prov["prompt_sha256"]:
            raise RoundRefused(f"the {name} round has another prompt hash than the current one")
        if h["profile"] != profile:
            raise RoundRefused(f"the {name} round is profile {h['profile']!r}, not {profile!r}")


def _source(stored: dict) -> dict:
    h = stored["header"]
    keys = ("round", "provenance", "profile", "model", "providers", "official")
    return {k: h[k] for k in keys}


def comparison(
    name: str, official: bool, prov: dict, cheap: dict, strong: dict, c: list[Answer]
) -> dict:
    """The three policies side by side, the rule and the escalations."""
    a, b = single(load_grades(cheap)), single(load_grades(strong))
    policies = {"A": metrics(a), "B": metrics(b), "C": metrics(c)}
    header = {
        "round": name,
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "official": official,
        "provenance": prov,
        "cheap_round": _source(cheap),
        "strong_round": _source(strong),
    }
    escalations = [
        {
            "case_id": x.stages[0].case_id,
            "cheap_transcript_id": x.stages[0].transcript_id,
            "cheap_label": x.stages[0].label,
            "strong": x.final.__dict__ | {"passed": x.final.passed},
        }
        for x in c
        if len(x.stages) > 1
    ]
    rule = pays_off(policies["C"], policies["B"])
    return {"header": header, "policies": policies, "rule": rule, "escalations": escalations}


def _money(x: float | None) -> str:
    return "-" if x is None else f"${x:.4f}"


def _pct(x: float | None) -> str:
    return "-" if x is None else f"{100 * x:.1f}%"


ROWS = (
    ("conversations (provider errors excluded)", lambda m: f"{m['n']} ({m['excluded']})"),
    ("passed", lambda m: f"{m['passed']} of {m['n']} ({_pct(m['pass_rate'])})"),
    ("CHECKED", lambda m: str(m["labels"]["CHECKED"])),
    ("NO NUMBERS TO CHECK", lambda m: str(m["labels"][NO_FIGURES])),
    ("NOT CHECKED", lambda m: str(m["labels"]["NOT CHECKED"])),
    ("no label", lambda m: str(m["labels"]["none"])),
    ("escalations", lambda m: f"{m['escalations']} ({_pct(m['escalation_rate'])})"),
    ("total cost", lambda m: _money(m["cost_total"])),
    ("cost per verified answer", lambda m: _money(m["cost_per_verified"])),
    ("cost per passed answer", lambda m: _money(m["cost_per_passed"])),
    (
        "median seconds",
        lambda m: "-" if m["median_seconds"] is None else f"{m['median_seconds']:.1f}",
    ),
    ("CHECKED but failed", lambda m: str(m["checked_but_failed"])),
    ("verified but failed", lambda m: str(m["verified_but_failed"])),
)


def markdown(r: dict) -> str:
    """A short Markdown summary of the comparison."""
    h, p, rule = r["header"], r["policies"], r["rule"]
    lines = [f"# Policies {h['round']}" + ("" if h["official"] else " (UNOFFICIAL)"), ""]
    for label, key in (("A, cheap only", "cheap_round"), ("B, strong only", "strong_round")):
        s = h[key]
        lines.append(
            f"- {label}: round {s['round']}, {s['model']}, commit {s['provenance']['git_sha']}, "
            f"prompt {s['provenance']['prompt_sha256'][:12]}"
        )
    lines.append(
        f"- C, cascade: A's conversations, escalations at commit {h['provenance']['git_sha']}"
    )
    lines += ["", "| | A, cheap only | B, strong only | C, cascade |", "|---|---|---|---|"]
    lines += [f"| {name} | " + " | ".join(f(p[k]) for k in "ABC") + " |" for name, f in ROWS]
    lines += [
        "",
        f"Pre-registered rule: the cascade pays off: **{'yes' if rule['pays_off'] else 'no'}** "
        f"(pass rate no more than 10 points below B: {'yes' if rule['not_10_below'] else 'no'}; "
        f"cost per passed answer lower than B: {'yes' if rule['cheaper_per_passed'] else 'no'}).",
        "",
        NOISE,
        "",
        "## Escalations",
        "",
    ]
    lines += [
        f"- case {e['case_id']}: cheap {e['cheap_transcript_id']} ({e['cheap_label']}) -> strong "
        f"{e['strong']['transcript_id']} ({e['strong']['label']}, "
        f"{'passed' if e['strong']['passed'] else 'failed'})"
        for e in r["escalations"]
    ] or ["- none"]
    return "\n".join(lines) + "\n"
