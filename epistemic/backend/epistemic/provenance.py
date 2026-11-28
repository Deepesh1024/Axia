"""Reproducibility manifests (principle G).

Every executed experiment records: code version (git commit if available,
otherwise a hash of the backend source tree), library versions, dataset
versions, parameters, random seeds and timestamps.
"""
from __future__ import annotations

import hashlib
import platform
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

from .config import BACKEND_DIR
from .db import utcnow


@lru_cache(maxsize=1)
def code_version() -> dict:
    src = BACKEND_DIR / "epistemic"
    h = hashlib.sha256()
    for p in sorted(src.rglob("*.py")):
        h.update(str(p.relative_to(src)).encode())
        h.update(p.read_bytes())
    git = None
    try:
        git = subprocess.run(["git", "rev-parse", "HEAD"], cwd=BACKEND_DIR, capture_output=True,
                             text=True, timeout=5).stdout.strip() or None
    except Exception:
        pass
    return {"source_tree_sha256": h.hexdigest(), "git_commit": git}


@lru_cache(maxsize=1)
def library_versions() -> dict:
    out = {"python": sys.version.split()[0], "platform": platform.platform()}
    for mod in ("numpy", "pandas", "scipy", "statsmodels", "sklearn", "fastapi", "sqlalchemy"):
        try:
            out[mod] = __import__(mod).__version__
        except Exception:
            out[mod] = None
    return out


def manifest(params: dict, datasets: dict, seeds: dict | None = None) -> dict:
    return {
        "created_at": utcnow().isoformat(),
        "code": code_version(),
        "libraries": library_versions(),
        "datasets": datasets,
        "params": params,
        "seeds": seeds or {},
    }


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
