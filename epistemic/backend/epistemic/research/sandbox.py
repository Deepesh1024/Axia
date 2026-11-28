"""Sandboxed research execution.

Defence in depth on top of "specs are data, methods are a whitelist":
* experiments run in a separate spawned process (no shared interpreter state),
* with a CPU-time rlimit and a wall-clock timeout,
* the worker receives only a validated JSON spec and returns JSON.
No code supplied by a user or an LLM is ever executed. Set
EPISTEMIC_SANDBOX_ISOLATED=false to run in-process (debugging / tests).
"""
from __future__ import annotations

import multiprocessing as mp
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures import TimeoutError as FutTimeout

from ..config import settings


def _limit():
    try:
        import resource
        cpu = settings.sandbox_timeout_s + 30
        resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu + 5))
    except Exception:
        pass


def _worker(spec_json: str, prior_related: int, confounders: list[str]) -> dict:
    from .executor import run_experiment
    from .spec import ExperimentSpec
    return run_experiment(ExperimentSpec.model_validate_json(spec_json), prior_related, confounders)


def run_isolated(spec, prior_related: int = 0, confounders: list[str] | None = None, progress=lambda m: None) -> dict:
    if not settings.sandbox_isolated:
        from .executor import run_experiment
        return run_experiment(spec, prior_related, confounders, progress)
    progress("running in isolated worker process")
    with ProcessPoolExecutor(max_workers=1, mp_context=mp.get_context("spawn"), initializer=_limit) as ex:
        fut = ex.submit(_worker, spec.model_dump_json(), prior_related, confounders or [])
        try:
            return fut.result(timeout=min(settings.sandbox_timeout_s, spec.constraints.max_runtime_s + 60))
        except FutTimeout:
            for p in getattr(ex, "_processes", {}).values():
                p.terminate()
            return {"status": "INCONCLUSIVE", "decision": {"status": "INCONCLUSIVE", "reasons": ["sandbox timeout"]}}
