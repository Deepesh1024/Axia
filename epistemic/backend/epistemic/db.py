"""Persistence layer (SQLAlchemy 2.x).

Runs on Postgres (+TimescaleDB, +pgvector; see infra/sql/postgres_init.sql) in
the full stack, and on SQLite for zero-dependency local development. All
time columns are timezone-aware UTC.

Temporal model for every observation (principle E):
  event_time     when the economic fact happened (e.g. fiscal period end)
  published_at   when the source made it public (e.g. EDGAR filing date)
  available_at   earliest time a researcher could have used it (conservative)
  ingested_at    when EPISTEMIC fetched it
  revision_seq   0 = first publication of this (entity, concept, period);
                 1.. = later restatements. Rows are never updated in place.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Iterator

from sqlalchemy import (JSON, Boolean, Column, Date, DateTime, Float, Index, Integer, String, Text,
                        UniqueConstraint, create_engine, event)
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Dataset(Base):
    __tablename__ = "datasets"
    name = Column(String(80), primary_key=True)
    mode = Column(String(16), nullable=False)  # "real" | "synthetic"
    description = Column(Text)
    version = Column(String(64))  # content hash of the latest build
    built_at = Column(DateTime(timezone=True))
    meta = Column(JSON, default=dict)


class Entity(Base):
    __tablename__ = "entities"
    id = Column(Integer, primary_key=True)
    dataset = Column(String(80), nullable=False, index=True)
    key = Column(String(80), nullable=False)  # e.g. cik:0001045810, sic:3674
    kind = Column(String(24), nullable=False)  # company|security|sector|commodity|event|macro
    name = Column(String(200))
    attrs = Column(JSON, default=dict)
    is_synthetic = Column(Boolean, default=False, nullable=False)
    __table_args__ = (UniqueConstraint("dataset", "key"),)


class Observation(Base):
    __tablename__ = "observations"
    id = Column(Integer, primary_key=True)
    dataset = Column(String(80), nullable=False)
    entity_key = Column(String(80), nullable=False)
    concept = Column(String(80), nullable=False)
    value = Column(Float, nullable=False)
    unit = Column(String(24))
    period_start = Column(Date)
    period_end = Column(Date)
    event_time = Column(DateTime(timezone=True))
    published_at = Column(DateTime(timezone=True))
    available_at = Column(DateTime(timezone=True), nullable=False)
    ingested_at = Column(DateTime(timezone=True), default=utcnow)
    source = Column(String(40), nullable=False)
    source_ref = Column(String(120))  # accession number / URL
    form = Column(String(16))
    fiscal_period = Column(String(16))
    revision_seq = Column(Integer, default=0)
    is_derived = Column(Boolean, default=False)
    derivation = Column(String(200))
    is_synthetic = Column(Boolean, default=False, nullable=False)
    __table_args__ = (Index("ix_obs_lookup", "dataset", "entity_key", "concept", "period_end"),)


class Price(Base):
    __tablename__ = "prices"
    id = Column(Integer, primary_key=True)
    dataset = Column(String(80), nullable=False)
    entity_key = Column(String(80), nullable=False)
    date = Column(Date, nullable=False)
    open = Column(Float)
    high = Column(Float)
    low = Column(Float)
    close = Column(Float)
    adj_close = Column(Float)
    volume = Column(Float)
    available_at = Column(DateTime(timezone=True))
    ingested_at = Column(DateTime(timezone=True), default=utcnow)
    source = Column(String(40))
    is_synthetic = Column(Boolean, default=False, nullable=False)
    __table_args__ = (UniqueConstraint("dataset", "entity_key", "date"),
                      Index("ix_price_lookup", "dataset", "entity_key", "date"))


class EventRow(Base):
    __tablename__ = "events"
    id = Column(Integer, primary_key=True)
    dataset = Column(String(80), nullable=False, index=True)
    entity_key = Column(String(80), nullable=False, index=True)
    event_type = Column(String(40), nullable=False)
    event_time = Column(DateTime(timezone=True))
    published_at = Column(DateTime(timezone=True))
    available_at = Column(DateTime(timezone=True))
    ingested_at = Column(DateTime(timezone=True), default=utcnow)
    title = Column(String(300))
    details = Column(JSON, default=dict)
    citations = Column(JSON, default=list)  # [{source, ref, url, quote?}]
    extraction_method = Column(String(80))
    is_synthetic = Column(Boolean, default=False, nullable=False)


class Edge(Base):
    __tablename__ = "edges"
    id = Column(Integer, primary_key=True)
    dataset = Column(String(80), nullable=False, index=True)
    src = Column(String(80), nullable=False)
    dst = Column(String(80), nullable=False)
    rel = Column(String(40), nullable=False)
    provenance = Column(String(20), nullable=False)  # verified|source-reported|model-inferred|uncertain
    source_ref = Column(String(300))
    method = Column(String(200))
    attrs = Column(JSON, default=dict)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class RawArtifact(Base):
    __tablename__ = "raw_artifacts"
    id = Column(Integer, primary_key=True)
    provider = Column(String(40))
    url = Column(String(500))
    sha256 = Column(String(64), index=True)
    path = Column(String(500))
    nbytes = Column(Integer)
    fetched_at = Column(DateTime(timezone=True), default=utcnow)


class LedgerEntry(Base):
    """Append-only, hash-chained, versioned research memory (module 10)."""
    __tablename__ = "ledger_entries"
    id = Column(Integer, primary_key=True)
    entry_id = Column(String(40), nullable=False)  # logical id, e.g. HYP-0003
    kind = Column(String(24), nullable=False)  # investigation|hypothesis|spec|experiment|backtest|critique
    version = Column(Integer, nullable=False)
    status = Column(String(24))
    title = Column(String(300))
    payload = Column(JSON, nullable=False)
    parent_ids = Column(JSON, default=list)
    content_hash = Column(String(64), nullable=False)
    prev_hash = Column(String(64))
    created_at = Column(DateTime(timezone=True), default=utcnow)
    author = Column(String(80))
    note = Column(Text)
    __table_args__ = (UniqueConstraint("entry_id", "version"), Index("ix_ledger_kind", "kind"))


class Job(Base):
    __tablename__ = "jobs"
    id = Column(String(40), primary_key=True)
    kind = Column(String(40))
    status = Column(String(16))  # queued|running|done|failed
    progress = Column(JSON, default=list)
    params = Column(JSON, default=dict)
    result = Column(JSON)
    error = Column(Text)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow)


class PaperAccount(Base):
    """Forward paper trading account. Kept separate from backtests (module 9)."""
    __tablename__ = "paper_accounts"
    id = Column(String(40), primary_key=True)
    name = Column(String(120))
    dataset = Column(String(80))
    created_at = Column(DateTime(timezone=True), default=utcnow)
    starting_cash = Column(Float)
    cash = Column(Float)
    positions = Column(JSON, default=dict)
    params = Column(JSON, default=dict)
    is_synthetic = Column(Boolean, default=False)


class PaperOrder(Base):
    __tablename__ = "paper_orders"
    id = Column(Integer, primary_key=True)
    account_id = Column(String(40), index=True)
    entity_key = Column(String(80))
    side = Column(String(4))
    qty = Column(Float)
    order_type = Column(String(8))
    limit_price = Column(Float)
    status = Column(String(16))
    filled_qty = Column(Float, default=0)
    avg_price = Column(Float)
    fees = Column(Float, default=0)
    submitted_at = Column(DateTime(timezone=True), default=utcnow)
    eligible_from = Column(Date)  # first bar the order may fill on (delay model)
    filled_at = Column(Date)
    note = Column(Text)


engine = create_engine(settings.database_url, future=True,
                       connect_args={"check_same_thread": False, "timeout": 30} if settings.database_url.startswith("sqlite") else {})

if settings.database_url.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _):  # pragma: no cover
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.close()

SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, future=True)


def init_db() -> None:
    Base.metadata.create_all(engine)


def get_session() -> Iterator[Session]:
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


def write_retry(fn, attempts: int = 8):
    """Run a write function, retrying SQLite 'database is locked' (BUSY_SNAPSHOT is not covered by the busy timeout)."""
    import time as _t
    from sqlalchemy.exc import OperationalError
    for i in range(attempts):
        try:
            return fn()
        except OperationalError as e:
            if "locked" not in str(e) or i == attempts - 1:
                raise
            _t.sleep(0.05 * 2 ** i)


def as_utc(dt: datetime | None) -> datetime | None:
    """SQLite drops tzinfo; normalise every datetime read back to UTC-aware."""
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
