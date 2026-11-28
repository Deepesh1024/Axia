"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { Bars } from "@/components/charts";
import { AuditTable, Badge, Err, EvidenceList, JobBox, LedgerLink, PageHead, Panel, SynBanner, Tabs } from "@/components/ui";
import { Any, api, day, num, pct, signed, useDataset, useJob } from "@/lib/api";

const DEFAULT_Q = "Investigate whether rising inventory relative to revenue growth has historically predicted weaker subsequent performance in semiconductor companies.";

function Workspace() {
  const sp = useSearchParams();
  const router = useRouter();
  const id = sp.get("id");
  const [ds, setDs] = useDataset();
  const [q, setQ] = useState(DEFAULT_Q);
  const [report, setReport] = useState<Any>(null);
  const [err, setErr] = useState<string | null>(null);
  const { job, start, running } = useJob((j) => {
    if (j.status === "done") {
      setReport(j.result);
      if (j.result?.ledger?.investigation) router.replace(`/research?id=${j.result.ledger.investigation}`);
    }
  });
  useEffect(() => {
    if (!id) return;
    api(`/ledger/${id}`).then((e: Any) => { setReport(e.payload?.workflow ? e.payload : null); if (!e.payload?.workflow) setErr("This investigation has no final report version."); })
      .catch((e) => setErr(e.message));
  }, [id]);
  return (
    <div className="space-y-3">
      <PageHead code="F4 · RESEARCH WORKSPACE" title="Investigate"
        sub="Ask a research question. The system identifies companies, builds point-in-time metrics, retrieves context, generates competing hypotheses, formalises and tests them, and records everything in the ledger." />
      <Panel title="Question">
        <textarea className="input w-full h-16 prose-x" value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="flex items-center gap-3 mt-2">
          <select className="input" value={ds} onChange={(e) => setDs(e.target.value)}>
            <option value="edgar-semis">edgar-semis · REAL (EDGAR fundamentals, no licensed prices)</option>
            <option value="synthetic-semis-v1">synthetic-semis-v1 · SYNTHETIC (fundamentals + prices)</option>
          </select>
          <button className="btn btn-primary" disabled={running || q.length < 10}
            onClick={() => { setReport(null); setErr(null); start("/investigations", { question: q, dataset: ds }); }}>
            {running ? "running…" : "Run investigation"}
          </button>
          <span className="text-2xs text-fg-dim">Typically 20–60 s. Experiments run in an isolated worker process.</span>
        </div>
      </Panel>
      <JobBox job={job} label="investigation" />
      <Err e={err} />
      {report && <Report r={report} />}
    </div>
  );
}

