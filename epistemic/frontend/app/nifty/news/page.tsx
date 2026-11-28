"use client";
import Link from "next/link";
import { useMemo, useState } from "react";
import { Badge, Err, PageHead, Panel } from "@/components/ui";
import { Any, day, useFetch } from "@/lib/api";

export default function News() {
  const { data, error, loading, reload } = useFetch<Any>("/nifty/news");
  const [src, setSrc] = useState("all");
  const [onlyMatched, setOnlyMatched] = useState(false);
  const items = useMemo(() => (data?.items || []).filter((i: Any) => (src === "all" || i.source === src) && (!onlyMatched || i.symbols?.length)), [data, src, onlyMatched]);
  const sources = Array.from(new Set((data?.items || []).map((i: Any) => i.source))) as string[];
  return (
    <div className="space-y-3">
      <PageHead code="AXIA · LIVE NEWS" title="Filings, regulators, government and markets news"
        sub="Ranked by reliability tier. Matched to Nifty 50 companies by symbol or name. Forward-only: news is never used in the replay because no trustworthy point-in-time archive exists."
        right={<button className="btn" onClick={reload}>refresh</button>} />
      <Err e={error} />
      {data?.errors?.length > 0 && <div className="text-2xs text-amber">Feeds unavailable: {data.errors.map((e: Any) => e.source).join(", ")}</div>}
      <div className="flex gap-2 items-center">
        <select className="input" value={src} onChange={(e) => setSrc(e.target.value)}><option value="all">all sources</option>{sources.map((s) => <option key={s}>{s}</option>)}</select>
        <label className="text-[12px] text-fg-muted flex items-center gap-1"><input type="checkbox" checked={onlyMatched} onChange={(e) => setOnlyMatched(e.target.checked)} /> only Nifty 50 companies</label>
        {loading && <span className="text-fg-dim">fetching…</span>}
      </div>
      <Panel title={`${items.length} items`} bodyClass="max-h-[75vh] overflow-auto">
        <table className="tbl"><tbody>{items.map((i: Any, k: number) => (
          <tr key={k}>
            <td className="whitespace-nowrap text-fg-dim">{day(i.published_at)}</td>
            <td className="whitespace-nowrap"><span className="text-2xs text-fg-muted">{i.tier}</span><div className="text-2xs text-fg-dim">{i.source}</div></td>
            <td className="prose-x"><a className="hover:text-amber" href={i.link} target="_blank" rel="noreferrer">{i.title}</a>
              {i.red_flag_terms?.length > 0 && <div className="text-2xs text-down">red-flag terms: {i.red_flag_terms.join(", ")}</div>}
              {i.injection_flags?.length > 0 && <div className="text-2xs text-down">instruction-like text flagged and neutralised</div>}</td>
            <td className="text-2xs">{(i.symbols || []).map((s: string) => <Link key={s} href={`/nifty/stock/${s}`} className="mr-1 text-info hover:underline">{s}</Link>)}</td>
          </tr>))}</tbody></table>
      </Panel>
      <div className="text-2xs text-fg-dim">{data?.note} <Badge v="officially confirmed" /> T1 filings/regulators · <Badge v="corroborated" /> ≥ 2 sources · <Badge v="single-source" /> unverified.</div>
    </div>
  );
}
