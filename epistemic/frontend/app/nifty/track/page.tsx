"use client";
import Link from "next/link";
import { Lines } from "@/components/charts";
import { AuditTable, Badge, Err, JobBox, Json, PageHead, Panel, Stat } from "@/components/ui";
import { Any, num, pct, useFetch, useJob, useVariant } from "@/lib/api";

export default function Track() {
  const [variant] = useVariant();
  const { data: t, error, reload } = useFetch<Any>(`/nifty/track?variant=${variant}`, [variant]);
  const { job, start, running } = useJob(() => reload());
  const s = t?.scores?.replay_52w;
  const jury = s?.models?.[0];
  const probe = t?.gemini_probe;
  return (
    <div className="space-y-3">
      <PageHead code={`AXIA · TRACK RECORD · ${variant}`} title="Does the desk beat simple baselines?"
        sub="Every model, including the jury and the baselines, is scored on the same calls. The skill rule was written down before the first replay ran." />
      <Err e={error} />
      <JobBox job={job} label="Gemini probe" />
      {s && (
        <>
          <div className={`border px-3 py-2 prose-x ${s.skill_claim.met ? "border-up/60 text-up" : "border-amber/60 text-amber bg-amber/5"}`}>
            <b>{s.skill_claim.met ? "Skill demonstrated." : "No demonstrated skill."}</b> Rule: {s.skill_claim.rule}.
          </div>
          <Panel title="Test family (both pre-registered variants; Bonferroni α = 0.025 each)" bodyClass="">
            <table className="tbl">
              <thead><tr><th>variant</th><th className="num">calls</th><th className="num">jury skill</th><th>90% interval</th><th className="num">cross-sect. hit</th><th className="num">DM p</th><th>skill claim</th></tr></thead>
              <tbody>{(t.family || []).map((f: Any) => (
                <tr key={f.variant} className={f.variant === variant ? "bg-ink-2" : ""}>
                  <td>{f.variant}<div className="text-2xs text-fg-dim">{f.label}</div></td>
                  <td className="num">{f.n_calls}</td>
                  <td className={`num ${f.jury.bss_vs_base_rate > 0 ? "text-up" : "text-down"}`}>{f.jury.bss_vs_base_rate.toFixed(4)}</td>
                  <td className="text-2xs">[{f.jury.bss_ci90[0].toFixed(4)}, {f.jury.bss_ci90[1].toFixed(4)}]</td>
                  <td className="num">{pct(f.jury.relative_hit_rate, 1)}</td><td className="num">{num(f.jury.dm_p, 3)}</td>
                  <td>{f.skill_claim.met ? <Badge v="pass" /> : <Badge v="fail" />}</td>
                </tr>))}</tbody>
            </table>
            <div className="p-2 text-2xs text-fg-dim">H4 was pre-registered (ledger entry PREREG-H4) before any H4 code or result existed. A DM p below 0.05 with negative skill means significantly worse than the base rate.</div>
          </Panel>
          <div className="panel flex flex-wrap">
            <Stat label="replay calls" value={s.n_calls} sub={`${s.n_weeks} decisions`} />
            <Stat label="jury Brier skill" value={jury.bss_vs_base_rate.toFixed(4)} sub={`90% [${jury.bss_ci90[0].toFixed(4)}, ${jury.bss_ci90[1].toFixed(4)}]`} />
            <Stat label="jury DM p vs base rate" value={num(jury.dm_p, 3)} />
            <Stat label="cross-sectional hit" value={pct(jury.relative_hit_rate, 1)} />
            <Stat label="rank IC (mu vs excess)" value={num(s.rank_ic.mean, 4)} sub={`NW t ${num(s.rank_ic.t_nw, 2)}`} />
            <Stat label="stocks beating Nifty" value={pct(s.base_rate_outperform, 1)} sub="base rate in this window" />
            <Stat label="LIVE weeks scored" value={t.scores.live.n_calls} sub="first LIVE outcome pending" tone="amber" />
          </div>
          <Panel title={s.label} bodyClass="">
            <table className="tbl">
              <thead><tr><th>model</th><th className="num">Brier</th><th className="num">skill vs base rate</th><th>90% interval</th><th className="num">abs. hit</th><th className="num">cross-sect. hit</th><th className="num">DM p</th></tr></thead>
              <tbody>{s.models.map((m: Any) => (
                <tr key={m.model} className={m.model.startsWith("B") ? "text-fg-muted" : ""}>
                  <td>{m.model}</td><td className="num">{m.brier.toFixed(4)}</td>
                  <td className={`num ${m.bss_vs_base_rate > 0 ? "text-up" : "text-down"}`}>{m.bss_vs_base_rate.toFixed(4)}</td>
                  <td className="text-2xs">[{m.bss_ci90[0].toFixed(4)}, {m.bss_ci90[1].toFixed(4)}]</td>
                  <td className="num">{m.hit_rate == null ? "—" : pct(m.hit_rate, 1)}</td>
                  <td className="num">{m.relative_hit_rate == null ? "—" : pct(m.relative_hit_rate, 1)}</td>
                  <td className="num">{m.dm_p == null ? "—" : m.dm_p.toFixed(3)}</td>
                </tr>))}</tbody>
            </table>
            <div className="p-2 text-2xs text-fg-dim">{Object.entries(s.methods).map(([k, v]) => `${k}: ${v}`).join(" · ")}</div>
          </Panel>
          <div className="grid grid-cols-1 xl:grid-cols-2 gap-3">
            <Panel title="Calibration of the jury (mean p* vs observed share beating Nifty)">
              <Lines data={s.calibration.map((c: Any) => ({ ...c, ideal: c.mean_p }))} x="bin" ys={["observed", "ideal"]} names={["observed", "perfect calibration"]} zero={false} fmt={(v) => v.toFixed(2)} height={200} />
              <div className="text-2xs text-fg-dim">Bins with ≥ 10 calls. Probabilities cluster near 0.5 because the evidence is weak; that is the honest output.</div>
            </Panel>
            <Panel title="Gemini contamination probe" right={<button className="btn" disabled={running} onClick={() => start("/nifty/gemini/probe")}>run probe</button>}>
              {probe ? (
                <>
                  <div className="mb-1 text-[12px]">Effective knowledge horizon of {probe.model}: <b className="text-amber">{probe.effective_knowledge_horizon || "none within 2%"}</b></div>
                  <Lines data={probe.rows.map((r: Any) => ({ ...r, err: r.abs_pct_error == null ? null : r.abs_pct_error * 100 }))} x="month" ys={["err"]} names={["|error| %"]} zero={false} fmt={(v) => `${v.toFixed(1)}%`} height={160} />
                  <div className="text-2xs text-fg-dim">{probe.method}</div>
                </>
              ) : <div className="text-fg-dim prose-x">Not run yet. Asks Gemini for month-end Nifty 50 closes from memory and compares them with NSE data. Where the answers stay accurate shows how much of the replay period Gemini may already "know", which is why its replay calls never count. Needs GEMINI_API_KEY.</div>}
            </Panel>
          </div>
          <Panel title="Integrity checks" bodyClass=""><AuditTable checks={t.integrity} /></Panel>
          <div className="grid grid-cols-1 xl:grid-cols-2 gap-3">
            <Panel title="Pre-registered constants"><Json data={t.prereg} label="show" /></Panel>
            <Panel title="Reproducibility & ledger">
              <div className="text-[12px]">Data version {t.data.version.slice(0, 16)} · sessions {t.data.first_session} → {t.data.last_session} ({t.data.sessions})</div>
              <div className="text-[12px]">Weekly predictions are hash-chained as <Badge v="REPLAY_COMMITTED" /> / <Badge v="LIVE_COMMITTED" /> entries: <Link className="text-info hover:underline" href="/memory">open the ledger</Link> (kind: prediction_week).</div>
              <div className="text-[12px] mt-1">Corporate actions applied (pending human confirmation): {t.data.corporate_actions.map((a: Any) => `${a.symbol} ${a.ex_date} ×${a.ratio_label}`).join("; ")}</div>
              <Json data={t.manifest} label="manifest" />
            </Panel>
          </div>
        </>
      )}
    </div>
  );
}
