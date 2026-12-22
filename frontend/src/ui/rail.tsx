import { motion } from "motion/react";
import { useEffect, useState } from "react";
import { cn, clock } from "@/lib/util";
import { Tip } from "./controls";

export const useNow = (every = 1000) => {
  const [n, set] = useState(Date.now());
  useEffect(() => { const t = setInterval(() => set(Date.now()), every); return () => clearInterval(t); }, [every]);
  return n;
};
// When each registry starts deleting (UTC), as the app's own drop estimates use.
const RUNS: [number, string][] = [[12, ".com .net"], [15, ".io .co"], [18, ".org .info .biz"]];
/** The next registry deletion run: which extensions, and the time left. */
export function nextRun(now: number) {
  const d = new Date(now), sec = d.getUTCHours() * 3600 + d.getUTCMinutes() * 60 + d.getUTCSeconds(), next = RUNS.find(([h]) => h * 3600 > sec) ?? RUNS[0];
  return { tlds: next[1], left: (next[0] * 3600 - sec + 86400) % 86400 };
}
export type Job = { hour: number; label: string };
export type Win = { id: number; domain: string; start_at: string; end_at: string; status: string };

/** The drop day in UTC: registry deletion runs, your windows and the daily jobs against a moving "now". */
export function DayRail({ windows = [], jobs = [], bare }: { windows?: Win[]; jobs?: Job[]; bare?: boolean }) {
  const now = useNow(20_000), d = new Date(now), zero = Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate());
  const at = (ms: number) => ((ms - zero) / 864e5) * 100, x = at(now), hour = d.getUTCHours() + d.getUTCMinutes() / 60;
  const today = windows.filter((w) => Date.parse(w.end_at) > zero && Date.parse(w.start_at) < zero + 864e5);
  const byHour = Object.entries(jobs.reduce<Record<number, string[]>>((o, j) => ({ ...o, [j.hour]: [...(o[j.hour] ?? []), j.label] }), {}));
  const next = RUNS.find(([h]) => h > hour) ?? RUNS[0], wait = (((next[0] - hour) % 24) + 24) % 24;
  return (
    <div>
      {!bare && <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
        <div className="text-ink-2">Next deletion run <b className="font-semibold text-ink">{next[1]}</b> in <b className="num font-semibold text-ink">{Math.floor(wait)}h {String(Math.floor((wait % 1) * 60)).padStart(2, "0")}m</b></div>
        <div className="text-xs text-ink-3">UTC, estimated start times</div>
      </div>}
      <div className="relative mt-7 mb-7 h-11 rounded-xl border border-line bg-sunk">
        <motion.div className="absolute inset-y-0 left-0 rounded-l-xl bg-accent/12" initial={{ width: 0 }} animate={{ width: `${x}%` }} transition={{ duration: 1, ease: [0.22, 1, 0.36, 1] }} />
        {Array.from({ length: 23 }, (_, i) => i + 1).map((h) => <span key={h} className={cn("absolute bottom-0 w-px bg-line-strong", h % 6 ? "h-1.5" : "h-3")} style={{ left: `${(h / 24) * 100}%` }} />)}
        {[0, 6, 12, 18, 24].map((h) => <span key={h} className={cn("num absolute top-full mt-1.5 text-2xs text-ink-3", h === 0 ? "" : h === 24 ? "-translate-x-full" : "-translate-x-1/2")} style={{ left: `${(h / 24) * 100}%` }}>{String(h).padStart(2, "0")}:00</span>)}
        {RUNS.map(([h, l]) => (
          <div key={h} className="absolute inset-y-0" style={{ left: `${(h / 24) * 100}%` }}>
            <span className={cn("absolute inset-y-0 w-0.5 -translate-x-1/2 rounded", h <= hour ? "bg-ink-3" : "bg-warn")} />
            <span className={cn("absolute bottom-full mb-1.5 -translate-x-1/2 text-2xs font-medium whitespace-nowrap", h <= hour ? "text-ink-3" : "text-ink")}>{l.split(" ")[0]}<span className="max-sm:hidden">{l.slice(l.split(" ")[0].length)}</span></span>
          </div>
        ))}
        {today.map((w) => {
          const a = Math.max(0, at(Date.parse(w.start_at))), b = Math.min(100, at(Date.parse(w.end_at)));
          return <Tip key={w.id} text={`${w.domain}: ${clock(w.start_at)} to ${clock(w.end_at)}`}><span className={cn("absolute top-2 h-3 min-w-1.5 rounded-full", w.status === "running" ? "bg-accent" : w.status === "caught" ? "bg-ok" : w.status === "missed" ? "bg-bad" : "bg-accent/55")} style={{ left: `${a}%`, width: `${b - a}%` }} /></Tip>;
        })}
        {byHour.map(([h, l]) => <Tip key={h} text={`${h.padStart(2, "0")}:00 ${l.join(", ")}`}><span className="absolute bottom-3.5 size-2 -translate-x-1/2 rotate-45 rounded-[2px] border border-info bg-panel hover:bg-info" style={{ left: `${(+h / 24) * 100}%` }} /></Tip>)}
        <motion.div className="absolute -inset-y-1.5 w-0.5 -translate-x-1/2 rounded-full bg-accent" initial={{ left: 0 }} animate={{ left: `${x}%` }} transition={{ duration: 1, ease: [0.22, 1, 0.36, 1] }}>
          <span className="absolute -top-1 left-1/2 size-2.5 -translate-x-1/2 rounded-full bg-accent"><span className="absolute inset-0 animate-[ping-soft_2.2s_ease-out_infinite] rounded-full bg-accent opacity-60" /></span>
        </motion.div>
      </div>
      <div className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-ink-3">
        <span className="flex items-center gap-1.5"><i className="h-3 w-0.5 rounded bg-warn" />Registry deletes names</span>
        <span className="flex items-center gap-1.5"><i className="h-2 w-4 rounded-full bg-accent/60" />Your drop windows</span>
        <span className="flex items-center gap-1.5"><i className="size-2 rotate-45 rounded-[2px] border border-info" />Daily jobs</span>
      </div>
    </div>
  );
}
