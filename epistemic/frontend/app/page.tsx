"use client";
import Link from "next/link";
import { Fragment, useMemo, useState } from "react";
import { Badge, Err, JobBox, PageHead, Panel, Stat } from "@/components/ui";
import { Any, day, num, pct, post, signed, useFetch, useJob, useVariant } from "@/lib/api";

const ORDER = ["PRESCRIBE", "RECOMMEND", "NEUTRAL", "NOT_ADVISED", "INSUFFICIENT_EVIDENCE"];

export default function Desk() {
  const [variant] = useVariant();
  const { data: d, error, reload } = useFetch<Any>(`/nifty/desk?variant=${variant}`, [variant]);
  const { data: rep, reload: reloadRep } = useFetch<Any>(`/nifty/gemini/report?variant=${variant}`, [variant]);
  const { data: sys } = useFetch<Any>("/system");
  const { job, start, running } = useJob(() => reload());
  const [filter, setFilter] = useState("all");
  const [query, setQuery] = useState("");
  const [expanded, setExpanded] = useState<string | null>(null);
  const [reportBusy, setReportBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const calls = useMemo(() => {
    const q = query.trim().toUpperCase();
    return (d?.calls || []).filter((c: Any) =>
      (filter === "all" || c.tier === filter) &&
      (!q || c.symbol.includes(q) || c.name.toUpperCase().includes(q) || c.group.toUpperCase().includes(q))
    );
  }, [d, filter, query]);

  const ctx = d?.market_context || {};
  const models = sys?.llm?.models;

  const generateReport = async () => {
    setErr(null);
    setReportBusy(true);
    try {
      await post(`/nifty/gemini/report?variant=${variant}`);
      await reloadRep();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setReportBusy(false);
    }
  };

  return (
    <div className="space-y-[21px]">
      <PageHead
        code={`AXIA · DESK · ${variant}`}
        title={d ? `Calls made ${day(d.decision_date)} · ${d.outcome_window}` : "Desk"}
        sub={`Will each Nifty 50 stock beat the Nifty 50 over the ${variant === "H1" ? "next 5 sessions" : "next 4 weeks"}? Deterministic financial models → multi-juror pool (Gemini 3.8 Flash + Decision-1) → sector track record → tier.`}
        right={
          <>
            <button className="btn" disabled={running} onClick={() => start(`/nifty/run?variant=${variant}`)}>
              re-run desk
            </button>
            <button
              className="btn btn-primary"
              disabled={running || !d?.gemini_juror?.configured || variant !== "H1"}
              title={d?.gemini_juror?.configured ? "Score 50 anonymised packets with Gemini 3.8 Flash" : "Set GEMINI_API_KEY in .env"}
              onClick={() => { setErr(null); start("/nifty/gemini/jury?samples=3"); }}
            >
              run juror (3.8-flash)
            </button>
            <button
              className="btn btn-ambient"
              disabled={running || !d?.decision_model?.configured}
              title="Fast calibrated zero-output-token scoring via gemini-decision-1"
              onClick={() => { setErr(null); start("/nifty/gemini/decision"); }}
            >
              run decision-1
            </button>
          </>
        }
      />
      <Err e={error || err} />
      <JobBox job={job} label="desk" />
      {d && (
        <>
          <div className={`axia-enter stagger-1 rounded-[3px] border px-[13px] py-2 text-[12.5px] prose-x ${
            d.skill_claim?.met
              ? "border-up/60 text-up bg-up/5"
              : "border-amber/45 text-amber bg-amber/5"
          }`}>
            {d.skill_claim?.met
              ? "Skill demonstrated under the pre-registered rule. Tiers below may include recommendations."
              : "No demonstrated skill yet under the pre-registered rule (52-week Brier skill > 0 with a 90% interval above 0, and Diebold-Mariano p < 0.025 Bonferroni). The desk therefore withholds recommendations until a sector earns trust."}
            <Link href="/nifty/track" className="ml-2 text-ambient underline hover:text-fg transition-colors">see the evidence →</Link>
          </div>

          <div className="panel axia-enter stagger-2 flex flex-wrap">
            <Stat label="mode" value={<Badge v="LIVE" />} sub={`decided ${day(d.decision_date)}`} />
            {ORDER.map((t) => (
              <Stat
                key={t}
                label={t.replaceAll("_", " ").toLowerCase()}
                value={d.tiers[t] || 0}
                tone={t === "PRESCRIBE" || t === "RECOMMEND" ? "up" : t === "NOT_ADVISED" ? "down" : undefined}
              />
            ))}
            <Stat label="Nifty 50" value={num(ctx.nifty_close, 0)} sub={ctx.nifty_above_200dma ? "above 200-day avg" : "below 200-day avg"} />
            <Stat label="India VIX" value={num(ctx.india_vix, 2)} sub={`Nifty P/E ${num(ctx.nifty_pe, 1)}`} />
            <Stat
              label="Gemini 3.8 juror"
              value={d.gemini_juror?.used ? "in jury" : d.gemini_juror?.configured ? "ready" : "not set"}
              sub={d.gemini_juror?.model}
              tone={d.gemini_juror?.used ? "ambient" : undefined}
            />
            <Stat
              label="Decision-1"
              value={d.decision_model?.used ? "scored" : d.decision_model?.configured ? "ready" : "not set"}
              sub={d.decision_model?.model || "gemini-decision-1"}
              tone={d.decision_model?.used ? "amber" : undefined}
            />
          </div>

          <div className="grid grid-cols-1 xl:grid-cols-golden gap-[21px] items-start">
            <Panel
              className="stagger-3"
              title={<span>Nifty 50 Decision Matrix · {calls.length} calls</span>}
              right={
                <span className="flex flex-wrap items-center gap-2">
                  <input
                    className="input text-[11px] w-40 py-1"
                    placeholder="Filter symbol / sector…"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                  />
                  <select className="input text-[11px] py-1" value={filter} onChange={(e) => setFilter(e.target.value)}>
                    <option value="all">all tiers</option>
                    {ORDER.map((t) => <option key={t} value={t}>{t.replaceAll("_", " ").toLowerCase()}</option>)}
                  </select>
                </span>
              }
              bodyClass="max-h-[72vh] overflow-auto"
            >
              <table className="tbl">
                <thead>
                  <tr>
                    <th>stock</th>
                    <th>sector</th>
                    <th>tier</th>
                    <th className="num">p* beat</th>
                    <th className="num">quant</th>
                    <th className="num">3.8-flash</th>
                    <th className="num">decision-1</th>
                    <th className="num">exp. excess</th>
                    <th className="num">sector C</th>
                    <th>jurors M1–M4</th>
                  </tr>
                </thead>
                <tbody>
                  {calls.map((c: Any, idx: number) => {
                    const isOpen = expanded === c.symbol;
                    return (
                      <Fragment key={c.symbol}>
                        <tr
                          className={`row-click axia-row ${isOpen ? "bg-ink-2/95" : ""}`}
                          style={{ animationDelay: `${Math.min(idx * 12, 240)}ms` }}
                          onClick={() => setExpanded(isOpen ? null : c.symbol)}
                        >
                          <td>
                            <div className="flex items-center gap-1.5">
                              <span className={`text-2xs transition-transform duration-200 ${isOpen ? "rotate-90 text-amber" : "text-fg-dim"}`}>▸</span>
                              <Link className="hover:text-amber font-medium" href={`/nifty/stock/${c.symbol}`} onClick={(e) => e.stopPropagation()}>
                                {c.symbol}
                              </Link>
                            </div>
                            <div className="text-2xs text-fg-dim pl-3.5">{c.name}</div>
                          </td>
                          <td className="text-fg-muted">{c.group}</td>
                          <td><Badge v={c.tier} /></td>
                          <td className={`num font-medium ${c.p_star > 0.5 ? "text-up" : "text-fg-muted"}`}>{num(c.p_star, 3)}</td>
                          <td className="num text-fg-muted">{num(c.p_main, 3)}</td>
                          <td className="num text-syn">{c.p_gemini == null ? "—" : num(c.p_gemini, 3)}</td>
                          <td className="num text-ambient">{c.p_decision == null ? "—" : num(c.p_decision, 3)}</td>
                          <td className="num">{pct(c.mu, 2)}</td>
                          <td className="num">{num(c.sector_C, 2)}</td>
                          <td className="text-2xs whitespace-nowrap">
                            {Object.values(c.jurors).map((p: Any, i) => (
                              <span key={i} className={p > 0.5 ? "text-up" : "text-down"}>{num(p, 2)} </span>
                            ))}
                          </td>
                        </tr>
                        {isOpen && (
                          <tr key={`${c.symbol}-detail`}>
                            <td colSpan={10} className="bg-ink-0/90 border-b border-amber/30 p-[13px]">
                              <div className="axia-drawer grid grid-cols-1 md:grid-cols-2 gap-[13px]">
                                <div>
                                  <div className="text-2xs uppercase tracking-wider text-amber mb-1">Top Quant Drivers (logit)</div>
                                  <div className="text-[12px] text-fg-muted">
                                    {c.top_drivers.map((t: Any) => `${t.feature} ${signed(t.logit_contribution, 2)}`).join(" · ")}
                                  </div>
                                  <div className="text-2xs uppercase tracking-wider text-fg-dim mt-2 mb-0.5">Tier Rationale</div>
                                  <div className="prose-x text-[12px] text-fg-muted">{(c.reasons || []).join("; ")}</div>
                                </div>
                                <div className="flex flex-col justify-between items-start md:items-end gap-2">
                                  <div className="flex flex-wrap gap-2">
                                    <Link href={`/nifty/stock/${c.symbol}`} className="btn btn-primary text-[11px]">open full dossier →</Link>
                                    <Link href={`/nifty/ask?q=${encodeURIComponent(`Why is ${c.symbol} ${c.tier.replaceAll("_", " ")} this week?`)}`} className="btn text-[11px]">
                                      ask Gemini 3.8 →
                                    </Link>
                                  </div>
                                  <div className="text-2xs text-fg-dim">Click row again to collapse</div>
                                </div>
                              </div>
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </Panel>

            <div className="space-y-[21px]">
              <Panel
                ambient
                className="stagger-4"
                title={<span>Gemini 3.1 Pro · Weekly Research Note</span>}
                right={
                  <button className="btn btn-primary text-[11px] py-1" disabled={reportBusy || !d?.gemini_juror?.configured} onClick={generateReport}>
                    {reportBusy ? "synthesizing…" : rep?.report ? "refresh note" : "generate note"}
                  </button>
                }
              >
                {rep?.report ? (
                  <div className="axia-drawer space-y-2">
                    <div className="flex items-center justify-between text-2xs">
                      <span className="text-fg-dim">model: <span className="text-amber">{rep.model}</span></span>
                      {rep.verified ? <Badge v="pass" title="All numbers verified against computed packet" /> : <Badge v="warn" />}
                    </div>
                    <div className="prose-x text-[12.5px] whitespace-pre-wrap text-fg max-h-[360px] overflow-auto pr-1">
                      {rep.report}
                    </div>
                  </div>
                ) : (
                  <div className="prose-x text-[12.5px] text-fg-muted space-y-2">
                    <p>Generate a grounded weekly research note using <span className="text-amber">gemini-3.1-pro-preview</span>. Every numeric value in the output is verified against computed packet metrics.</p>
                    <div className="text-2xs text-fg-dim">Click <b>generate note</b> above to synthesize this week's {variant} briefing.</div>
                  </div>
                )}
              </Panel>

              <Panel className="stagger-5" title="Active Gemini Model Stack">
                <div className="space-y-2 text-[12px]">
                  <div className="flex items-center justify-between border-b border-ink-line/60 pb-1.5">
                    <span className="text-fg-muted">Decision Model (0 output tokens)</span>
                    <span className="text-amber">{models?.decision || "gemini-decision-1"}</span>
                  </div>
                  <div className="flex items-center justify-between border-b border-ink-line/60 pb-1.5">
                    <span className="text-fg-muted">Primary LLM (Juror & Q&A)</span>
                    <span className="text-fg">{models?.llms?.primary || "gemini-3.8-flash"}</span>
                  </div>
                  <div className="flex items-center justify-between border-b border-ink-line/60 pb-1.5">
                    <span className="text-fg-muted">Pro LLM (Weekly Synthesis)</span>
                    <span className="text-fg">{models?.llms?.pro || "gemini-3.1-pro-preview"}</span>
                  </div>
                  <div className="flex items-center justify-between border-b border-ink-line/60 pb-1.5">
                    <span className="text-fg-muted">Fast-Lite (News Claims)</span>
                    <span className="text-fg">{models?.llms?.fast || "gemini-3.5-flash-lite"}</span>
                  </div>
                  <div className="flex items-center justify-between border-b border-ink-line/60 pb-1.5">
                    <span className="text-fg-muted">Research Agent (Web)</span>
                    <span className="text-ambient">{models?.research?.standard || "deep-research-preview-04-2026"}</span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-fg-muted">Embeddings (Memory & Analogues)</span>
                    <span className="text-fg">{models?.embedding?.multimodal || "gemini-embedding-2"}</span>
                  </div>
                </div>
                <div className="mt-3 pt-2 border-t border-ink-line/60 flex flex-wrap gap-2">
                  <Link href="/nifty/ask" className="btn text-[11px]">Ask & Deep Research →</Link>
                  <Link href="/nifty/news" className="btn text-[11px]">News Claims (3.5-lite) →</Link>
                </div>
              </Panel>
            </div>
          </div>

          <div className="text-2xs text-fg-dim pt-1">
            Data: NSE end-of-day files, last session {d.data?.last_session}, version {d.data?.version?.slice(0, 12)}. Generated {d.generated_at?.slice(0, 16)}.
            p* = jury probability (logarithmic pool, weights earned by past Brier scores). Exp. excess = ridge estimate vs Nifty over the window, before costs (round trip ≈ 0.30%). {d.disclaimer}
          </div>
        </>
      )}
      {!d && !error && <div className="text-fg-dim">loading…</div>}
      {error?.includes("No desk run") && (
        <button className="btn btn-primary" onClick={() => post(`/nifty/run?variant=${variant}`).then(() => reload()).catch((e) => setErr(e.message))}>
          build the desk
        </button>
      )}
    </div>
  );
}
