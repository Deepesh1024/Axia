"use client";
import Link from "next/link";
import { Lines } from "@/components/charts";
import { Badge, Err, PageHead, Panel, Stat, SynBanner } from "@/components/ui";
import { Any, day, pct, useDataset, useFetch } from "@/lib/api";

export default function Pulse() {
  const [ds] = useDataset();
  const { data, error, loading } = useFetch<Any>(`/pulse/${ds}`, [ds]);
  const c = data?.counts || {};
  return (
    <div className="space-y-3">
      <PageHead code="F2 · MARKET PULSE" title="Point-in-time data feed"
        sub="Every value carries event, publication, availability and ingestion timestamps. Revisions are stored as new versions, never overwrites." />
      <SynBanner show={!!data?.is_synthetic} />
      <Err e={error} />
      {loading && !data && <div className="text-fg-dim">loading…</div>}
      {data && (
        <>
          <div className="panel flex flex-wrap">
            <Stat label="firms" value={c.firms} />
            <Stat label="firm-quarters" value={c.firm_quarters?.toLocaleString()} />
            <Stat label="observations" value={c.observations?.toLocaleString()} sub="all published versions" />
            <Stat label="revisions" value={c.revised_observations?.toLocaleString()} sub="later value ≠ first" tone="amber" />
            <Stat label="derived Q4" value={c.derived_q4?.toLocaleString()} sub="FY − 9M YTD" />
            <Stat label="dataset version" value={<span className="text-[12px]">{data.dataset.version.slice(0, 12)}</span>} sub={day(data.dataset.built_at)} />
          </div>
          <Panel title="Industry: median YoY inventory growth vs revenue growth (by calendar quarter of availability)">
            <Lines data={data.industry_series} x="bucket" ys={["median_inv_growth", "median_rev_growth", "median_signal"]}
              names={["median inventory growth", "median revenue growth", "median inv − rev growth"]} fmt={(v) => pct(v, 0)} height={250} />
            <div className="text-2xs text-fg-dim mt-1">Descriptive. Quarters with fewer than 5 reporting firms omitted.</div>
          </Panel>
          <div className="grid grid-cols-1 2xl:grid-cols-2 gap-3">
            <Panel title="Latest filings (signal as known at availability)" bodyClass="max-h-[460px] overflow-auto">
              <table className="tbl">
                <thead><tr><th>company</th><th>period</th><th>available</th><th className="num">inv g</th><th className="num">rev g</th><th className="num">inv − rev</th><th>source</th></tr></thead>
                <tbody>
                  {data.latest_filings.map((r: Any) => (
                    <tr key={r.entity_key}>
                      <td><Link className="hover:text-amber" href={`/company/${encodeURIComponent(r.entity_key)}`}>{r.name}</Link></td>
                      <td>{day(r.period_end)}</td><td className="text-fg-muted">{day(r.signal_date)}</td>
                      <td className="num">{pct(r.inv_growth)}</td><td className="num">{pct(r.rev_growth)}</td>
                      <td className={`num ${r.signal > 0 ? "text-amber" : "text-fg-muted"}`}>{pct(r.signal)}</td>
                      <td className="text-2xs text-fg-dim">{r.source_ref}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Panel>
            <Panel title="Recent structured events (8-K items)" right={<span className="text-fg-dim">{Object.entries(data.event_counts || {}).length} types</span>} bodyClass="max-h-[460px] overflow-auto">
              <table className="tbl">
                <thead><tr><th>time</th><th>company</th><th>event</th><th>citation</th></tr></thead>
                <tbody>
                  {data.recent_events.map((e: Any, i: number) => (
                    <tr key={i}>
                      <td className="whitespace-nowrap text-fg-muted">{day(e.event_time)}</td>
                      <td>{e.name}</td>
                      <td><Badge v={e.type} /><div className="text-2xs text-fg-dim">{e.title}</div></td>
                      <td className="text-2xs">{e.citations?.[0]?.url ? <a className="text-info hover:underline" href={e.citations[0].url} target="_blank" rel="noreferrer">{e.citations[0].ref}</a> : e.citations?.[0]?.ref}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Panel>
          </div>
        </>
      )}
    </div>
  );
}
