"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { Bars, Lines } from "@/components/charts";
import { AuditTable, Badge, Err, JobBox, Json, LedgerLink, PageHead, Panel, SynBanner, Tabs } from "@/components/ui";
import { Any, api, num, post, signed, useFetch, useJob } from "@/lib/api";

const STATES = ["DRAFT", "FORMALIZED", "DATA_VALIDATED", "EXECUTED", "EVALUATED", "ROBUSTNESS_TESTED"];

function Lab() {
  const sp = useSearchParams();
  const router = useRouter();
  const id = sp.get("id");
  const specId = sp.get("spec");
  const { data: list, reload } = useFetch<Any[]>("/ledger?kind=experiment");
  const [entry, setEntry] = useState<Any>(null);
  const [specText, setSpecText] = useState("");
  const [val, setVal] = useState<Any>(null);
  const [err, setErr] = useState<string | null>(null);
  const { job, start, running } = useJob((j) => { if (j.status === "done" && j.result?.entry_id) { reload(); router.push(`/lab?id=${j.result.entry_id}`); } });

  useEffect(() => {
    setErr(null);
    if (id) api(`/ledger/${id}`).then((e: Any) => { setEntry(e); if (e.payload?.spec) setSpecText(JSON.stringify(e.payload.spec, null, 2)); }).catch((e) => setErr(e.message));
    else setEntry(null);
  }, [id]);
  useEffect(() => {
    if (specId) api(`/ledger/${specId}`).then((e: Any) => setSpecText(JSON.stringify(e.payload.spec, null, 2))).catch((e) => setErr(e.message));
  }, [specId]);

  const parse = () => { try { return JSON.parse(specText); } catch (e) { setErr(`spec is not valid JSON: ${(e as Error).message}`); return null; } };
  const p = entry?.payload;
  return (
    <div className="space-y-3">
      <PageHead code="F6 · QUANT LAB" title="Experiments"
        sub={<>Lifecycle: {STATES.join(" → ")} → ACCEPTED / REJECTED / INCONCLUSIVE. Specs reference registered variables and methods only, and are validated before execution in an isolated worker.</>} />
      <Err e={err} />
      <div className="grid grid-cols-1 xl:grid-cols-[340px_1fr] gap-3">
        <Panel title={`Experiments (${list?.length ?? 0})`} bodyClass="max-h-[80vh] overflow-auto">
          {(list || []).map((r) => (
            <Link key={r.entry_id} href={`/lab?id=${r.entry_id}`} className={`block border-b border-ink-line/60 py-1.5 px-1 hover:bg-ink-2 ${r.entry_id === id ? "bg-ink-2" : ""}`}>
              <div className="flex justify-between"><span className="text-info">{r.entry_id}</span><Badge v={r.status} /></div>
              <div className="prose-x text-[12px] text-fg-muted line-clamp-2">{r.title}</div>
            </Link>
          ))}
        </Panel>
        <div className="space-y-3 min-w-0">
          <Panel title="Spec editor (JSON; validated against the schema and registries)" right={
            <span className="flex gap-1">
              <button className="btn" onClick={async () => { const s = parse(); if (s) { setErr(null); try { setVal(await post("/specs/validate", s)); } catch (e) { setErr((e as Error).message); } } }}>validate</button>
              <button className="btn btn-primary" disabled={running || !specText} onClick={() => { const s = parse(); if (s) start("/experiments", { spec: s, parent_ids: [specId || id].filter(Boolean) }); }}>execute</button>
            </span>}>
            <textarea className="input w-full h-48 text-[11.5px] font-mono" spellCheck={false} placeholder="Load a spec from the Forge (formalise) or open an experiment to re-run it with edits." value={specText} onChange={(e) => setSpecText(e.target.value)} />
            {val && <div className="mt-1 text-[12px]">{val.ok ? <span className="text-up">✓ valid</span> : <span className="text-down">✕ invalid</span>}
              {val.errors?.map((e: string) => <div key={e} className="text-down">{e}</div>)}{val.warnings?.map((e: string) => <div key={e} className="text-amber">! {e}</div>)}</div>}
            <div className="mt-2"><JobBox job={job} label="experiment" /></div>
          </Panel>
          {p && <Experiment e={entry} />}
        </div>
      </div>
    </div>
  );
}

