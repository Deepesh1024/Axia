"""Market World Model (Module 3): a typed graph over companies, securities,
sectors, suppliers, customers, commodities and events.

Every edge carries a provenance label:
  verified         read from a primary structured source (e.g. EDGAR SIC code, ticker list)
  source-reported  stated in a cited document (accession/URL + quote)
  model-inferred   produced by a model or analyst heuristic; must say how
  uncertain        plausible but unconfirmed; kept to make gaps visible
Storage is the `edges` table (Postgres in production; a graph DB is a later option).
"""
from __future__ import annotations

from sqlalchemy import select

from ..db import Edge, Entity, EventRow, SessionLocal, as_utc

PROVENANCE = ["verified", "source-reported", "model-inferred", "uncertain"]

# Seed relationships for the REAL dataset. These come from assistant background knowledge,
# not from a cited document, so they are labelled model-inferred / uncertain on purpose.
SEED_EDGES = [
    ("cik:0001045810", "org:TSMC", "supplier", "model-inferred", "Foundry supplier; commonly disclosed in NVIDIA 10-K risk factors. Verify in filing text."),
    ("cik:0000002488", "org:TSMC", "supplier", "model-inferred", "Foundry supplier for AMD. Verify in filing text."),
    ("cik:0001730168", "org:TSMC", "supplier", "uncertain", "Foundry relationship plausible; not confirmed from a cited source."),
    ("cik:0000723125", "commodity:DRAM", "produces", "model-inferred", "Micron is a DRAM/NAND producer (business description)."),
    ("cik:0000723125", "commodity:NAND", "produces", "model-inferred", "Business description; verify."),
    ("sic:3674", "commodity:silicon_wafers", "input", "uncertain", "Generic industry input; not firm-specific."),
]


def add_seed_edges(dataset: str) -> int:
    with SessionLocal() as s:
        n = 0
        for src, dst, rel, prov, note in SEED_EDGES:
            if s.execute(select(Edge).where(Edge.dataset == dataset, Edge.src == src, Edge.dst == dst, Edge.rel == rel)).first():
                continue
            s.add(Edge(dataset=dataset, src=src, dst=dst, rel=rel, provenance=prov, method="seed (assistant knowledge)",
                       source_ref=None, attrs={"note": note}))
            n += 1
        s.commit()
    return n


def neighborhood(dataset: str, key: str, max_events: int = 25) -> dict:
    with SessionLocal() as s:
        edges = list(s.execute(select(Edge).where(Edge.dataset == dataset, (Edge.src == key) | (Edge.dst == key))).scalars())
        ent = s.execute(select(Entity).where(Entity.dataset == dataset, Entity.key == key)).scalar_one_or_none()
        evs = list(s.execute(select(EventRow).where(EventRow.dataset == dataset, EventRow.entity_key == key)
                             .order_by(EventRow.event_time.desc()).limit(max_events)).scalars())
    nodes = {key: {"id": key, "kind": ent.kind if ent else "unknown", "name": ent.name if ent else key}}
    links = []
    for e in edges:
        other = e.dst if e.src == key else e.src
        nodes.setdefault(other, {"id": other, "kind": other.split(":")[0], "name": other.split(":", 1)[-1]})
        links.append({"src": e.src, "dst": e.dst, "rel": e.rel, "provenance": e.provenance, "method": e.method,
                      "source_ref": e.source_ref, "note": (e.attrs or {}).get("note")})
    for ev in evs:
        eid = f"event:{ev.id}"
        nodes[eid] = {"id": eid, "kind": "event", "name": ev.title, "event_type": ev.event_type,
                      "time": as_utc(ev.event_time).isoformat() if ev.event_time else None}
        links.append({"src": key, "dst": eid, "rel": "had_event", "provenance": "verified" if ev.citations else "uncertain",
                      "method": ev.extraction_method, "source_ref": (ev.citations or [{}])[0].get("url") or (ev.citations or [{}])[0].get("ref")})
    return {"nodes": list(nodes.values()), "links": links, "provenance_labels": PROVENANCE}
