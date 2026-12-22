import { AnimatePresence, motion } from "motion/react";
import { useEffect } from "react";
import { create } from "zustand";
import { api } from "@/lib/api";
import { calm, Water } from "./water";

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
  const dot = now?.name.indexOf(".") ?? 0, size = now ? `clamp(1.5rem, ${Math.min(11, 118 / now.name.length)}vw, 9rem)` : "";
  return (
    <AnimatePresence>
      {now && (
        <motion.div key={now.name} role="status" onClick={close} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.35 }} className="fixed inset-0 z-[90] cursor-pointer bg-bg">
          <Water rain={40} className="size-full" onReady={(s) => { s.drip(0, 2, 0.75, 11); if (!calm()) [900, 1500, 2300, 3300].forEach((ms, i) => setTimeout(() => s.splash(0, 2, 1.8 - i * 0.3), ms)); }}>
            <div className="absolute inset-0 flex flex-col items-center justify-center gap-4 px-6 text-center">
              <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 1 }} className={now.practice ? "text-lg font-medium text-warn" : "text-lg font-medium text-ok"}>{now.practice ? "Practice catch" : "Caught"}</motion.div>
              <div aria-label={now.name} className="flex leading-none font-semibold tracking-[-0.045em]" style={{ fontSize: size }}>
                {[...now.name].map((c, i) => <motion.span key={i} aria-hidden initial={{ y: "0.9em", opacity: 0, filter: "blur(14px)" }} animate={{ y: 0, opacity: 1, filter: "blur(0px)" }} transition={{ type: "spring", stiffness: 130, damping: 15, delay: 0.75 + i * 0.035 }} className={i >= dot ? "text-ink-3" : ""}>{c}</motion.span>)}
              </div>
              <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 1.6 }} className="text-ink-2">{now.practice ? "Simulated, so nothing was bought" : `Registered with ${now.by}`}</motion.div>
            </div>
          </Water>
        </motion.div>)}
    </AnimatePresence>
  );
}