function Experiment({ e }: { e: Any }) {
  const p = e.payload;
  const [tab, setTab] = useState("decision");
  const t = p.tests || {};
  return (
    <div className="space-y-3">
      <SynBanner show={p.is_synthetic} />
      <Panel title={<span>{e.entry_id} v{e.version} · parents {(e.parent_ids || []).map((x: string) => <LedgerLink key={x} id={x} />)}</span>} right={<Badge v={p.status} />}>
        <div className="prose-x text-[13.5px]">{p.spec?.title}</div>
        <div className="flex flex-wrap items-center gap-1 mt-2 text-2xs">
          {(p.lifecycle || []).map((s: Any, i: number) => <span key={i} className="flex items-center gap-1">{i > 0 && <span className="text-fg-dim">→</span>}<span title={s.reason} className={`border px-1 ${["ACCEPTED", "REJECTED", "INCONCLUSIVE"].includes(s.state) ? "border-amber text-amber" : "border-ink-line text-fg-muted"}`}>{s.state}</span></span>)}
        </div>
      </Panel>
      <Tabs tabs={["decision", "tests", "robustness", "audit", "reproducibility"]} value={tab} onChange={setTab} />
      {tab === "decision" && (
        <div className="grid grid-cols-1 xl:grid-cols-2 gap-3">
          <Panel title="Decision">
            <ul className="list-disc pl-5 prose-x">{(p.decision?.reasons || []).map((r: string) => <li key={r}>{r}</li>)}</ul>
            {p.decision?.conditions && <table className="tbl mt-2"><tbody>{Object.entries(p.decision.conditions).map(([k, v]) => <tr key={k}><td>{k}</td><td>{v ? <span className="text-up">yes</span> : <span className="text-down">no</span>}</td></tr>)}</tbody></table>}
            <div className="text-2xs text-fg-dim mt-2 prose-x">{p.decision?.rule}</div>
          </Panel>
          <Panel title="Falsification rules (evaluated by code)" bodyClass="">
            <table className="tbl"><thead><tr><th>rule</th><th>metric</th><th className="num">observed</th><th>test</th><th>triggered</th></tr></thead>
              <tbody>{(p.falsification || []).map((f: Any) => (
                <tr key={f.name}><td className="prose-x">{f.name}<div className="text-2xs text-fg-dim">{f.meaning}</div></td><td className="text-2xs">{f.metric}</td><td className="num">{num(f.observed, 3)}</td><td>{f.op} {f.value}</td>
                  <td>{f.triggered === null ? <span className="text-fg-dim">n/a</span> : f.triggered ? <span className="text-down">YES</span> : <span className="text-up">no</span>}</td></tr>
              ))}</tbody></table>
          </Panel>
          <Panel title="Primary estimates" className="xl:col-span-2" bodyClass="">
            <table className="tbl"><thead><tr><th>test</th><th className="num">estimate</th><th className="num">t / stat</th><th className="num">p</th><th className="num">Holm p</th><th>uncertainty method</th></tr></thead>
              <tbody>{Object.entries(t).map(([k, v]: Any) => (
                <tr key={k}><td>{k}</td>
                  <td className="num">{v.ok === false ? <span className="text-fg-dim">{v.reason}</span> : signed(v.mean_slope ?? v.coef ?? v.mean_spread_high_minus_low ?? v.observed_mean_slope ?? v.mean_oos_rank_ic ?? v.car_end_mean, 4)}</td>
                  <td className="num">{num(v.t ?? v.t_nw ?? v.t_cross_sectional, 2)}</td><td className="num">{num(v.p ?? v.p_nw ?? v.p_two_sided, 4)}</td>
                  <td className="num">{num(p.evaluation?.holm_adjusted_p?.[k], 4)}</td><td className="text-2xs text-fg-dim prose-x max-w-[420px]">{v.method}</td></tr>
              ))}</tbody></table>
          </Panel>
        </div>
      )}
      {tab === "tests" && (
        <div className="grid grid-cols-1 xl:grid-cols-2 gap-3">
          {t.fama_macbeth?.series && <Panel title="Fama-MacBeth per-quarter slopes"><Bars data={t.fama_macbeth.series} x="bucket" y="slope" fmt={(v) => v.toFixed(2)} /></Panel>}
          {t.sort_spread?.series && <Panel title={`Tercile spread high − low (95% block-bootstrap CI ${signed(t.sort_spread.ci95_block_bootstrap?.[0])} … ${signed(t.sort_spread.ci95_block_bootstrap?.[1])})`}><Lines data={t.sort_spread.series} x="bucket" ys={["low", "high", "spread"]} fmt={(v) => v.toFixed(2)} /></Panel>}
          {t.walk_forward?.series && <Panel title={`Walk-forward OOS rank IC (mean ${signed(t.walk_forward.mean_oos_rank_ic)})`}><Bars data={t.walk_forward.series} x="bucket" y="rank_ic" fmt={(v) => v.toFixed(2)} /></Panel>}
          {t.event_study?.caar && <Panel title={`Event study CAAR (n=${t.event_study.n_events})`}><Lines data={t.event_study.rel_days.map((d: number, i: number) => ({ d, caar: t.event_study.caar[i] }))} x="d" ys={["caar"]} fmt={(v) => (v * 100).toFixed(1) + "%"} /></Panel>}
          <Panel title="Regime split & change points">
            {t.regime_split?.regimes && <table className="tbl mb-2"><tbody>{Object.entries(t.regime_split.regimes).map(([k, v]: Any) => <tr key={k}><td>{k}</td><td className="num">{signed(v.mean_slope, 4)}</td><td className="num">t {num(v.t, 2)}</td><td className="num">{v.n_periods} q</td></tr>)}</tbody></table>}
            <div className="text-[12px]">Change points: {t.change_points?.change_points?.length ? t.change_points.change_points.map((c: Any) => `${c.at} (p ${c.p_perm.toFixed(3)}, ${signed(c.mean_before, 3)} → ${signed(c.mean_after, 3)})`).join("; ") : "none at p ≤ 0.05"}</div>
            <div className="text-2xs text-fg-dim prose-x mt-1">{t.change_points?.method}</div>
          </Panel>
        </div>
      )}
      {tab === "robustness" && (
        <Panel title={`Robustness (expected-sign share: ${num(p.evaluation?.derived?.robust_sign_share, 2)})`} bodyClass="">
          <table className="tbl"><thead><tr><th>variant</th><th className="num">FM slope</th><th className="num">t</th><th className="num">p</th><th className="num">quarters</th></tr></thead>
            <tbody>{Object.entries(p.robustness || {}).map(([k, v]: Any) => (
              <tr key={k}><td>{k}</td><td className="num">{v.ok === false ? <span className="text-fg-dim">{v.reason}</span> : signed(v.mean_slope, 4)}</td><td className="num">{num(v.t, 2)}</td><td className="num">{num(v.p, 4)}</td><td className="num">{v.n_periods}</td></tr>
            ))}</tbody></table>
        </Panel>
      )}
      {tab === "audit" && (
        <Panel title="Integrity audit (pre- and post-execution)" bodyClass=""><AuditTable checks={[...(p.audit_pre || []), ...(p.audit_post || [])]} /></Panel>
      )}
      {tab === "reproducibility" && (
        <Panel title="Manifest">
          <dl className="kv text-[12px]">
            <dt>dataset</dt><dd>{p.dataset?.name} · {p.dataset?.mode} · version {p.dataset?.version}</dd>
            <dt>code</dt><dd>source sha256 {p.manifest?.code?.source_tree_sha256?.slice(0, 20)}… · git {p.manifest?.code?.git_commit || "not a git repo"}</dd>
            <dt>libraries</dt><dd>{Object.entries(p.manifest?.libraries || {}).map(([k, v]) => `${k} ${v}`).join(" · ")}</dd>
            <dt>seeds</dt><dd>{JSON.stringify(p.manifest?.seeds)}</dd>
            <dt>created</dt><dd>{p.manifest?.created_at} · runtime {p.runtime_s}s</dd>
            <dt>rows</dt><dd>{p.diagnostics?.n_rows} firm-quarters · {p.diagnostics?.n_firms} firms · {p.diagnostics?.n_quarters} quarters</dd>
          </dl>
          <div className="mt-2"><Json data={p.spec} label="spec" /><Json data={p} label="full payload" /></div>
        </Panel>
      )}
    </div>
  );
}

export default function Page() {
  return <Suspense fallback={<div className="text-fg-dim">loading…</div>}><Lab /></Suspense>;
}
