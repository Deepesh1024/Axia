"use client";
import Link from "next/link";
import { useState } from "react";
import { Lines } from "@/components/charts";
import { Badge, Err, PageHead, Panel, Stat } from "@/components/ui";
import { Any, num, pct, post, useFetch, useVariant } from "@/lib/api";

export default function Portfolio() {
  const [variant] = useVariant();
  const { data: p, error } = useFetch<Any>(`/nifty/portfolio?variant=${variant}`, [variant]);
  const [text, setText] = useState("HDFCBANK 100\nRELIANCE 50\nINFY 40\nTRENT 10");
  const [res, setRes] = useState<Any>(null);
  const [err, setErr] = useState<string | null>(null);
  const m = p?.["52w"]?.metrics;
  const w = p?.["52w"]?.holdings?.slice(-1)[0]?.weights || {};
  const check = async () => {
    setErr(null);
    const holdings = text.split("\n").map((l) => l.trim().split(/[\s,]+/)).filter((x) => x[0]).map(([symbol, qty]) => ({ symbol, qty: Number(qty) || null }));
    try { setRes(await post(`/nifty/portfolio/check?variant=${variant}`, { holdings })); } catch (e) { setErr((e as Error).message); }
  };
  return (
    <div className="space-y-3">
      <PageHead code={`AXIA · PAPER PORTFOLIO · ${variant}`} title="Model portfolio and your holdings"
        sub="Long-only. Recommended names are tilted in by mu/σ², capped at 10% per stock and 30% per sector; the rest sits in NIFTYBEES. Trades at Monday's open with Indian delivery costs. Paper only: no broker, no orders." />
      <Err e={error || err} />
      {m && (
        <>
          <div className="panel flex flex-wrap">
            <Stat label="~52-week return" value={pct(m.total_return, 2)} />
            <Stat label="NIFTYBEES" value={pct(m.benchmark_return, 2)} />
            <Stat label="excess" value={pct(m.excess_return, 2)} tone={m.excess_return >= 0 ? "up" : "down"} />
            <Stat label="max drawdown" value={pct(m.max_drawdown, 1)} tone="down" />
            <Stat label="cost drag" value={pct(m.cost_drag, 2)} />
            <Stat label="avg active weight" value={pct(m.avg_active_weight, 1)} sub="share outside NIFTYBEES" />
          </div>
          {m.avg_active_weight === 0 && <div className="border border-amber/50 text-amber px-3 py-1.5 prose-x text-[12.5px]">The portfolio stayed fully in NIFTYBEES all year because no sector earned the track record needed for a recommendation. That is the decision rule working as designed, not a bug.</div>}
          <Panel title="52 weeks · desk portfolio vs NIFTYBEES"><Lines data={p["52w"].curve} x="decision_date" ys={["equity", "benchmark"]} names={["desk", "NIFTYBEES"]} zero={false} fmt={(v) => v.toFixed(3)} height={240} /></Panel>
          <Panel title="Current target weights" bodyClass="">
            <table className="tbl"><tbody>{Object.entries(w).sort((a: Any, b: Any) => b[1] - a[1]).map(([s, v]: Any) => (
              <tr key={s}><td>{s === "NIFTYBEES" ? s : <Link className="hover:text-amber" href={`/nifty/stock/${s}`}>{s}</Link>}</td><td className="num">{pct(v, 1)}</td></tr>))}</tbody></table>
          </Panel>
        </>
      )}
      <Panel title="Check my holdings (paper)">
        <div className="text-2xs text-fg-dim mb-1">One holding per line: SYMBOL QUANTITY</div>
        <textarea className="input w-full h-28 font-mono text-[12px]" value={text} onChange={(e) => setText(e.target.value)} />
        <button className="btn btn-primary mt-2" onClick={check}>check against this week's calls</button>
        {res && (
          <table className="tbl mt-3">
            <thead><tr><th>holding</th><th className="num">qty</th><th>tier</th><th className="num">p*</th><th>research signal</th><th>why</th></tr></thead>
            <tbody>{res.holdings.map((h: Any) => (
              <tr key={h.symbol}><td>{h.symbol}<div className="text-2xs text-fg-dim">{h.name}</div></td><td className="num">{h.qty ?? "—"}</td><td><Badge v={h.tier} /></td>
                <td className="num">{num(h.p_star, 3)}</td><td>{h.action}</td><td className="text-2xs prose-x text-fg-muted">{(h.reasons || []).join("; ")}</td></tr>))}</tbody>
          </table>
        )}
        {res?.not_in_nifty50?.length > 0 && <div className="text-2xs text-amber mt-1">Not in the Nifty 50 desk: {res.not_in_nifty50.join(", ")}</div>}
        {res && <div className="text-2xs text-fg-dim mt-1">{res.note}</div>}
      </Panel>
    </div>
  );
}