function Report({ r }: { r: Any }) {
  const [tab, setTab] = useState("summary");
  const exps = r.experiments || {};
  return (
    <div className="space-y-3">
      <SynBanner show={r.is_synthetic} />
      <Panel title={<span>Report · {r.ledger?.investigation && <LedgerLink id={r.ledger.investigation} />} · {day(r.generated_at)}</span>}
        right={<span className="text-fg-dim">{r.dataset.name} @ {r.dataset.version?.slice(0, 12)} · <Badge v={r.dataset.mode} /></span>}>
        <div className="prose-x text-[14px] mb-2">{r.question}</div>
        <div className="flex flex-wrap gap-1 text-2xs">
          {r.workflow.map((s: Any) => <span key={s.stage} title={s.summary} className="border border-ink-line px-1.5 py-0.5"><span className="text-amber">{s.stage}</span> <span className="text-fg-muted">{s.summary}</span></span>)}
        </div>
      </Panel>
      <Tabs tabs={["summary", "hypotheses", "experiments", "context", "universe"]} value={tab} onChange={setTab} />
      {tab === "summary" && (
        <div className="grid grid-cols-1 xl:grid-cols-2 gap-3">
          <Panel title="Results (computed, deterministic)" className="xl:col-span-2" bodyClass="">
            <table className="tbl">
              <thead><tr><th>hypothesis</th><th>expected</th><th>outcome</th><th className="num">FM slope</th><th className="num">t (NW)</th><th className="num">Holm p</th><th className="num">perm p</th><th className="num">OOS IC</th><th>status</th></tr></thead>
              <tbody>
                {r.hypotheses.map((h: Any) => {
                  const e = exps[h.id];
                  const fm = e?.tests?.fama_macbeth; const wf = e?.tests?.walk_forward; const pm = e?.tests?.permutation_test;
                  return (
                    <tr key={h.id}>
                      <td className="prose-x max-w-[420px]"><span className="text-amber font-mono">{h.id}</span> {h.statement}{r.ledger?.hypotheses?.[h.id] && <> · <LedgerLink id={r.ledger.hypotheses[h.id]} /></>}</td>
                      <td>{h.expected_sign}</td><td className="text-2xs">{h.variables?.outcome}</td>
                      <td className="num">{signed(fm?.mean_slope, 4)}</td><td className="num">{num(fm?.t, 2)}</td>
                      <td className="num">{num(e?.evaluation?.holm_adjusted_p?.fama_macbeth, 3)}</td>
                      <td className="num">{num(pm?.p_two_sided, 3)}</td><td className="num">{signed(wf?.mean_oos_rank_ic, 3)}</td>
                      <td><Badge v={h.status} />{r.ledger?.experiments?.[h.id] && <div><LedgerLink id={r.ledger.experiments[h.id]} /></div>}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <div className="p-2 text-2xs text-fg-dim">Status reasons are under the Hypotheses tab. ACCEPTED means the hypothesis survived these specific tests. It is never “validated”.</div>
          </Panel>
          <Panel title="Facts (computed from data)"><EvidenceList items={r.facts} /></Panel>
          <Panel title="Interpretations (secondary, not tested here)"><EvidenceList items={r.interpretations} /></Panel>
          <Panel title="Limitations"><ul className="list-disc pl-5 prose-x text-fg-muted space-y-0.5">{r.limitations.map((l: string) => <li key={l}>{l}</li>)}</ul></Panel>
          <Panel title="Next steps · simulation">
            <ul className="list-disc pl-5 prose-x text-fg-muted space-y-0.5">{r.next_steps.map((l: string) => <li key={l}>{l}</li>)}</ul>
            {r.strategy && <div className="mt-2 border-t border-ink-line pt-2 prose-x">{r.strategy.note}
              {r.strategy.draft_spec && <div className="mt-1"><Link className="btn btn-primary" href={`/simulator?from=${encodeURIComponent(JSON.stringify(r.strategy.draft_spec))}`}>Open in Strategy Simulator →</Link></div>}</div>}
          </Panel>
        </div>
      )}
      {tab === "hypotheses" && (
        <div className="space-y-3">
          {r.hypotheses.map((h: Any) => (
            <Panel key={h.id} title={<span><span className="text-amber">{h.id}</span> · {h.category} · expected {h.expected_sign}</span>} right={<Badge v={h.status} />}>
              <div className="prose-x text-[13.5px]">{h.statement}</div>
              <div className="prose-x text-fg-muted mt-1"><span className="text-fg-dim font-mono text-2xs">MECHANISM </span>{h.mechanism}</div>
              {h.status_reason && <div className="text-[12px] mt-1 text-amber/90 prose-x">{h.status_reason}</div>}
              <div className="grid grid-cols-1 xl:grid-cols-2 gap-3 mt-2">
                <div><div className="text-2xs text-up uppercase mb-1">supporting</div><EvidenceList items={h.supporting_evidence} /></div>
                <div><div className="text-2xs text-down uppercase mb-1">contradictory</div><EvidenceList items={h.contradictory_evidence} /></div>
              </div>
              {(r.critiques?.[h.id] || []).length > 0 && (
                <div className="mt-2 text-[12px]"><div className="text-2xs text-fg-dim uppercase">critique</div>
                  {(r.critiques[h.id]).map((c: Any, i: number) => <div key={i}><Badge v={c.severity} /> <span className="prose-x">{c.issue}</span> <span className="text-fg-dim prose-x">· {c.suggestion}</span></div>)}
                </div>)}
            </Panel>
          ))}
        </div>
      )}
      {tab === "experiments" && (
        <div className="space-y-3">
          {Object.entries(exps).map(([hid, e]: Any) => (
            <Panel key={hid} title={<span>{hid} · {r.ledger?.experiments?.[hid] && <LedgerLink id={r.ledger.experiments[hid]} />}</span>} right={<Badge v={e.status} />}>
              <div className="prose-x mb-2">{(e.decision?.reasons || []).join(" · ")}</div>
              {e.tests?.fama_macbeth?.series && <Bars data={e.tests.fama_macbeth.series} x="bucket" y="slope" height={150} fmt={(v) => v.toFixed(2)} />}
              <div className="text-2xs text-fg-dim mb-2">Per-quarter cross-sectional slope (Fama-MacBeth inputs)</div>
              <AuditTable checks={[...(e.audit_pre || []), ...(e.audit_post || [])]} />
            </Panel>
          ))}
          {!Object.keys(exps).length && <div className="text-fg-dim">No experiments were run.</div>}
        </div>
      )}
      {tab === "context" && (
        <div className="grid grid-cols-1 xl:grid-cols-2 gap-3">
          <Panel title="Industry inventory-build episodes (descriptive)" bodyClass="">
            <table className="tbl">
              <thead><tr><th>quarter</th><th className="num">median inv−rev</th><th className="num">share building</th><th className="num">median fwd rev g</th><th className="num">median fwd Δgm</th><th className="num">firms</th></tr></thead>
              <tbody>{r.context.industry_episodes.episodes.map((e: Any) => (
                <tr key={e.bucket}><td>{e.bucket}</td><td className="num">{pct(e.median_signal)}</td><td className="num">{pct(e.share_inv_outgrowing_rev, 0)}</td><td className="num">{pct(e.median_fwd_rev_growth)}</td><td className="num">{pct(e.median_fwd_gm_change)}</td><td className="num">{e.n_firms}</td></tr>
              ))}</tbody>
            </table>
            <div className="p-2 text-2xs text-fg-dim prose-x">{r.context.industry_episodes.method} {r.context.industry_episodes.note}</div>
          </Panel>
          <Panel title={`Analogues for the strongest current inventory build (${r.context.analogues?.query?.name || "—"})`}>
            {r.context.analogues?.ok ? (
              <>
                <table className="tbl mb-2"><tbody>{Object.entries(r.context.analogues.outcome_summary).map(([k, v]: Any) => (
                  <tr key={k}><td>{k}</td><td className="num">analogues {signed(v.analogue_mean)}</td><td className="num">90% [{signed(v.ci90_bootstrap[0])}, {signed(v.ci90_bootstrap[1])}]</td><td className="num">pool {signed(v.pool_mean)}</td></tr>
                ))}</tbody></table>
                <div className="text-2xs text-fg-dim">{r.context.analogues.analogues.map((a: Any) => `${a.name} ${a.period_end}`).join(" · ")}</div>
                <Link className="text-info text-2xs hover:underline" href={`/company/${encodeURIComponent(r.context.analogues.query.entity_key)}`}>open company → analogues tab</Link>
              </>
            ) : <div className="text-fg-dim">{r.context.analogues?.reason || "none"}</div>}
          </Panel>
          <Panel title="Similar prior entries in the ledger" className="xl:col-span-2" bodyClass="">
            <table className="tbl"><tbody>
              {r.context.similar_prior_entries.map((s: Any) => (
                <tr key={s.entry_id}><td><LedgerLink id={s.entry_id} /></td><td className="prose-x">{s.title}</td><td><Badge v={s.status} /></td><td className="num">{num(s.score, 2)}</td><td className="text-2xs prose-x text-fg-muted">{Array.isArray(s.outcome_summary) ? s.outcome_summary.join("; ") : s.outcome_summary?.reasons?.join?.("; ")}</td></tr>
              ))}
              {!r.context.similar_prior_entries.length && <tr><td className="text-fg-dim">No similar prior research at the time of this run.</td></tr>}
            </tbody></table>
          </Panel>
        </div>
      )}
      {tab === "universe" && (
        <Panel title={`${r.universe.n_firms} firms · ${r.universe.definition}`} bodyClass="max-h-[600px] overflow-auto">
          <table className="tbl">
            <thead><tr><th>company</th><th>status</th><th>first</th><th>last</th><th className="num">quarters</th></tr></thead>
            <tbody>{r.universe.firms.map((f: Any) => (
              <tr key={f.key}><td><Link className="hover:text-amber" href={`/company/${encodeURIComponent(f.key)}`}>{f.name}</Link></td><td><Badge v={f.status} /></td><td>{f.first}</td><td>{f.last}</td><td className="num">{f.n_quarters}</td></tr>
            ))}</tbody>
          </table>
          {r.universe.excluded_at_build?.length > 0 && <div className="p-2 text-2xs text-fg-dim">Excluded at build: {r.universe.excluded_at_build.map((x: Any) => `${x.name || x.cik} (${x.reason})`).join("; ")}</div>}
        </Panel>
      )}
    </div>
  );
}

export default function Page() {
  return <Suspense fallback={<div className="text-fg-dim">loading…</div>}><Workspace /></Suspense>;
}
