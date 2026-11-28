"use client";
import Link from "next/link";
import { ReactNode, useState } from "react";
import { Any, Job } from "@/lib/api";

export function Panel({ title, right, children, className = "", bodyClass = "p-[13px]", ambient = false }:
  { title?: ReactNode; right?: ReactNode; children: ReactNode; className?: string; bodyClass?: string; ambient?: boolean }) {
  return (
    <section className={`panel axia-enter ${ambient ? "panel-ambient" : ""} ${className}`}>
      {title !== undefined && <header className="panel-h"><span>{title}</span><span className="normal-case tracking-normal">{right}</span></header>}
      <div className={`overflow-x-auto ${bodyClass}`}>{children}</div>
    </section>
  );
}

export function PageHead({ code, title, sub, right }: { code: string; title: string; sub?: ReactNode; right?: ReactNode }) {
  return (
    <div className="axia-enter flex flex-wrap items-end justify-between gap-[21px] border-b border-ink-line pb-[13px] mb-[13px] relative">
      <div>
        <div className="flex items-center gap-2 text-2xs text-ambient/90 tracking-[0.22em] uppercase">
          <span className="inline-block w-1.5 h-1.5 rounded-full bg-ambient pulse-dot" />
          <span>{code}</span>
        </div>
        <h1 className="text-[21px] leading-[1.3] font-display font-medium tracking-[-0.015em] text-fg mt-0.5">{title}</h1>
        {sub && <div className="text-fg-muted text-[12.5px] mt-1 max-w-4xl prose-x">{sub}</div>}
      </div>
      {right && <div className="flex flex-wrap items-center gap-2">{right}</div>}
    </div>
  );
}

const STATUS_COLOR: Record<string, string> = {
  ACCEPTED: "text-up border-up/50", REJECTED: "text-down border-down/50", INCONCLUSIVE: "text-amber border-amber/50",
  pass: "text-up border-up/40", fail: "text-down border-down/50", warn: "text-amber border-amber/50",
  human_review: "text-info border-info/50", "n/a": "text-fg-dim border-ink-line", FORMALIZED: "text-info border-info/50",
  DRAFT: "text-fg-muted border-ink-line", UNTESTABLE_WITH_CURRENT_DATA: "text-fg-dim border-ink-line",
  done: "text-up border-up/40", failed: "text-down border-down/50", running: "text-amber border-amber/50",
  queued: "text-fg-muted border-ink-line", COMPLETE: "text-up border-up/40", VALIDATED: "text-up border-up/40",
  INVALID: "text-down border-down/50", verified: "text-up border-up/40", "source-reported": "text-info border-info/50",
  "model-inferred": "text-amber border-amber/50", uncertain: "text-fg-dim border-ink-line", fact: "text-up border-up/40",
  interpretation: "text-syn border-syn/50", "verified-ok": "text-up border-up/40", "key-required": "text-amber border-amber/50",
  "personal-use-only": "text-amber border-amber/50", "prohibits-automation": "text-down border-down/50",
  unverified: "text-fg-dim border-ink-line", synthetic: "text-syn border-syn/50", BACKTEST: "text-info border-info/50",
  FORWARD_PAPER: "text-syn border-syn/50", real: "text-up border-up/40",
  high: "text-down border-down/50", medium: "text-amber border-amber/50", low: "text-fg-muted border-ink-line",
  active: "text-up border-up/40", ceased_periodic_filing: "text-amber border-amber/50", delisted: "text-amber border-amber/50", pending: "text-amber border-amber/50", filled: "text-up border-up/40",
  PRESCRIBE: "text-ink-0 bg-up border-up font-medium", RECOMMEND: "text-up bg-up/10 border-up/60", NOT_ADVISED: "text-down bg-down/10 border-down/60", NEUTRAL: "text-fg-muted bg-ink-2 border-ink-line",
  INSUFFICIENT_EVIDENCE: "text-fg-dim bg-ink-0/60 border-ink-line/80", LIVE: "text-ink-0 bg-amber border-amber font-semibold", REPLAY: "text-info bg-info/10 border-info/50",
  LIVE_COMMITTED: "text-amber bg-amber/10 border-amber/60", REPLAY_COMMITTED: "text-info bg-info/10 border-info/50", SCORED: "text-up bg-up/10 border-up/40", "officially confirmed": "text-up bg-up/10 border-up/40", corroborated: "text-info bg-info/10 border-info/50", "single-source": "text-fg-dim bg-ink-0/60 border-ink-line",
};

