"use client";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { Badge, Err, Json, LedgerLink, PageHead, Panel, Tabs } from "@/components/ui";
import { Any, api, day, num, post, useFetch } from "@/lib/api";

const KINDS = ["all", "investigation", "hypothesis", "spec", "experiment", "backtest"];

function Memory() {
  const sp = useSearchParams();
  const [kind, setKind] = useState("all");
  const { data: rows } = useFetch<Any[]>(`/ledger${kind === "all" ? "" : `?kind=${kind}`}`, [kind]);
  const { data: chain, reload: reverify } = useFetch<Any>("/ledger/verify");
  const [sel, setSel] = useState<string | null>(sp.get("id"));
  const [entry, setEntry] = useState<Any>(null);
  const [ver, setVer] = useState<Any>(null);
  const [q, setQ] = useState("");
  const [sim, setSim] = useState<Any[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { setVer(null); if (sel) api(`/ledger/${sel}`).then(setEntry).catch((e) => setErr(e.message)); }, [sel]);
  return (
    <div className="space-y-3">
      <PageHead code="F8 · RESEARCH MEMORY" title="Epistemic ledger"
        sub="Append-only and versioned. Each row stores a hash of its content and of the previous row, so a silent edit breaks the chain. A new idea is checked against what has already been tested."
        right={<span className="text-[12px]">chain: {chain ? (chain.intact ? <span className="text-up">intact · {chain.rows} rows</span> : <span className="text-down">BROKEN at {chain.broken_row_ids.join(",")}</span>) : "…"} <button className="btn ml-2" onClick={reverify}>verify</button></span>} />
      <Err e={err} />
      <Panel title="Has this been tested before?">
        <div className="flex gap-2">
          <input className="input flex-1 prose-x" placeholder="Describe a hypothesis or idea…" value={q} onChange={(e) => setQ(e.target.value)} />
          <button className="btn btn-primary" disabled={q.length < 5} onClick={async () => { try { setSim(await post("/ledger/similar", { text: q })); } catch (e) { setErr((e as Error).message); } }}>search</button>
        </div>
        {sim && (sim.length ? (
          <table className="tbl mt-2"><thead><tr><th>entry</th><th>status</th><th>method</th><th className="num">score</th><th className="num">text cos</th><th className="num">structured</th><th>what happened</th></tr></thead>
            <tbody>{sim.map((s) => <tr key={s.entry_id}><td><LedgerLink id={s.entry_id} /><div className="prose-x text-2xs text-fg-muted">{s.title}</div></td><td><Badge v={s.status} /></td><td className="text-2xs text-ambient">{s.similarity_method || "bow_cosine"}</td><td className="num">{num(s.score, 2)}</td><td className="num">{num(s.text_cosine, 2)}</td><td className="num">{num(s.structured_overlap, 2)}</td>
              <td className="prose-x text-[12px] text-fg-muted">{Array.isArray(s.outcome_summary) ? s.outcome_summary.join("; ") : s.outcome_summary?.reasons ? s.outcome_summary.reasons.join("; ") : "—"}</td></tr>)}</tbody></table>
        ) : <div className="text-fg-dim mt-2">Nothing similar in the ledger (threshold 0.35; method: 0.6·semantic/cosine + 0.4·structured overlap).</div>)}
      </Panel>
      <div className="grid grid-cols-1 xl:grid-cols-[1fr_1fr] gap-3">
        <Panel title="Entries (latest version)" bodyClass="max-h-[70vh] overflow-auto">
          <Tabs tabs={KINDS} value={kind} onChange={setKind} />
          <table className="tbl"><tbody>{(rows || []).map((r) => (
            <tr key={r.entry_id} className="cursor-pointer" onClick={() => setSel(r.entry_id)}>
              <td className="text-info whitespace-nowrap">{r.entry_id}</td><td>v{r.version}</td><td><Badge v={r.status} /></td><td className="prose-x text-[12px]">{r.title}</td><td className="text-fg-dim whitespace-nowrap">{day(r.created_at)}</td>
            </tr>))}</tbody></table>
        </Panel>
        <div className="space-y-3">
          {entry && (
            <Panel title={<span><LedgerLink id={entry.entry_id} /> · {entry.kind}</span>} right={<Badge v={entry.status} />}>
              <div className="prose-x mb-2">{entry.title}</div>
              <div className="text-[12px] mb-2">parents: {(entry.parent_ids || []).map((p: string) => <span key={p} className="mr-2"><LedgerLink id={p} /></span>)}{!entry.parent_ids?.length && "—"}</div>
              <table className="tbl"><thead><tr><th>version</th><th>status</th><th>created</th><th>content hash</th><th>prev hash</th><th>note</th><th></th></tr></thead>
                <tbody>{entry.history.map((h: Any) => (
                  <tr key={h.version}><td>v{h.version}</td><td><Badge v={h.status} /></td><td>{h.created_at?.slice(0, 19).replace("T", " ")}</td><td className="text-2xs text-fg-dim">{h.content_hash.slice(0, 12)}</td><td className="text-2xs text-fg-dim">{h.prev_hash?.slice(0, 12) || "genesis"}</td><td className="text-fg-muted">{h.note}</td>
                    <td><button className="btn" onClick={() => api(`/ledger/${entry.entry_id}?version=${h.version}`).then(setVer)}>view</button></td></tr>))}</tbody></table>
              {ver && <div className="mt-2"><Json data={ver.payload} label={`payload v${ver.version}`} open /></div>}
            </Panel>
          )}
        </div>
      </div>
    </div>
  );
}

export default function Page() {
  return <Suspense fallback={<div className="text-fg-dim">loading…</div>}><Memory /></Suspense>;
}
