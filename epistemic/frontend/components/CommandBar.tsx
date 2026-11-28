"use client";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { ResultCards } from "@/components/cards";
import { GeminiLogo } from "@/components/ui";
import { Any, post, useVariant } from "@/lib/api";

const HOLD_KEY = "axia.holdings";
const EXAMPLES = [
  "Simulate 50% HDFC Bank and 50% TCS for the next month",
  "What if the Nifty falls 5%?",
  "Anything in the news I should read?",
  "Compare Infosys and TCS",
];

/** Fire a command from anywhere in the app (e.g. a suggestion chip). */
export function runCommand(text: string) {
  window.dispatchEvent(new CustomEvent("axia:command", { detail: text }));
}

function loadHoldings(): Any[] {
  try { return JSON.parse(localStorage.getItem(HOLD_KEY) || "[]"); } catch { return []; }
}

export default function CommandBar() {
  const router = useRouter();
  const [variant, setVariant] = useVariant();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [listening, setListening] = useState(false);
  const [res, setRes] = useState<Any>(null);
  const [heard, setHeard] = useState("");
  const [holdings, setHoldings] = useState<Any[]>([]);
  const input = useRef<HTMLInputElement>(null);
  const rec = useRef<Any>(null);
  const listeningUsed = useRef(false);
  const variantRef = useRef(variant);
  variantRef.current = variant;

  useEffect(() => { setHoldings(loadHoldings()); }, []);

  const run = useCallback(async (raw: string) => {
    const q = raw.trim();
    if (q.length < 2) return;
    setBusy(true);
    setHeard(q);
    setText("");
    try {
      const r = await post("/axia/command", { text: q, variant: variantRef.current, holdings: loadHoldings() });
      setRes(r);
      if (r.remember_holdings?.length) {
        try { localStorage.setItem(HOLD_KEY, JSON.stringify(r.remember_holdings)); } catch {}
        setHoldings(r.remember_holdings);
        window.dispatchEvent(new Event("axia:holdings"));
      }
      for (const a of r.actions || []) {
        if (a.type === "navigate") router.push(a.href);
        if (a.type === "set_variant") setVariant(a.value);
      }
      try {
        if (r.say && "speechSynthesis" in window && listeningUsed.current) {
          const u = new SpeechSynthesisUtterance(r.say);
          u.lang = "en-IN";
          window.speechSynthesis.speak(u);
        }
      } catch {}
    } catch (e) {
      setRes({ say: (e as Error).message, cards: [], error: true });
    } finally {
      setBusy(false);
      listeningUsed.current = false;
    }
  }, [router, setVariant]);

  useEffect(() => {
    const onCmd = (e: Event) => run((e as CustomEvent).detail);
    const onKey = (e: KeyboardEvent) => {
      const typing = ["INPUT", "TEXTAREA", "SELECT"].includes((e.target as HTMLElement)?.tagName);
      if ((e.key === "k" && (e.metaKey || e.ctrlKey)) || (e.key === "/" && !typing)) {
        e.preventDefault();
        input.current?.focus();
      }
      if (e.key === "Escape") setRes(null);
    };
    window.addEventListener("axia:command", onCmd);
    window.addEventListener("keydown", onKey);
    return () => { window.removeEventListener("axia:command", onCmd); window.removeEventListener("keydown", onKey); };
  }, [run]);

  // detected after mount so server and browser render the same HTML (avoids a hydration mismatch)
  const [SR, setSR] = useState<Any>(null);
  useEffect(() => { setSR(() => (window as Any).SpeechRecognition || (window as Any).webkitSpeechRecognition || null); }, []);
  const toggleMic = () => {
    if (!SR) return;
    if (listening) { rec.current?.stop(); return; }
    const r = new SR();
    r.lang = "en-IN";
    r.interimResults = true;
    r.continuous = false;
    r.onresult = (e: Any) => {
      const t = Array.from(e.results).map((x: Any) => x[0].transcript).join(" ");
      setText(t);
      if (e.results[e.results.length - 1].isFinal) { listeningUsed.current = true; run(t); }
    };
    r.onend = () => setListening(false);
    r.onerror = () => setListening(false);
    rec.current = r;
    setListening(true);
    r.start();
  };

  return (
    <div className="sticky bottom-3 z-40 mt-6">
      {(res || busy) && (
        <div className="mb-2 rounded-[8px] border border-ambient/40 bg-ink-0/95 backdrop-blur p-[13px] max-h-[62vh] overflow-auto shadow-[0_-8px_40px_-12px_rgba(0,0,0,0.8)] axia-drawer">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-start gap-2">
              <GeminiLogo size={18} />
              <div>
                <div className="text-2xs text-fg-dim">“{heard}”</div>
                {busy ? <div className="text-ambient text-[13px] animate-pulse">working on it…</div>
                  : <div className={`prose-x text-[14px] ${res?.error ? "text-down" : "text-fg"}`}>{res?.say}</div>}
              </div>
            </div>
            <button className="text-fg-dim hover:text-fg text-[13px]" onClick={() => setRes(null)} aria-label="close">✕</button>
          </div>
          {!busy && res?.cards?.length > 0 && <div className="mt-3"><ResultCards cards={res.cards} /></div>}
          {!busy && res?.model && <div className="text-2xs text-fg-dim mt-2">Gemini chose: {(res.tool_calls || []).map((t: Any) => t.name).join(", ") || "no action"} · {res.model} · numbers computed by AXIA, not written by the model</div>}
        </div>
      )}
      <form onSubmit={(e) => { e.preventDefault(); run(text); }}
        className="flex items-center gap-2 rounded-full border border-amber/45 bg-ink-1/95 backdrop-blur px-3 py-2 shadow-[0_8px_30px_-10px_rgba(216,169,75,0.35)]">
        <GeminiLogo size={18} />
        <input ref={input} value={text} onChange={(e) => setText(e.target.value)}
          placeholder={listening ? "Listening… say “Hey Gemini, …”" : "Hey Gemini, simulate 50% HDFC Bank and 50% TCS for a month…  (⌘K)"}
          className="flex-1 bg-transparent outline-none text-[13.5px] text-fg placeholder:text-fg-dim" />
        {holdings.length > 0 && (
          <span className="hidden md:inline-flex items-center gap-1 text-2xs text-fg-dim" title="Used when you say 'my portfolio'">
            my mix: {holdings.slice(0, 3).map((h: Any) => h.symbol).join(", ")}{holdings.length > 3 ? "…" : ""}
            <button type="button" className="hover:text-down" onClick={() => { try { localStorage.removeItem(HOLD_KEY); } catch {} setHoldings([]); window.dispatchEvent(new Event("axia:holdings")); }}>✕</button>
          </span>
        )}
        {SR && (
          <button type="button" onClick={toggleMic} title="Speak"
            className={`h-7 w-7 rounded-full border flex items-center justify-center text-[13px] ${listening ? "border-down text-down animate-pulse" : "border-ink-line text-fg-muted hover:text-amber"}`}>●</button>
        )}
        <button className="btn btn-primary py-1 rounded-full" disabled={busy || text.trim().length < 2}>{busy ? "…" : "go"}</button>
      </form>
      {!res && !busy && (
        <div className="flex flex-wrap gap-1.5 mt-1.5 justify-center">
          {EXAMPLES.map((e) => <button key={e} className="text-2xs text-fg-dim hover:text-amber border border-ink-line rounded-full px-2 py-0.5" onClick={() => run(e)}>{e}</button>)}
        </div>
      )}
    </div>
  );
}
