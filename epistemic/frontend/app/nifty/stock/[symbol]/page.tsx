"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Bars, Lines } from "@/components/charts";
import { Badge, Err, PageHead, Panel, Stat } from "@/components/ui";
import { Any, day, num, pct, signed, useFetch, useVariant } from "@/lib/api";

export default function Stock() {
  const symbol = String(useParams().symbol).toUpperCase();
  const [variant] = useVariant();
  const { data: s, error } = useFetch<Any>(`/nifty/stock/${symbol}?variant=${variant}`, [symbol, variant]);
  const { data: n, loading: nl } = useFetch<Any>(`/nifty/news?symbol=${symbol}`, [symbol]);
  const hist = (s?.history || []).map((h: Any) => ({ ...h, d: h.date.slice(2), beat: h.y == null ? null : h.y }));
  const contrib = Object.entries(s?.contributions || {}).map(([k, v]) => ({ feature: k, v })).sort((a: Any, b: Any) => Math.abs(b.v) - Math.abs(a.v));
  return (
    <div className="space-y-3">
      <PageHead code={`AXIA · STOCK · ${variant}`} title={s ? `${s.name} (${symbol})` : symbol}
        sub={s && <span>{s.group} · call made {day(s.decision_date)} ({variant === "H1" ? "next 5 sessions" : "next 4 weeks"}) · <Badge v={s.tier} /> · {s.action}</span>}
        right={<Link className="btn" href={`/nifty/ask?q=${encodeURIComponent(`Explain the call on ${symbol}`)}`}>ask Gemini about {symbol} →</Link>} />
      <Err e={error} />
      {s && (
        <>
          <div className="panel axia-enter stagger-1 flex flex-wrap">
            <Stat label="p* beat Nifty" value={num(s.p_star, 3)} tone={s.p_star > 0.5 ? "up" : undefined} />
            <Stat label="quant model" value={num(s.p_main, 3)} />
            <Stat label="Gemini 3.8 juror" value={s.p_gemini == null ? "—" : num(s.p_gemini, 3)} sub="LIVE weeks only" />
            <Stat label="Decision-1" value={s.p_decision == null ? "—" : num(s.p_decision, 3)}
              sub={s.decision_detail?.red_flag_prob != null ? `red-flag ${pct(s.decision_detail.red_flag_prob, 1)}` : "0-token calibrated"}
              tone={s.p_decision != null ? "ambient" : undefined} />
            <Stat label="expected excess" value={pct(s.mu, 2)} sub={`± ${pct(s.sigma, 1)} (residual sd)`} />
            <Stat label="sector C" value={num(s.sector_confidence?.C, 2)} sub={`posterior ${pct(s.sector_confidence?.posterior_mean, 1)}`} />
            <Stat label="last 12 weeks" value={`${s.recent_record.absolute_hits}/${s.recent_record.weeks}`} sub="p*>0.5 matched outcome" />
          </div>
          <div className="text-[12.5px] prose-x text-fg-muted">{(s.reasons || []).join("; ")}</div>
          <div className="grid grid-cols-1 xl:grid-cols-golden gap-[21px]">
            <Panel className="stagger-2" title="Why: logit contributions in the quant model (this week)">
              <Bars data={contrib} x="feature" y="v" fmt={(v) => v.toFixed(2)} height={220} />
              <div className="text-2xs text-fg-dim">Positive bars push toward beating the Nifty. Coefficients are re-fitted each week on past weeks only.</div>
            </Panel>
            <Panel className="stagger-3" title="Jurors (probability of beating Nifty)" bodyClass="">
              <table className="tbl"><tbody>
                {[["jury p*", s.p_star], ["quant model", s.p_main], ...Object.entries(s.jurors), ["Gemini 3.8 (anonymised)", s.p_gemini], ["Decision-1 (0-token)", s.p_decision]].map(([k, v]: Any) => (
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
            <Panel title="Live news & disclosures (forward-only; not used in the replay)" className="xl:col-span-2" bodyClass="max-h-[420px] overflow-auto">
              {nl && <div className="text-fg-dim">fetching feeds…</div>}
              <table className="tbl"><tbody>
                {(n?.items || []).map((i: Any, k: number) => (
                  <tr key={k}>
                    <td className="whitespace-nowrap text-fg-dim">{day(i.published_at)}</td>
                    <td><Badge v={i.claim_status} /><div className="text-2xs text-fg-dim">{i.tier}</div></td>
                    <td className="prose-x"><a className="hover:text-amber" href={i.link} target="_blank" rel="noreferrer">{i.title}</a>
                      <div className="text-2xs text-fg-dim">{i.source}{i.red_flag_terms?.length ? <span className="text-down"> · red-flag terms: {i.red_flag_terms.join(", ")}</span> : ""}{i.injection_flags?.length ? <span className="text-down"> · injection pattern flagged</span> : ""}</div></td>
                  </tr>))}
                {n && !n.items?.length && <tr><td className="text-fg-dim">No items in the last 7 days.</td></tr>}
              </tbody></table>
            </Panel>
          </div>
        </>
      )}
    </div>
  );
}
