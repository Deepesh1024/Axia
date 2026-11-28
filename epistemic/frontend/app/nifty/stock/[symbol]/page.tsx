"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { Bars, Lines } from "@/components/charts";
import { Badge, Err, PageHead, Panel, ProseBlock, Stat } from "@/components/ui";
import { Any, day, num, pct, post, useFetch, useVariant } from "@/lib/api";

export default function Stock() {
  const symbol = String(useParams().symbol).toUpperCase();
  const [variant] = useVariant();
  const { data: s, error, reload } = useFetch<Any>(`/nifty/stock/${symbol}?variant=${variant}`, [symbol, variant]);
  const { data: n, loading: nl } = useFetch<Any>(`/nifty/news?symbol=${symbol}`, [symbol]);
  const [memoBusy, setMemoBusy] = useState(false);
  const [memoErr, setMemoErr] = useState<string | null>(null);
  const hist = (s?.history || []).map((h: Any) => ({ ...h, d: h.date.slice(2), beat: h.y == null ? null : h.y }));
  const contrib = Object.entries(s?.contributions || {}).map(([k, v]) => ({ feature: k, v })).sort((a: Any, b: Any) => Math.abs(b.v) - Math.abs(a.v));

  const generateMemo = async () => {
    setMemoBusy(true);
    setMemoErr(null);
    try {
      await post(`/nifty/stock/${symbol}/analyze?variant=${variant}`);
      await reload();
    } catch (e) {
      setMemoErr((e as Error).message);
    } finally {
      setMemoBusy(false);
    }
  };

  return (
    <div className="space-y-[21px]">
      <PageHead code={`AXIA · EQUITY TEAR SHEET · ${variant}`} title={s ? `${s.name} (${symbol})` : symbol}
        sub={s && <span>{s.group} · {s.horizon} · as of {day(s.decision_date)}</span>}
        right={
          <>
            <button className="btn btn-primary" disabled={memoBusy || !s} onClick={generateMemo}>
              {memoBusy ? "writing note…" : s?.ai_memo ? "refresh Gemini note" : "write a Gemini note"}
            </button>
            <Link className="btn" href={`/nifty/ask?q=${encodeURIComponent(`Explain the call on ${symbol}`)}`}>ask AXIA →</Link>
          </>
        } />
      <Err e={error || memoErr} />
      {s && (
        <>
          <Panel className="axia-enter" title="Bottom line">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div className="space-y-1.5 max-w-2xl">
                <div className="text-[19px] font-display font-semibold text-fg">{s.call_plain}</div>
                <div className="prose-x text-[13px] text-fg-muted">{s.view_plain}. {s.tier === "INSUFFICIENT_EVIDENCE" ? `${s.track_plain}, so this lean isn't reliable yet.` : `${s.track_plain}.`}</div>
                {s.drivers_plain?.length > 0 && (
                  <div className="flex flex-wrap gap-1.5 pt-1">
                    {s.drivers_plain.map((t: string) => <span key={t} className="text-2xs border border-ink-line px-1.5 py-0.5 rounded-[3px] text-fg-muted">{t}</span>)}
                  </div>
                )}
              </div>
              <div className="text-right">
                <div className="text-2xs text-fg-dim uppercase tracking-wider">last close</div>
                <div className="text-[18px] tabular-nums text-fg">{s.close == null ? "—" : `₹${s.close.toLocaleString("en-IN", { maximumFractionDigits: 2 })}`}</div>
              </div>
            </div>
          </Panel>
            <Panel title="News about this company (last 7 days)" bodyClass="max-h-[420px] overflow-auto">
              {nl && <div className="text-ambient">fetching feeds…</div>}
              <table className="tbl"><tbody>
                {(n?.items || []).map((i: Any, k: number) => (
                  <tr key={k}>
                    <td className="whitespace-nowrap text-fg-dim">{day(i.published_at)}</td>
                    <td><Badge v={i.claim_status} /><div className="text-2xs text-fg-dim">{i.tier}</div></td>
                    <td>
                      {i.sentiment ? <span className={`text-2xs ${i.sentiment === "bullish" ? "text-up" : i.sentiment === "bearish" ? "text-down" : "text-fg-muted"}`}>{i.sentiment === "bullish" ? "positive" : i.sentiment === "bearish" ? "negative" : "neutral"}</span> : <span className="text-fg-dim text-2xs">—</span>}
                    </td>
                    <td className="prose-x"><a className="hover:text-amber transition-colors" href={i.link} target="_blank" rel="noreferrer">{i.title}</a>
                      <div className="text-2xs text-fg-dim">{i.source}{i.red_flag_terms?.length ? <span className="text-down"> · red-flag terms: {i.red_flag_terms.join(", ")}</span> : ""}{i.injection_flags?.length ? <span className="text-down"> · injection pattern flagged</span> : ""}</div></td>
                  </tr>))}
                {n && !n.items?.length && <tr><td className="text-fg-dim">No items in the last 7 days.</td></tr>}
              </tbody></table>
            </Panel>


          {s.ai_memo?.memo && (
            <Panel ambient className="axia-drawer" title={`Gemini note on ${symbol}`}
              right={s.ai_memo.verified ? <Badge v="pass" title="All numbers verified against packet" /> : <Badge v="warn" />}>
              <ProseBlock text={s.ai_memo.memo} />
            </Panel>
          )}

          <details className="panel">
            <summary className="panel-h cursor-pointer select-none">The numbers behind this (for the curious)</summary>
            <div className="p-[13px] space-y-[13px]">
              <div className="flex flex-wrap">
                <Stat label="chance to beat Nifty" value={pct(s.p_star, 1)} sub="AXIA's combined model" />
                <Stat label="quant model alone" value={pct(s.p_main, 1)} />
                <Stat label="expected vs Nifty" value={pct(s.mu, 2)} sub={`± ${pct(s.sigma, 1)} typical miss`} />
                <Stat label="sector record" value={s.track_plain} sub={`confidence ${num(s.sector_confidence?.C, 2)}`} />
              </div>
              {s.on_trial_applies ? (
                <div className="text-[12px] text-fg-muted border border-dashed border-ink-line rounded-[3px] p-2">
                  <span className="text-fg">On trial, not yet scored:</span> Gemini juror {s.p_gemini == null ? "—" : pct(s.p_gemini, 0)} · Decision-1 {s.p_decision == null ? "—" : pct(s.p_decision, 0)}
                  {s.decision_detail?.red_flag_prob != null ? ` · Decision-1 red-flag reading ${pct(s.decision_detail.red_flag_prob, 0)}` : ""}.
                  {" "}They are recorded every week and will only count once their record is checked.
                </div>
              ) : (
                <div className="text-2xs text-fg-dim">Experimental Gemini models answer a 1-week question, so they are not shown for the 4-week view.</div>
              )}
          <div className="grid grid-cols-1 xl:grid-cols-golden gap-[21px]">
            <Panel className="stagger-2" title="Why: logit contributions in the quant model (this week)">
              <Bars data={contrib} x="feature" y="v" fmt={(v) => v.toFixed(2)} height={220} />
              <div className="text-2xs text-fg-dim">Positive bars push toward beating the Nifty. Coefficients are re-fitted each week on past weeks only.</div>
            </Panel>
            <Panel className="stagger-3" title="Jurors (probability of beating Nifty)" bodyClass="">
              <table className="tbl"><tbody>
                {[["combined (jury)", s.p_star], ["quant model", s.p_main], ...Object.entries(s.jurors)].map(([k, v]: Any) => (
                  <tr key={k}><td>{k}</td><td className="num">{v == null ? "—" : num(v, 3)}</td>
                    <td className="w-48">{v != null && <div className="relative h-2 bg-ink-2 rounded-[2px]"><div className={`absolute h-2 rounded-[2px] ${v > 0.5 ? "bg-up left-1/2" : "bg-down"}`} style={v > 0.5 ? { width: `${(v - 0.5) * 200}%` } : { right: "50%", width: `${(0.5 - v) * 200}%` }} /></div>}</td></tr>))}
              </tbody></table>
              <table className="tbl mt-2"><thead><tr><th>feature (as of decision)</th><th className="num">value</th></tr></thead><tbody>
                {Object.entries(s.features || {}).map(([k, v]: Any) => <tr key={k}><td className="text-fg-muted">{k}</td><td className="num">{v == null ? "—" : num(v, 4)}</td></tr>)}
              </tbody></table>
            </Panel>
            <Panel title="History: p* each week and excess return that followed" className="xl:col-span-2">
              <Lines data={hist} x="d" ys={["p_star", "excess"]} names={["p*", "excess vs Nifty"]} fmt={(v) => v.toFixed(2)} />
            </Panel>

          </div>
            </div>
          </details>
        </>
      )}
    </div>
  );
}
