"use client";
import Link from "next/link";
import { Badge, JobBox, LedgerLink, PageHead, Panel, Stat } from "@/components/ui";
import { Any, day, useFetch, useJob } from "@/lib/api";

export default function Overview() {
  const { data: sys, reload } = useFetch<Any>("/system");
  const { data: inv } = useFetch<Any[]>("/ledger?kind=investigation");
  const { data: exps } = useFetch<Any[]>("/ledger?kind=experiment");
  const { data: prov } = useFetch<Any[]>("/providers");
  const { job, start, running } = useJob(() => reload());
  const counts = sys?.ledger_counts || {};
  return (
    <div className="space-y-3">
      <PageHead code="F1 · OVERVIEW" title="Research lab status"
        sub="OBSERVE → CONTEXTUALIZE → RETRIEVE → HYPOTHESIZE → FORMALIZE → TEST → FALSIFY → SIMULATE → UPDATE"
        right={<Link className="btn btn-primary" href="/research">New investigation →</Link>} />
      <div className="panel flex flex-wrap">
        <Stat label="investigations" value={counts.investigation ?? 0} />
        <Stat label="hypotheses" value={counts.hypothesis ?? 0} />
        <Stat label="experiments" value={counts.experiment ?? 0} />
        <Stat label="backtests" value={counts.backtest ?? 0} />
        <Stat label="llm" value={sys?.llm?.available ? sys.llm.provider : "none"} sub={sys?.llm?.available ? sys.llm.model : "deterministic templates"} />
        <Stat label="sandbox" value={sys?.sandbox?.isolated ? "isolated" : "in-process"} sub={`timeout ${sys?.sandbox?.timeout_s ?? "—"}s`} />
        <Stat label="brokerage" value="none" sub="paper only" tone="amber" />
      </div>
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-3">
        <Panel title="Datasets" className="xl:col-span-2" bodyClass="">
          <table className="tbl">
            <thead><tr><th>name</th><th>mode</th><th>version</th><th>built</th><th className="num">obs</th><th>prices</th><th></th></tr></thead>
            <tbody>
              {(sys?.datasets || []).map((d: Any) => (
                <tr key={d.name}>
                  <td>{d.name}<div className="text-2xs text-fg-dim prose-x">{d.description}</div></td>
                  <td><Badge v={d.mode} /></td>
                  <td className="text-fg-muted">{d.version?.slice(0, 12)}</td>
                  <td>{day(d.built_at)}</td>
                  <td className="num">{d.meta?.n_observations?.toLocaleString()}</td>
                  <td>{d.meta?.has_prices ? <span className="text-up">yes</span> : <span className="text-fg-dim">none licensed</span>}</td>
                  <td><button className="btn" disabled={running} onClick={() => start(`/datasets/${d.name}/build`)}>rebuild</button></td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="p-2"><JobBox job={job} label="dataset build" /></div>
        </Panel>
        <Panel title="Principles (enforced in code)">
          <dl className="space-y-1.5">
            {Object.entries(sys?.principles || {}).map(([k, v]) => (
              <div key={k} className="flex gap-2"><span className="text-amber w-3">{k}</span><span className="prose-x text-[12px] text-fg-muted">{v as string}</span></div>
            ))}
          </dl>
        </Panel>
      </div>
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-3">
        <Panel title="Recent investigations" bodyClass="">
          <table className="tbl"><tbody>
            {(inv || []).slice(0, 10).map((r) => (
              <tr key={r.entry_id}><td className="w-24"><LedgerLink id={r.entry_id} /></td><td className="prose-x">{r.title}</td><td><Badge v={r.status} /></td><td className="text-fg-dim">{day(r.created_at)}</td></tr>
            ))}
            {!inv?.length && <tr><td className="text-fg-dim">None yet. Start one in the Research Workspace.</td></tr>}
          </tbody></table>
        </Panel>
        <Panel title="Recent experiments" bodyClass="">
          <table className="tbl"><tbody>
            {(exps || []).slice(0, 10).map((r) => (
              <tr key={r.entry_id}><td className="w-24"><LedgerLink id={r.entry_id} /></td><td className="prose-x">{r.title}</td><td><Badge v={r.status} /></td></tr>
            ))}
          </tbody></table>
        </Panel>
      </div>
      <Panel title="Data providers · terms status" bodyClass="">
        <table className="tbl">
          <thead><tr><th>provider</th><th>terms</th><th>enabled</th><th>summary</th><th>checked</th></tr></thead>
          <tbody>
            {(prov || []).map((p) => (
              <tr key={p.name}>
                <td className="whitespace-nowrap">{p.name}<div className="text-2xs text-fg-dim">{p.kinds?.join(", ")}</div></td>
                <td><Badge v={p.terms_status} /></td>
                <td>{p.enabled ? <span className="text-up">on</span> : <span className="text-fg-dim" title={p.disabled_reason}>off · {p.disabled_reason}</span>}</td>
                <td className="prose-x text-[12px] text-fg-muted">{p.terms_summary}</td>
                <td className="text-fg-dim">{p.terms_checked_on || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="px-2 py-1 text-2xs text-fg-dim">{sys?.fred_notice}</div>
      </Panel>
    </div>
  );
}
