"use client";
import Link from "next/link";
import { useMemo, useState } from "react";
import { Lines } from "@/components/charts";
import { Badge, Err, PageHead, Panel } from "@/components/ui";
import { Any, num, pct, useFetch, useVariant } from "@/lib/api";

export default function Sectors() {
  const [variant] = useVariant();
  const { data: s, error } = useFetch<Any>(`/nifty/sectors?variant=${variant}`, [variant]);
  const [pick, setPick] = useState<string[]>(["Banking", "Financial Services", "Insurance", "Energy", "Logistics & Transport"]);
  const rows = useMemo(() => Object.entries(s?.sectors || {}).sort((a: Any, b: Any) => b[1].C - a[1].C), [s]);
  const series = useMemo(() => {
    if (!s) return [];
    const byDate: Record<string, Any> = {};
    for (const g of pick) for (const p of s.history[g] || []) { byDate[p.date] = { ...(byDate[p.date] || { date: p.date }), [g]: p.C }; }
    return Object.values(byDate).sort((a: Any, b: Any) => a.date.localeCompare(b.date));
  }, [s, pick]);
  return (
    <div className="space-y-3">
      <PageHead code={`AXIA · SECTOR CONFIDENCE · ${variant}`} title="Has the desk earned trust in each sector?"
        sub="Empirical-Bayes beta-binomial on cross-sectional hits: small sectors are pulled toward the all-sector rate; calls in the same sector-week count as partly the same evidence (design effect); recent weeks weigh more (half-life 13 weeks)." />
      <Err e={error} />
      {s && (
        <>
          <Panel title={`As of ${s.asof} · pooled hit rate ${pct(s.pooled_hit_rate, 1)} · within-sector-week correlation ρ ${num(s.icc, 3)} · prior strength κ ${s.kappa}`} bodyClass="">
            <table className="tbl">
              <thead><tr><th>sector</th><th className="num">calls</th><th className="num">eff. n</th><th className="num">raw hit</th><th className="num">posterior</th>
                <th>90% interval</th><th className="num">C</th><th className="num">Brier skill</th><th className="num">last 4 wks</th><th>status</th><th>members (tier)</th></tr></thead>
              <tbody>{rows.map(([g, v]: Any) => (
                <tr key={g}>
                  <td>{g}</td><td className="num">{v.n_calls}</td><td className="num">{num(v.n_eff, 0)}</td><td className="num">{pct(v.raw_hit_rate, 1)}</td>
                  <td className="num">{pct(v.posterior_mean, 1)}</td>
                  <td className="w-44">
                    <div className="relative h-3 bg-ink-2">
                      <div className="absolute top-0 h-3 bg-info/40" style={{ left: `${(v.ci90[0] - 0.35) / 0.3 * 100}%`, width: `${(v.ci90[1] - v.ci90[0]) / 0.3 * 100}%` }} />
                      <div className="absolute top-0 h-3 w-px bg-amber" style={{ left: `${(0.5 - 0.35) / 0.3 * 100}%` }} />
                    </div>
                    <div className="text-2xs text-fg-dim">{pct(v.ci90[0], 0)} – {pct(v.ci90[1], 0)}</div>
                  </td>
                  <td className={`num ${v.C >= 0.75 ? "text-up" : "text-fg-muted"}`}>{num(v.C, 2)}</td>
                  <td className="num">{v.bss == null ? "—" : v.bss.toFixed(4)}</td>
                  <td className="num">{v.last4.hits}/{v.last4.calls}</td>
                  <td>{v.C >= s.gate.prescribe.C ? <Badge v="PRESCRIBE" /> : v.C >= s.gate.recommend.C ? <Badge v="RECOMMEND" /> : <Badge v="INSUFFICIENT_EVIDENCE" />}</td>
                  <td className="text-2xs">{(s.members[g] || []).map((m: Any) => <Link key={m.symbol} href={`/nifty/stock/${m.symbol}`} className="mr-2 hover:text-amber">{m.symbol}</Link>)}</td>
                </tr>))}</tbody>
            </table>
            <div className="p-2 text-2xs text-fg-dim prose-x">{s.method} The amber tick marks 50%. The status column shows the highest tier the sector's record allows, not this week's calls.</div>
          </Panel>
          <Panel title="Confidence C over time" right={
            <span className="flex flex-wrap gap-1">{Object.keys(s.history).map((g) => (
              <button key={g} onClick={() => setPick(pick.includes(g) ? pick.filter((x) => x !== g) : [...pick, g].slice(-5))}
                className={`text-2xs px-1.5 border ${pick.includes(g) ? "border-amber text-amber" : "border-ink-line text-fg-dim"}`}>{g}</button>))}</span>}>
            <Lines data={series} x="date" ys={pick} zero={false} fmt={(v) => v.toFixed(2)} height={260} />
            <div className="text-2xs text-fg-dim">Up to 5 sectors. The 0.75 line is the recommendation gate.</div>
          </Panel>
        </>
      )}
    </div>
  );
}
