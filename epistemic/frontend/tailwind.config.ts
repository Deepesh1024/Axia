import type { Config } from "tailwindcss";

export default {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: { 0: "rgb(var(--bg) / <alpha-value>)", 1: "rgb(var(--panel) / <alpha-value>)", 2: "rgb(var(--panel-2) / <alpha-value>)", line: "rgb(var(--line) / <alpha-value>)" },
        fg: { DEFAULT: "rgb(var(--fg) / <alpha-value>)", muted: "rgb(var(--muted) / <alpha-value>)", dim: "rgb(var(--dim) / <alpha-value>)" },
        amber: "rgb(var(--amber) / <alpha-value>)", up: "rgb(var(--up) / <alpha-value>)", down: "rgb(var(--down) / <alpha-value>)", info: "rgb(var(--info) / <alpha-value>)", syn: "rgb(var(--syn) / <alpha-value>)",
      },
      fontFamily: {
        mono: ["var(--font-mono)"],
        sans: ["var(--font-sans)"],
      },
      fontSize: { "2xs": ["10.5px", "14px"] },
    },
  },
  plugins: [],
} satisfies Config;
