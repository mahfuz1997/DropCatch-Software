import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";
import { create } from "zustand";
import { api } from "@/lib/api";
import { calm, word } from "./flap-engine";
import { Flaps } from "./flaps";

type Catch = { name: string; by: string; practice: boolean };
const useCatch = create<{ queue: Catch[] }>(() => ({ queue: [] }));
const told = new Set<string>();
/** A name is yours: the one moment that takes over the whole screen. Told once per name. */
export function celebrate(name: string, account: string, label: string) {
  if (told.has(name)) return;
  told.add(name); useCatch.setState((s) => ({ queue: [...s.queue, { name, by: label, practice: account === "dryrun" }].slice(-4) }));
}
/** Watches the totals for a new catch by any route: auto-register, a window or your own click. */
export function useCatches(summary: any, label: (k: string) => string) {
  const total = summary && summary.watches.secured + summary.schedules.caught;
  useEffect(() => {
    if (total === undefined) return;
    Promise.all([api<any[]>("/api/watches"), api<any[]>("/api/schedules")]).then(([w, s]) => {
      const won = [...w.filter((x) => x.status === "secured"), ...s.filter((x) => x.status === "caught")];
      if (!seeded) { won.forEach((x) => told.add(x.domain)); seeded = true; } else won.forEach((x) => { const k = x.caught_by || x.registrar; celebrate(x.domain, k, label(k)); });
    }, () => {});
  }, [total]); // eslint-disable-line
}
let seeded = false;

export function CaughtHost() {
  const now = useCatch((s) => s.queue[0]), close = () => useCatch.setState((s) => ({ queue: s.queue.slice(1) }));
  useEffect(() => {
    if (!now) return;
    let t = 0; const time = () => { clearTimeout(t); if (!document.hidden) t = window.setTimeout(close, 6500); }; // waits for you if the window is away
    time(); document.addEventListener("visibilitychange", time);
    const k = (e: KeyboardEvent) => { if (e.key === "Escape" || e.key === "Enter") close(); };
    addEventListener("keydown", k); return () => { clearTimeout(t); document.removeEventListener("visibilitychange", time); removeEventListener("keydown", k); };
  }, [now]);
  return <AnimatePresence>{now && <Moment key={now.name} now={now} close={close} />}</AnimatePresence>;
}
/** The name is spelled out across the whole window, then every tile turns green. */
function Moment({ now, close }: { now: Catch; close: () => void }) {
  const [done, setDone] = useState(false), n = now.name.length, w = Math.min(92, Math.floor((innerWidth * 0.92) / n) - 4), middle = (n - 1) / 2;
  useEffect(() => { const t = setTimeout(() => setDone(true), calm() ? 0 : 1250 + n * 45); return () => clearTimeout(t); }, [n]);
  return (
    <motion.div role="status" aria-label={`${now.practice ? "Practice catch" : "Caught"}: ${now.name}`} onClick={close} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.22 }} className="fixed inset-0 z-[90] flex cursor-pointer flex-col items-center justify-center gap-8 bg-bg px-4 text-center">
      <motion.div initial={{ opacity: 0, y: 12 }} animate={done ? { opacity: 1, y: 0 } : {}} transition={{ duration: 0.4, ease: [0.22, 1, 0.36, 1] }} className={now.practice ? "text-2xl font-semibold tracking-tight text-warn" : "text-2xl font-semibold tracking-tight text-ok"}>{now.practice ? "Practice catch" : "Caught"}</motion.div>
      <motion.div animate={done && !calm() ? { scale: [1, 1.035, 1] } : {}} transition={{ duration: 0.5, delay: 0.1 }}><Flaps tiles={word(now.name, n, done ? (now.practice ? "fill:--warn" : "fill:--ok") : "")} cols={n} w={w} gap={4} spin={done ? 0 : 9} wave={(c) => (done ? Math.abs(c - middle) * 38 : c * 45)} /></motion.div>
      <motion.div initial={{ opacity: 0 }} animate={{ opacity: done ? 1 : 0 }} transition={{ duration: 0.4, delay: 0.25 }} className="text-[0.9375rem] text-ink-2">{now.practice ? "Simulated, so nothing was bought" : `Registered with ${now.by}`}</motion.div>
    </motion.div>
  );
}
