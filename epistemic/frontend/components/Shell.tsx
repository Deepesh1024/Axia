"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { ReactNode, useEffect, useMemo, useState } from "react";
import CommandBar from "@/components/CommandBar";
import { GeminiLogo } from "@/components/ui";
import { Any, pct, post, useFetch, useVariant } from "@/lib/api";

const AXIA = [
  ["/", "01", "Today"],
  ["/nifty/recap", "02", "1-Week Recap Video"],
  ["/nifty/news", "03", "News & Mood"],
  ["/nifty/stocks", "04", "All 50 Stocks"],
  ["/nifty/portfolio", "05", "Portfolio"],
  ["/nifty/ask", "06", "Ask AXIA"],
  ["/nifty/sectors", "07", "Sectors"],
  ["/nifty/replay", "08", "Past Results"],
  ["/nifty/track", "09", "Track Record"],
];

function NavItem({ href, k, label, path, badge }: { href: string; k: string; label: string; path: string; badge?: string }) {
  const active = href === "/" ? path === "/" : path.startsWith(href);
  return (
    <Link href={href}
      className={`group flex items-center gap-2.5 px-3.5 py-[7px] border-l-2 transition-all duration-150 active:scale-[0.985] ${
        active
          ? "border-amber bg-ink-2/90 text-fg shadow-[inset_0_1px_0_rgba(216,169,75,0.08)]"
          : "border-transparent text-fg-muted hover:text-fg hover:bg-ink-2/60 hover:translate-x-[2px]"
      }`}>
      <span className={`text-2xs w-5 transition-colors ${active ? "text-amber" : "text-fg-dim group-hover:text-ambient"}`}>{k}</span>
      <span className="truncate">{label}</span>
      {badge && <span className="ml-auto text-[9px] uppercase px-1 py-0.5 rounded-[2px] bg-ambient/15 text-ambient">{badge}</span>}
      {!badge && active && <span className="ml-auto w-1.5 h-1.5 rounded-full bg-ambient pulse-dot" />}
    </Link>
  );
}

