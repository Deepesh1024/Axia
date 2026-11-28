"use client";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { runCommand } from "@/components/CommandBar";
import { Card, CardLabel, NewsCard, SimulationCard, VerdictCard } from "@/components/cards";
import { Err, GeminiLogo, ProseBlock } from "@/components/ui";
import { Any, day, num, post, useFetch, useVariant } from "@/lib/api";

const HOLD_KEY = "axia.holdings";
const sp = (x: number | null | undefined, d = 1) => (x == null || !isFinite(x) ? "—" : `${x >= 0 ? "+" : ""}${(x * 100).toFixed(d)}%`);

function readHoldings(): Any[] {
  try { return JSON.parse(localStorage.getItem(HOLD_KEY) || "[]"); } catch { return []; }
}

export default function Today() {
  const [variant] = useVariant();
  const { data: d, error } = useFetch<Any>(`/nifty/desk?variant=${variant}`, [variant]);
  const { data: rep } = useFetch<Any>(`/nifty/gemini/report?variant=${variant}`, [variant]);
  const { data: recap } = useFetch<Any>("/nifty/recap");
  const [holdings, setHoldings] = useState<Any[]>([]);
  const [sim, setSim] = useState<Any>(null);
  const [simKind, setSimKind] = useState("forward_range");
  const [simErr, setSimErr] = useState<string | null>(null);
  const [noteOpen, setNoteOpen] = useState(false);

  useEffect(() => {
    setHoldings(readHoldings());
    const h = () => setHoldings(readHoldings());
    window.addEventListener("axia:holdings", h);
    return () => window.removeEventListener("axia:holdings", h);
  }, []);

  const simulate = useCallback(async (kind: string) => {
    if (!holdings.length) return;
    setSimKind(kind);
    setSimErr(null);
    try {
      setSim(await post("/nifty/simulate", { holdings, kind, horizon_weeks: 4, months: 6, nifty_move_pct: -5 }));
    } catch (e) { setSimErr((e as Error).message); }
  }, [holdings]);
  useEffect(() => { if (holdings.length) simulate("forward_range"); }, [holdings, simulate]);

  const movers = useMemo(() => {
    const c = [...(d?.calls || [])].filter((x: Any) => x.rev_1w != null).sort((a: Any, b: Any) => b.rev_1w - a.rev_1w);
    return { up: c.slice(0, 3), down: c.slice(-3).reverse() };
  }, [d]);
  const sectors = useMemo(() => {
    const b: Record<string, number[]> = {};
    for (const c of d?.calls || []) if (c.mom_3m != null) (b[c.group] ||= []).push(c.mom_3m);
    const rows = Object.entries(b).map(([g, v]) => ({ g, m: v.reduce((a, x) => a + x, 0) / v.length })).sort((a, b2) => b2.m - a.m);
    return { top: rows.slice(0, 3), bottom: rows.slice(-2).reverse() };
  }, [d]);
  const ctx = d?.market_context || {};
  const noteParas = (rep?.report || "").split(/\n\s*\n/);

  return (
    <div className="space-y-[21px]">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <div className="flex items-center gap-2 text-2xs uppercase tracking-[0.22em] text-ambient"><GeminiLogo size={14} /> AXIA · Nifty 50 · {day(d?.decision_date)}</div>
          <h1 className="text-[24px] font-display font-semibold text-fg mt-0.5">Today</h1>
          <p className="prose-x text-[13px] text-fg-muted">What matters this week, in a few cards. Ask Gemini anything in the bar below.</p>
        </div>
        {recap?.ready && <Link href="/nifty/recap" className="btn btn-primary">▶ Watch this week&apos;s 2-minute recap</Link>}
      </div>
      <Err e={error} />

      {d && (
        <>
          <div className="grid grid-cols-1 lg:grid-cols-golden gap-[13px]">
            <VerdictCard v={d.verdict} window={d.outcome_window} />
            <Card>
              <CardLabel>Market</CardLabel>
              <div className="text-[20px] tabular-nums font-display text-fg">Nifty 50 · {num(ctx.nifty_close, 0)}</div>
              <div className="prose-x text-[13px] text-fg-muted mt-1">
                {ctx.nifty_above_200dma ? "Still in a long-term uptrend (above its 200-day average)." : "Below its 200-day average: the long-term trend has weakened."}{" "}
                Fear gauge (India VIX) at {num(ctx.india_vix, 1)}: {ctx.india_vix < 14 ? "calm" : ctx.india_vix < 20 ? "normal" : "nervous"}.
              </div>
            </Card>
          </div>

          <div className="flex flex-wrap gap-1.5">
            <span className="text-2xs text-fg-dim self-center mr-1">Try asking Gemini:</span>
            {["Anything in the news I should read?", "Simulate 40% Infosys, 30% ITC and 30% SBI for a month", "What if the Nifty falls 5%?",
              "Compare HDFC Bank and ICICI Bank", "Switch to the 4-week view"].map((t) => (
              <button key={t} onClick={() => runCommand(t)} className="text-[11.5px] border border-ink-line hover:border-amber hover:text-amber rounded-full px-2.5 py-1 text-fg-muted">{t}</button>
            ))}
          </div>

          <div>
            <div className="text-2xs uppercase tracking-[0.16em] text-fg-dim mb-2">Worth reading</div>
            {d.attention?.length ? (
              <div className="grid grid-cols-1 md:grid-cols-3 gap-[13px]">{d.attention.map((a: Any, i: number) => <NewsCard key={i} a={a} />)}</div>
            ) : <Card><div className="prose-x text-[13px] text-fg-muted">Nothing alarming in the news about Nifty 50 companies right now.</div></Card>}
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-golden gap-[13px] items-start">
            {holdings.length ? (
              <div className="space-y-2">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-2xs uppercase tracking-[0.16em] text-fg-dim mr-1">Your mix</span>
                  {[["forward_range", "next month's range"], ["backtest", "last 6 months"], ["shock", "if Nifty falls 5%"]].map(([k, l]) => (
                    <button key={k} onClick={() => simulate(k)} className={`text-[11px] rounded-full px-2.5 py-0.5 border ${simKind === k ? "border-ambient text-ambient" : "border-ink-line text-fg-muted hover:text-fg"}`}>{l}</button>
                  ))}
                </div>
                <Err e={simErr} />
                {sim ? <SimulationCard r={sim} /> : <Card><div className="text-ambient text-[13px] animate-pulse">simulating…</div></Card>}
              </div>
            ) : (
              <Card tone="ambient">
                <CardLabel>Your mix</CardLabel>
                <div className="text-[16px] text-fg">Tell Gemini what you own</div>
                <div className="prose-x text-[13px] text-fg-muted mt-1">Say or type something like “Simulate 40% Infosys, 30% ITC and 30% SBI”. AXIA will remember it and show how it could move, how it did, and what a market fall would do.</div>
                <button className="btn btn-ambient mt-2" onClick={() => runCommand("Simulate 40% Infosys, 30% ITC and 30% SBI for a month")}>try an example</button>
              </Card>
            )}
            <div className="space-y-[13px]">
              <Card>
                <CardLabel>This week&apos;s biggest moves</CardLabel>
                {[...movers.up, ...movers.down].map((c: Any) => (
                  <Link key={c.symbol} href={`/nifty/stock/${c.symbol}`} className="flex justify-between text-[13px] py-0.5 hover:text-amber">
                    <span className="text-fg">{c.symbol} <span className="text-fg-dim text-2xs">{c.group}</span></span>
                    <span className={c.rev_1w >= 0 ? "text-up" : "text-down"}>{sp(c.rev_1w)}</span>
                  </Link>
                ))}
              </Card>
              <Card>
                <CardLabel>Sectors over 3 months</CardLabel>
                <div className="prose-x text-[13px] text-fg-muted">
                  Leading: {sectors.top.map((s) => `${s.g} (${sp(s.m, 0)})`).join(", ")}.<br />
                  Lagging: {sectors.bottom.map((s) => `${s.g} (${sp(s.m, 0)})`).join(", ")}.
                </div>
              </Card>
            </div>
          </div>

          {rep?.report && (
            <Card>
              <div className="flex items-center justify-between">
                <CardLabel>Weekly note · written by Gemini from AXIA&apos;s numbers{rep.verified ? " · numbers verified" : ""}</CardLabel>
                <button className="text-2xs text-ambient hover:underline" onClick={() => setNoteOpen(!noteOpen)}>{noteOpen ? "show less" : "read all"}</button>
              </div>
              <ProseBlock text={noteOpen ? rep.report : noteParas.slice(0, 2).join("\n\n")} />
            </Card>
          )}

          <Link href="/nifty/stocks" className="block">
            <Card className="hover:border-amber transition-colors">
              <div className="flex items-center justify-between">
                <div><CardLabel>All 50 stocks</CardLabel><div className="text-[13px] text-fg-muted">Prices, weekly moves, AXIA&apos;s call and news for every Nifty 50 company.</div></div>
                <span className="text-amber">→</span>
              </div>
            </Card>
          </Link>
        </>
      )}
    </div>
  );
}