export function Badge({ v, title }: { v: string | null | undefined; title?: string }) {
  if (!v) return <span className="text-fg-dim">—</span>;
  const livePulse = v === "LIVE" || v === "running";
  const label = v === "INSUFFICIENT_EVIDENCE" ? "GATE · HOLD" : v.replaceAll("_", " ");
  return (
    <span title={title || v.replaceAll("_", " ")} className={`inline-flex items-center gap-1 border rounded-[3px] px-1.5 leading-[18px] text-[10px] uppercase tracking-wider whitespace-nowrap transition-transform duration-150 ${STATUS_COLOR[v] || "text-fg-muted border-ink-line"}`}>
      {livePulse && <span className={`inline-block w-1.5 h-1.5 rounded-full ${v === "LIVE" ? "bg-ink-0 animate-pulse" : "bg-amber pulse-gold"}`} />}
      {label}
    </span>
  );
}

export function Stat({ label, value, sub, tone }: { label: string; value: ReactNode; sub?: ReactNode; tone?: "up" | "down" | "amber" | "ambient" }) {
  const c = tone === "up" ? "text-up" : tone === "down" ? "text-down" : tone === "amber" ? "text-amber" : tone === "ambient" ? "text-ambient" : "text-fg";
  return (
    <div className="px-[13px] py-[10px] border-r border-ink-line/80 last:border-r-0 min-w-[126px] transition-colors duration-150 hover:bg-ink-2/60">
      <div className="text-2xs uppercase tracking-[0.12em] text-fg-dim">{label}</div>
      <div className={`text-[21px] leading-[1.25] font-display tabular-nums mt-0.5 ${c}`}>{value}</div>
      {sub && <div className="text-2xs text-fg-muted mt-0.5">{sub}</div>}
    </div>
  );
}

export function SynBanner({ show }: { show: boolean }) {
  if (!show) return null;
  return (
    <div className="axia-enter border border-syn/60 bg-syn/10 text-syn px-3 py-1.5 mb-3 text-[12px] rounded-[3px]">
      SYNTHETIC DATA — generated by a documented process for demonstration and method testing. Not real market data.
    </div>
  );
}

export function JobBox({ job, label }: { job: Job | null; label?: string }) {
  if (!job) return null;
  return (
    <div className="panel panel-ambient axia-drawer p-[13px] text-[12px]">
      <div className="flex items-center gap-2 mb-1.5">
        <Badge v={job.status} /> <span className="text-fg-muted">{label || job.kind} {job.id}</span>
      </div>
      <ol className="text-fg-muted max-h-40 overflow-auto space-y-0.5">
        {job.progress?.map((p, i) => <li key={i} className="axia-row"><span className="text-ambient/80">{p.t.slice(11, 19)}</span> {p.msg}</li>)}
      </ol>
      {job.error && <pre className="text-down whitespace-pre-wrap text-2xs mt-1.5 max-h-48 overflow-auto">{job.error}</pre>}
    </div>
  );
}

export function Err({ e }: { e: string | null }) {
  return e ? <div className="axia-drawer border border-down/50 bg-down/5 text-down px-3 py-1.5 text-[12px] my-2 rounded-[3px]">{e}</div> : null;
}

export function Json({ data, label = "raw json", open = false }: { data: Any; label?: string; open?: boolean }) {
  const [o, setO] = useState(open);
  return (
    <div className="text-2xs">
      <button className="inline-flex items-center gap-1.5 text-fg-dim hover:text-amber transition-all duration-150 active:scale-95" onClick={() => setO(!o)}>
        <span className={`inline-block transition-transform duration-200 ${o ? "rotate-90 text-amber" : ""}`}>▸</span>
        <span>{label}</span>
      </button>
      {o && <pre className="axia-drawer mt-1.5 p-2.5 bg-ink-0 border border-ink-line rounded-[3px] overflow-auto max-h-[420px] text-fg-muted">{JSON.stringify(data, null, 2)}</pre>}
    </div>
  );
}

export function EvidenceList({ items, empty = "none recorded" }: { items: Any[] | undefined; empty?: string }) {
  if (!items?.length) return <div className="text-fg-dim text-[12px]">{empty}</div>;
  return (
    <ul className="space-y-1">
      {items.map((e, i) => (
        <li key={i} className="flex gap-2 items-start">
          <Badge v={e.kind} />
          <div className="prose-x text-[12.5px]">
            {e.claim}
            <div className="text-2xs text-fg-dim font-mono">src: {e.source}{e.ref ? ` · ${e.ref}` : ""}{e.note ? ` · ${e.note}` : ""}</div>
          </div>
        </li>
      ))}
    </ul>
  );
}

