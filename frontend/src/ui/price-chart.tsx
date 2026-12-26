import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { dt } from "@/lib/util";
import { fmt } from "@/pages/prices";

/** A listing's price over time. */
export default function PriceChart({ hist, currency }: { hist: any[]; currency?: string }) {
  return (
    <div className="h-80"><ResponsiveContainer><AreaChart data={hist} margin={{ left: 4, right: 8, top: 8 }}>
      <defs><linearGradient id="fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="var(--accent)" stopOpacity={0.35} /><stop offset="1" stopColor="var(--accent)" stopOpacity={0} /></linearGradient></defs>
      <CartesianGrid vertical={false} stroke="var(--line)" /><XAxis dataKey="at" tickFormatter={(v) => String(v).slice(5, 10)} stroke="var(--ink-3)" fontSize={11} tickLine={false} axisLine={false} minTickGap={40} /><YAxis stroke="var(--ink-3)" fontSize={11} tickLine={false} axisLine={false} width={64} domain={["auto", "auto"]} tickFormatter={(v) => Number(v).toLocaleString("en-US")} />
      <Tooltip contentStyle={{ background: "var(--raised)", border: "1px solid var(--line-strong)", borderRadius: 10, fontSize: 12 }} labelStyle={{ color: "var(--ink-3)" }} itemStyle={{ color: "var(--ink)" }} labelFormatter={(v) => dt(String(v))} formatter={(v) => [fmt(v, currency), "Price"]} />
      <Area dataKey="price" type="stepAfter" stroke="var(--accent-text)" strokeWidth={2} fill="url(#fill)" animationDuration={700} /></AreaChart></ResponsiveContainer></div>
  );
}
