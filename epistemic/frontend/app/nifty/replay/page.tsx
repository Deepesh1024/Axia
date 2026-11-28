"use client";
import Link from "next/link";
import { useState } from "react";
import { Bars, Lines } from "@/components/charts";
import { Badge, Err, PageHead, Panel, Stat, Tabs } from "@/components/ui";
import { Any, day, num, pct, useFetch, useVariant } from "@/lib/api";

export default function Replay() {
  const [variant] = useVariant();
  const { data: h, error } = useFetch<Any>(`/nifty/headline?variant=${variant}`, [variant]);
  const { data: t } = useFetch<Any>(`/nifty/track?variant=${variant}`, [variant]);
  const { data: pf } = useFetch<Any>(`/nifty/portfolio?variant=${variant}`, [variant]);
  const [wk, setWk] = useState(0);
  const weeks = h?.weeks || [];
  const w = weeks[wk];
  const weekly = (t?.weekly || []).filter((x: Any) => x.evidence && x.relative_hit_rate != null).map((x: Any) => ({ ...x, d: x.decision_date.slice(5) }));
  return (
    <div className="space-y-3">
      <PageHead code={`AXIA · ONE MONTH BACK · ${variant}`} title={variant === "H1" ? "What the desk said over the last four weeks, and what happened" : "The last four 4-week decisions, and what happened"}
        sub={`Each decision was reconstructed using only data available at that day's close, then scored over the following ${variant === "H1" ? "5 sessions" : "4 weeks"} against the Nifty 50. Sector confidence is updated after every scored decision.`} />
      <div className="border border-info/50 text-info px-3 py-1.5 text-[12px]"><Badge v="REPLAY" /> {h?.note}</div>
      <Err e={error} />
      {w && (
        <>
          <Tabs tabs={weeks.map((x: Any, i: number) => `decision ${i + 1} · ${day(x.decision_date)}`)} value={`decision ${wk + 1} · ${day(w.decision_date)}`}
            onChange={(v) => setWk(parseInt(v.split(" ")[1]) - 1)} />
          <div className="panel flex flex-wrap">
            <Stat label="calls scored" value={w.calls} />
            <Stat label="cross-sectional hit rate" value={pct(w.relative_hit_rate, 0)} sub={`${w.relative_hits}/${w.calls} ranked on the right side of the median`}
              tone={w.relative_hit_rate > 0.5 ? "up" : "down"} />
            <Stat label="absolute hit rate" value={pct(w.hit_rate, 0)} sub="p* > 0.5 vs beat Nifty (base-rate sensitive)" />
            {Object.entries(w.tiers).map(([k, v]) => <Stat key={k} label={k.replaceAll("_", " ").toLowerCase()} value={v as number} />)}
          </div>
          <div className="grid grid-cols-1 xl:grid-cols-[1fr_380px] gap-3">
            <Panel title={`Calls made ${day(w.decision_date)} vs outcome (${variant === "H1" ? "next 5 sessions" : "next 4 weeks"})`} bodyClass="max-h-[520px] overflow-auto">
              <table className="tbl">
                <thead><tr><th>stock</th><th>sector</th><th>tier</th><th className="num">p*</th><th className="num">excess vs Nifty</th><th>outcome</th></tr></thead>
                <tbody>{w.rows.map((r: Any) => (
                  <tr key={r.symbol}>
                    <td><Link className="hover:text-amber" href={`/nifty/stock/${r.symbol}`}>{r.symbol}</Link></td>
                    <td className="text-fg-muted">{r.group}</td><td><Badge v={r.tier} /></td>
                    <td className="num">{num(r.p_star, 3)}</td>
                    <td className={`num ${r.excess > 0 ? "text-up" : "text-down"}`}>{pct(r.excess, 2)}</td>
                    <td>{r.outperformed == null ? "—" : r.outperformed ? <span className="text-up">beat</span> : <span className="text-down">lagged</span>}</td>
                  </tr>))}</tbody>
              </table>
            </Panel>
            <Panel title="Sector confidence C at this decision" bodyClass="">
              <table className="tbl"><tbody>{Object.entries(w.sector_C).sort((a: Any, b: Any) => b[1] - a[1]).map(([g, c]: Any) => (
                <tr key={g}><td>{g}</td><td className="num">{num(c, 2)}</td>
                  <td className="w-32"><div className="h-2 bg-ink-2"><div className={`h-2 ${c >= 0.75 ? "bg-up" : "bg-fg-dim"}`} style={{ width: `${c * 100}%` }} /></div></td></tr>
              ))}</tbody></table>
              <div className="p-2 text-2xs text-fg-dim">C = P(sector hit rate &gt; 50% | evidence). Recommendations need C ≥ 0.75; prescriptions need C ≥ 0.90.</div>
            </Panel>
          </div>
        </>
      )}
      <Panel title="Last 4 decisions · paper portfolio vs NIFTYBEES">
        {pf?.["4w"]?.curve?.length ? <Lines data={pf["4w"].curve} x="decision_date" ys={["equity", "benchmark"]} names={["desk portfolio", "NIFTYBEES"]} zero={false} fmt={(v) => v.toFixed(3)} height={180} /> : <div className="text-fg-dim">no data</div>}
      </Panel>
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-3">
        <Panel title="The longer record · cross-sectional hit rate per decision (evidence window)">
          <Bars data={weekly.map((x: Any) => ({ ...x, edge: x.relative_hit_rate - 0.5 }))} x="d" y="edge" fmt={(v) => `${(v * 100).toFixed(0)}pp`} />
          <div className="text-2xs text-fg-dim">Bars show each week's cross-sectional hit rate minus 50%. Four weeks is far too few to judge skill; see Track record for the 52-week tests.</div>
        </Panel>
        <Panel title="52-week paper portfolio vs NIFTYBEES">
          {pf?.["52w"]?.curve?.length ? <Lines data={pf["52w"].curve} x="decision_date" ys={["equity", "benchmark"]} names={["desk portfolio", "NIFTYBEES"]} zero={false} fmt={(v) => v.toFixed(2)} /> : <div className="text-fg-dim">no data</div>}
          <div className="text-2xs text-fg-dim">{pf?.["52w"]?.method}</div>
        </Panel>
      </div>
    </div>
  );
}
