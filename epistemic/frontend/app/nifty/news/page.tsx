"use client";
import Link from "next/link";
import { useMemo, useState } from "react";
import { Bars } from "@/components/charts";
import { Badge, Err, JobBox, PageHead, Panel, Stat } from "@/components/ui";
import { Any, day, pct, useFetch, useJob } from "@/lib/api";

export default function News() {
  const { data, error, loading, reload } = useFetch<Any>("/nifty/news");
  const { data: analysis, reload: reloadAnalysis } = useFetch<Any>("/nifty/news/analyze");
  const { job, start, running } = useJob(() => { reload(); reloadAnalysis(); });
  const [src, setSrc] = useState("all");
  const [sentFilter, setSentFilter] = useState("all");
  const [onlyMatched, setOnlyMatched] = useState(false);

  const feedItems = analysis?.items?.length ? analysis.items : (data?.items || []);
  const items = useMemo(
    () => feedItems.filter((i: Any) =>
      (src === "all" || i.source === src) &&
      (sentFilter === "all" || i.sentiment === sentFilter) &&
      (!onlyMatched || i.symbols?.length)
    ),
    [feedItems, src, sentFilter, onlyMatched]
  );
  const sources = Array.from(new Set(feedItems.map((i: Any) => i.source))) as string[];
  const counts = analysis?.counts;
  const brief = analysis?.brief;
  const claims = analysis?.claims;

  const moodChart = counts ? [
    { mood: "Bullish", count: counts.bullish || 0, color: "#34d399" },
    { mood: "Neutral", count: counts.neutral || 0, color: "#d8a94b" },
    { mood: "Bearish", count: counts.bearish || 0, color: "#f87171" },
    { mood: "Material", count: counts.material || 0, color: "#2dd4bf" },
  ] : [];

  return (
    <div className="space-y-[21px]">
      <PageHead
        code="AXIA · NEWS & MOOD"
        title="Nifty 50 Live News & Catalyst Analysis"
        sub="Live NSE filings, RBI updates, and market headlines scored with Gemini AI."
        right={
          <>
            <button className="btn btn-primary" disabled={running} onClick={() => start("/nifty/news/analyze")}>
              {running ? "analyzing…" : "refresh AI analysis"}
            </button>
            <button className="btn" onClick={() => { reload(); reloadAnalysis(); }}>reload</button>
          </>
        }
      />
      <Err e={error} />
      <JobBox job={job} label="AI news analysis" />

      <div className="panel axia-enter stagger-1 flex flex-wrap">
        <Stat label="items analyzed" value={feedItems.length} />
        <Stat label="positive / bullish" value={counts?.bullish ?? "—"} tone="up" />
        <Stat label="negative / bearish" value={counts?.bearish ?? "—"} tone="down" />
        <Stat label="key catalysts" value={counts?.material ?? "—"} tone="amber" />
        <Stat label="verified claims" value={claims?.quote_verified ?? "—"} tone="ambient" />
      </div>

      {moodChart.length > 0 && (
        <div className="grid grid-cols-1 lg:grid-cols-golden gap-[21px]">
          <Panel ambient className="stagger-2" title="Top Catalysts Highlighted by Gemini">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-[13px]">
              {(brief?.top_catalysts || []).slice(0, 4).map((cat: Any, idx: number) => {
                const bull = cat.direction === "bullish";
                const bear = cat.direction === "bearish";
                return (
                  <div key={idx} className={`border rounded-[4px] p-2.5 ${
                    bull ? "border-up/40 bg-up/5" : bear ? "border-down/40 bg-down/5" : "border-amber/35 bg-amber/5"
                  }`}>
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-display font-semibold text-amber">{cat.symbol_or_macro}</span>
                      <Badge v={bull ? "pass" : bear ? "fail" : "warn"} title={cat.direction} />
                    </div>
                    <div className="prose-x text-[12px] text-fg mt-1">{cat.headline}</div>
                    <div className="prose-x text-[11.5px] text-fg-muted mt-1">{cat.rationale}</div>
                  </div>
                );
              })}
            </div>
          </Panel>
          <Panel className="stagger-3" title="Live News Sentiment Breakdown">
            <Bars data={moodChart} x="mood" y="count" height={200} />
          </Panel>
        </div>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-golden gap-[21px] items-start">
        <Panel
          className="stagger-2"
          title={`Scored Live News Feed · ${items.length} items`}
          right={
            <span className="flex flex-wrap items-center gap-2">
              <select className="input text-[11px] py-1" value={sentFilter} onChange={(e) => setSentFilter(e.target.value)}>
                <option value="all">all sentiment</option>
                <option value="bullish">bullish</option>
                <option value="bearish">bearish</option>
                <option value="neutral">neutral</option>
              </select>
              <select className="input text-[11px] py-1" value={src} onChange={(e) => setSrc(e.target.value)}>
                <option value="all">all sources</option>
                {sources.map((s) => <option key={s}>{s}</option>)}
              </select>
              <label className="text-[11px] text-fg-muted flex items-center gap-1 cursor-pointer">
                <input type="checkbox" checked={onlyMatched} onChange={(e) => setOnlyMatched(e.target.checked)} /> Nifty 50 only
              </label>
              {loading && <span className="text-ambient text-2xs">fetching…</span>}
            </span>
          }
          bodyClass="max-h-[76vh] overflow-auto"
        >
          <table className="tbl">
            <thead>
              <tr>
                <th>date</th>
                <th>source / tier</th>
                <th>AI sentiment</th>
                <th className="num">materiality</th>
                <th>headline</th>
                <th>Nifty 50</th>
              </tr>
            </thead>
            <tbody>
              {items.map((i: Any, k: number) => (
                <tr key={k} className="axia-row">
                  <td className="whitespace-nowrap text-fg-dim">{day(i.published_at)}</td>
                  <td className="whitespace-nowrap">
                    <span className="text-2xs text-fg-muted">{i.tier}</span>
                    <div className="text-2xs text-fg-dim">{i.source}</div>
                  </td>
                  <td className="whitespace-nowrap">
                    {i.sentiment ? (
                      <div className="flex flex-col gap-0.5">
                        <Badge v={i.sentiment === "bullish" ? "pass" : i.sentiment === "bearish" ? "fail" : "warn"} title={`bullish p=${i.bullish_prob}`} />
                        {i.bullish_prob != null && <span className="text-2xs text-fg-dim">{pct(i.bullish_prob, 0)} bull</span>}
                      </div>
                    ) : <span className="text-fg-dim text-2xs">—</span>}
                  </td>
                  <td className={`num ${(i.materiality ?? 0) >= 0.6 ? "text-amber font-medium" : "text-fg-dim"}`}>
                    {i.materiality == null ? "—" : pct(i.materiality, 0)}
                  </td>
                  <td className="prose-x">
                    <a className="hover:text-amber transition-colors" href={i.link} target="_blank" rel="noreferrer">{i.title}</a>
                    {(i.red_flag_terms?.length > 0 || (i.red_flag_prob ?? 0) >= 0.5) && (
                      <div className="text-2xs text-down mt-0.5">
                        red-flag {i.red_flag_prob != null ? `(${pct(i.red_flag_prob, 0)}) ` : ""}{i.red_flag_terms?.join(", ")}
                      </div>
                    )}
                    {i.injection_flags?.length > 0 && (
                      <div className="text-2xs text-down">instruction-like text flagged and neutralised</div>
                    )}
                  </td>
                  <td className="text-2xs">
                    {(i.symbols || []).map((s: string) => (
                      <Link key={s} href={`/nifty/stock/${s}`} className="mr-1.5 text-info hover:text-amber hover:underline">{s}</Link>
                    ))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>

        <div className="space-y-[21px]">
          <Panel ambient className="stagger-3" title={`Gemini 3.1 Pro · Market & Sector Brief`}>
            {brief ? (
              <div className="axia-drawer space-y-3">
                <div className="prose-x text-[12.5px] text-fg">{brief.executive_summary}</div>
                <div className="border-t border-ink-line/60 pt-2">
                  <div className="text-2xs uppercase tracking-wider text-ambient mb-1">Macro / RBI / Government Regime</div>
                  <div className="prose-x text-[12px] text-fg-muted">{brief.macro_regime}</div>
                </div>
                {(brief.sector_impacts || []).length > 0 && (
                  <div className="border-t border-ink-line/60 pt-2 space-y-1.5">
                    <div className="text-2xs uppercase tracking-wider text-amber">Sector Catalyst Radar</div>
                    {brief.sector_impacts.map((sec: Any, idx: number) => (
                      <div key={idx} className="text-[12px] border border-ink-line/60 rounded-[3px] p-2 bg-ink-0/60">
                        <div className="flex items-center justify-between">
                          <span className="font-medium text-fg">{sec.sector}</span>
                          <Badge v={sec.bias === "bullish" ? "pass" : sec.bias === "bearish" ? "fail" : "warn"} title={sec.bias} />
                        </div>
                        <div className="prose-x text-[11.5px] text-fg-muted mt-0.5">{sec.summary}</div>
                      </div>
                    ))}
                  </div>
                )}
                {(brief.risk_alerts || []).length > 0 && (
                  <div className="border-t border-ink-line/60 pt-2">
                    <div className="text-2xs uppercase tracking-wider text-down mb-1">Risk Alerts</div>
                    <ul className="space-y-1 text-[11.5px] text-down/90 list-disc pl-4">
                      {brief.risk_alerts.map((r: string, idx: number) => <li key={idx}>{r}</li>)}
                    </ul>
                  </div>
                )}
              </div>
            ) : (
              <div className="prose-x text-[12.5px] text-fg-muted">
                Click <b>run AI news analysis</b> above to score live filings & headlines with <b>gemini-decision-1</b> and generate a <b>gemini-3.1-pro-preview</b> market brief.
              </div>
            )}
          </Panel>

          {claims?.claims?.length > 0 && (
            <Panel className="stagger-4" title={`Quote-Verified Claims · ${claims.model}`} bodyClass="max-h-[320px] overflow-auto">
              <div className="space-y-2">
                {claims.claims.map((c: Any, idx: number) => (
                  <div key={idx} className="border border-ink-line/60 rounded-[3px] p-2 bg-ink-0/60 text-[11.5px]">
                    <div className="flex items-center justify-between gap-2 mb-1">
                      <span className="flex items-center gap-1.5">
                        <Badge v={c.event_type} />
                        <Badge v={c.direction === "positive" ? "pass" : c.direction === "negative" ? "fail" : "warn"} title={c.direction} />
                      </span>
                      <span className="text-2xs text-info">{(c.symbols || []).join(", ")}</span>
                    </div>
                    <div className="prose-x text-fg">“{c.quote}”</div>
                    <div className="text-2xs text-fg-dim mt-0.5">{c.source} · {c.tier}</div>
                  </div>
                ))}
              </div>
            </Panel>
          )}
        </div>
      </div>
      <div className="text-2xs text-fg-dim">{data?.note}</div>
    </div>
  );
}
