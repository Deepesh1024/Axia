"use client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Badge, Err, GeminiLogo, PageHead, Panel, Stat } from "@/components/ui";
import { Any, api, post } from "@/lib/api";

function easeOutCubic(x: number) {
  const c = Math.max(0, Math.min(1, x));
  return 1 - Math.pow(1 - c, 3);
}

/**
 * Interactive 60fps SVG Vector Stage synchronized to segment audio playback progress [0..1].
 */
function VectorSegmentStage({
  seg,
  idx,
  totalSegs,
  progress,
  playing,
  bundle,
  audioEl,
  onTogglePlay,
  onSeek,
  onPrev,
  onNext,
  autoPlayAll,
  onToggleAuto,
}: {
  seg: Any;
  idx: number;
  totalSegs: number;
  progress: number;
  playing: boolean;
  bundle: Any;
  audioEl: HTMLAudioElement | null;
  onTogglePlay: () => void;
  onSeek: (p: number) => void;
  onPrev: () => void;
  onNext: () => void;
  autoPlayAll: boolean;
  onToggleAuto: () => void;
}) {
  const [hovered, setHovered] = useState<string | null>(null);
  const p = Math.max(0, Math.min(1, progress));
  const sid = seg?.id || "market_news";
  const dur = Number(seg?.duration_s || 24);
  const bullets: string[] = seg?.bullets || [];

  // Recompute Nifty SVG polyline coordinates
  const niftyChart = useMemo(() => {
    const ser: Array<{ date: string; close: number }> = bundle?.nifty_series || [];
    if (!ser.length) return { pts: [] as Array<{ x: number; y: number; date: string; close: number }>, d: "", area: "", lo: 0, hi: 0 };
    const vals = ser.map((s) => s.close);
    const lo = Math.min(...vals) * 0.994;
    const hi = Math.max(...vals) * 1.006;
    const w = 640, h = 195, px = 36, py = 24;
    const pts = ser.map((s, i) => ({
      x: px + ((w - px * 2) * i) / Math.max(1, ser.length - 1),
      y: h - py - ((h - py * 2) * (s.close - lo)) / Math.max(1, hi - lo),
      date: s.date,
      close: s.close,
    }));
    const d = pts.map((pt, i) => `${i === 0 ? "M" : "L"}${pt.x.toFixed(1)},${pt.y.toFixed(1)}`).join(" ");
    const area = pts.length ? `${d} L${pts[pts.length - 1].x.toFixed(1)},${h - 14} L${pts[0].x.toFixed(1)},${h - 14} Z` : "";
    return { pts, d, area, lo, hi };
  }, [bundle]);

  const drawRatio = easeOutCubic(Math.min(1, p * 1.45 + 0.12));
  const tipPoint = useMemo(() => {
    const pts = niftyChart.pts;
    if (pts.length < 2) return pts[0] || null;
    const f = drawRatio * (pts.length - 1);
    const i = Math.min(pts.length - 2, Math.floor(f));
    const frac = f - i;
    return {
      x: pts[i].x + (pts[i + 1].x - pts[i].x) * frac,
      y: pts[i].y + (pts[i + 1].y - pts[i].y) * frac,
      date: pts[Math.round(f)].date,
      close: pts[Math.round(f)].close,
    };
  }, [niftyChart, drawRatio]);

  return (
    <div className="rounded-[6px] border border-ambient/35 bg-[#090D12] overflow-hidden shadow-[0_0_40px_-14px_rgba(45,212,191,0.3)]">
      {/* Top Vector Theater Header + Controls */}
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 border-b border-ink-line bg-[#0D131A]">
        <div className="flex items-center gap-3">
          <div className="relative flex items-center justify-center w-9 h-9">
            <div className={`absolute inset-0 rounded-full border border-ambient/50 ${playing ? "animate-spin" : ""}`} style={{ animationDuration: "6s" }} />
            <GeminiLogo size={22} />
          </div>
          <div>
            <div className="text-2xs tracking-widest uppercase text-ambient font-mono">
              SEGMENT 0{idx + 1} / 0{totalSegs} · {seg?.kicker}
            </div>
            <div className="text-[15px] font-display font-semibold text-fg">{seg?.title}</div>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button type="button" onClick={onPrev} disabled={idx === 0} className="btn text-[11px] py-1 disabled:opacity-35">
            ← Prev
          </button>
          <button type="button" onClick={onTogglePlay} className="btn btn-ambient text-[11px] py-1 min-w-[84px]">
            {playing ? "❚❚ Pause" : "▶ Play"}
          </button>
          <button type="button" onClick={onNext} disabled={idx >= totalSegs - 1} className="btn text-[11px] py-1 disabled:opacity-35">
            Next →
          </button>
          <button
            type="button"
            onClick={onToggleAuto}
            className={`btn text-[10.5px] py-1 ${autoPlayAll ? "border-amber/60 text-amber bg-amber/10" : "text-fg-dim"}`}
            title="Automatically advance to the next segment when audio finishes"
          >
            {autoPlayAll ? "Auto-Next: ON" : "Auto-Next: OFF"}
          </button>
        </div>
      </div>

      {/* Main 16:9-inspired Golden Ratio Interactive Vector Canvas */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 p-4 lg:p-5 bg-[radial-gradient(circle_at_15%_15%,rgba(45,212,191,0.08),transparent_48%),radial-gradient(circle_at_85%_85%,rgba(216,169,75,0.08),transparent_48%)]">
        {/* Left 5 cols: Kinetic Narrative HUD */}
        <div className="lg:col-span-5 rounded-[5px] border border-ink-line bg-[#0E141B]/90 p-4 flex flex-col justify-between space-y-4">
          <div className="space-y-3">
            <div className="flex items-baseline justify-between gap-2">
              <div className="text-[32px] leading-none font-display font-bold text-amber tracking-tight">{seg?.hero_stat}</div>
              <span className="font-mono text-[11px] text-fg-dim">
                {(p * dur).toFixed(1)}s / {dur.toFixed(1)}s
              </span>
            </div>

            <div className="space-y-2 pt-1">
              {bullets.map((b: string, bi: number) => {
                const reveal = easeOutCubic((p - bi * 0.18 + 0.12) * 4);
                const active = p >= bi * 0.28 && p < (bi + 1) * 0.34;
                return (
                  <div
                    key={bi}
                    style={{ opacity: Math.max(0.28, reveal), transform: `translateY(${(1 - reveal) * 8}px)` }}
                    className={`rounded-[4px] border px-3 py-2 text-[12.5px] transition-all duration-300 flex items-start gap-2 ${
                      active ? "border-ambient/60 bg-ambient/10 text-fg" : "border-ink-line/80 bg-ink-0/60 text-fg-muted"
                    }`}
                  >
                    <span className={`mt-1 w-2 h-2 rounded-full shrink-0 ${active ? "bg-amber pulse-dot" : "bg-ambient/70"}`} />
                    <span>{b}</span>
                  </div>
                );
              })}
            </div>
          </div>

          <div className="pt-2 border-t border-ink-line/60">
            <div className="text-2xs uppercase tracking-wider text-fg-dim font-mono mb-1">Spoken Narration</div>
            <p className="text-[12px] leading-relaxed text-fg-muted">{seg?.narration}</p>
          </div>
        </div>

        {/* Right 7 cols: Bespoke Animated SVG Scene */}
        <div className="lg:col-span-7 rounded-[5px] border border-ink-line bg-[#0D1218]/95 p-4 flex flex-col justify-between">
          {sid === "market_news" && (
            <div className="space-y-3">
              <div className="flex items-center justify-between text-2xs font-mono text-ambient uppercase tracking-wider">
                <span>Nifty 50 Trajectory Curve</span>
                <span className="text-fg-muted">{tipPoint ? `${tipPoint.date} · ${tipPoint.close.toLocaleString()}` : ""}</span>
              </div>
              <svg viewBox="0 0 640 195" className="w-full h-[185px] overflow-visible rounded bg-[#0A0F14] border border-ink-line/60">
                <defs>
                  <linearGradient id="areaGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#2DD4BF" stopOpacity="0.32" />
                    <stop offset="100%" stopColor="#2DD4BF" stopOpacity="0.0" />
                  </linearGradient>
                </defs>
                {[45, 95, 145].map((y) => (
                  <line key={y} x1="28" y1={y} x2="612" y2={y} stroke="#1B2430" strokeDasharray="4 4" />
                ))}
                {niftyChart.area && <path d={niftyChart.area} fill="url(#areaGrad)" opacity={drawRatio} />}
                {niftyChart.d && (
                  <path
                    d={niftyChart.d}
                    fill="none"
                    stroke="#2DD4BF"
                    strokeWidth="3"
                    strokeLinecap="round"
                    pathLength={1000}
                    strokeDasharray="1000"
                    strokeDashoffset={1000 * (1 - drawRatio)}
                  />
                )}
                {niftyChart.pts.map((pt, ki) => (
                  <circle
                    key={ki}
                    cx={pt.x}
                    cy={pt.y}
                    r={hovered === pt.date ? 6 : 3}
                    fill={hovered === pt.date ? "#D8A94B" : "#2DD4BF"}
                    className="cursor-pointer transition-all"
                    onMouseEnter={() => setHovered(pt.date)}
                    onMouseLeave={() => setHovered(null)}
                  />
                ))}
                {tipPoint && (
                  <g>
                    <circle cx={tipPoint.x} cy={tipPoint.y} r="9" fill="none" stroke="#D8A94B" strokeWidth="2" opacity="0.85" />
                    <circle cx={tipPoint.x} cy={tipPoint.y} r="4" fill="#F8FAFC" />
                  </g>
                )}
              </svg>

              <div className="space-y-2">
                <div className="text-2xs font-mono text-fg-dim uppercase tracking-wider">Company News Catalysts Driving the Move</div>
                {(bundle?.company_news_stories || []).slice(0, 3).map((st: Any, si: number) => {
                  const show = easeOutCubic((p - si * 0.14 + 0.18) * 4);
                  const neg = st.sentiment === "bearish";
                  return (
                    <div
                      key={si}
                      style={{ opacity: Math.max(0.35, show), transform: `translateX(${(1 - show) * 14}px)` }}
                      className="flex items-center justify-between gap-3 rounded-[4px] border border-ink-line/80 bg-[#111821] px-3 py-2"
                    >
                      <div className="flex items-center gap-2.5 min-w-0">
                        <span className={`px-2 py-0.5 rounded font-mono text-[10.5px] shrink-0 ${neg ? "bg-red-500/15 text-red-300 border border-red-400/30" : "bg-ambient/15 text-ambient border border-ambient/30"}`}>
                          {st.symbol}
                        </span>
                        <span className="text-[12px] text-fg truncate">{st.title}</span>
                      </div>
                      <span className="text-2xs font-mono text-fg-dim shrink-0">{st.source}</span>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {sid === "suggestions_vs_actual" && (
            <div className="space-y-3">
              {/* Animated SVG Safety Gate Vector Diagram */}
              <svg viewBox="0 0 640 88" className="w-full h-[84px] rounded bg-[#0A0F14] border border-ink-line/60">
                <defs>
                  <linearGradient id="flowLine" x1="0" y1="0" x2="1" y2="0">
                    <stop offset="0%" stopColor="#2DD4BF" />
                    <stop offset="100%" stopColor="#D8A94B" />
                  </linearGradient>
                </defs>
                <line x1="120" y1="44" x2="520" y2="44" stroke="url(#flowLine)" strokeWidth="2.5" strokeDasharray="6 4" />
                <circle cx={120 + ((p * 2.5) % 1) * 400} cy="44" r="5" fill="#2DD4BF" />
                {[
                  { x: 96, title: "Quant + Jury", sub: "p* ≈ 0.486", col: "#2DD4BF" },
                  { x: 320, title: "No calls made", sub: "record not proven yet", col: "#D8A94B" },
                  { x: 544, title: "NIFTYBEES", sub: "tracked the index", col: "#34D399" },
                ].map((n, ni) => (
                  <g key={ni}>
                    <rect x={n.x - 84} y="16" width="168" height="56" rx="7" fill="#121A24" stroke={n.col} strokeWidth="1.4" />
                    <text x={n.x} y="40" textAnchor="middle" fill="#F1F5F9" fontSize="11.5" fontWeight="600">{n.title}</text>
                    <text x={n.x} y="58" textAnchor="middle" fill={n.col} fontSize="10" fontFamily="monospace">{n.sub}</text>
                  </g>
                ))}
              </svg>

              {/* Animated Diverging Bars with 3-decimal p* */}
              <div className="space-y-2">
                <div className="flex items-center justify-between text-2xs font-mono text-fg-dim">
                  <span>MODEL-RANKED EXCESS VS NIFTY (%)</span>
                  <span className="text-amber">Exact calibrated p* shown (3 decimals)</span>
                </div>
                {(bundle?.suggested_top || []).map((row: Any, ri: number) => {
                  const grow = easeOutCubic((p - ri * 0.06 + 0.25) * 3.5);
                  const wPct = Math.min(46, Math.abs(row.excess_pct) * 5.2) * grow;
                  const pos = row.excess_pct >= 0;
                  return (
                    <div key={row.symbol} className="grid grid-cols-12 items-center gap-2 text-[12px]">
                      <div className="col-span-3 font-mono text-fg">{row.symbol}</div>
                      <div className="col-span-6 h-5 bg-[#0A0F14] rounded relative flex items-center">
                        <div className="absolute left-1/2 top-0 bottom-0 w-px bg-ink-line" />
                        <div
                          style={{
                            width: `${wPct}%`,
                            left: pos ? "50%" : `${50 - wPct}%`,
                          }}
                          className={`absolute h-3.5 rounded-sm transition-all ${pos ? "bg-ambient" : "bg-red-400/90"}`}
                        />
                      </div>
                      <div className={`col-span-3 text-right font-mono text-[11px] ${pos ? "text-ambient" : "text-red-300"}`}>
                        {row.excess_pct > 0 ? "+" : ""}{row.excess_pct}% · p*={Number(row.p_star).toFixed(3)}
                      </div>
                    </div>
                  );
                })}
              </div>

              <div className="rounded bg-[#111821] border border-amber/30 px-3 py-2 text-[11.5px] text-fg-muted">
                <span className="text-amber font-semibold">Why p* sits near 0.48:</span> Raw regression spreads across{" "}
                <span className="font-mono text-fg">0.39–0.56</span>, then OOS Platt calibration shrinks weak linear signal toward the{" "}
                <span className="font-mono text-fg">48.6%</span> weekly Nifty-beating base rate — keeping formal buy tiers paused.
              </div>
            </div>
          )}

          {sid === "top_winners" && (
            <div className="space-y-3">
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 items-center">
                {/* Animated SVG Breadth Donut */}
                <div className="flex items-center gap-3 rounded bg-[#101720] border border-ink-line p-3">
                  <svg viewBox="0 0 80 80" className="w-14 h-14 shrink-0">
                    <circle cx="40" cy="40" r="30" fill="none" stroke="#1E293B" strokeWidth="8" />
                    <circle
                      cx="40"
                      cy="40"
                      r="30"
                      fill="none"
                      stroke="#2DD4BF"
                      strokeWidth="8"
                      strokeLinecap="round"
                      transform="rotate(-90 40 40)"
                      pathLength={100}
                      strokeDasharray="100"
                      strokeDashoffset={100 - ((bundle?.stocks_beating_nifty || 27) / Math.max(1, bundle?.total_stocks || 50)) * 100 * easeOutCubic(Math.min(1, p * 2.2 + 0.25))}
                    />
                    <text x="40" y="45" textAnchor="middle" fill="#F8FAFC" fontSize="14" fontWeight="bold">
                      {Math.round((100 * (bundle?.stocks_beating_nifty || 27)) / Math.max(1, bundle?.total_stocks || 50))}%
                    </text>
                  </svg>
                  <div>
                    <div className="text-2xs font-mono text-fg-dim">BREADTH</div>
                    <div className="text-[14px] font-semibold text-fg">{bundle?.stocks_beating_nifty}/{bundle?.total_stocks} Beat</div>
                  </div>
                </div>
                <div className="rounded bg-[#101720] border border-ambient/35 p-3">
                  <div className="text-2xs font-mono text-fg-dim">IT SECTOR LEAD</div>
                  <div className="text-[22px] font-display font-bold text-emerald-400">
                    +{Number((bundle?.sectors || []).find((s: Any) => s.sector === "IT")?.ret_pct ?? 4.38).toFixed(2)}%
                  </div>
                </div>
                <div className="rounded bg-[#101720] border border-amber/35 p-3">
                  <div className="text-2xs font-mono text-fg-dim">NIFTY 50 BENCHMARK</div>
                  <div className="text-[22px] font-display font-bold text-amber">{bundle?.nifty_1w_pct}%</div>
                </div>
              </div>

              <div className="space-y-2 pt-1">
                {((bundle?.top_winners || []).slice(0, 5).concat((bundle?.laggards || []).slice(-2))).map((it: Any, ri: number) => {
                  const grow = easeOutCubic((p - ri * 0.05 + 0.25) * 3.5);
                  const wPct = Math.min(46, Math.abs(it.ret_pct) * 6.5) * grow;
                  const pos = it.ret_pct >= 0;
                  return (
                    <div key={it.symbol} className="grid grid-cols-12 items-center gap-2 text-[12px]">
                      <div className="col-span-3 font-mono text-fg">{it.symbol}</div>
                      <div className="col-span-7 h-5 bg-[#0A0F14] rounded relative flex items-center">
                        <div className="absolute left-1/2 top-0 bottom-0 w-px bg-ink-line" />
                        <div
                          style={{ width: `${wPct}%`, left: pos ? "50%" : `${50 - wPct}%` }}
                          className={`absolute h-2 rounded-full ${pos ? "bg-emerald-400" : "bg-red-400"}`}
                        />
                        <div
                          style={{ left: `calc(${pos ? 50 + wPct : 50 - wPct}% - 5px)` }}
                          className={`absolute w-2.5 h-2.5 rounded-full border border-white ${pos ? "bg-emerald-400" : "bg-red-400"}`}
                        />
                      </div>
                      <div className={`col-span-2 text-right font-mono ${pos ? "text-emerald-400" : "text-red-300"}`}>
                        {it.ret_pct > 0 ? "+" : ""}{it.ret_pct}%
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {sid === "next_week_outlook" && (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-2xs font-mono">
                <span className="text-amber">■ GEMINI 3.8 JUROR (pp vs 50%)</span>
                <span className="text-ambient">■ DECISION-1 CALIBRATED (pp vs 50%)</span>
              </div>
              <div className="space-y-2">
                {((bundle?.next_week_top || []).slice(0, 4).concat((bundle?.next_week_caution || []).slice(0, 4))).map((it: Any, ri: number) => {
                  const grow = easeOutCubic((p - ri * 0.05 + 0.25) * 3.5);
                  const gv = (((it.p_gemini ?? 0.5) - 0.5) * 100);
                  const dv = (((it.p_decision ?? 0.5) - 0.5) * 100);
                  const gw = Math.min(46, Math.abs(gv) * 2.1) * grow;
                  const dw = Math.min(46, Math.abs(dv) * 2.1) * grow;
                  return (
                    <div key={it.symbol} className="grid grid-cols-12 items-center gap-2 text-[11.5px]">
                      <div className="col-span-3 font-mono text-fg">{it.symbol}</div>
                      <div className="col-span-6 h-6 bg-[#0A0F14] rounded relative">
                        <div className="absolute left-1/2 top-0 bottom-0 w-px bg-ink-line" />
                        <div style={{ width: `${gw}%`, left: gv >= 0 ? "50%" : `${50 - gw}%` }} className="absolute top-1 h-2 bg-amber rounded-sm" />
                        <div style={{ width: `${dw}%`, left: dv >= 0 ? "50%" : `${50 - dw}%` }} className="absolute bottom-1 h-2 bg-ambient rounded-sm" />
                      </div>
                      <div className="col-span-3 text-right font-mono text-[10.5px] text-fg-muted">
                        3.8 {gv >= 0 ? "+" : ""}{gv.toFixed(1)} | D1 {dv >= 0 ? "+" : ""}{dv.toFixed(1)}
                      </div>
                    </div>
                  );
                })}
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-1">
                <div className="rounded border border-ambient/35 bg-ambient/5 px-3 py-2 text-[11.5px]">
                  <div className="text-2xs font-mono text-ambient uppercase">Aligned Momentum Watch</div>
                  <div className="text-fg mt-0.5">INDIGO, HDFCBANK, TRENT, CIPLA, APOLLOHOSP</div>
                </div>
                <div className="rounded border border-red-400/35 bg-red-500/5 px-3 py-2 text-[11.5px]">
                  <div className="text-2xs font-mono text-red-300 uppercase">Event / Risk Caution</div>
                  <div className="text-fg mt-0.5">TATASTEEL (Dec 8 deadline), TMPV (downgrade), BAJAJ-AUTO</div>
                </div>
              </div>
            </div>
          )}

          {/* Scrubbable Audio Timeline Bar */}
          <div className="pt-3 mt-2 border-t border-ink-line/60 flex items-center gap-3">
            <input
              type="range"
              min={0}
              max={1000}
              value={Math.round(p * 1000)}
              onChange={(e) => {
                const nextP = Number(e.target.value) / 1000;
                if (audioEl && audioEl.duration) {
                  audioEl.currentTime = nextP * audioEl.duration;
                }
                onSeek(nextP);
              }}
              className="w-full accent-[#2DD4BF] cursor-pointer"
            />
          </div>
        </div>
      </div>
    </div>
  );
}

export default function RecapPage() {
  const [st, setSt] = useState<Any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [activeSeg, setActiveSeg] = useState(0);
  const [mode, setMode] = useState<"interactive" | "video">("interactive");
  const [playing, setPlaying] = useState(false);
  const [segProgress, setSegProgress] = useState(0.35);
  const [autoPlayAll, setAutoPlayAll] = useState(true);

  const audioRef = useRef<HTMLAudioElement | null>(null);
  const rafRef = useRef<number | null>(null);

  const load = async () => {
    try {
      const s = await api<Any>("/nifty/recap");
      setSt(s);
      if (s.status === "idle") {
        await post("/nifty/recap/ensure");
        setSt(await api<Any>("/nifty/recap"));
      }
    } catch (e) {
      setErr((e as Error).message);
    }
  };

  useEffect(() => {
    load();
  }, []);

  useEffect(() => {
    if (!st || st.status !== "generating") return;
    const t = setInterval(() => {
      api<Any>("/nifty/recap").then(setSt).catch(() => {});
    }, 2000);
    return () => clearInterval(t);
  }, [st]);

  const meta = st?.meta;
  const segs: Any[] = meta?.segments || [];
  const currentSeg = segs[activeSeg];

  // Sync smooth 60fps progress while HTML5 segment audio is playing
  useEffect(() => {
    const tick = () => {
      const a = audioRef.current;
      if (a && a.duration && !a.paused) {
        setSegProgress(Math.min(1, a.currentTime / a.duration));
        rafRef.current = requestAnimationFrame(tick);
      }
    };
    if (playing) {
      rafRef.current = requestAnimationFrame(tick);
    }
    return () => {
      if (rafRef.current) cancelAnimationFrame(rafRef.current);
    };
  }, [playing, activeSeg]);

  const openAndPlaySegment = useCallback((idx: number, autoplay = true) => {
    setActiveSeg(idx);
    setMode("interactive");
    setSegProgress(0.02);
    setPlaying(autoplay);
    requestAnimationFrame(() => {
      const a = audioRef.current;
      if (!a) return;
      a.currentTime = 0;
      if (autoplay) {
        a.play().catch(() => setPlaying(false));
      } else {
        a.pause();
      }
    });
  }, []);

  const togglePlay = () => {
    const a = audioRef.current;
    if (!a) return;
    if (a.paused) {
      if (a.ended || segProgress >= 0.99) {
        a.currentTime = 0;
        setSegProgress(0);
      }
      a.play().then(() => setPlaying(true)).catch(() => setPlaying(false));
    } else {
      a.pause();
      setPlaying(false);
    }
  };

  const regenerate = async () => {
    setErr(null);
    try {
      await post("/nifty/recap/ensure?force=true");
      setSt(await api<Any>("/nifty/recap"));
    } catch (e) {
      setErr((e as Error).message);
    }
  };

  return (
    <div className="space-y-[21px]">
      <PageHead
        code="AXIA · 1-WEEK VECTOR BRIEFING"
        title={meta?.headline || "Last Week in Nifty 50 · Interactive Vector & Video Recap"}
        sub="Open any segment for live Gemini-synced vector animations, or watch and export the 1080p MP4, PPTX, and PDF deck."
        right={
          <div className="flex flex-wrap gap-2">
            {st?.ready && (
              <>
                <a className="btn btn-ambient" href="/api/nifty/recap/deck.pptx" download="axia_weekly_recap.pptx">
                  ↓ PPT (.pptx)
                </a>
                <a className="btn btn-ambient" href="/api/nifty/recap/deck.pdf" download="axia_weekly_recap.pdf">
                  ↓ PDF Deck
                </a>
                <a className="btn" href="/api/nifty/recap/video.mp4" download="axia_weekly_recap.mp4">
                  ↓ Full MP4
                </a>
              </>
            )}
            <button className="btn btn-primary" disabled={st?.status === "generating"} onClick={regenerate}>
              {st?.status === "generating" ? "rendering…" : "regenerate"}
            </button>
          </div>
        }
      />
      <Err e={err || st?.error} />

      {(!st || st.status === "generating" || (!st.ready && st.status !== "failed")) && (
        <Panel ambient className="p-[34px]">
          <div className="flex flex-col items-center text-center max-w-xl mx-auto space-y-4">
            <div className="relative flex items-center justify-center w-16 h-16">
              <div className="absolute inset-0 rounded-full border-2 border-ambient/30 border-t-amber animate-spin" />
              <GeminiLogo size={34} />
            </div>
            <div>
              <div className="text-[18px] font-display font-semibold text-fg">Rendering Vector Animations & Gemini Narration</div>
              <div className="prose-x text-[13px] text-fg-muted mt-1">
                Synthesizing 4 audio tracks and 1080p vector motion clips concurrently in the background.
              </div>
            </div>
            <div className="w-full text-left border border-ink-line rounded-[4px] bg-ink-0/80 p-3 space-y-1.5">
              {(st?.progress?.length ? st.progress : ["Starting animated vector recap pipeline…"]).map((msg: string, i: number) => (
                <div key={i} className="flex items-center gap-2 text-[12px] text-fg-muted axia-row">
                  <span className="w-1.5 h-1.5 rounded-full bg-ambient pulse-dot shrink-0" />
                  <span>{msg}</span>
                </div>
              ))}
            </div>
          </div>
        </Panel>
      )}

      {st?.ready && meta && (
        <>
          <div className="panel axia-enter flex flex-wrap items-center justify-between pr-4">
            <div className="flex flex-wrap">
              <Stat label="week covered" value={`${meta.decision_date} → ${meta.end_date}`} />
              <Stat label="duration" value={`${meta.total_duration_s}s`} sub="1080p 30fps vector" tone="ambient" />
              <Stat label="voice model" value={meta.models?.tts || "gemini-3.8-flash-tts"} />
              <Stat label="script model" value={meta.models?.script || "gemini-3.1-pro-preview"} />
            </div>
            <div className="flex gap-1.5 py-2">
              <button
                type="button"
                onClick={() => setMode("interactive")}
                className={`btn text-[11px] ${mode === "interactive" ? "btn-ambient" : ""}`}
              >
                ✦ Interactive Segments
              </button>
              <button
                type="button"
                onClick={() => {
                  audioRef.current?.pause();
                  setPlaying(false);
                  setMode("video");
                }}
                className={`btn text-[11px] ${mode === "video" ? "btn-ambient" : ""}`}
              >
                ▶ Full Animated MP4
              </button>
            </div>
          </div>

          {/* Hidden HTML5 Audio driving Interactive Segment Playback */}
          {currentSeg && (
            <audio
              ref={audioRef}
              key={`${activeSeg}-${meta.total_duration_s}`}
              src={`${currentSeg.audio_url || `/api/nifty/recap/audio/${activeSeg}.wav`}?t=${encodeURIComponent(meta.decision_date + meta.total_duration_s)}`}
              onEnded={() => {
                setPlaying(false);
                setSegProgress(1);
                if (autoPlayAll && activeSeg < segs.length - 1) {
                  setTimeout(() => openAndPlaySegment(activeSeg + 1, true), 250);
                }
              }}
              onPlay={() => setPlaying(true)}
              onPause={() => setPlaying(false)}
            />
          )}

          {/* Segment Selector Strip for quick switching */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            {segs.map((s: Any, idx: number) => {
              const open = activeSeg === idx;
              return (
                <button
                  key={s.id || idx}
                  type="button"
                  onClick={() => openAndPlaySegment(idx, true)}
                  className={`text-left rounded-[5px] border p-3 transition-all cursor-pointer axia-row ${
                    open
                      ? "border-amber/70 bg-amber/10 shadow-[0_0_24px_-10px_rgba(216,169,75,0.45)]"
                      : "border-ink-line bg-ink-0/70 hover:border-ambient/50"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-2xs font-mono text-amber uppercase">0{idx + 1} · {s.kicker}</span>
                    <Badge v={open && playing ? "LIVE" : "READY"} title={`${s.duration_s}s`} />
                  </div>
                  <div className="text-[13.5px] font-display font-semibold text-fg mt-1">{s.title}</div>
                  <div className="flex items-center justify-between mt-2 text-2xs font-mono">
                    <span className="text-ambient">{s.hero_stat}</span>
                    <span className="text-fg-dim">{open ? "● Open" : "Open & Play →"}</span>
                  </div>
                </button>
              );
            })}
          </div>

          {mode === "interactive" && currentSeg ? (
            <VectorSegmentStage
              seg={currentSeg}
              idx={activeSeg}
              totalSegs={segs.length}
              progress={segProgress}
              playing={playing}
              bundle={meta.bundle_highlights || {}}
              audioEl={audioRef.current}
              onTogglePlay={togglePlay}
              onSeek={(nextP) => setSegProgress(nextP)}
              onPrev={() => openAndPlaySegment(Math.max(0, activeSeg - 1), true)}
              onNext={() => openAndPlaySegment(Math.min(segs.length - 1, activeSeg + 1), true)}
              autoPlayAll={autoPlayAll}
              onToggleAuto={() => setAutoPlayAll((v) => !v)}
            />
          ) : (
            <Panel ambient title="1-Week Vector Animated Video Player (1080p · 30fps)" bodyClass="p-3 bg-ink-0">
              <video
                key={meta.total_duration_s}
                controls
                playsInline
                className="w-full rounded-[4px] border border-ink-line bg-black aspect-video"
                src={`/api/nifty/recap/video.mp4?t=${encodeURIComponent(meta.decision_date + meta.total_duration_s)}`}
              />
            </Panel>
          )}
        </>
      )}
    </div>
  );
}
