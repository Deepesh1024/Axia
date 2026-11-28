"""Quant Lab lifecycle (Module 7). Transitions are enforced; each transition is
recorded as a new ledger version of the experiment, never an overwrite."""
from __future__ import annotations

STATES = ["DRAFT", "FORMALIZED", "DATA_VALIDATED", "EXECUTED", "EVALUATED", "ROBUSTNESS_TESTED",
          "ACCEPTED", "REJECTED", "INCONCLUSIVE"]
TERMINAL = {"ACCEPTED", "REJECTED", "INCONCLUSIVE"}
ALLOWED = {
    "DRAFT": {"FORMALIZED"},
    "FORMALIZED": {"DATA_VALIDATED", "INCONCLUSIVE"},
    "DATA_VALIDATED": {"EXECUTED", "INCONCLUSIVE"},
    "EXECUTED": {"EVALUATED"},
    "EVALUATED": {"ROBUSTNESS_TESTED", "REJECTED", "INCONCLUSIVE"},
    "ROBUSTNESS_TESTED": {"ACCEPTED", "REJECTED", "INCONCLUSIVE"},
}

DECISION_RULE = (
    "ACCEPTED only if ALL hold: (1) Holm-adjusted primary p < alpha; (2) primary estimate has the expected sign; "
    "(3) >= 70% of robustness checks keep the expected sign; (4) walk-forward mean OOS rank IC > 0; "
    "(5) no falsification rule triggered; (6) no integrity check with status 'fail'; (7) no unresolved "
    "confounding warning (e.g. a mechanical link between signal and outcome). "
    "REJECTED if any falsification rule is triggered. Otherwise INCONCLUSIVE. "
    "ACCEPTED means 'survived these specific tests on this data', never 'validated' or 'true'."
)


class LifecycleError(ValueError):
    pass


class Lifecycle:
    def __init__(self, state: str = "DRAFT"):
        if state not in STATES:
            raise LifecycleError(state)
        self.state = state
        self.trail: list[dict] = [{"state": state}]

    def to(self, new: str, reason: str = "") -> None:
        if new not in ALLOWED.get(self.state, set()):
            raise LifecycleError(f"illegal transition {self.state} -> {new}")
        self.state = new
        self.trail.append({"state": new, "reason": reason})
