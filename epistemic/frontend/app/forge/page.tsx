"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Fragment, Suspense, useEffect, useState } from "react";
import { Badge, Err, EvidenceList, Json, LedgerLink, PageHead, Panel } from "@/components/ui";
import { Any, api, day, post, put, useDataset, useFetch } from "@/lib/api";

const FIELDS: [string, string][] = [
  ["id", "1 · id"], ["statement", "2 · statement"], ["mechanism", "3 · mechanism"], ["observed", "4 · observed"],
  ["supporting_evidence", "5 · supporting evidence"], ["contradictory_evidence", "6 · contradictory evidence"],
  ["assumptions", "7 · assumptions"], ["confounders", "8 · confounders"], ["required_data", "9 · required data"],
  ["variables", "10 · variables"], ["measurable_predictions", "11 · measurable predictions"], ["math_formulation", "12 · math formulation"],
  ["falsification_conditions", "13 · falsification conditions"], ["statistical_method", "14 · statistical method"],
  ["analogues", "15 · analogues"], ["uncertainty_method", "16 · uncertainty method"], ["limitations", "17 · limitations"], ["status", "18 · status"],
];

function Field({ k, v }: { k: string; v: Any }) {
  if (k.endsWith("evidence") || k === "observed") return <EvidenceList items={v} />;
  if (k === "status") return <Badge v={v} />;
  if (k === "variables") return <span className="text-amber">{v?.signal} → {v?.outcome}{v?.controls?.length ? ` | controls: ${v.controls.join(", ")}` : ""}</span>;
  if (k === "analogues") return <div className="text-2xs text-fg-muted">{(v || []).map((a: Any) => `${a.bucket}: median signal ${(a.median_signal * 100).toFixed(1)}%, next-4Q median revenue growth ${a.median_fwd_rev_growth == null ? "n/a" : (a.median_fwd_rev_growth * 100).toFixed(1) + "%"}`).join(" · ") || "—"}</div>;
  if (Array.isArray(v)) return v.length ? <ul className="list-disc pl-4 prose-x">{v.map((x, i) => <li key={i}>{String(x)}</li>)}</ul> : <span className="text-fg-dim">—</span>;
  return <span className="prose-x">{String(v ?? "—")}</span>;
}

