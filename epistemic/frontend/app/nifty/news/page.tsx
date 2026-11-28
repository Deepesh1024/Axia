"use client";
import Link from "next/link";
import { useMemo, useState } from "react";
import { Badge, Err, PageHead, Panel } from "@/components/ui";
import { Any, day, post, useFetch } from "@/lib/api";

export default function News() {
  const { data, error, loading, reload } = useFetch<Any>("/nifty/news");
  const [src, setSrc] = useState("all");
  const [onlyMatched, setOnlyMatched] = useState(false);
  const [claims, setClaims] = useState<Any>(null);
  const [claimBusy, setClaimBusy] = useState(false);
  const [claimErr, setClaimErr] = useState<string | null>(null);

  const items = useMemo(() => (data?.items || []).filter((i: Any) => (src === "all" || i.source === src) && (!onlyMatched || i.symbols?.length)), [data, src, onlyMatched]);
  const sources = Array.from(new Set((data?.items || []).map((i: Any) => i.source))) as string[];

  const extractClaims = async () => {
    setClaimBusy(true);
    setClaimErr(null);
    try {
      setClaims(await post("/nifty/news/claims?limit=20"));
    } catch (e) {
      setClaimErr((e as Error).message);
    } finally {
      setClaimBusy(false);
    }
  };

  return (
    <div className="space-y-[13px]">
      <PageHead code="AXIA · LIVE NEWS" title="Filings, regulators, government and markets news"
        sub="Ranked by reliability tier. Matched to Nifty 50 companies by symbol or name. Forward-only: news is never used in the replay because no trustworthy point-in-time archive exists."
        right={
          <>
            <button className="btn btn-ambient" disabled={claimBusy} onClick={extractClaims}>
              {claimBusy ? "extracting…" : "extract claims (3.5-flash-lite)"}
            </button>
            <button className="btn" onClick={reload}>refresh</button>
          </>
        } />
      <Err e={error || claimErr} />
      {data?.errors?.length > 0 && <div className="text-2xs text-amber">Feeds unavailable: {data.errors.map((e: Any) => e.source).join(", ")}</div>}
      {claims && (
        <Panel ambient className="axia-drawer" title={`Quote-verified atomic claims · ${claims.model} (${claims.quote_verified}/${claims.total_extracted} verified)`} bodyClass="max-h-[300px] overflow-auto">
          <table className="tbl">
            <thead><tr><th>type</th><th>direction</th><th>quote (verified substring)</th><th>source</th></tr></thead>
            <tbody>
              {(claims.claims || []).map((c: Any, idx: number) => (
                <tr key={idx}>
                  <td><Badge v={c.event_type} /></td>
                  <td><Badge v={c.direction === "positive" ? "pass" : c.direction === "negative" ? "fail" : "warn"} title={c.direction} /></td>
                  <td className="prose-x text-[12px]">{c.quote}</td>
                  <td className="text-2xs text-fg-dim">{c.source} · {c.tier}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      )}
      <div className="flex gap-2 items-center">
        <select className="input" value={src} onChange={(e) => setSrc(e.target.value)}><option value="all">all sources</option>{sources.map((s) => <option key={s}>{s}</option>)}</select>
        <label className="text-[12px] text-fg-muted flex items-center gap-1.5 cursor-pointer"><input type="checkbox" checked={onlyMatched} onChange={(e) => setOnlyMatched(e.target.checked)} /> only Nifty 50 companies</label>
        {loading && <span className="text-ambient">fetching…</span>}
      </div>
      <Panel title={`${items.length} items`} bodyClass="max-h-[75vh] overflow-auto">
        <table className="tbl"><tbody>{items.map((i: Any, k: number) => (
          <tr key={k}>
            <td className="whitespace-nowrap text-fg-dim">{day(i.published_at)}</td>
            <td className="whitespace-nowrap"><span className="text-2xs text-fg-muted">{i.tier}</span><div className="text-2xs text-fg-dim">{i.source}</div></td>
            <td className="prose-x"><a className="hover:text-amber transition-colors" href={i.link} target="_blank" rel="noreferrer">{i.title}</a>
              {i.red_flag_terms?.length > 0 && <div className="text-2xs text-down">red-flag terms: {i.red_flag_terms.join(", ")}</div>}
              {i.injection_flags?.length > 0 && <div className="text-2xs text-down">instruction-like text flagged and neutralised</div>}</td>
            <td className="text-2xs">{(i.symbols || []).map((s: string) => <Link key={s} href={`/nifty/stock/${s}`} className="mr-1 text-info hover:underline">{s}</Link>)}</td>
          </tr>))}</tbody></table>
      </Panel>
      <div className="text-2xs text-fg-dim">{data?.note} <Badge v="officially confirmed" /> T1 filings/regulators · <Badge v="corroborated" /> ≥ 2 sources · <Badge v="single-source" /> unverified.</div>
    </div>
  );
}
