"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { Lines } from "@/components/charts";
import { Badge, Err, JobBox, LedgerLink, PageHead, Panel, Stat, SynBanner, Tabs } from "@/components/ui";
import { Any, api, day, num, pct, post, SYN, useDataset, useFetch, useJob, usd } from "@/lib/api";

const DEFAULT = {
  name: "inventory-build long/short", signal: "inv_minus_rev_growth", direction: "long_short", quantile: 0.8, holding_days: 63,
  delay_days: 0, order_type: "market", limit_offset_bps: 25, position_weight: 0.04, max_position_weight: 0.08, max_gross_exposure: 1.0,
  max_positions: 30, fees_bps: 5, slippage_bps: 10, borrow_bps_annual: 50, participation_rate: 0.05, max_fill_days: 3, initial_capital: 1000000,
};

function Sim() {
  const sp = useSearchParams();
  const router = useRouter();
  const id = sp.get("id");
  const [ds] = useDataset();
  const [mode, setMode] = useState("backtest");
  const [spec, setSpec] = useState<Any>(DEFAULT);
  const [entry, setEntry] = useState<Any>(null);
  const [err, setErr] = useState<string | null>(null);
  const { data: bts, reload } = useFetch<Any[]>("/ledger?kind=backtest");
  const { job, start, running } = useJob((j) => {
    if (j.status === "done") {
      if (j.result?.entry_id) { reload(); router.push(`/simulator?id=${j.result.entry_id}`); }
      else if (j.result?.reason) setErr(j.result.reason);
    }
  });
  useEffect(() => {
    const from = sp.get("from");
    if (from) try { setSpec({ ...DEFAULT, ...JSON.parse(from) }); } catch {}
  }, [sp]);
  useEffect(() => { if (id) api(`/ledger/${id}`).then(setEntry).catch((e) => setErr(e.message)); }, [id]);
  const set = (k: string, v: Any) => setSpec({ ...spec, [k]: v });
  const field = (k: string, type: "num" | "sel" = "num", opts: string[] = []) => (
    <label key={k} className="flex flex-col text-2xs text-fg-dim uppercase tracking-wider">{k.replaceAll("_", " ")}
      {type === "sel" ? <select className="input mt-0.5 normal-case" value={spec[k]} onChange={(e) => set(k, e.target.value)}>{opts.map((o) => <option key={o}>{o}</option>)}</select>
        : <input className="input mt-0.5" type="number" step="any" value={spec[k]} onChange={(e) => set(k, parseFloat(e.target.value))} />}
    </label>
  );
  const r = entry?.payload;
  return (
    <div className="space-y-3">
      <PageHead code="F7 · STRATEGY SIMULATOR" title="Paper portfolios"
        sub="Backtests (historical, hypothetical) and forward paper trading are kept strictly separate. There is no brokerage connection and no real money anywhere in this system." />
      <Tabs tabs={["backtest", "forward paper trading"]} value={mode} onChange={setMode} />
      <Err e={err} />
      {mode === "backtest" && (
        <div className="grid grid-cols-1 xl:grid-cols-[380px_1fr] gap-3">
          <div className="space-y-3">
            <Panel title="Strategy spec" right={<Badge v="BACKTEST" />}>
              <div className="grid grid-cols-2 gap-2">
                <label className="col-span-2 flex flex-col text-2xs text-fg-dim uppercase">name<input className="input mt-0.5 normal-case" value={spec.name} onChange={(e) => set("name", e.target.value)} /></label>
                {field("direction", "sel", ["long_short", "short_high", "long_low"])}
                {field("order_type", "sel", ["market", "limit"])}
                {["quantile", "holding_days", "delay_days", "position_weight", "max_position_weight", "max_gross_exposure", "max_positions",
                  "fees_bps", "slippage_bps", "borrow_bps_annual", "participation_rate", "max_fill_days", "limit_offset_bps", "initial_capital"].map((k) => field(k))}
              </div>
              <div className="mt-2 text-2xs text-fg-dim">dataset: {ds} · signal: {spec.signal}</div>
              <button className="btn btn-primary mt-2 w-full justify-center" disabled={running}
                onClick={() => { setErr(null); start("/simulations/backtest", { spec: { ...spec, dataset: ds }, parent_ids: [] }); }}>Run backtest</button>
              {ds !== SYN && <div className="text-2xs text-amber mt-1">The real dataset has no licensed prices, so the backtest will refuse. Switch to the synthetic dataset for a labelled demo.</div>}
              <div className="mt-2"><JobBox job={job} label="backtest" /></div>
            </Panel>
            <Panel title="Saved backtests" bodyClass="max-h-[300px] overflow-auto">
              {(bts || []).map((b) => <Link key={b.entry_id} href={`/simulator?id=${b.entry_id}`} className="block py-1 border-b border-ink-line/60 hover:bg-ink-2"><span className="text-info">{b.entry_id}</span> <span className="text-fg-muted">{b.title}</span></Link>)}
            </Panel>
          </div>
          <div className="space-y-3 min-w-0">
            {!r && <div className="text-fg-dim">Run or open a backtest.</div>}
            {r && (
              <>
                <SynBanner show={r.is_synthetic} />
                <Panel title={<span><LedgerLink id={entry.entry_id} /> · {r.spec.name} · {r.spec.dataset}</span>} right={<Badge v={r.mode} />} bodyClass="">
                  <div className="flex flex-wrap">
                    <Stat label="total return" value={pct(r.metrics.total_return)} tone={r.metrics.total_return >= 0 ? "up" : "down"} />
                    <Stat label="ann. return" value={pct(r.metrics.annualized_return)} />
                    <Stat label="ann. vol" value={pct(r.metrics.annualized_volatility)} />
                    <Stat label="sharpe" value={num(r.metrics.sharpe, 2)} sub={r.metrics.sharpe_ci90_block_bootstrap ? `90% [${num(r.metrics.sharpe_ci90_block_bootstrap[0], 2)}, ${num(r.metrics.sharpe_ci90_block_bootstrap[1], 2)}]` : ""} />
                    <Stat label="sortino" value={num(r.metrics.sortino, 2)} />
                    <Stat label="max drawdown" value={pct(r.metrics.max_drawdown)} tone="down" />
                    <Stat label="turnover / yr" value={num(r.metrics.turnover_annual, 2)} />
                    <Stat label="excess vs bench" value={pct(r.metrics.excess_return_ann_vs_benchmark)} sub={`TE ${pct(r.metrics.tracking_error)}`} />
                    <Stat label="win rate" value={pct(r.metrics.win_rate, 0)} sub={`${r.metrics.n_trades} trades`} />
                    <Stat label="profit factor" value={num(r.metrics.profit_factor, 2)} />
                    <Stat label="gross / net exp" value={`${num(r.metrics.avg_gross_exposure, 2)} / ${num(r.metrics.avg_net_exposure, 2)}`} />
                  </div>
                </Panel>
                <Panel title="Equity vs equal-weighted universe benchmark">
                  <Lines data={r.equity_curve} x="date" ys={["equity", "benchmark"]} zero={false} fmt={(v) => usd(v)} height={260} />
                </Panel>
                <div className="grid grid-cols-1 xl:grid-cols-2 gap-3">
                  <Panel title="Attribution (P&L by name)" bodyClass="">
                    <table className="tbl"><tbody>
                      {[...r.metrics.attribution_top, ...r.metrics.attribution_bottom].map(([k, v]: Any, i: number) => <tr key={i}><td>{k}</td><td className={`num ${v >= 0 ? "text-up" : "text-down"}`}>{usd(v)}</td></tr>)}
                    </tbody></table>
                    <div className="p-2 text-2xs text-fg-dim">Share of positive P&L from the top 3 names: {pct(r.metrics.pnl_share_top3_names, 0)}</div>
                  </Panel>
                  <Panel title="Execution log">
                    <div className="text-[12px] mb-1">{r.n_signal_events} signal events · {r.n_fills} fills · rejections {Object.entries(r.rejections).map(([k, v]) => `${k} ${v}`).join(", ")}</div>
                    <div className="max-h-[220px] overflow-auto">
                      <table className="tbl"><tbody>{r.fills_sample.slice(0, 80).map((f: Any, i: number) => (
                        <tr key={i}><td>{f.date}</td><td>{f.key}</td><td className={f.side === "BUY" ? "text-up" : "text-down"}>{f.side}</td><td className="num">{f.qty}</td><td className="num">{f.price}</td><td className="text-fg-dim">{f.purpose}{f.partial ? " · partial" : ""}</td></tr>
                      ))}</tbody></table>
                    </div>
                  </Panel>
                </div>
                <Panel title="Assumptions & warnings">
                  <pre className="whitespace-pre-wrap text-[11.5px] text-fg-muted">{r.assumptions}</pre>
                  <ul className="list-disc pl-5 text-amber prose-x mt-2">{r.warnings.map((w: string) => <li key={w}>{w}</li>)}</ul>
                  <div className="text-2xs text-fg-dim mt-1">{Object.entries(r.metrics.methods).map(([k, v]) => `${k}: ${v}`).join(" · ")}</div>
                </Panel>
              </>
            )}
          </div>
        </div>
      )}
      {mode === "forward paper trading" && <Forward ds={ds} />}
    </div>
  );
}

