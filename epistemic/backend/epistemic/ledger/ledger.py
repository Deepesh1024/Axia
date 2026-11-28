"""Epistemic Ledger: versioned, append-only, hash-chained research memory.

* Nothing is ever updated in place. `record()` with an existing entry_id
  appends version n+1; previous versions stay readable.
* Each row stores sha256(payload) and the hash of the previous ledger row,
  so silent edits to the database are detectable with `verify_chain()`.
* `find_similar()` detects when a new hypothesis/spec resembles one that was
  already tested and returns what was tested and why it ended as it did.
"""
from __future__ import annotations

import re
from typing import Any

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import LedgerEntry, as_utc
from ..llm.interface import gemini_embed
from ..objectstore import sha256_json
from ..util import jsonable

PREFIX = {"investigation": "INV", "hypothesis": "HYP", "spec": "SPEC", "experiment": "EXP",
          "backtest": "BT", "critique": "CRT", "report": "RPT", "paper_account": "PA"}


def _next_id(s: Session, kind: str) -> str:
    prefix = PREFIX.get(kind, kind[:4].upper())
    n = s.execute(select(func.count(func.distinct(LedgerEntry.entry_id))).where(LedgerEntry.kind == kind)).scalar() or 0
    return f"{prefix}-{n + 1:04d}"


_record_lock = __import__("threading").Lock()


def record(s: Session, kind: str, payload: dict, **kw) -> LedgerEntry:
    """Append to the ledger. Serialised in-process; retried on SQLite write contention."""
    from ..db import write_retry

    def attempt():
        try:
            return _record(s, kind, payload, **kw)
        except Exception:
            s.rollback()
            raise
    with _record_lock:
        return write_retry(attempt)


def _record(s: Session, kind: str, payload: dict, *, entry_id: str | None = None, status: str | None = None,
            title: str | None = None, parent_ids: list[str] | None = None, author: str = "local-researcher",
            note: str | None = None) -> LedgerEntry:
    payload = jsonable(payload)
    if entry_id is None:
        entry_id = _next_id(s, kind)
        version = 1
    else:
        cur = s.execute(select(func.max(LedgerEntry.version)).where(LedgerEntry.entry_id == entry_id)).scalar()
        version = (cur or 0) + 1
    prev = s.execute(select(LedgerEntry.content_hash).order_by(LedgerEntry.id.desc()).limit(1)).scalar()
    body = {"entry_id": entry_id, "kind": kind, "version": version, "status": status, "payload": payload,
            "parent_ids": parent_ids or [], "prev_hash": prev}
    row = LedgerEntry(entry_id=entry_id, kind=kind, version=version, status=status, title=title,
                      payload=payload, parent_ids=parent_ids or [], content_hash=sha256_json(body),
                      prev_hash=prev, author=author, note=note)
    s.add(row)
    s.commit()
    return row


def latest(s: Session, entry_id: str) -> LedgerEntry | None:
    return s.execute(select(LedgerEntry).where(LedgerEntry.entry_id == entry_id)
                     .order_by(LedgerEntry.version.desc()).limit(1)).scalar_one_or_none()


def history(s: Session, entry_id: str) -> list[LedgerEntry]:
    return list(s.execute(select(LedgerEntry).where(LedgerEntry.entry_id == entry_id)
                          .order_by(LedgerEntry.version)).scalars())


def list_latest(s: Session, kind: str | None = None, limit: int = 200) -> list[LedgerEntry]:
    sub = select(LedgerEntry.entry_id, func.max(LedgerEntry.version).label("v")).group_by(LedgerEntry.entry_id)
    if kind:
        sub = sub.where(LedgerEntry.kind == kind)
    sub = sub.subquery()
    q = (select(LedgerEntry).join(sub, (LedgerEntry.entry_id == sub.c.entry_id) & (LedgerEntry.version == sub.c.v))
         .order_by(LedgerEntry.id.desc()).limit(limit))
    return list(s.execute(q).scalars())


def verify_chain(s: Session) -> dict:
    rows = list(s.execute(select(LedgerEntry).order_by(LedgerEntry.id)).scalars())
    prev = None
    bad = []
    for r in rows:
        body = {"entry_id": r.entry_id, "kind": r.kind, "version": r.version, "status": r.status,
                "payload": r.payload, "parent_ids": r.parent_ids or [], "prev_hash": r.prev_hash}
        if sha256_json(body) != r.content_hash or r.prev_hash != prev:
            bad.append(r.id)
        prev = r.content_hash
    return {"rows": len(rows), "intact": not bad, "broken_row_ids": bad}


