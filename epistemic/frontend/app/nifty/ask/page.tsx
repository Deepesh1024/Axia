"use client";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { Badge, PageHead, Panel } from "@/components/ui";
import { Any, post } from "@/lib/api";

const EXAMPLES = ["Why is HDFCBANK not recommended this week?", "Which sector does the desk trust most, and how sure is it?",
  "Has the desk beaten the baselines over the last year?", "How did the paper portfolio do against NIFTYBEES?"];

function Ask() {
  const sp = useSearchParams();
  const [q, setQ] = useState(sp.get("q") || "");
  const [log, setLog] = useState<{ q: string; a?: Any; err?: string }[]>([]);
  const [busy, setBusy] = useState(false);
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
  return (
    <div className="space-y-3 max-w-4xl">
      <PageHead code="AXIA · ASK GEMINI" title="Ask about this week's calls"
        sub="Gemini answers by calling the desk's own tools (stock, sector, track record, portfolio). Every number in the answer is checked against the tool outputs; unverifiable sentences are removed." />
      <div className="flex flex-wrap gap-1">{EXAMPLES.map((e) => <button key={e} className="btn text-[11.5px]" onClick={() => send(e)} disabled={busy}>{e}</button>)}</div>
      <div className="space-y-3">
        {log.map((x, i) => (
          <div key={i} className="space-y-1">
            <div className="text-amber prose-x">› {x.q}</div>
            {!x.a && !x.err && <div className="text-fg-dim">thinking…</div>}
            {x.err && <div className="text-down">{x.err}</div>}
            {x.a && (
              <Panel title={<span>{x.a.model}</span>} right={<span className="flex gap-1">{x.a.verified ? <Badge v="pass" title="all numbers verified" /> : <Badge v="warn" />}</span>}>
                <div className="prose-x whitespace-pre-wrap">{x.a.answer}</div>
                <div className="mt-2 text-2xs text-fg-dim">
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
      <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); send(q); }}>
        <input className="input flex-1 prose-x" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask about a stock, a sector, the track record or the portfolio…" />
        <button className="btn btn-primary" disabled={busy || q.length < 3}>ask</button>
      </form>
      <div className="text-2xs text-fg-dim">Research demo, not investment advice.</div>
    </div>
  );
}

export default function Page() {
  return <Suspense fallback={<div className="text-fg-dim">loading…</div>}><Ask /></Suspense>;
}
