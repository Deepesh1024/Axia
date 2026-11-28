"use client";
import Link from "next/link";
import { useState } from "react";
import { Badge, Err, PageHead, Panel, SynBanner } from "@/components/ui";
import { Any, day, SYN, useDataset, useFetch } from "@/lib/api";

export default function Companies() {
  const [ds] = useDataset();
  const { data, error } = useFetch<Any[]>(`/companies?dataset=${ds}`, [ds]);
  const [q, setQ] = useState("");
  const rows = (data || []).filter((c) => !q || `${c.name} ${(c.tickers || []).join(" ")}`.toLowerCase().includes(q.toLowerCase()));
  return (
    <div className="space-y-3">
      <PageHead code="F3 · COMPANY INTELLIGENCE" title="Universe" sub="Companies in the selected dataset. Status shows whether periodic filings continue (survivorship visibility)."
        right={<input className="input w-64" placeholder="filter name / ticker" value={q} onChange={(e) => setQ(e.target.value)} />} />
      <SynBanner show={ds === SYN} />
      <Err e={error} />
      <Panel title={`${rows.length} companies`} bodyClass="">
        <table className="tbl">
          <thead><tr><th>company</th><th>tickers</th><th>key</th><th>SIC</th><th>status</th><th>last periodic filing</th><th>fiscal YE</th></tr></thead>
          <tbody>
            {rows.map((c) => (
              <tr key={c.key}>
                <td><Link className="hover:text-amber" href={`/company/${encodeURIComponent(c.key)}`}>{c.name}</Link></td>
                <td>{(c.tickers || []).join(", ") || <span className="text-fg-dim">none listed</span>}</td>
                <td className="text-fg-dim">{c.key}</td>
                <td>{c.sic}</td>
                <td><Badge v={c.status} /></td>
                <td>{day(c.last_periodic_filing)}</td>
                <td className="text-fg-muted">{c.fiscal_year_end || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </div>
  );
}
