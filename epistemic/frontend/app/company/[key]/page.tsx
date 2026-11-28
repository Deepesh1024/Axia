"use client";
import { useParams } from "next/navigation";
import { useMemo, useState } from "react";
import { Lines } from "@/components/charts";
import { Badge, Err, PageHead, Panel, Stat, SynBanner, Tabs } from "@/components/ui";
import { Any, day, num, pct, signed, useDataset, useFetch, usd } from "@/lib/api";

const METHODS = ["composite", "euclidean", "mahalanobis", "structured", "trajectory", "embedding"];

export default function Company() {
  const params = useParams();
  const key = decodeURIComponent(String(params.key));
  const [ds] = useDataset();
  const { data, error } = useFetch<Any>(`/companies/${encodeURIComponent(key)}?dataset=${ds}`, [ds, key]);
  const [tab, setTab] = useState("metrics");
  const [concept, setConcept] = useState("revenue");
  const [method, setMethod] = useState("composite");
  const [period, setPeriod] = useState<string>("");
  const { data: an, loading: anLoading } = useFetch<Any>(
    tab === "analogues" ? `/companies/${encodeURIComponent(key)}/analogues?dataset=${ds}&method=${method}${period ? `&period_end=${period}` : ""}` : null,
    [tab, method, period, ds]);

  const metrics = useMemo(() => (data?.metrics || []).map((m: Any) => ({ ...m, q: day(m.period_end) })), [data]);
  const last = metrics[metrics.length - 1];
  const fund = data?.fundamentals?.[concept] || [];
  return (
    <div className="space-y-3">
      <PageHead code="F3 · COMPANY INTELLIGENCE" title={data?.entity?.name || key}
        sub={data && <span>{data.entity.key} · SIC {data.entity.sic} {data.entity.sic_description} · tickers {(data.entity.tickers || []).join(", ") || "none"} · <Badge v={data.entity.status} /></span>} />
      <SynBanner show={!!data?.entity?.is_synthetic} />
      <Err e={error} />
      {data && (
        <>
          <div className="panel flex flex-wrap">
            <Stat label="latest period" value={day(last?.period_end)} sub={`available ${day(last?.signal_date)}`} />
            <Stat label="inventory YoY" value={pct(last?.inv_growth)} />
            <Stat label="revenue YoY" value={pct(last?.rev_growth)} />
            <Stat label="inv − rev growth" value={pct(last?.inv_minus_rev_growth)} tone={last?.inv_minus_rev_growth > 0 ? "amber" : undefined} />
            <Stat label="gross margin" value={pct(last?.gross_margin)} />
            <Stat label="quarters" value={metrics.length} />
          </div>
          <Tabs tabs={["metrics", "fundamentals & revisions", "events", "world model", "analogues"]} value={tab} onChange={setTab} />
          {tab === "metrics" && (
            <div className="grid grid-cols-1 xl:grid-cols-2 gap-3">
              <Panel title="YoY growth as known at each availability date">
                <Lines data={metrics} x="q" ys={["inv_growth", "rev_growth"]} names={["inventory YoY", "revenue YoY"]} fmt={(v) => pct(v, 0)} />
              </Panel>
              <Panel title="Signal vs subsequent 4Q revenue growth (outcome known later)">
                <Lines data={metrics} x="q" ys={["inv_minus_rev_growth", "fwd_rev_growth_4q"]} names={["inv − rev growth", "fwd 4Q revenue growth"]} fmt={(v) => pct(v, 0)} />
              </Panel>
              {data.prices?.length > 0 && (
                <Panel title="Adjusted close" className="xl:col-span-2"><Lines data={data.prices} x="date" ys={["close"]} zero={false} fmt={(v) => v.toFixed(0)} /></Panel>
              )}
              <Panel title="Point-in-time metric table" className="xl:col-span-2" bodyClass="max-h-[420px] overflow-auto">
                <table className="tbl">
                  <thead><tr><th>period</th><th>signal date</th><th>max feature avail.</th><th className="num">inv g</th><th className="num">rev g</th><th className="num">signal</th><th className="num">if revised</th><th className="num">gm</th><th className="num">fwd rev g</th><th>Q4 derived</th><th>source</th></tr></thead>
                  <tbody>
                    {[...metrics].reverse().map((m: Any) => (
                      <tr key={m.q}>
                        <td>{m.q}</td><td className="text-fg-muted">{day(m.signal_date)}</td><td className="text-fg-dim">{day(m.features_max_available_at)}</td>
                        <td className="num">{pct(m.inv_growth)}</td><td className="num">{pct(m.rev_growth)}</td>
                        <td className="num text-amber">{pct(m.inv_minus_rev_growth)}</td>
                        <td className={`num ${Math.abs((m.signal_if_revised_data ?? 0) - m.inv_minus_rev_growth) > 1e-9 ? "text-down" : "text-fg-dim"}`}>{pct(m.signal_if_revised_data)}</td>
                        <td className="num">{pct(m.gross_margin)}</td><td className="num">{pct(m.fwd_rev_growth_4q)}</td>
                        <td>{m.q_is_derived ? "yes" : ""}</td><td className="text-2xs text-fg-dim">{m.source_ref}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <div className="text-2xs text-fg-dim p-2">“if revised” = the same signal computed with values revised later. Red where it differs. It is shown for audit only and never used as a feature.</div>
              </Panel>
            </div>
          )}
          {tab === "fundamentals & revisions" && (
            <Panel title="Every published version" right={
              <select className="input" value={concept} onChange={(e) => setConcept(e.target.value)}>
                {Object.keys(data.fundamentals).map((c) => <option key={c}>{c}</option>)}
              </select>} bodyClass="max-h-[560px] overflow-auto">
              <table className="tbl">
                <thead><tr><th>period end</th><th>rev#</th><th className="num">value</th><th>published</th><th>available</th><th>ingested</th><th>form</th><th>accession / derivation</th></tr></thead>
                <tbody>
                  {[...fund].reverse().flatMap((p: Any) => p.versions.map((v: Any, i: number) => (
                    <tr key={p.period_end + i} className={v.revision_seq > 0 ? "text-amber" : ""}>
                      <td>{i === 0 ? p.period_end : ""}</td><td>{v.revision_seq}</td><td className="num">{usd(v.value)}</td>
                      <td>{day(v.published_at)}</td><td>{String(v.available_at).slice(0, 16).replace("T", " ")}</td>
                      <td className="text-fg-dim">{day(v.ingested_at)}</td><td>{v.form}</td>
                      <td className="text-2xs text-fg-dim">{v.is_derived ? v.derivation : v.source_ref}</td>
                    </tr>
                  )))}
                </tbody>
              </table>
            </Panel>
          )}
          {tab === "events" && (
            <div className="grid grid-cols-1 xl:grid-cols-2 gap-3">
              <Panel title="Structured filing events (cited)" bodyClass="max-h-[560px] overflow-auto">
                <table className="tbl"><tbody>
                  {data.events.map((e: Any, i: number) => (
                    <tr key={i}><td className="whitespace-nowrap">{day(e.event_time)}</td><td><Badge v={e.type} /></td>
                      <td className="text-2xs">{e.citations?.[0]?.url ? <a className="text-info hover:underline" href={e.citations[0].url} target="_blank" rel="noreferrer">{e.citations[0].ref}</a> : e.citations?.[0]?.ref}
                        <div className="text-fg-dim">{e.method}</div></td></tr>
                  ))}
                </tbody></table>
              </Panel>
              <Panel title="Quantitative events (rules over point-in-time metrics)" bodyClass="max-h-[560px] overflow-auto">
                <table className="tbl"><tbody>
                  {[...(data.quant_events || [])].reverse().map((e: Any, i: number) => (
                    <tr key={i}><td>{e.period_end}</td><td><Badge v={e.event_type} /></td><td className="prose-x">{e.title}<div className="text-2xs text-fg-dim font-mono">rule: {e.rule} · {e.citations?.[0]?.ref}</div></td></tr>
                  ))}
                </tbody></table>
                <div className="text-2xs text-fg-dim p-2">Earnings surprises need consensus estimates. No configured provider supplies them, so none are shown.</div>
              </Panel>
            </div>
          )}
          {tab === "world model" && (
            <Panel title="Relationships with provenance" bodyClass="">
              <table className="tbl">
                <thead><tr><th>src</th><th>relation</th><th>dst</th><th>provenance</th><th>method / source</th></tr></thead>
                <tbody>
                  {data.graph.links.filter((l: Any) => l.rel !== "had_event").map((l: Any, i: number) => (
                    <tr key={i}><td>{l.src}</td><td className="text-amber">{l.rel}</td><td>{l.dst}</td><td><Badge v={l.provenance} /></td>
                      <td className="text-2xs text-fg-dim">{l.method}{l.note ? ` · ${l.note}` : ""}{l.source_ref ? ` · ${l.source_ref}` : ""}</td></tr>
                  ))}
                </tbody>
              </table>
              <div className="text-2xs text-fg-dim p-2">{data.graph.links.filter((l: Any) => l.rel === "had_event").length} event links omitted here (see Events). Labels: verified · source-reported · model-inferred · uncertain.</div>
            </Panel>
          )}
          {tab === "analogues" && (
            <div className="space-y-3">
              <div className="flex gap-2 items-center">
                <span className="text-fg-dim text-2xs uppercase">method</span>
                <select className="input" value={method} onChange={(e) => setMethod(e.target.value)}>{METHODS.map((m) => <option key={m}>{m}</option>)}</select>
                <span className="text-fg-dim text-2xs uppercase ml-3">query quarter</span>
                <select className="input" value={period} onChange={(e) => setPeriod(e.target.value)}>
                  <option value="">latest</option>{[...metrics].reverse().map((m: Any) => <option key={m.q} value={m.q}>{m.q}</option>)}
                </select>
                {anLoading && <span className="text-fg-dim">retrieving…</span>}
              </div>
              {an && !an.ok && <Err e={an.reason} />}
              {an?.ok && (
                <>
                  <Panel title={`Query state ${an.query.period_end} (available ${an.query.signal_date}) · ${an.candidate_pool} candidates whose outcomes were known before that date`}>
                    <div className="flex flex-wrap gap-4 text-[12px]">
                      {Object.entries(an.query.state).map(([k, v]) => <span key={k}><span className="text-fg-dim">{k}</span> {num(v as number)}</span>)}
                      <span><span className="text-fg-dim">regime</span> {an.query.regime}</span>
                    </div>
                  </Panel>
                  <Panel title="What followed the analogues (not proof)" bodyClass="">
                    <table className="tbl">
                      <thead><tr><th>outcome</th><th className="num">analogue mean</th><th className="num">90% bootstrap</th><th className="num">pool mean</th><th className="num">n</th></tr></thead>
                      <tbody>{Object.entries(an.outcome_summary).map(([k, v]: Any) => (
                        <tr key={k}><td>{k}</td><td className="num">{signed(v.analogue_mean)}</td><td className="num">[{signed(v.ci90_bootstrap[0])}, {signed(v.ci90_bootstrap[1])}]</td><td className="num">{signed(v.pool_mean)}</td><td className="num">{v.n}</td></tr>
                      ))}</tbody>
                    </table>
                    <div className="text-2xs text-fg-dim p-2">{an.uncertainty_method}</div>
                  </Panel>
                  <Panel title="Analogues" bodyClass="max-h-[420px] overflow-auto">
                    <table className="tbl">
                      <thead><tr><th>firm-quarter</th><th className="num">dist</th><th>matched on</th><th>differed on</th><th>subsequent</th></tr></thead>
                      <tbody>{an.analogues.map((a: Any, i: number) => (
                        <tr key={i}>
                          <td>{a.name}<div className="text-2xs text-fg-dim">{a.period_end} · {a.regime}</div></td>
                          <td className="num">{num(a.distance, 2)}</td>
                          <td className="text-2xs text-up">{a.matched_on.join(", ") || "—"}</td>
                          <td className="text-2xs text-amber">{Object.entries(a.differed_on).map(([k, v]) => `${k} ${signed(v as number, 2)}`).join(" · ") || "—"}</td>
                          <td className="text-2xs">{Object.entries(a.subsequent).map(([k, v]) => `${k.replace("fwd_", "")} ${v === null ? "—" : pct(v as number)}`).join(" · ")}</td>
                        </tr>
                      ))}</tbody>
                    </table>
                  </Panel>
                  <Panel title="Limitations"><ul className="list-disc pl-5 prose-x text-fg-muted">{an.limitations.map((l: string) => <li key={l}>{l}</li>)}</ul></Panel>
                </>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}