def to_dict(r: LedgerEntry, with_payload: bool = True) -> dict:
    d = {"entry_id": r.entry_id, "kind": r.kind, "version": r.version, "status": r.status, "title": r.title,
         "parent_ids": r.parent_ids, "content_hash": r.content_hash, "prev_hash": r.prev_hash,
         "created_at": as_utc(r.created_at).isoformat() if r.created_at else None, "author": r.author,
         "note": r.note}
    if with_payload:
        d["payload"] = r.payload
    return d


# ---------------------------------------------------------------- similarity
_TOKEN = re.compile(r"[a-z][a-z0-9_]+")
_STOP = set("the a an of to in and or on for with by is are was were be been has have that this whether as at from "
            "than then it its into over under not no does do did".split())


def _stem(t: str) -> str:
    for suf in ("ing", "ies", "ed", "es", "s"):
        if t.endswith(suf) and len(t) - len(suf) >= 4:
            return t[: -len(suf)] + ("y" if suf == "ies" else "")
    return t


def _tokens(text: str) -> list[str]:
    return [_stem(t) for t in _TOKEN.findall(text.lower()) if t not in _STOP]


def _vec(tokens: list[str], vocab: dict[str, int]) -> np.ndarray:
    v = np.zeros(len(vocab))
    for t in tokens:
        if t in vocab:
            v[vocab[t]] += 1
    n = np.linalg.norm(v)
    return v / n if n else v


def _structured_key(payload: dict) -> dict:
    spec = payload.get("spec") or payload
    return {"signal": (spec.get("signal") or {}).get("name") if isinstance(spec.get("signal"), dict) else spec.get("signal"),
            "outcome": (spec.get("outcome") or {}).get("name") if isinstance(spec.get("outcome"), dict) else spec.get("outcome"),
            "universe": (spec.get("sample") or {}).get("universe") if isinstance(spec.get("sample"), dict) else None}


def find_similar(s: Session, text: str, payload: dict | None = None, kinds=("hypothesis", "spec", "experiment"),
                 threshold: float = 0.35, exclude: set[str] | None = None) -> list[dict]:
    """Semantic similarity (Gemini embeddings when configured + online, bag-of-words cosine fallback)
    plus structured match on (signal, outcome, universe).

    Score = 0.6*cosine(text) + 0.4*structured_overlap, where structured_overlap is the share of non-null
    (signal, outcome, universe) fields that match.
    """
    exclude = exclude or set()
    rows = [r for k in kinds for r in list_latest(s, k) if r.entry_id not in exclude]
    if not rows:
        return []
    raw_docs = [text] + [((r.title or "") + " " + str((r.payload or {}).get("statement", ""))).strip() for r in rows]
    emb = gemini_embed(raw_docs, model=settings.gemini_embedding_text_model, task_type="SEMANTIC_SIMILARITY")
    if emb is not None and len(emb) == len(raw_docs):
        cos_scores = [float(emb[0] @ emb[i + 1]) for i in range(len(rows))]
        sim_method = f"gemini:{settings.gemini_embedding_text_model}"
    else:
        docs = [_tokens(d) for d in raw_docs]
        vocab = {t: i for i, t in enumerate(sorted({t for d in docs for t in d}))}
        q = _vec(docs[0], vocab)
        cos_scores = [float(q @ _vec(d, vocab)) for d in docs[1:]]
        sim_method = "bow_cosine"
    key_q = _structured_key(payload or {})
    out = []
    for r, cos in zip(rows, cos_scores):
        key_r = _structured_key(r.payload or {})
        fields = [f for f in key_q if key_q[f] is not None and key_r.get(f) is not None]
        struct = (sum(key_q[f] == key_r[f] for f in fields) / len(fields)) if fields else 0.0
        score = 0.6 * cos + 0.4 * struct
        if score >= threshold:
            out.append({"entry_id": r.entry_id, "kind": r.kind, "version": r.version, "status": r.status,
                        "title": r.title, "score": round(score, 3), "text_cosine": round(cos, 3),
                        "structured_overlap": round(struct, 3), "similarity_method": sim_method,
                        "outcome_summary": (r.payload or {}).get("decision") or (r.payload or {}).get("status_reason")})
    return sorted(out, key=lambda x: -x["score"])[:10]
