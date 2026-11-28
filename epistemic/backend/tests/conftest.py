import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="epistemic-test-")
os.environ["EPISTEMIC_DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["EPISTEMIC_OBJECT_STORE_DIR"] = f"{_tmp}/objects"
os.environ["EPISTEMIC_ALLOW_NETWORK"] = "false"
os.environ["EPISTEMIC_SANDBOX_ISOLATED"] = "false"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402


@pytest.fixture(scope="session")
def synthetic_ds():
    from epistemic.db import init_db
    from epistemic.pulse.service import build_synthetic_dataset
    init_db()
    return build_synthetic_dataset()
