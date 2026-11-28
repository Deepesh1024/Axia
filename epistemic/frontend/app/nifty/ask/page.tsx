"use client";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { Badge, Err, JobBox, PageHead, Panel } from "@/components/ui";
import { Any, post, useFetch, useJob } from "@/lib/api";

const EXAMPLES = [
  "Why is HDFCBANK not recommended this week?",
  "Which sector does the desk trust most, and how sure is it?",
  "Has the desk beaten the baselines over the last year?",
  "How did the paper portfolio do against NIFTYBEES?",
];

const RESEARCH_EXAMPLES = [
  "Why did Indian large-cap equity momentum reverse during 2025-2026?",
  "Key regulatory and RBI policy developments affecting Nifty 50 Banking stocks in Nov 2026",
];

function Ask() {
  const sp = useSearchParams();
  const [q, setQ] = useState(sp.get("q") || "");
  const [log, setLog] = useState<{ q: string; a?: Any; err?: string }[]>([]);
  const [busy, setBusy] = useState(false);

  const [rq, setRq] = useState("");
  const [maxDepth, setMaxDepth] = useState(false);
  const [openReport, setOpenReport] = useState<number | null>(0);
  const { data: savedResearch, reload: reloadResearch } = useFetch<Any>("/nifty/research");
  const { job: resJob, start: startResearch, running: resRunning } = useJob(() => reloadResearch());

  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth" }); }, [log]);

  const send = async (text: string) => {
    if (!text.trim()) return;
    setBusy(true);
    setLog((l) => [...l, { q: text }]);
    setQ("");
    try {
      const a = await post("/nifty/ask", { question: text });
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
    <div className="space-y-[21px]">
      <PageHead
        code="AXIA · ASK GEMINI & DEEP RESEARCH"
        title="Grounded Q&A and Autonomous Web Research"
        sub="Left (61.8%): Gemini 3.8 Flash calls the desk's deterministic tools and verifies every number. Right (38.2%): Deep Research Agent autonomously investigates live web sources (forward-only; never mixed into replay)."
      />
      <div className="grid grid-cols-1 xl:grid-cols-golden gap-[21px] items-start">
        <Panel
          className="stagger-1"
          title="Desk Q&A Responder · gemini-3.8-flash (numeric verified)"
          bodyClass="p-[13px] space-y-3"
        >
          <div className="flex flex-wrap gap-1.5">
            {EXAMPLES.map((e) => (
              <button key={e} className="btn text-[11.5px]" onClick={() => send(e)} disabled={busy}>{e}</button>
            ))}
          </div>
          <div className="space-y-3 min-h-[220px]">
            {!log.length && (
              <div className="text-fg-dim prose-x text-[12.5px] py-6 border border-dashed border-ink-line rounded-[3px] text-center">
                Ask about any Nifty 50 stock, sector confidence, track record, or portfolio performance.
              </div>
            )}
            {log.map((x, i) => (
              <div key={i} className="space-y-1.5 axia-drawer">
                <div className="text-amber prose-x font-medium">› {x.q}</div>
                {!x.a && !x.err && <div className="text-ambient text-[12px] animate-pulse">calling tools & verifying numbers…</div>}
                {x.err && <Err e={x.err} />}
                {x.a && (
                  <Panel
                    title={<span>{x.a.model}</span>}
                    right={<span className="flex gap-1">{x.a.verified ? <Badge v="pass" title="all numbers verified" /> : <Badge v="warn" />}</span>}
                  >
                    <div className="prose-x whitespace-pre-wrap">{x.a.answer}</div>
                    <div className="mt-2 pt-2 border-t border-ink-line/60 text-2xs text-fg-dim">
                      {x.a.tool_calls?.length ? `tools: ${x.a.tool_calls.map((t: Any) => `${t.name}(${t.args ? JSON.stringify(t.args) : ""})`).join(", ")}` : "no tool calls"}
                      {x.a.unverified_numbers?.length ? <span className="text-down"> · unverified numbers removed: {x.a.unverified_numbers.join(", ")}</span> : ""}
                      {x.a.injection_flags?.length ? <span className="text-down"> · injection pattern in question flagged</span> : ""}
                    </div>
                  </Panel>
                )}
              </div>
            ))}
            <div ref={end} />
          </div>
          <form className="flex gap-2 pt-1" onSubmit={(e) => { e.preventDefault(); send(q); }}>
            <input className="input flex-1 prose-x" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask about a stock, a sector, the track record or the portfolio…" />
            <button className="btn btn-primary" disabled={busy || q.length < 3}>ask</button>
          </form>
        </Panel>

        <div className="space-y-[13px]">
          <Panel
            ambient
            className="stagger-2"
            title="Deep Research Agent (forward-only)"
            right={<Badge v="LIVE" title="Autonomous multi-step web research" />}
            bodyClass="p-[13px] space-y-2.5"
          >
            <div className="text-2xs text-fg-muted prose-x">
              Runs <span className="text-ambient">{maxDepth ? "deep-research-max-preview-04-2026" : "deep-research-preview-04-2026"}</span> via Interactions API (runs several minutes in the background).
            </div>
            <div className="flex gap-1.5">
              <button type="button" onClick={() => setMaxDepth(false)} className={`btn flex-1 text-[11px] py-1 ${!maxDepth ? "btn-ambient" : ""}`}>
                Standard
              </button>
              <button type="button" onClick={() => setMaxDepth(true)} className={`btn flex-1 text-[11px] py-1 ${maxDepth ? "btn-primary" : ""}`}>
                Max Depth
              </button>
            </div>
            <div className="flex flex-col gap-1.5">
              {RESEARCH_EXAMPLES.map((ex) => (
                <button key={ex} type="button" className="btn text-left justify-start text-[11px] text-fg-muted" disabled={resRunning} onClick={() => launchResearch(ex)}>
                  ↗ {ex}
                </button>
              ))}
            </div>
            <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); launchResearch(rq); }}>
              <input className="input flex-1 text-[12px]" value={rq} onChange={(e) => setRq(e.target.value)} placeholder="Research topic (e.g. HDFCBANK NIM outlook)…" />
              <button className="btn btn-ambient" disabled={resRunning || rq.trim().length < 5}>research</button>
            </form>
            <JobBox job={resJob} label="Deep Research" />
          </Panel>

          {reports.length > 0 && (
            <Panel className="stagger-3" title={`Saved Research Reports (${reports.length})`} bodyClass="p-[13px] space-y-2 max-h-[460px] overflow-auto">
              {reports.map((rep: Any, idx: number) => {
                const isOpen = openReport === idx;
                return (
                  <div key={rep.interaction_id || idx} className="border border-ink-line rounded-[3px] bg-ink-0/60">
                    <button
                      type="button"
                      onClick={() => setOpenReport(isOpen ? null : idx)}
                      className="w-full text-left px-2.5 py-2 flex items-center justify-between gap-2 hover:bg-ink-2/60 transition-colors cursor-pointer"
                    >
                      <div className="min-w-0">
                        <div className="text-[12px] text-fg truncate">{rep.query}</div>
                        <div className="text-2xs text-fg-dim">{rep.agent} · {rep.status}</div>
                      </div>
                      <span className={`text-2xs transition-transform duration-200 ${isOpen ? "rotate-90 text-amber" : "text-fg-dim"}`}>▸</span>
                    </button>
                    {isOpen && (
                      <div className="axia-drawer px-2.5 pb-2.5 pt-1 border-t border-ink-line/60 prose-x text-[12px] whitespace-pre-wrap text-fg-muted max-h-[300px] overflow-auto">
                        {rep.report || rep.note || "No report text."}
                      </div>
                    )}
                  </div>
                );
              })}
            </Panel>
          )}
        </div>
      </div>
      <div className="text-2xs text-fg-dim">Research demo, not investment advice.</div>
    </div>
  );
}

export default function Page() {
  return <Suspense fallback={<div className="text-fg-dim">loading…</div>}><Ask /></Suspense>;
}
