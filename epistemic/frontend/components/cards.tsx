"use client";
import Link from "next/link";
import { ReactNode } from "react";
import { Lines } from "@/components/charts";
import { Any } from "@/lib/api";

const sp = (x: number | null | undefined, d = 1) =>
  x == null || !isFinite(x) ? "—" : `${x >= 0 ? "+" : ""}${(x * 100).toFixed(d)}%`;

export function Card({ children, tone, className = "" }: { children: ReactNode; tone?: "up" | "down" | "amber" | "ambient"; className?: string }) {
  const t = tone === "up" ? "border-up/40" : tone === "down" ? "border-down/40" : tone === "amber" ? "border-amber/45" : tone === "ambient" ? "border-ambient/40" : "border-ink-line";
  return <div className={`rounded-[6px] border ${t} bg-ink-1/90 p-[13px] axia-enter ${className}`}>{children}</div>;
}

export function CardLabel({ children }: { children: ReactNode }) {
  return <div className="text-2xs uppercase tracking-[0.16em] text-fg-dim mb-1.5">{children}</div>;
}

export function VerdictCard({ v, window: w }: { v: Any; window?: string }) {
  return (
    <Card tone={v?.actionable_calls ? "amber" : "up"}>
      <CardLabel>This week{w ? ` · ${w}` : ""}</CardLabel>
      <div className="text-[20px] font-display font-semibold text-fg leading-tight">{v?.headline}</div>
      <div className="prose-x text-[13px] text-fg-muted mt-1.5">{v?.why}</div>
      <Link href="/nifty/track" className="text-2xs text-ambient hover:underline mt-2 inline-block">how we know →</Link>
    </Card>
  );
}

export function NewsCard({ a }: { a: Any }) {
  const src = a.tier?.startsWith("T1") ? "official filing" : a.reported_by > 1 ? `reported by ${a.reported_by} sources` : "one source so far";
  return (
    <Card tone="down">
      <CardLabel>Worth reading · {a.symbols?.join(", ")}</CardLabel>
      <a href={a.link} target="_blank" rel="noreferrer" className="prose-x text-[13px] text-fg hover:text-amber line-clamp-3">{a.headline}</a>
      <div className="text-2xs text-fg-dim mt-1.5">{a.why} · {src}</div>
    </Card>
  );
}

export function StockCard({ s }: { s: Any }) {
  return (
    <Card>
      <div className="flex items-start justify-between gap-2">
        <div>
          <CardLabel>{s.group} · {s.horizon}</CardLabel>
          <Link href={`/nifty/stock/${s.symbol}`} className="font-display font-semibold text-[15px] text-fg hover:text-amber">{s.name}</Link>
        </div>
        <div className="text-right tabular-nums text-fg">{s.close == null ? "" : `₹${Number(s.close).toLocaleString("en-IN", { maximumFractionDigits: 1 })}`}</div>
      </div>
      <div className="text-[15px] text-fg mt-2">{s.call_plain}</div>
      <div className="prose-x text-[12.5px] text-fg-muted mt-1">{s.view_plain}. {s.track_plain}.</div>
      {s.drivers_plain?.length > 0 && (
        <div className="flex flex-wrap gap-1 mt-2">
          {s.drivers_plain.map((t: string) => <span key={t} className="text-2xs border border-ink-line px-1.5 py-0.5 rounded-[3px] text-fg-muted">{t}</span>)}
        </div>
      )}
      {s.news?.length > 0 && (
        <ul className="mt-2 space-y-1">
          {s.news.map((n: Any, i: number) => (
            <li key={i} className="text-[12px] prose-x"><a href={n.link} target="_blank" rel="noreferrer" className="text-fg-muted hover:text-amber line-clamp-1">· {n.headline}</a></li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function RangeBar({ q }: { q: Any }) {
  const lo = Math.min(q[5], -0.01), hi = Math.max(q[95], 0.01);
  const span = hi - lo;
  const pos = (x: number) => `${((x - lo) / span) * 100}%`;
  return (
    <div className="mt-3">
      <div className="relative h-3 rounded-full bg-ink-0 border border-ink-line">
        <div className="absolute top-0 h-full rounded-full bg-ambient/25" style={{ left: pos(q[5]), width: `${((q[95] - q[5]) / span) * 100}%` }} />
        <div className="absolute top-0 h-full rounded-full bg-ambient/50" style={{ left: pos(q[25]), width: `${((q[75] - q[25]) / span) * 100}%` }} />
        <div className="absolute -top-1 h-5 w-[2px] bg-amber" style={{ left: pos(q[50]) }} title="middle outcome" />
        <div className="absolute -top-0.5 h-4 w-px bg-fg-dim" style={{ left: pos(0) }} title="0%" />
      </div>
      <div className="flex justify-between text-2xs text-fg-dim mt-1 tabular-nums">
        <span>{sp(q[5])} (bad case)</span><span className="text-amber">{sp(q[50])} middle</span><span>{sp(q[95])} (good case)</span>
      </div>
    </div>
  );
}

export function SimulationCard({ r }: { r: Any }) {
  const title = r.kind === "backtest" ? `How it did · last ${r.months} months` : r.kind === "shock" ? `If the Nifty moves ${sp(r.nifty_move, 0)}` : `Range of outcomes · next ${r.horizon_weeks} weeks`;
  return (
    <Card tone="ambient">
      <CardLabel>Simulation · {title}</CardLabel>
      <div className="flex flex-wrap gap-1 mb-2">
        {r.holdings?.map((h: Any) => <span key={h.symbol} className="text-2xs border border-ink-line px-1.5 py-0.5 rounded-[3px] text-fg">{h.symbol} {(h.weight * 100).toFixed(0)}%</span>)}
      </div>
      <div className="prose-x text-[13.5px] text-fg leading-[1.5]">{r.summary}</div>
      {r.kind === "forward_range" && <RangeBar q={r.percentiles} />}
      {r.kind === "backtest" && r.curve && (
        <div className="mt-2"><Lines data={r.curve} x="date" ys={["portfolio", "nifty"]} names={["your mix", "Nifty"]} zero={false} fmt={(v) => v.toFixed(2)} height={150} /></div>
      )}
      {r.kind === "shock" && (
        <div className="mt-2 grid grid-cols-2 gap-1">
          {r.rows?.map((x: Any) => (
            <div key={x.symbol} className="flex justify-between text-[12px] border border-ink-line/60 rounded-[3px] px-2 py-1">
              <span className="text-fg-muted">{x.symbol}</span><span className={x.est_move < 0 ? "text-down" : "text-up"}>{sp(x.est_move)}</span>
            </div>
          ))}
        </div>
      )}
      <div className="text-2xs text-fg-dim mt-2">{r.method} {r.disclaimer}</div>
    </Card>
  );
}

export function ResultCards({ cards }: { cards: Any[] }) {
  return (
    <div className="grid grid-cols-1 md:grid-cols-2 gap-[13px]">
      {cards.map((c, i) => (
        <div key={i} className={c.type === "simulation" ? "md:col-span-2" : ""}>
          {c.type === "simulation" && <SimulationCard r={c.data} />}
          {c.type === "stock" && <StockCard s={c.data} />}
          {c.type === "news" && <NewsCard a={c.data} />}
          {c.type === "verdict" && <VerdictCard v={c.data} />}
        </div>
      ))}
    </div>
  );
}
