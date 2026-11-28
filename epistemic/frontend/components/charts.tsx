"use client";
import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Any } from "@/lib/api";

const AXIS = { stroke: "#2d3742", tick: { fill: "#8e9aa8", fontSize: 10, fontFamily: "var(--font-mono)" } };
const TIP = {
  contentStyle: { background: "#0f1318", border: "1px solid #212a34", borderRadius: "4px", fontSize: 11, fontFamily: "var(--font-mono)" },
  labelStyle: { color: "#8e9aa8" }, itemStyle: { padding: 0 },
};
export const SERIES = ["#d8a94b", "#2dd4bf", "#60a5fa", "#c084fc", "#f87171"];

export function Lines({ data, x, ys, height = 220, fmt, zero = true, names }:
  { data: Any[]; x: string; ys: string[]; height?: number; fmt?: (v: number) => string; zero?: boolean; names?: string[] }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
        <CartesianGrid stroke="#182028" vertical={false} />
        <XAxis dataKey={x} {...AXIS} minTickGap={40} />
        <YAxis {...AXIS} width={56} tickFormatter={fmt} />
        {zero && <ReferenceLine y={0} stroke="#2d3742" />}
        <Tooltip {...TIP} formatter={(v: Any) => (typeof v === "number" && fmt ? fmt(v) : v)} />
        {ys.map((y, i) => (
          <Line key={y} type="linear" dataKey={y} name={names?.[i] || y} stroke={SERIES[i % SERIES.length]} dot={false}
            strokeWidth={1.6} isAnimationActive={true} animationDuration={460} animationEasing="ease-out" connectNulls />
        ))}
      </LineChart>
    </ResponsiveContainer>
  );
}

export function Bars({ data, x, y, height = 180, fmt, signedColor = false }:
  { data: Any[]; x: string; y: string; height?: number; fmt?: (v: number) => string; signedColor?: boolean }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
        <CartesianGrid stroke="#182028" vertical={false} />
        <XAxis dataKey={x} {...AXIS} minTickGap={16} />
        <YAxis {...AXIS} width={52} tickFormatter={fmt} />
        <ReferenceLine y={0} stroke="#2d3742" />
        <Tooltip {...TIP} formatter={(v: Any) => (typeof v === "number" && fmt ? fmt(v) : v)} />
        <Bar dataKey={y} radius={[3, 3, 0, 0]} isAnimationActive={true} animationDuration={480} animationEasing="ease-out">
          {data.map((entry, idx) => (
            <Cell
              key={idx}
              fill={
                entry.color
                  ? entry.color
                  : signedColor
                    ? (Number(entry[y]) >= 0 ? "#34d399" : "#f87171")
                    : "#2dd4bf"
              }
            />
          ))}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}
