"use client";
import Link from "next/link";
import { useMemo, useState } from "react";
import { Badge, Err, JobBox, PageHead, Panel, Stat } from "@/components/ui";
import { Any, day, num, pct, post, signed, useFetch, useJob, useVariant } from "@/lib/api";

const ORDER = ["PRESCRIBE", "RECOMMEND", "NEUTRAL", "NOT_ADVISED", "INSUFFICIENT_EVIDENCE"];

export default function Desk() {
  const [variant] = useVariant();
  const { data: d, error, reload } = useFetch<Any>(`/nifty/desk?variant=${variant}`, [variant]);
  const { job, start, running } = useJob(() => reload());
  const [filter, setFilter] = useState("all");
  const [err, setErr] = useState<string | null>(null);
  const calls = useMemo(() => (d?.calls || []).filter((c: Any) => filter === "all" || c.tier === filter), [d, filter]);
  const ctx = d?.market_context || {};
  return (
    <div className="space-y-3">
      <PageHead code={`AXIA · DESK · ${variant}`} title={d ? `Calls made ${day(d.decision_date)} · ${d.outcome_window}` : "Desk"}
        sub={`Will each Nifty 50 stock beat the Nifty 50 over the ${variant === "H1" ? "next 5 sessions" : "next 4 weeks"}? Financial models → decision jury (with Gemini as a juror) → sector track record → tier. Every decision is hash-committed before its outcome exists.`}
        right={<span className="flex gap-1">
          <button className="btn" disabled={running} onClick={() => start(`/nifty/run?variant=${variant}`)}>re-run desk</button>
          <button className="btn btn-primary" disabled={running || !d?.gemini_juror?.configured || variant !== "H1"}
            title={d?.gemini_juror?.configured ? "" : "Set GEMINI_API_KEY in epistemic/backend/.env"}
            onClick={() => { setErr(null); start("/nifty/gemini/jury?samples=3"); }}>run Gemini juror (H1)</button>
        </span>} />
      <Err e={error || err} />
      <JobBox job={job} label="desk" />
      {d && (
        <>
          <div className={`border px-3 py-2 text-[12.5px] prose-x ${d.skill_claim?.met ? "border-up/60 text-up" : "border-amber/60 text-amber bg-amber/5"}`}>
            {d.skill_claim?.met
              ? "Skill demonstrated under the pre-registered rule. Tiers below may include recommendations."
              : "No demonstrated skill yet under the pre-registered rule (52-week Brier skill > 0 with a 90% interval above 0, and Diebold-Mariano p < 0.05). The desk therefore withholds recommendations: a call is only made where a sector's track record has been proven."}
            <Link href="/nifty/track" className="ml-2 underline">see the evidence →</Link>
          </div>
          <div className="panel flex flex-wrap">
            <Stat label="mode" value={<Badge v="LIVE" />} sub={`decided ${day(d.decision_date)}`} />
            {ORDER.map((t) => <Stat key={t} label={t.replaceAll("_", " ").toLowerCase()} value={d.tiers[t] || 0}
              tone={t === "PRESCRIBE" || t === "RECOMMEND" ? "up" : t === "NOT_ADVISED" ? "down" : undefined} />)}
            <Stat label="Nifty 50" value={num(ctx.nifty_close, 0)} sub={ctx.nifty_above_200dma ? "above 200-day avg" : "below 200-day avg"} />
            <Stat label="India VIX" value={num(ctx.india_vix, 2)} sub={`Nifty P/E ${num(ctx.nifty_pe, 1)}`} />
            <Stat label="Gemini juror" value={d.gemini_juror.used ? "in jury" : d.gemini_juror.configured ? "ready" : "not set"} sub={d.gemini_juror.model} />
          </div>
          <Panel title={`${calls.length} calls`} right={
            <select className="input" value={filter} onChange={(e) => setFilter(e.target.value)}>
              <option value="all">all tiers</option>{ORDER.map((t) => <option key={t} value={t}>{t.replaceAll("_", " ").toLowerCase()}</option>)}
            </select>} bodyClass="">
            <table className="tbl">
              <thead><tr><th>stock</th><th>sector</th><th>tier</th><th className="num">p* beat Nifty</th><th className="num">quant</th><th className="num">Gemini</th>
                <th className="num">exp. excess</th><th className="num">sector C</th><th>jurors M1–M4</th><th>top drivers</th><th>why</th></tr></thead>
              <tbody>
                {calls.map((c: Any) => (
                  <tr key={c.symbol}>
                    <td><Link className="hover:text-amber" href={`/nifty/stock/${c.symbol}`}>{c.symbol}</Link><div className="text-2xs text-fg-dim">{c.name}</div></td>
                    <td className="text-fg-muted">{c.group}</td>
                    <td><Badge v={c.tier} /></td>
                    <td className={`num ${c.p_star > 0.5 ? "text-up" : "text-fg-muted"}`}>{num(c.p_star, 3)}</td>
                    <td className="num text-fg-muted">{num(c.p_main, 3)}</td>
                    <td className="num text-syn">{c.p_gemini == null ? "—" : num(c.p_gemini, 3)}</td>
                    <td className="num">{pct(c.mu, 2)}</td>
                    <td className="num">{num(c.sector_C, 2)}</td>
                    <td className="text-2xs whitespace-nowrap">{Object.values(c.jurors).map((p: Any, i) => <span key={i} className={p > 0.5 ? "text-up" : "text-down"}>{num(p, 2)} </span>)}</td>
                    <td className="text-2xs text-fg-muted">{c.top_drivers.map((t: Any) => `${t.feature} ${signed(t.logit_contribution, 2)}`).join(" · ")}</td>
                    <td className="text-2xs prose-x text-fg-muted max-w-[260px]">{(c.reasons || []).join("; ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>
          <div className="text-2xs text-fg-dim">
            Data: NSE end-of-day files, last session {d.data?.last_session}, version {d.data?.version?.slice(0, 12)}. Generated {d.generated_at?.slice(0, 16)}.
            p* = jury probability (logarithmic pool, weights earned by past Brier scores). Exp. excess = ridge estimate vs Nifty over the window, before costs (round trip ≈ 0.30%). {d.disclaimer}
          </div>
        </>
      )}
      {!d && !error && <div className="text-fg-dim">loading…</div>}
      {error?.includes("No desk run") && <button className="btn btn-primary" onClick={() => post(`/nifty/run?variant=${variant}`).then(() => reload()).catch((e) => setErr(e.message))}>build the desk</button>}
    </div>
  );
}
