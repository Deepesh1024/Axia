"use client";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { Badge, Err, GeminiLogo, JobBox, PageHead, Panel, ProseBlock, Tabs } from "@/components/ui";
import { Any, post, useFetch, useJob, useVariant } from "@/lib/api";

const EXAMPLES = [
  "Should I do anything about HDFC Bank this week?",
  "Is there anything in the news I should read?",
  "How much should I trust AXIA right now?",
  "How did the paper portfolio do against NIFTYBEES?",
];

const RESEARCH_EXAMPLES = [
  "Why did Indian large-cap equity momentum reverse during 2025-2026?",
  "Key regulatory and RBI policy developments affecting Nifty 50 Banking stocks in Nov 2026",
];

function Ask() {
  const sp = useSearchParams();
  const [variant] = useVariant();
  const [q, setQ] = useState(sp.get("q") || "");
  const [log, setLog] = useState<{ q: string; a?: Any; err?: string }[]>([]);
  const [busy, setBusy] = useState(false);

  const [rq, setRq] = useState("");
  const [maxDepth, setMaxDepth] = useState(false);
  const [openReport, setOpenReport] = useState<number | null>(0);
  const { data: savedResearch, reload: reloadResearch } = useFetch<Any>("/nifty/research");
  const { job: resJob, start: startResearch, running: resRunning } = useJob(() => reloadResearch());

  const [tab, setTab] = useState("Ask AXIA");
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth" }); }, [log]);

  const send = async (text: string) => {
    if (!text.trim()) return;
    setBusy(true);
    setLog((l) => [...l, { q: text }]);
    setQ("");
    try {
      const a = await post(`/nifty/ask?variant=${variant}`, { question: text });
      setLog((l) => l.map((x, i) => (i === l.length - 1 ? { ...x, a } : x)));
    } catch (e) {
      setLog((l) => l.map((x, i) => (i === l.length - 1 ? { ...x, err: (e as Error).message } : x)));
    } finally { setBusy(false); }
  };

  const launchResearch = (topic: string) => {
    if (topic.trim().length < 5) return;
    startResearch("/nifty/research", { query: topic.trim(), max_depth: maxDepth });
    setRq("");
  };

  const reports = savedResearch?.reports || [];

  return (
    <div className="space-y-[21px] max-w-5xl">
      <PageHead
        code="AXIA · GEMINI ASSISTANT"
        title="Ask AXIA or Run Deep Web Research"
        sub="Ask plain-English questions about any Nifty 50 stock, sector, or your portfolio — every number is verified."
      />
      <Tabs tabs={["Ask AXIA", "Deep Research"]} value={tab} onChange={setTab} />

      {tab === "Ask AXIA" && (
        <Panel className="stagger-1" bodyClass="p-[21px] space-y-4">
          <div className="flex flex-wrap gap-1.5">
            {EXAMPLES.map((e) => (
              <button key={e} className="btn text-[11.5px]" onClick={() => send(e)} disabled={busy}>{e}</button>
            ))}
          </div>
          <div className="space-y-4 min-h-[240px]">
            {!log.length && (
              <div className="flex flex-col items-center justify-center py-10 text-center border border-dashed border-ink-line rounded-[4px] space-y-2">
                <GeminiLogo size={28} />
                <div className="prose-x text-[13px] text-fg-muted">Ask anything about Nifty 50 stocks, sectors, or performance.</div>
              </div>
            )}
            {log.map((x, i) => (
              <div key={i} className="space-y-2 axia-drawer">
                <div className="text-amber prose-x font-medium">› {x.q}</div>
                {!x.a && !x.err && <div className="text-ambient text-[12px] animate-pulse">checking data and writing answer…</div>}
                {x.err && <Err e={x.err} />}
                {x.a && (
                  <Panel
                    ambient
                    title={<span className="flex items-center gap-1.5"><GeminiLogo size={14} /> AXIA</span>}
                    right={x.a.verified ? <Badge v="pass" title="all numbers verified" /> : <Badge v="warn" />}
                  >
                    <ProseBlock text={x.a.answer} />
                  </Panel>
                )}
              </div>
            ))}
            <div ref={end} />
          </div>
          <form className="flex gap-2 pt-1" onSubmit={(e) => { e.preventDefault(); send(q); }}>
            <input className="input flex-1 prose-x" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask about any Nifty 50 company, sector, or portfolio…" />
            <button className="btn btn-primary" disabled={busy || q.length < 3}>ask</button>
          </form>
        </Panel>
      )}

      {tab === "Deep Research" && (
        <div className="space-y-[13px]">
          <Panel ambient className="stagger-1" title="Deep Research Agent" right={<Badge v="LIVE" />} bodyClass="p-[13px] space-y-3">
            <div className="flex gap-1.5 max-w-xs">
              <button type="button" onClick={() => setMaxDepth(false)} className={`btn flex-1 text-[11px] py-1 ${!maxDepth ? "btn-ambient" : ""}`}>Standard</button>
              <button type="button" onClick={() => setMaxDepth(true)} className={`btn flex-1 text-[11px] py-1 ${maxDepth ? "btn-primary" : ""}`}>Max Depth</button>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {RESEARCH_EXAMPLES.map((ex) => (
                <button key={ex} type="button" className="btn text-[11px] text-fg-muted" disabled={resRunning} onClick={() => launchResearch(ex)}>
                  ↗ {ex}
                </button>
              ))}
            </div>
            <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); launchResearch(rq); }}>
              <input className="input flex-1 text-[12px]" value={rq} onChange={(e) => setRq(e.target.value)} placeholder="Enter a stock or market topic for autonomous research…" />
              <button className="btn btn-ambient" disabled={resRunning || rq.trim().length < 5}>research</button>
            </form>
            <JobBox job={resJob} label="Deep Research" />
          </Panel>

          {reports.length > 0 && (
            <Panel title={`Saved Research Reports (${reports.length})`} bodyClass="p-[13px] space-y-2">
              {reports.map((rep: Any, idx: number) => {
                const isOpen = openReport === idx;
                return (
                  <div key={rep.interaction_id || idx} className="border border-ink-line rounded-[4px] bg-ink-0/60">
                    <button
                      type="button"
                      onClick={() => setOpenReport(isOpen ? null : idx)}
                      className="w-full text-left px-3 py-2 flex items-center justify-between gap-2 hover:bg-ink-2/60 transition-colors cursor-pointer"
                    >
                      <div className="min-w-0">
                        <div className="text-[12.5px] text-fg truncate">{rep.query}</div>
                        <div className="text-2xs text-fg-dim">{rep.agent} · {rep.status}</div>
                      </div>
                      <span className={`text-2xs transition-transform duration-200 ${isOpen ? "rotate-90 text-amber" : "text-fg-dim"}`}>▸</span>
                    </button>
                    {isOpen && (
                      <div className="axia-drawer px-3 pb-3 pt-2 border-t border-ink-line/60 max-h-[420px] overflow-auto">
                        <ProseBlock text={rep.report || rep.note || "No report text."} />
                      </div>
                    )}
                  </div>
                );
              })}
            </Panel>
          )}
        </div>
      )}
      <div className="text-2xs text-fg-dim">Research demo, not investment advice.</div>
    </div>
  );
}

export default function Page() {
  return <Suspense fallback={<div className="text-fg-dim">loading…</div>}><Ask /></Suspense>;
}
