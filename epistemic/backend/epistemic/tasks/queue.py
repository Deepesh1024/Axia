"""Task queue and scheduler.

In-process implementation: a bounded thread pool with job state persisted in
the `jobs` table (so the UI can poll progress and jobs survive as records).
The interface (submit(kind, fn, params) -> job_id; get(job_id)) is what a
Redis-backed queue (RQ/Celery/Arq) would implement; see TASKS.md.
The scheduler runs periodic refresh tasks when EPISTEMIC_SCHEDULER=1.
"""
from __future__ import annotations

import os
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from ..db import Job, SessionLocal, utcnow, write_retry
from ..logging_setup import get_logger
from ..util import jsonable

log = get_logger("tasks")
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="epistemic-job")
_lock = threading.Lock()


def _update(job_id: str, **kw) -> None:
    with _lock:
        write_retry(lambda: _update_once(job_id, **kw))


def _update_once(job_id: str, **kw) -> None:
    with SessionLocal() as s:
        j = s.get(Job, job_id)
        if not j:
            return
        for k, v in kw.items():
            if k == "progress_msg":
                j.progress = [*(j.progress or []), {"t": utcnow().isoformat(), "msg": v}]
            else:
                setattr(j, k, v)
        j.updated_at = utcnow()
        s.commit()


def submit(kind: str, fn: Callable[..., dict], params: dict) -> str:
    job_id = f"job-{uuid.uuid4().hex[:10]}"
    def _ins():
        with SessionLocal() as s:
            s.add(Job(id=job_id, kind=kind, status="queued", params=params, progress=[]))
            s.commit()
    write_retry(_ins)

    def run():
        _update(job_id, status="running")
        try:
            res = fn(progress=lambda m: _update(job_id, progress_msg=m), **params)
            _update(job_id, status="done", result=jsonable(res))
        except Exception as e:
            log.error("job_failed", extra={"job_id": job_id, "error": str(e)})
            _update(job_id, status="failed", error=f"{type(e).__name__}: {e}\n{traceback.format_exc()[-2000:]}")

    _pool.submit(run)
    return job_id


def get(job_id: str) -> dict | None:
    with SessionLocal() as s:
        j = s.get(Job, job_id)
        if not j:
            return None
        return {"id": j.id, "kind": j.kind, "status": j.status, "progress": j.progress, "params": j.params,
                "result": j.result, "error": j.error, "created_at": j.created_at.isoformat() if j.created_at else None}


def start_scheduler() -> None:
    if os.environ.get("EPISTEMIC_SCHEDULER", "0") != "1":
        return

    def loop():
        from ..pulse.service import build_real_dataset
        interval = int(os.environ.get("EPISTEMIC_REFRESH_HOURS", "24")) * 3600
        while True:
            time.sleep(interval)
            submit("refresh_edgar", lambda progress: build_real_dataset(progress=progress), {})

    threading.Thread(target=loop, daemon=True, name="epistemic-scheduler").start()