export default function Shell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const [variant, setVariant] = useVariant();
  const [tickerQ, setTickerQ] = useState("");
  const { data: sys } = useFetch<Any>("/system");
  const { data: desk } = useFetch<Any>(`/nifty/desk?variant=${variant}`, [variant]);
  const { data: recap, reload: reloadRecap } = useFetch<Any>("/nifty/recap");

  // Trigger 1-week recap video generation in background as soon as the site opens
  useEffect(() => {
    post("/nifty/recap/ensure")
      .then(() => reloadRecap())
      .catch(() => {});
  }, [reloadRecap]);

  const matches = useMemo(() => {
    const q = tickerQ.trim().toUpperCase();
    if (!q || !desk?.calls) return [];
    return desk.calls
      .filter((c: Any) => c.symbol.includes(q) || c.name.toUpperCase().includes(q))
      .slice(0, 6);
  }, [tickerQ, desk]);

  const goTicker = (sym: string) => {
    setTickerQ("");
    router.push(`/nifty/stock/${sym}`);
  };

  const tape = useMemo(() => {
    const rows = (desk?.calls || []).filter((c: Any) => c.close != null).slice(0, 18);
    return [...rows, ...rows];
  }, [desk]);

  return (
    <div className="min-h-screen flex">
      <aside className="w-[236px] shrink-0 border-r border-ink-line bg-ink-1/95 backdrop-blur-sm flex flex-col relative">
        <div className="px-3.5 py-[13px] border-b border-ink-line relative overflow-hidden">
          <div className="absolute inset-0 pointer-events-none bg-[radial-gradient(circle_at_15%_15%,rgba(45,212,191,0.14),transparent_65%)]" />
          <div className="relative flex flex-col items-start gap-1">
            <div className="flex items-center gap-2">
              <GeminiLogo size={24} className="animate-pulse" />
              <span className="text-amber tracking-[0.26em] text-[15px] font-display font-semibold">AXIA</span>
            </div>
            <div className="text-[11px] text-fg-muted">The Gemini Financial Assistant</div>
          </div>
        </div>

        <div className="px-3.5 pt-[13px] pb-1">
          <div className="text-2xs text-fg-dim uppercase tracking-[0.14em] mb-1">Find Nifty 50 Stock</div>
          <div className="relative">
            <input
              className="input w-full text-[11.5px] py-1 uppercase"
              placeholder="RELIANCE, TCS, HDFC…"
              value={tickerQ}
              onChange={(e) => setTickerQ(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && matches.length > 0) goTicker(matches[0].symbol);
              }}
            />
            {matches.length > 0 && (
              <div className="axia-drawer absolute left-0 right-0 mt-1 bg-ink-1 border border-amber/40 rounded-[3px] shadow-xl z-40 overflow-hidden">
                {matches.map((m: Any) => (
                  <button
                    key={m.symbol}
                    type="button"
                    onClick={() => goTicker(m.symbol)}
                    className="w-full text-left px-2.5 py-1.5 hover:bg-ink-2 flex items-center justify-between text-[11px] border-b border-ink-line/40 last:border-b-0 cursor-pointer"
                  >
                    <span className="text-amber font-medium">{m.symbol}</span>
                    <span className="text-fg-dim truncate ml-2">{m.group}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>

        <div className="px-3.5 pt-[10px] pb-1 text-2xs text-fg-dim uppercase tracking-[0.14em]">horizon</div>
        <div className="px-3.5 pb-[8px] flex gap-1.5">
          {[["H1", "1 week"], ["H4", "4 weeks"]].map(([v, l]) => (
            <button key={v} onClick={() => setVariant(v)}
              className={`flex-1 text-2xs py-1 rounded-[3px] border transition-all duration-150 active:scale-[0.96] cursor-pointer ${
                variant === v
                  ? "border-amber/80 bg-amber/15 text-amber shadow-[0_0_12px_-4px_rgba(216,169,75,0.4)]"
                  : "border-ink-line text-fg-dim hover:text-fg hover:border-fg-dim"
              }`}>{v} · {l}</button>))}
        </div>

        <nav className="py-1 flex-1">
          {AXIA.map(([h, k, l]) => (
            <NavItem
              key={h}
              href={h}
              k={k}
              label={l}
              path={path}
              badge={h === "/nifty/recap" ? (recap?.ready ? "READY" : recap?.status === "generating" ? "BUILDING" : undefined) : undefined}
            />
          ))}
        </nav>

        <div className="p-3.5 border-t border-ink-line space-y-1.5 text-2xs bg-ink-0/45">
          <div className="flex items-center justify-between">
            <span className="text-up flex items-center gap-1.5">
              <span className="inline-block w-1.5 h-1.5 rounded-full bg-up" />
              NSE Nifty 50
            </span>
            <span className={sys?.llm?.gemini_configured ? "text-ambient" : "text-fg-dim"}>
              {sys?.llm?.gemini_configured ? "Gemini Live" : "Offline"}
            </span>
          </div>
          <div className="text-fg-dim">Research demo · not investment advice</div>
        </div>
      </aside>
      <div className="flex-1 min-w-0 flex flex-col">
        {tape.length > 0 && (
          <div className="ticker-wrap border-b border-ink-line bg-ink-1/90 backdrop-blur-sm overflow-hidden h-[30px] flex items-center">
            <div className="shrink-0 px-3 h-full flex items-center gap-1.5 border-r border-ink-line bg-ink-0/90 text-2xs uppercase tracking-widest text-ambient">
              <span className="w-1.5 h-1.5 rounded-full bg-ambient pulse-dot" />
              <span>NIFTY 50 LIVE</span>
            </div>
            <div className="ticker-track">
              {tape.map((c: Any, idx: number) => (
                <Link
                  key={`${c.symbol}-${idx}`}
                  href={`/nifty/stock/${c.symbol}`}
                  className="inline-flex items-center gap-2 px-3.5 text-[11px] border-r border-ink-line/50 hover:bg-ink-2/70 transition-colors h-[30px]"
                >
                  <span className="font-medium text-fg">{c.symbol}</span>
                  <span className="tabular-nums text-fg-muted">₹{c.close?.toLocaleString("en-IN", { maximumFractionDigits: 1 })}</span>
                  <span className={`tabular-nums ${(c.rev_1w ?? 0) >= 0 ? "text-up" : "text-down"}`}>
                    {(c.rev_1w ?? 0) >= 0 ? "▲" : "▼"} {pct(c.rev_1w, 1)}
                  </span>
                </Link>
              ))}
            </div>
          </div>
        )}
        <main className="flex-1 min-w-0 p-[21px]">
          <div key={path} className="axia-page-in">{children}</div>
          <CommandBar />
        </main>
      </div>
    </div>
  );
}