function Forge() {
  const sp = useSearchParams();
  const router = useRouter();
  const id = sp.get("id");
  const [ds] = useDataset();
  const { data: list, reload } = useFetch<Any[]>("/ledger?kind=hypothesis");
  const [entry, setEntry] = useState<Any>(null);
  const [crit, setCrit] = useState<Any[] | null>(null);
  const [alts, setAlts] = useState<Any[] | null>(null);
  const [formal, setFormal] = useState<Any>(null);
  const [edit, setEdit] = useState<Any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [gen, setGen] = useState<Any>(null);

  useEffect(() => {
    setCrit(null); setAlts(null); setFormal(null); setEdit(null); setErr(null);
    if (id) api(`/ledger/${id}`).then(setEntry).catch((e) => setErr(e.message)); else setEntry(null);
  }, [id]);
  const h = entry?.payload;
  const act = async (fn: () => Promise<void>) => { setErr(null); try { await fn(); } catch (e) { setErr((e as Error).message); } };
  const save = (hyp: Any, parents: string[] = []) => act(async () => {
    const r = await post("/hypotheses", { hypothesis: hyp, parent_ids: parents });
    reload(); router.push(`/forge?id=${r.entry.entry_id}`);
  });

  return (
    <div className="space-y-3">
      <PageHead code="F5 · HYPOTHESIS FORGE" title="Competing hypotheses"
        sub="Each hypothesis has 18 fields and a category. Critique, propose alternatives, refine (each edit is a new ledger version), and formalise into a validated experiment spec." />
      <Panel title="Generate competing hypotheses from a question">
        <div className="flex gap-2">
          <input className="input flex-1 prose-x" placeholder="e.g. Does inventory build predict gross-margin compression in semiconductors?" value={q} onChange={(e) => setQ(e.target.value)} />
          <button className="btn btn-primary" disabled={q.length < 10} onClick={() => act(async () => setGen(await post("/hypotheses/generate", { question: q, dataset: ds })))}>Generate</button>
        </div>
        {gen && (
          <div className="mt-2 space-y-1">
            <div className="text-2xs text-fg-dim">{gen.llm_note} {gen.parsed?.ambiguities?.join(" ")}</div>
            {gen.hypotheses.map((x: Any) => (
              <div key={x.id} className="flex items-start gap-2 border-b border-ink-line/60 py-1">
                <span className="text-amber w-8">{x.id}</span><Badge v={x.category} /><span className="prose-x flex-1">{x.statement}</span>
                {(gen.similar_prior?.[x.id] || []).length > 0 && <span className="text-2xs text-amber">similar to {gen.similar_prior[x.id].slice(0, 2).map((s: Any) => `${s.entry_id} (${s.status})`).join(", ")}</span>}
                <button className="btn" onClick={() => save(x)}>save</button>
              </div>
            ))}
          </div>
        )}
      </Panel>
      <Err e={err} />
      <div className="grid grid-cols-1 xl:grid-cols-[360px_1fr] gap-3">
        <Panel title={`Ledger hypotheses (${list?.length ?? 0})`} bodyClass="max-h-[75vh] overflow-auto">
          {(list || []).map((r) => (
            <Link key={r.entry_id} href={`/forge?id=${r.entry_id}`} className={`block border-b border-ink-line/60 py-1.5 px-1 hover:bg-ink-2 ${r.entry_id === id ? "bg-ink-2" : ""}`}>
              <div className="flex justify-between"><span className="text-info">{r.entry_id} <span className="text-fg-dim">v{r.version}</span></span><Badge v={r.status} /></div>
              <div className="prose-x text-[12px] text-fg-muted line-clamp-2">{r.title}</div>
            </Link>
          ))}
        </Panel>
        <div className="space-y-3">
          {!h && <div className="text-fg-dim">Select a hypothesis.</div>}
          {h && (
            <>
              <Panel title={<span>{entry.entry_id} v{entry.version} · {h.category} · origin {h.origin} · expected {h.expected_sign}</span>}
                right={<span className="flex gap-1">
                  <button className="btn" onClick={() => act(async () => setCrit(await post(`/hypotheses/${entry.entry_id}/critique?dataset=${ds}`)))}>critique</button>
                  <button className="btn" onClick={() => act(async () => setAlts(await post(`/hypotheses/${entry.entry_id}/alternatives`)))}>alternatives</button>
                  <button className="btn" onClick={() => setEdit({ ...h })}>refine</button>
                  <button className="btn btn-primary" onClick={() => act(async () => setFormal(await post(`/hypotheses/${entry.entry_id}/formalize?dataset=${ds}`)))}>formalise</button>
                </span>}>
                {h.status_reason && <div className="text-amber/90 prose-x mb-2">{h.status_reason}</div>}
                {h.similar_prior?.length > 0 && (
                  <div className="border border-amber/40 p-2 mb-2 text-[12px]">
                    <div className="text-amber text-2xs uppercase">resembles earlier research</div>
                    {h.similar_prior.slice(0, 4).map((s: Any) => <div key={s.entry_id}><LedgerLink id={s.entry_id} /> <Badge v={s.status} /> score {s.score} · <span className="prose-x text-fg-muted">{s.title}</span></div>)}
                  </div>)}
                <dl className="kv">
                  {FIELDS.map(([k, label]) => (<Fragment key={k}><dt>{label}</dt><dd><Field k={k} v={h[k]} /></dd></Fragment>))}
                </dl>
              </Panel>
              {edit && (
                <Panel title="Refine (saved as a new version; the old one stays in the ledger)">
                  {["statement", "mechanism", "math_formulation"].map((k) => (
                    <div key={k} className="mb-2"><div className="text-2xs text-fg-dim uppercase">{k}</div>
                      <textarea className="input w-full h-14 prose-x" value={edit[k]} onChange={(e) => setEdit({ ...edit, [k]: e.target.value })} /></div>
                  ))}
                  {["measurable_predictions", "falsification_conditions", "confounders", "limitations"].map((k) => (
                    <div key={k} className="mb-2"><div className="text-2xs text-fg-dim uppercase">{k} (one per line)</div>
                      <textarea className="input w-full h-16 prose-x" value={(edit[k] || []).join("\n")} onChange={(e) => setEdit({ ...edit, [k]: e.target.value.split("\n").filter(Boolean) })} /></div>
                  ))}
                  <button className="btn btn-primary" onClick={() => act(async () => {
                    const { similar_prior, ...hyp } = edit; void similar_prior;
                    await put(`/hypotheses/${entry.entry_id}`, { hypothesis: hyp }); setEdit(null);
                    setEntry(await api(`/ledger/${entry.entry_id}`)); reload();
                  })}>save version</button>
                </Panel>)}
              {crit && (
                <Panel title="Critique (deterministic checklist)">
                  {crit.length === 0 && <div className="text-up">No issues found by the checklist.</div>}
                  {crit.map((c, i) => <div key={i} className="mb-1"><Badge v={c.severity} /> <span className="prose-x">{c.issue}</span><div className="text-fg-dim prose-x text-[12px] pl-1">→ {c.suggestion}</div></div>)}
                </Panel>)}
              {alts && (
                <Panel title="Alternatives / rivals">
                  {alts.map((a, i) => (
                    <div key={i} className="flex gap-2 items-start border-b border-ink-line/60 py-1">
                      <Badge v={a.category} /><span className="prose-x flex-1">{a.statement}<div className="text-2xs text-fg-dim">{a.measurable_predictions?.join("; ")}</div></span>
                      <button className="btn" onClick={() => save({ ...a, id: "" }, [entry.entry_id])}>save</button>
                    </div>))}
                </Panel>)}
              {formal && (
                <Panel title={<span>Formalised spec <LedgerLink id={formal.entry_id} /></span>} right={formal.validation.ok ? <Badge v="VALIDATED" /> : <Badge v="INVALID" />}>
                  {formal.validation.errors.map((e: string) => <div key={e} className="text-down">✕ {e}</div>)}
                  {formal.validation.warnings.map((e: string) => <div key={e} className="text-amber">! {e}</div>)}
                  <div className="text-[12px] my-2">signal <span className="text-amber">{formal.spec.variables.signal}</span> → outcome <span className="text-amber">{formal.spec.variables.outcome}</span> · controls {formal.spec.variables.controls.join(", ") || "none"} · tests {formal.spec.tests.map((t: Any) => t.method).join(", ")}</div>
                  <div className="text-[12px] mb-2">falsification: {formal.spec.falsification_tests.map((f: Any) => `${f.name} (${f.metric} ${f.op} ${f.value})`).join(" · ") || "none"}</div>
                  {formal.validation.ok && <Link className="btn btn-primary" href={`/lab?spec=${formal.entry_id}`}>Open in Quant Lab →</Link>}
                  <Json data={formal.spec} label="spec json" />
                </Panel>)}
              <Panel title="Version history" bodyClass="">
                <table className="tbl"><tbody>{entry.history.map((v: Any) => (
                  <tr key={v.version}><td>v{v.version}</td><td><Badge v={v.status} /></td><td className="text-fg-dim">{day(v.created_at)}</td><td className="text-2xs text-fg-dim">{v.content_hash.slice(0, 16)}</td><td className="text-fg-muted">{v.note}</td></tr>
                ))}</tbody></table>
              </Panel>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

export default function Page() {
  return <Suspense fallback={<div className="text-fg-dim">loading…</div>}><Forge /></Suspense>;
}