function Forward({ ds }: { ds: string }) {
  const { data: accts, reload } = useFetch<Any[]>("/paper/accounts");
  const [sel, setSel] = useState<string | null>(null);
  const [acct, setAcct] = useState<Any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [order, setOrder] = useState<Any>({ entity_key: "", side: "BUY", qty: 100, order_type: "market", limit_price: null });
  const { data: cos } = useFetch<Any[]>(`/companies?dataset=${ds}`, [ds]);
  const load = (id: string) => api(`/paper/accounts/${id}`).then(setAcct).catch((e) => setErr(e.message));
  useEffect(() => { if (sel) load(sel); }, [sel]);
  const act = async (fn: () => Promise<void>) => { setErr(null); try { await fn(); } catch (e) { setErr((e as Error).message); } };
  return (
    <div className="space-y-3">
      <div className="border border-syn/50 text-syn px-3 py-1.5 text-[12px]">FORWARD PAPER TRADING · Orders fill only against price bars dated after submission. With no live licensed price feed configured, orders stay pending. Nothing is back-filled from history.</div>
      <Err e={err} />
      <div className="grid grid-cols-1 xl:grid-cols-[340px_1fr] gap-3">
        <Panel title="Accounts" right={<button className="btn" onClick={() => act(async () => { const a = await post("/paper/accounts", { name: `paper-${new Date().toISOString().slice(0, 10)}`, dataset: ds, cash: 1000000 }); reload(); setSel(a.id); })}>+ new on {ds}</button>}>
          {(accts || []).map((a) => <button key={a.id} onClick={() => setSel(a.id)} className={`block w-full text-left py-1 border-b border-ink-line/60 hover:bg-ink-2 ${sel === a.id ? "bg-ink-2" : ""}`}>
            <span className="text-info">{a.id}</span> {a.name} <span className="text-fg-dim">{a.dataset}</span> {a.is_synthetic && <Badge v="synthetic" />}</button>)}
        </Panel>
        {acct && (
          <div className="space-y-3">
            <Panel title={`${acct.id} · ${acct.name}`} right={<Badge v={acct.mode} />} bodyClass="">
              <div className="flex flex-wrap"><Stat label="cash" value={usd(acct.cash)} /><Stat label="starting" value={usd(acct.starting_cash)} /><Stat label="positions" value={Object.keys(acct.positions || {}).length} /></div>
            </Panel>
            <Panel title="Submit paper order">
              <div className="flex flex-wrap gap-2 items-end">
                <select className="input" value={order.entity_key} onChange={(e) => setOrder({ ...order, entity_key: e.target.value })}>
                  <option value="">company…</option>{(cos || []).map((c) => <option key={c.key} value={c.key}>{c.name}</option>)}
                </select>
                <select className="input" value={order.side} onChange={(e) => setOrder({ ...order, side: e.target.value })}><option>BUY</option><option>SELL</option></select>
                <input className="input w-24" type="number" value={order.qty} onChange={(e) => setOrder({ ...order, qty: parseFloat(e.target.value) })} />
                <select className="input" value={order.order_type} onChange={(e) => setOrder({ ...order, order_type: e.target.value })}><option>market</option><option>limit</option></select>
                {order.order_type === "limit" && <input className="input w-24" type="number" placeholder="limit" onChange={(e) => setOrder({ ...order, limit_price: parseFloat(e.target.value) })} />}
                <button className="btn btn-primary" disabled={!order.entity_key} onClick={() => act(async () => { await post(`/paper/accounts/${acct.id}/orders`, order); load(acct.id); })}>submit</button>
                <button className="btn" onClick={() => act(async () => { await post(`/paper/accounts/${acct.id}/process`); load(acct.id); })}>process fills</button>
              </div>
            </Panel>
            <Panel title="Orders" bodyClass="">
              <table className="tbl"><thead><tr><th>#</th><th>company</th><th>side</th><th className="num">qty</th><th>type</th><th>status</th><th>submitted</th><th>eligible from</th><th className="num">avg px</th><th>note</th></tr></thead>
                <tbody>{acct.orders.map((o: Any) => <tr key={o.id}><td>{o.id}</td><td>{o.entity_key}</td><td>{o.side}</td><td className="num">{o.qty}</td><td>{o.type}{o.limit ? ` @${o.limit}` : ""}</td><td><Badge v={o.status} /></td><td>{day(o.submitted_at)}</td><td>{day(o.eligible_from)}</td><td className="num">{num(o.avg_price, 2)}</td><td className="text-2xs text-fg-dim">{o.note}</td></tr>)}</tbody></table>
            </Panel>
          </div>
        )}
      </div>
    </div>
  );
}

export default function Page() {
  return <Suspense fallback={<div className="text-fg-dim">loading…</div>}><Sim /></Suspense>;
}
