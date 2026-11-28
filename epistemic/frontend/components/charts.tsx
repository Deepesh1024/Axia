"use client";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Any } from "@/lib/api";

const AXIS = { stroke: "#3a434c", tick: { fill: "#8a949e", fontSize: 10, fontFamily: "var(--font-mono)" } };
const TIP = {
  contentStyle: { background: "#101316", border: "1px solid #222930", fontSize: 11, fontFamily: "var(--font-mono)" },
  labelStyle: { color: "#8a949e" }, itemStyle: { padding: 0 },
};
export const SERIES = ["#e0b04a", "#6aa9e9", "#4cc38a", "#c58af9", "#ef6461"];

export function Lines({ data, x, ys, height = 220, fmt, zero = true, names }:
  { data: Any[]; x: string; ys: string[]; height?: number; fmt?: (v: number) => string; zero?: boolean; names?: string[] }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={data} margin={{ top: 6, right: 12, bottom: 0, left: 0 }}>
        <CartesianGrid stroke="#1a2026" vertical={false} />
        <XAxis dataKey={x} {...AXIS} minTickGap={40} />
        <YAxis {...AXIS} width={56} tickFormatter={fmt} />
        {zero && <ReferenceLine y={0} stroke="#3a434c" />}
        <Tooltip {...TIP} formatter={(v: Any) => (typeof v === "number" && fmt ? fmt(v) : v)} />
        {ys.map((y, i) => (
          <Line key={y} type="linear" dataKey={y} name={names?.[i] || y} stroke={SERIES[i % SERIES.length]} dot={false}
            strokeWidth={1.4} isAnimationActive={false} connectNulls />
        ))}
      </LineChart>
    </ResponsiveContainer>
  );
}

export function Bars({ data, x, y, height = 180, fmt }: { data: Any[]; x: string; y: string; height?: number; fmt?: (v: number) => string }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} margin={{ top: 6, right: 12, bottom: 0, left: 0 }}>
        <CartesianGrid stroke="#1a2026" vertical={false} />
        <XAxis dataKey={x} {...AXIS} minTickGap={30} />
        <YAxis {...AXIS} width={56} tickFormatter={fmt} />
        <ReferenceLine y={0} stroke="#3a434c" />
        <Tooltip {...TIP} formatter={(v: Any) => (typeof v === "number" && fmt ? fmt(v) : v)} />
        <Bar dataKey={y} fill="#6aa9e9" isAnimationActive={false} />
      </BarChart>
    </ResponsiveContainer>
  );
}
