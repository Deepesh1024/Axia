"use client";
import { useCallback, useEffect, useRef, useState } from "react";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Any = any;

const TOKEN_KEY = "epistemic.token";

function headers(): HeadersInit {
  const h: Record<string, string> = { "content-type": "application/json" };
  try {
    const t = localStorage.getItem(TOKEN_KEY);
    if (t) h.authorization = `Bearer ${t}`;
  } catch {}
  return h;
}

export async function api<T = Any>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`/api${path}`, { ...init, headers: { ...headers(), ...(init?.headers || {}) } });
  const text = await r.text();
  let body: Any = null;
  try { body = text ? JSON.parse(text) : null; } catch { body = text; }
  if (!r.ok) {
    const detail = body?.detail ?? body ?? r.statusText;
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return body as T;
}

export const post = <T = Any>(path: string, body?: unknown) =>
  api<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });
export const put = <T = Any>(path: string, body?: unknown) =>
  api<T>(path, { method: "PUT", body: JSON.stringify(body) });

export function useFetch<T = Any>(path: string | null, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const seq = useRef(0);
  const load = useCallback(async () => {
    if (!path) return;
    const my = ++seq.current;  // only the latest request may update state (prevents stale responses winning a race)
    setLoading(true);
    setError(null);
    try {
      const d = await api<T>(path);
      if (my === seq.current) setData(d);
    } catch (e) {
      if (my === seq.current) setError((e as Error).message);
    } finally {
      if (my === seq.current) setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, ...deps]);
  useEffect(() => { load(); }, [load]);
  return { data, error, loading, reload: load, setData };
}

export type Job = { id: string; kind: string; status: string; progress: { t: string; msg: string }[]; result: Any; error: string | null };

export function useJob(onDone?: (j: Job) => void) {
  const [job, setJob] = useState<Job | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const cb = useRef(onDone);
  cb.current = onDone;
  const poll = useCallback(async (id: string) => {
    try {
      const j = await api<Job>(`/jobs/${id}`);
      setJob(j);
      if (j.status === "done" || j.status === "failed") { cb.current?.(j); return; }
    } catch {}
    timer.current = setTimeout(() => poll(id), 1200);
  }, []);
  const start = useCallback(async (path: string, body?: unknown) => {
    if (timer.current) clearTimeout(timer.current);
    setJob({ id: "", kind: "", status: "queued", progress: [], result: null, error: null });
    try {
      const { job_id } = await post<{ job_id: string }>(path, body);
      poll(job_id);
    } catch (e) {
      setJob({ id: "", kind: "", status: "failed", progress: [], result: null, error: (e as Error).message });
    }
  }, [poll]);
  useEffect(() => () => { if (timer.current) clearTimeout(timer.current); }, []);
  return { job, start, running: job?.status === "queued" || job?.status === "running" };
}

// ---------- dataset selection (per-viewer convenience only)
const DS_KEY = "epistemic.dataset";
export const REAL = "edgar-semis";
export const SYN = "synthetic-semis-v1";

export function useDataset(): [string, (d: string) => void] {
  const [ds, setDs] = useState<string>(REAL);
  useEffect(() => {
    try { const v = localStorage.getItem(DS_KEY); if (v) setDs(v); } catch {}
    const h = (e: Event) => setDs((e as CustomEvent).detail);
    window.addEventListener("epistemic:dataset", h);
    return () => window.removeEventListener("epistemic:dataset", h);
  }, []);
  const set = (d: string) => {
    try { localStorage.setItem(DS_KEY, d); } catch {}
    setDs(d);
    window.dispatchEvent(new CustomEvent("epistemic:dataset", { detail: d }));
  };
  return [ds, set];
}

// ---------- formatting
export const pct = (v: number | null | undefined, d = 1) =>
  v === null || v === undefined || !isFinite(v) ? "—" : `${(v * 100).toFixed(d)}%`;
export const num = (v: number | null | undefined, d = 3) =>
  v === null || v === undefined || !isFinite(v) ? "—" : v.toFixed(d);
export const signed = (v: number | null | undefined, d = 3) =>
  v === null || v === undefined || !isFinite(v) ? "—" : `${v >= 0 ? "+" : ""}${v.toFixed(d)}`;
export const usd = (v: number | null | undefined) => {
  if (v === null || v === undefined || !isFinite(v)) return "—";
  const a = Math.abs(v);
  if (a >= 1e9) return `$${(v / 1e9).toFixed(2)}B`;
  if (a >= 1e6) return `$${(v / 1e6).toFixed(1)}M`;
  if (a >= 1e3) return `$${(v / 1e3).toFixed(1)}K`;
  return `$${v.toFixed(0)}`;
};
export const day = (s: string | null | undefined) => (s ? String(s).slice(0, 10) : "—");

// ---------- AXIA horizon variant (H1 = 1 week, H4 = 4 weeks, pre-registered as a second test)
const VAR_KEY = "axia.variant";
export function useVariant(): [string, (v: string) => void] {
  const [v, setV] = useState<string>("H1");
  useEffect(() => {
    try { const x = localStorage.getItem(VAR_KEY); if (x === "H1" || x === "H4") setV(x); } catch {}
    const h = (e: Event) => setV((e as CustomEvent).detail);
    window.addEventListener("axia:variant", h);
    return () => window.removeEventListener("axia:variant", h);
  }, []);
  const set = (x: string) => {
    try { localStorage.setItem(VAR_KEY, x); } catch {}
    setV(x);
    window.dispatchEvent(new CustomEvent("axia:variant", { detail: x }));
  };
  return [v, set];
}
