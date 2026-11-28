"use client";
import Link from "next/link";
import { Fragment, useMemo, useState } from "react";
import { Bars } from "@/components/charts";
import { Badge, Err, GeminiLogo, JobBox, Panel, ProseBlock, Stat } from "@/components/ui";
import { Any, day, num, pct, post, useFetch, useJob, useVariant } from "@/lib/api";

export default function AllStocks() {
  const [variant] = useVariant();
  const { data: d, error, reload } = useFetch<Any>(`/nifty/desk?variant=${variant}`, [variant]);
  const { data: rep, reload: reloadRep } = useFetch<Any>(`/nifty/gemini/report?variant=${variant}`, [variant]);
  const { data: recap } = useFetch<Any>("/nifty/recap");
  const { job, start, running } = useJob(() => reload());
  const [viewMode, setViewMode] = useState<"all" | "news" | "gainers">("all");
  const [query, setQuery] = useState("");
  const [expanded, setExpanded] = useState<string | null>(null);
  const [reportBusy, setReportBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const calls = useMemo(() => {
    const q = query.trim().toUpperCase();
    let list = (d?.calls || []).filter((c: Any) =>
      (viewMode !== "news" || Boolean(c.news)) &&
      (!q || c.symbol.includes(q) || c.name.toUpperCase().includes(q) || c.group.toUpperCase().includes(q))
    );
    if (viewMode === "gainers") {
      list = [...list].sort((a: Any, b: Any) => (b.rev_1w ?? -9) - (a.rev_1w ?? -9));
    }
    return list;
  }, [d, viewMode, query]);

  const moversChart = useMemo(() => {
    const sorted = [...(d?.calls || [])].filter((c: Any) => c.rev_1w != null).sort((a: Any, b: Any) => b.rev_1w - a.rev_1w);
    return [...sorted.slice(0, 4), ...sorted.slice(-4)].map((c: Any) => ({
      name: c.symbol,
      pct1w: Number((c.rev_1w * 100).toFixed(2)),
    }));
  }, [d]);

  const sectorChart = useMemo(() => {
    const buckets: Record<string, number[]> = {};
    for (const c of d?.calls || []) {
      if (c.mom_3m != null) (buckets[c.group] ||= []).push(c.mom_3m * 100);
    }
    return Object.entries(buckets)
      .map(([g, vals]) => ({
        sector: g.length > 10 ? g.slice(0, 10) : g,
        mom3m: Number((vals.reduce((a, b) => a + b, 0) / vals.length).toFixed(2)),
      }))
      .sort((a, b) => b.mom3m - a.mom3m)
      .slice(0, 8);
  }, [d]);

  const inTheNews = useMemo(
    () => (d?.calls || []).filter((c: Any) => c.news).sort((a: Any, b: Any) => (b.news?.avg_bullish || 0) - (a.news?.avg_bullish || 0)).slice(0, 6),
    [d]
  );

  const ctx = d?.market_context || {};
  const na = d?.news_analysis;
  const brief = na?.brief;
  const topWinner = moversChart[0];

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
      {/* Opening Gemini Identity Hero */}
      <div className="panel panel-ambient axia-enter p-[21px] relative overflow-hidden">
        <div className="absolute inset-0 pointer-events-none bg-[radial-gradient(ellipse_60%_80%_at_90%_20%,rgba(216,169,75,0.10),transparent_60%)]" />
        <div className="relative flex flex-wrap items-center justify-between gap-[21px]">
          <div className="flex items-center gap-4">
            <div className="w-12 h-12 rounded-[6px] border border-ambient/40 bg-ink-0/90 flex items-center justify-center shadow-[0_0_24px_-6px_rgba(45,212,191,0.5)]">
              <GeminiLogo size={30} />
            </div>
            <div>
              <div className="flex items-center gap-2 text-2xs uppercase tracking-[0.22em] text-ambient">
                <span>Powered by Gemini</span>
                <span className="text-fg-dim">·</span>
                <span>Nifty 50 · {day(d?.decision_date)}</span>
              </div>
              <h1 className="text-[24px] leading-[1.2] font-display font-semibold text-fg mt-0.5">
                All 50 stocks <span className="text-amber font-normal">· the detailed view</span>
              </h1>
              <p className="prose-x text-[13px] text-fg-muted mt-0.5">
                Clear prices, visual market trends, live news mood, and grounded AI insights across India&apos;s top 50 companies.
              </p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Link href="/nifty/recap" className="btn btn-primary">
              {recap?.ready ? "▶ Watch 1-Week Recap Video" : "⏳ 1-Week Recap Video"}
            </Link>
            <Link href="/nifty/news" className="btn btn-ambient">News &amp; Catalysts →</Link>
            <Link href="/nifty/ask" className="btn">Ask AXIA →</Link>
          </div>
        </div>
      </div>

      <Err e={error || err} />
      <JobBox job={job} label="update" />

      {d && (
        <>
          <div className="grid grid-cols-1 lg:grid-cols-golden gap-[21px] axia-enter">
            <Panel title={`This week · ${d.outcome_window}`}>
              <div className="flex items-start gap-3">
                <span className={`mt-1 h-2.5 w-2.5 rounded-full shrink-0 ${d.verdict?.actionable_calls ? "bg-amber" : "bg-up"}`} />
                <div>
                  <div className="text-[18px] font-display font-semibold text-fg">{d.verdict?.headline}</div>
                  <div className="prose-x text-[13px] text-fg-muted mt-1 max-w-2xl">{d.verdict?.why}</div>
                  <Link href="/nifty/track" className="text-2xs text-ambient hover:underline mt-2 inline-block">how we know →</Link>
                </div>
              </div>
            </Panel>
            <Panel title={`Worth reading · ${d.attention?.length || 0}`} right={<Link href="/nifty/news" className="text-2xs text-ambient hover:underline">all news →</Link>}>
              {d.attention?.length ? (
                <ul className="space-y-2">
                  {d.attention.map((a: Any, i: number) => (
                    <li key={i} className="text-[12.5px]">
                      <div className="flex items-baseline gap-2">
                        <span className="text-amber font-medium shrink-0">{a.symbols.join(", ")}</span>
                        <a href={a.link} target="_blank" rel="noreferrer" className="prose-x text-fg hover:text-amber line-clamp-2">{a.headline}</a>
                      </div>
                      <div className="text-2xs text-fg-dim pl-0.5">
                        {a.why} · {a.tier?.startsWith("T1") ? "official filing" : a.reported_by > 1 ? `reported by ${a.reported_by} sources` : "one source so far"}
                      </div>
                    </li>
                  ))}
                </ul>
              ) : <div className="prose-x text-[12.5px] text-fg-muted">Nothing alarming in the news about Nifty 50 companies right now.</div>}
            </Panel>
          </div>

          <div className="panel axia-enter stagger-1 flex flex-wrap">
            <Stat label="Nifty 50" value={num(ctx.nifty_close, 0)} sub={ctx.nifty_above_200dma ? "Healthy · above 200-day avg" : "Below 200-day avg"} tone={ctx.nifty_above_200dma ? "up" : "amber"} />
            <Stat label="India VIX" value={num(ctx.india_vix, 2)} sub={`Market P/E ${num(ctx.nifty_pe, 1)}`} />
            <Stat label="Top 1W Gainer" value={topWinner ? `${topWinner.name} +${topWinner.pct1w}%` : "—"} tone="up" sub="Past 5 sessions" />
            <Stat
              label="News Mood"
              value={na?.used ? `${na.counts?.bullish ?? 0} positive · ${na.counts?.material ?? 0} key` : "Ready"}
              sub={`${na?.counts?.analyzed ?? 0} headlines scored`}
              tone="ambient"
            />
            <Stat label="Calls to act on" value={d.verdict?.actionable_calls ?? 0} sub="only where AXIA's record is proven" tone={d.verdict?.actionable_calls ? "amber" : undefined} />
          </div>

          {/* 3-Card Visual Charts & Highlights Row */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-[21px]">
            <Panel className="stagger-2" title="This Week's Movers (1W %)">
              <Bars data={moversChart} x="name" y="pct1w" fmt={(v) => `${v > 0 ? "+" : ""}${v.toFixed(1)}%`} signedColor height={190} />
            </Panel>
            <Panel className="stagger-3" title="Sector 3-Month Trend (%)">
              <Bars data={sectorChart} x="sector" y="mom3m" fmt={(v) => `${v > 0 ? "+" : ""}${v.toFixed(1)}%`} signedColor height={190} />
            </Panel>
            <Panel ambient className="stagger-4" title="Gemini's read of the news (interpretation)" right={<Link href="/nifty/news" className="text-2xs text-ambient hover:underline">all news →</Link>}>
              {brief ? (
                <div className="space-y-2 text-[12px]">
                  <p className="prose-x text-fg leading-[1.5]">{brief.executive_summary}</p>
                  <div className="pt-1 border-t border-ink-line/60 text-2xs text-amber">{brief.macro_regime}</div>
                </div>
              ) : (
                <div className="space-y-2">
                  <p className="prose-x text-[12px] text-fg-muted">Run live news analysis to see today&apos;s positive catalysts and sector mood.</p>
                  <button className="btn btn-ambient" disabled={running} onClick={() => start("/nifty/news/analyze")}>analyze news</button>
                </div>
              )}
            </Panel>
          </div>

          {inTheNews.length > 0 && (
            <Panel
              className="stagger-4"
              title={`Stocks in the News Today (${inTheNews.length})`}
              right={<Link href="/nifty/news" className="text-2xs text-ambient hover:underline">full news feed →</Link>}
            >
              <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-[13px]">
                {inTheNews.map((c: Any) => {
                  const bull = c.news?.sentiment === "bullish";
                  const bear = c.news?.sentiment === "bearish";
                  return (
                    <Link
                      key={c.symbol}
                      href={`/nifty/stock/${c.symbol}`}
                      className={`group border rounded-[4px] p-2.5 transition-all duration-200 hover:-translate-y-[2px] active:scale-[0.985] ${
                        bull ? "border-up/45 bg-up/5 hover:border-up" :
                        bear ? "border-down/40 bg-down/5 hover:border-down" :
                        "border-amber/35 bg-amber/5 hover:border-amber"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-display font-semibold text-fg group-hover:text-amber transition-colors">
                          {c.symbol} <span className="text-2xs font-mono text-fg-dim font-normal">₹{c.close?.toLocaleString("en-IN", { maximumFractionDigits: 1 })}</span>
                        </span>
                        <span className={`text-[10px] uppercase px-1.5 py-0.5 rounded-[2px] font-medium ${
                          bull ? "bg-up/20 text-up" : bear ? "bg-down/20 text-down" : "bg-amber/20 text-amber"
                        }`}>
                          {c.news.sentiment}
                        </span>
                      </div>
                      <div className="prose-x text-[12px] text-fg-muted mt-1 line-clamp-2">{c.news.top_headline}</div>
                    </Link>
                  );
                })}
              </div>
            </Panel>
          )}

          <div className="grid grid-cols-1 xl:grid-cols-golden gap-[21px] items-start">
            <Panel
              className="stagger-5"
              title={<span>Nifty 50 Companies · {calls.length}</span>}
              right={
                <span className="flex flex-wrap items-center gap-1.5">
                  <button type="button" onClick={() => setViewMode("all")} className={`btn py-1 text-[10.5px] ${viewMode === "all" ? "btn-primary" : ""}`}>All 50</button>
                  <button type="button" onClick={() => setViewMode("gainers")} className={`btn py-1 text-[10.5px] ${viewMode === "gainers" ? "btn-primary" : ""}`}>Top 1W Movers</button>
                  <button type="button" onClick={() => setViewMode("news")} className={`btn py-1 text-[10.5px] ${viewMode === "news" ? "btn-ambient" : ""}`}>In News ({(d?.calls || []).filter((x: Any) => x.news).length})</button>
                  <input
                    className="input text-[11px] w-36 py-1"
                    placeholder="Search stock…"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                  />
                </span>
              }
              bodyClass="max-h-[70vh] overflow-auto"
            >
              <table className="tbl">
                <thead>
                  <tr>
                    <th>company</th>
                    <th>sector</th>
                    <th className="num">price ₹</th>
                    <th className="num">1W %</th>
                    <th className="num">3M %</th>
                    <th>AXIA&apos;s call</th>
                    <th>news</th>
                  </tr>
                </thead>
                <tbody>
                  {calls.map((c: Any, idx: number) => {
                    const isOpen = expanded === c.symbol;
                    const rowCls = c.news?.sentiment === "bullish"
                      ? "row-news-bull"
                      : c.news?.sentiment === "bearish"
                        ? "row-news-bear"
                        : c.news
                          ? "row-news-neutral"
                          : "";
                    return (
                      <Fragment key={c.symbol}>
                        <tr
                          className={`row-click axia-row ${rowCls} ${isOpen ? "bg-ink-2/95" : ""}`}
                          style={{ animationDelay: `${Math.min(idx * 8, 200)}ms` }}
                          onClick={() => setExpanded(isOpen ? null : c.symbol)}
                        >
                          <td>
                            <div className="flex items-center gap-1.5">
                              <span className={`text-2xs transition-transform duration-200 ${isOpen ? "rotate-90 text-amber" : "text-fg-dim"}`}>▸</span>
                              <Link className="hover:text-amber font-medium text-fg" href={`/nifty/stock/${c.symbol}`} onClick={(e) => e.stopPropagation()}>
                                {c.symbol}
                              </Link>
                            </div>
                            <div className="text-2xs text-fg-dim pl-3.5 truncate max-w-[140px]">{c.name}</div>
                          </td>
                          <td className="text-fg-muted text-[11px]">{c.group}</td>
                          <td className="num text-fg font-medium">{c.close == null ? "—" : c.close.toLocaleString("en-IN", { maximumFractionDigits: 1 })}</td>
                          <td className={`num ${(c.rev_1w ?? 0) >= 0 ? "text-up" : "text-down"}`}>{pct(c.rev_1w, 1)}</td>
                          <td className={`num ${(c.mom_3m ?? 0) >= 0 ? "text-up" : "text-down"}`}>{pct(c.mom_3m, 1)}</td>
                          <td title={`${c.view_plain}. ${c.track_plain}.`}>
                            <span className={`text-[11.5px] ${c.tier === "INSUFFICIENT_EVIDENCE" || c.tier === "NEUTRAL" ? "text-fg-muted" :
                              c.tier === "NOT_ADVISED" ? "text-down" : "text-up"}`}>{c.call_plain}</span>
                            {c.red_flag && <span className="ml-1.5 text-2xs text-down">· news to read</span>}
                          </td>
                          <td>
                            {c.news ? (
                              <span
                                title={c.news.top_headline}
                                className={`inline-flex items-center gap-1 text-[10px] font-medium border px-1.5 py-0.5 rounded-[3px] whitespace-nowrap ${
                                  c.news.sentiment === "bullish" ? "text-up bg-up/15 border-up/50" :
                                  c.news.sentiment === "bearish" ? "text-down bg-down/15 border-down/50" :
                                  "text-amber bg-amber/15 border-amber/40"
                                }`}
                              >
                                {c.news.sentiment === "bullish" ? "▲" : c.news.sentiment === "bearish" ? "▼" : "●"} {c.news.count} {c.news.sentiment}
                              </span>
                            ) : <span className="text-fg-dim text-2xs">—</span>}
                          </td>
                        </tr>
                        <tr>
                          <td colSpan={7} className="!p-0 border-0">
                            <div className={`drawer-grid ${isOpen ? "open" : ""}`}>
                              <div className="drawer-inner">
                                {isOpen && (
                                  <div className="bg-ink-0/95 border-b border-amber/35 p-[13px] flex flex-wrap items-center justify-between gap-3">
                                    <div className="space-y-1 max-w-xl">
                                      <div className="text-[12.5px] text-fg">{c.view_plain}.</div>
                                      <div className="text-[12px] text-fg-muted">{c.track_plain}{c.drivers_plain?.length ? ` · ${c.drivers_plain.join(" · ")}` : ""}</div>
                                      {variant === "H1" && (c.p_gemini != null || c.p_decision != null) && (
                                        <div className="text-2xs text-fg-dim">On trial, not yet scored: Gemini juror {c.p_gemini != null ? pct(c.p_gemini, 0) : "—"} · Decision-1 {c.p_decision != null ? pct(c.p_decision, 0) : "—"}</div>
                                      )}
                                      {c.news?.top_headline && (
                                        <div className="prose-x text-[12px] text-ambient">Latest news: {c.news.top_headline}</div>
                                      )}
                                    </div>
                                    <div className="flex gap-2">
                                      <Link href={`/nifty/stock/${c.symbol}`} className="btn btn-primary text-[11px]">open full chart &amp; memo →</Link>
                                      <Link href={`/nifty/ask?q=${encodeURIComponent(`Tell me about ${c.symbol} this week`)}`} className="btn text-[11px]">ask AXIA →</Link>
                                    </div>
                                  </div>
                                )}
                              </div>
                            </div>
                          </td>
                        </tr>
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </Panel>

            <Panel
              ambient
              className="stagger-5"
              title="AXIA Weekly Summary"
              right={
                <button className="btn btn-primary text-[11px] py-1" disabled={reportBusy || !d?.gemini_juror?.configured} onClick={generateReport}>
                  {reportBusy ? "writing…" : rep?.report ? "refresh" : "generate"}
                </button>
              }
            >
              {rep?.report ? (
                <div className="axia-drawer space-y-2 max-h-[540px] overflow-auto pr-1">
                  <div className="flex items-center justify-between text-2xs">
                    <span className="text-fg-dim">by {rep.model}</span>
                    {rep.verified ? <Badge v="pass" title="Numbers verified" /> : <Badge v="warn" />}
                  </div>
                  <ProseBlock text={rep.report} />
                </div>
              ) : (
                <div className="prose-x text-[12.5px] text-fg-muted">
                  Click <b>generate</b> for a plain-English weekly summary of the Nifty 50 desk.
                </div>
              )}
            </Panel>
          </div>
        </>
      )}
      {!d && !error && <div className="text-fg-dim">loading…</div>}
    </div>
  );
}