export function AuditTable({ checks }: { checks: Any[] | undefined }) {
  if (!checks?.length) return <div className="text-fg-dim">no checks</div>;
  return (
    <table className="tbl">
      <thead><tr><th>check</th><th>status</th><th>detail</th><th>method</th></tr></thead>
      <tbody>
        {checks.map((c, i) => (
          <tr key={i}>
            <td className="whitespace-nowrap text-fg-muted">{c.id}<div className="text-2xs text-fg-dim">{c.category}</div></td>
            <td><Badge v={c.status} /></td>
            <td className="prose-x text-[12px]">{c.detail}</td>
            <td className="text-2xs text-fg-dim max-w-[260px]">{c.method}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function LedgerLink({ id }: { id: string }) {
  const kind = id.split("-")[0];
  const href = kind === "INV" ? `/research?id=${id}` : kind === "HYP" ? `/forge?id=${id}` : kind === "EXP" || kind === "SPEC" ? `/lab?id=${id}`
    : kind === "BT" ? `/simulator?id=${id}` : `/memory?id=${id}`;
  return <Link href={href} className="text-info hover:underline">{id}</Link>;
}

export function Tabs({ tabs, value, onChange }: { tabs: string[]; value: string; onChange: (t: string) => void }) {
  return (
    <div className="flex flex-wrap border-b border-ink-line mb-2">
      {tabs.map((t) => (
        <button key={t} onClick={() => onChange(t)}
          className={`px-3 py-1.5 text-2xs uppercase tracking-wider border-b-2 -mb-px transition-all duration-150 active:scale-[0.97] ${value === t ? "border-amber text-amber bg-amber/5" : "border-transparent text-fg-muted hover:text-fg hover:bg-ink-2/50"}`}>
          {t}
        </button>
      ))}
    </div>
  );
}

export function GeminiLogo({ size = 28, className = "" }: { size?: number; className?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" fill="none" className={className} aria-hidden="true">
      <defs>
        <linearGradient id="axia-gem-grad" x1="4" y1="4" x2="28" y2="28" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#2DD4BF" />
          <stop offset="50%" stopColor="#60A5FA" />
          <stop offset="100%" stopColor="#D8A94B" />
        </linearGradient>
      </defs>
      <path
        d="M16 2C16.5 9.8 22.2 15.5 30 16C22.2 16.5 16.5 22.2 16 30C15.5 22.2 9.8 16.5 2 16C9.8 15.5 15.5 9.8 16 2Z"
        fill="url(#axia-gem-grad)"
      />
    </svg>
  );
}

function cleanMathAndInline(s: string): string {
  return s
    .replace(/\$\\text\{([^}]*)\}_?\{?([^}$]*)\}?\$/g, (_, a, b) => (b ? `${a}${b}` : a))
    .replace(/\$([^$]+)\$/g, (_, inner) =>
      inner
        .replace(/\\text\{([^}]*)\}/g, "$1")
        .replace(/\\mu/g, "μ")
        .replace(/\\sigma/g, "σ")
        .replace(/\^?\*/g, "*")
        .replace(/[_^{}\\]/g, "")
    );
}

function renderInline(text: string): ReactNode[] {
  const cleaned = cleanMathAndInline(text);
  const parts = cleaned.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return parts.map((p, idx) => {
    if (p.startsWith("**") && p.endsWith("**")) {
      return <strong key={idx} className="text-fg font-semibold">{p.slice(2, -2)}</strong>;
    }
    if (p.startsWith("`") && p.endsWith("`")) {
      return <code key={idx} className="px-1 py-0.5 bg-ink-0 border border-ink-line rounded-[2px] text-amber text-[11.5px] font-mono">{p.slice(1, -1)}</code>;
    }
    return p;
  });
}

export function ProseBlock({ text }: { text: string }) {
  const lines = text.split("\n");
  return (
    <div className="prose-x space-y-2 text-[13px] text-fg-muted leading-[1.6]">
      {lines.map((raw, i) => {
        const line = raw.trim();
        if (!line) return <div key={i} className="h-1" />;
        if (line === "---") return <hr key={i} className="border-ink-line/70 my-2" />;
        if (line.startsWith("### ") || line.startsWith("## ")) {
          const title = line.replace(/^#{2,3}\s+/, "");
          return <h3 key={i} className="text-[13.5px] font-display font-semibold text-amber pt-1">{renderInline(title)}</h3>;
        }
        if (/^[-*•]\s+/.test(line)) {
          return (
            <div key={i} className="flex gap-2 pl-2">
              <span className="text-ambient mt-0.5">•</span>
              <span className="flex-1">{renderInline(line.replace(/^[-*•]\s+/, ""))}</span>
            </div>
          );
        }
        if (/^\d+\.\s+/.test(line)) {
          const m = line.match(/^(\d+\.)\s+(.*)$/);
          return (
            <div key={i} className="flex gap-2 pl-1">
              <span className="text-amber font-mono text-[12px] pt-0.5">{m?.[1]}</span>
              <span className="flex-1">{renderInline(m?.[2] || "")}</span>
            </div>
          );
        }
        return <p key={i}>{renderInline(line)}</p>;
      })}
    </div>
  );
}
