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
      className={`flex items-center gap-2 px-3 py-[5px] border-l-2 ${active ? "border-amber bg-ink-2 text-fg" : "border-transparent text-fg-muted hover:text-fg hover:bg-ink-2"}`}>
      <span className="text-2xs text-fg-dim w-5">{k}</span>{label}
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
  return (
    <div className="min-h-screen flex">
      <aside className="w-[200px] shrink-0 border-r border-ink-line bg-ink-1 flex flex-col">
        <div className="px-3 py-3 border-b border-ink-line">
          <div className="text-amber tracking-[0.3em] text-[14px]">AXIA</div>
          <div className="text-2xs text-fg-dim">Nifty 50 research desk · Gemini</div>
        </div>
        <div className="px-3 pt-2 text-2xs text-fg-dim uppercase tracking-wider">horizon</div>
        <div className="px-3 pb-1 flex gap-1">
          {[["H1", "1 week"], ["H4", "4 weeks"]].map(([v, l]) => (
            <button key={v} onClick={() => setVariant(v)}
              className={`flex-1 text-2xs py-0.5 border ${variant === v ? "border-amber text-amber" : "border-ink-line text-fg-dim hover:text-fg"}`}>{v} · {l}</button>))}
        </div>
        <nav className="py-1">
          {AXIA.map(([h, k, l]) => <NavItem key={h} href={h} k={k} label={l} path={path} />)}
        </nav>
        <div className="px-3 pt-3 pb-1 text-2xs text-fg-dim uppercase tracking-wider border-t border-ink-line mt-1">Research lab (EPISTEMIC)</div>
        <nav className="flex-1 pb-1">
          {LAB.map(([h, k, l]) => <NavItem key={h} href={h} k={k} label={l} path={path} />)}
        </nav>
        <div className="p-3 border-t border-ink-line space-y-2 text-2xs">
          {isLab && (
            <>
              <div className="text-fg-dim uppercase tracking-wider">lab dataset</div>
              <select className="input w-full text-[11px]" value={ds} onChange={(e) => setDs(e.target.value)}>
                <option value={REAL}>edgar-semis · REAL</option>
                <option value={SYN}>synthetic-semis-v1 · SYNTHETIC</option>
              </select>
            </>
          )}
          <div className="text-up">■ NSE end-of-day data (source: NSE)</div>
          <div className="text-fg-dim">LLM: {sys?.llm?.available ? sys.llm.provider : "Gemini via GEMINI_API_KEY"}</div>
          <div className="text-fg-dim">paper only · no broker · not advice</div>
        </div>
      </aside>
      <main className="flex-1 min-w-0 p-4">
        {isSyn && <div className="fixed top-0 right-0 bg-syn text-ink-0 text-2xs px-2 py-0.5 z-50 tracking-wider">SYNTHETIC MODE</div>}
        {children}
      </main>
    </div>
  );
}
