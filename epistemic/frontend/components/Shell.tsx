"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { ReactNode } from "react";
import { REAL, SYN, useDataset, useFetch, useVariant } from "@/lib/api";

const AXIA = [
  ["/", "D", "Desk · this week"],
  ["/nifty/replay", "R", "One month back"],
  ["/nifty/sectors", "S", "Sector confidence"],
  ["/nifty/track", "T", "Track record"],
  ["/nifty/ask", "A", "Ask Gemini"],
  ["/nifty/portfolio", "P", "Paper portfolio"],
  ["/nifty/news", "N", "Live news"],
];
const LAB = [
  ["/overview", "F1", "Lab overview"],
  ["/pulse", "F2", "Market Pulse"],
  ["/company", "F3", "Company Intel"],
  ["/research", "F4", "Research Workspace"],
  ["/forge", "F5", "Hypothesis Forge"],
  ["/lab", "F6", "Quant Lab"],
  ["/simulator", "F7", "Strategy Simulator"],
  ["/memory", "F8", "Research Memory"],
];

function NavItem({ href, k, label, path }: { href: string; k: string; label: string; path: string }) {
  const active = href === "/" ? path === "/" : path.startsWith(href);
  return (
    <Link href={href}
      className={`group flex items-center gap-2.5 px-3.5 py-[6px] border-l-2 transition-all duration-150 active:scale-[0.985] ${
        active
          ? "border-amber bg-ink-2/90 text-fg shadow-[inset_0_1px_0_rgba(216,169,75,0.08)]"
          : "border-transparent text-fg-muted hover:text-fg hover:bg-ink-2/60 hover:translate-x-[2px]"
      }`}>
      <span className={`text-2xs w-5 transition-colors ${active ? "text-amber" : "text-fg-dim group-hover:text-ambient"}`}>{k}</span>
      <span className="truncate">{label}</span>
      {active && <span className="ml-auto w-1.5 h-1.5 rounded-full bg-ambient pulse-dot" />}
    </Link>
  );
}

export default function Shell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const [ds, setDs] = useDataset();
  const [variant, setVariant] = useVariant();
  const { data: sys } = useFetch("/system");
  const isLab = LAB.some(([h]) => path.startsWith(h)) || ["/pulse", "/company", "/research", "/forge", "/lab", "/simulator", "/memory"].some((h) => path.startsWith(h));
  const isSyn = isLab && ds === SYN;
  const models = sys?.llm?.models;
  return (
    <div className="min-h-screen flex">
      <aside className="w-[236px] shrink-0 border-r border-ink-line bg-ink-1/95 backdrop-blur-sm flex flex-col relative">
        <div className="px-3.5 py-[13px] border-b border-ink-line relative overflow-hidden">
          <div className="absolute inset-0 pointer-events-none bg-[radial-gradient(circle_at_15%_15%,rgba(45,212,191,0.10),transparent_65%)]" />
          <div className="relative flex items-center gap-2.5">
            <svg width="24" height="24" viewBox="0 0 24 24" className="shrink-0" aria-hidden="true">
              <rect x="1.5" y="1.5" width="21" height="21" rx="3" fill="#090B0E" stroke="#D8A94B" strokeOpacity="0.65" />
              <path d="M7 17L12 6.5L17 17M9.1 13.4H14.9" stroke="#D8A94B" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
              <circle cx="18.5" cy="5.5" r="1.5" fill="#2DD4BF" />
            </svg>
            <div>
              <div className="text-amber tracking-[0.28em] text-[14px] font-display font-semibold">AXIA</div>
              <div className="text-2xs text-fg-dim">Nifty 50 research desk</div>
            </div>
          </div>
        </div>
        <div className="px-3.5 pt-[13px] pb-1 text-2xs text-fg-dim uppercase tracking-[0.14em]">horizon</div>
        <div className="px-3.5 pb-[8px] flex gap-1.5">
          {[["H1", "1 week"], ["H4", "4 weeks"]].map(([v, l]) => (
            <button key={v} onClick={() => setVariant(v)}
              className={`flex-1 text-2xs py-1 rounded-[3px] border transition-all duration-150 active:scale-[0.96] cursor-pointer ${
                variant === v
                  ? "border-amber/80 bg-amber/12 text-amber shadow-[0_0_12px_-4px_rgba(216,169,75,0.4)]"
                  : "border-ink-line text-fg-dim hover:text-fg hover:border-fg-dim"
              }`}>{v} · {l}</button>))}
        </div>
        <nav className="py-1">
          {AXIA.map(([h, k, l]) => <NavItem key={h} href={h} k={k} label={l} path={path} />)}
        </nav>
        <div className="px-3.5 pt-[13px] pb-1 text-2xs text-fg-dim uppercase tracking-[0.14em] border-t border-ink-line mt-1">Research lab (EPISTEMIC)</div>
        <nav className="flex-1 pb-2">
          {LAB.map(([h, k, l]) => <NavItem key={h} href={h} k={k} label={l} path={path} />)}
        </nav>
        <div className="p-3.5 border-t border-ink-line space-y-2 text-2xs bg-ink-0/45">
          {isLab && (
            <>
              <div className="text-fg-dim uppercase tracking-wider">lab dataset</div>
              <select className="input w-full text-[11px]" value={ds} onChange={(e) => setDs(e.target.value)}>
                <option value={REAL}>edgar-semis · REAL</option>
                <option value={SYN}>synthetic-semis-v1 · SYNTHETIC</option>
              </select>
            </>
          )}
          <div className="flex items-center gap-1.5 text-up">
            <span className="inline-block w-1.5 h-1.5 rounded-full bg-up" />
            <span>NSE EOD data (source: NSE)</span>
          </div>
          <div className="border border-ink-line/80 rounded-[3px] p-2 bg-ink-1/70 space-y-1">
            <div className="flex items-center justify-between text-fg-muted">
              <span>GEMINI STACK</span>
              <span className={sys?.llm?.gemini_configured ? "text-ambient" : "text-fg-dim"}>
                {sys?.llm?.gemini_configured ? "● online" : "offline"}
              </span>
            </div>
            {models && (
              <div className="text-[10px] text-fg-dim leading-[1.45] space-y-0.5">
                <div>LLM: <span className="text-fg-muted">{models.llms?.primary}</span></div>
                <div>Pro: <span className="text-fg-muted">{models.llms?.pro}</span></div>
                <div>Decision: <span className="text-amber">{models.decision}</span></div>
                <div>Research: <span className="text-ambient">{models.research?.standard}</span></div>
                <div>Embed: <span className="text-fg-muted">{models.embedding?.multimodal}</span></div>
              </div>
            )}
          </div>
          <div className="text-fg-dim">paper only · no broker · not advice</div>
        </div>
      </aside>
      <main className="flex-1 min-w-0 p-[21px]">
        {isSyn && <div className="fixed top-0 right-0 bg-syn text-ink-0 text-2xs px-2.5 py-0.5 z-50 tracking-wider">SYNTHETIC MODE</div>}
        {children}
      </main>
    </div>
  );
}
