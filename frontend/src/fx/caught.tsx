import { AnimatePresence, motion } from "motion/react";
import { useEffect, useMemo } from "react";
import { create } from "zustand";
import { api } from "@/lib/api";
import { calm } from "@/lib/util";
import { useWidth } from "@/ui/domain";

type Catch = { name: string; by: string; practice: boolean; x: number; y: number };
const useCatch = create<{ queue: Catch[] }>(() => ({ queue: [] }));
const told = new Set<string>(), key = (name: string, practice: boolean) => (practice ? `${name} practice` : name); // a simulated catch doesn't hide the real one after it
/** These are told somewhere else, such as in the window they are bought in. `off`: they weren't bought, so a later catch is news. */
export const hush = (names: string[], off = false) => names.forEach((n) => [key(n, false), key(n, true)].forEach((k) => (off ? told.delete(k) : told.add(k))));
let press = { x: 0, y: 0, at: -1e9 };
addEventListener("pointerdown", (e) => { press = { x: e.clientX, y: e.clientY, at: performance.now() }; }, true);

/** A name is yours: the one moment that takes over the whole screen. Told once per name. */
export function celebrate(name: string, account: string, label: string, practice = account === "dryrun") {
  if (told.has(key(name, practice))) return;
  const near = performance.now() - press.at < 20_000; // it spreads from the button you pressed, else from the middle
  told.add(key(name, practice)); useCatch.setState((s) => ({ queue: [...s.queue, { name, by: label, practice, x: near ? press.x : innerWidth / 2, y: near ? press.y : innerHeight / 2 }].slice(-4) }));
}
/** Watches the totals for a new catch by any route: auto-register, a window or your own click. */
export function useCatches(summary: any, label: (k: string) => string) {
  const total = summary && summary.watches.secured + summary.schedules.caught;
  useEffect(() => {
    if (total === undefined) return;
    Promise.all([api<any[]>("/api/watches"), api<any[]>("/api/schedules")]).then(([w, s]) => {
      const won = [...w.filter((x) => x.status === "secured"), ...s.filter((x) => x.status === "caught")];
      if (!seeded) { won.forEach((x) => told.add(key(x.domain, (x.caught_by || x.registrar) === "dryrun"))); seeded = true; } else won.forEach((x) => { const k = x.caught_by || x.registrar; celebrate(x.domain, k, label(k)); });
    }, () => {});
  }, [total]); // eslint-disable-line
}
let seeded = false;

export function CaughtHost() {
  const now = useCatch((s) => s.queue[0]), close = () => useCatch.setState((s) => ({ queue: s.queue.slice(1) }));
  useEffect(() => {
    if (!now) return;
    let t = 0; const time = () => { clearTimeout(t); if (!document.hidden) t = window.setTimeout(close, now.practice ? 3200 : 6000); }; // waits for you if the window is away
    time(); document.addEventListener("visibilitychange", time);
    const k = (e: KeyboardEvent) => { if (e.key === "Escape" || e.key === "Enter") { e.preventDefault(); e.stopPropagation(); close(); } }; // what lies under it stays as it is
    addEventListener("keydown", k, true); return () => { clearTimeout(t); document.removeEventListener("visibilitychange", time); removeEventListener("keydown", k, true); };
  }, [now]);
  return <AnimatePresence>{now && <Moment key={now.name} now={now} close={close} />}</AnimatePresence>;
}

const EASE = [0.16, 1, 0.3, 1] as const, SHARDS = ["var(--accent)", "var(--g2)", "var(--g3)", "var(--pop-ink)"];
/** Colour floods the window from where you clicked, then the name rises letter by letter. */
function Moment({ now, close }: { now: Catch; close: () => void }) {
  const box = useWidth(), dot = now.name.indexOf("."), far = Math.hypot(Math.max(now.x, innerWidth - now.x), Math.max(now.y, innerHeight - now.y)), still = calm();
  const shards = useMemo(() => Array.from({ length: still ? 0 : 22 }, (_, i) => { const a = (i / 22) * Math.PI * 2 + Math.random() * 0.25, d = 0.34 + Math.random() * 0.3; return { x: Math.cos(a) * innerWidth * d, y: Math.sin(a) * innerHeight * d, s: 14 + Math.random() * 34, r: (Math.random() - 0.5) * 300, c: SHARDS[i % 4] }; }), []); // eslint-disable-line
  return (
    <motion.div role="status" aria-label={`${now.practice ? "Practice catch" : "Caught"}: ${now.name}`} onPointerDown={(e) => e.stopPropagation()} onClick={close} exit={{ opacity: 0, y: "-4%" }} transition={{ duration: 0.3 }} className="pointer-events-auto fixed inset-0 z-[90] flex cursor-pointer flex-col items-center justify-center overflow-hidden px-6 text-center" style={{ color: now.practice ? "#141a02" : "var(--pop-ink)" }}>
      <motion.span className="absolute size-[200px] rounded-full" style={{ left: now.x - 100, top: now.y - 100, background: now.practice ? "#ffb35a" : "var(--pop)" }} initial={{ scale: 0 }} animate={{ scale: far / 100 + 0.1 }} transition={{ duration: 0.75, ease: [0.3, 0, 0.1, 1] }} />
      {shards.map((s, i) => <motion.span key={i} className="absolute rounded-[28%]" style={{ width: s.s, height: s.s, background: s.c }} initial={{ x: 0, y: 0, scale: 0, rotate: 0 }} animate={{ x: s.x, y: s.y, scale: [0, 1, 1, 0], rotate: s.r }} transition={{ duration: 2.2, delay: 0.5, ease: EASE, scale: { duration: 2.2, delay: 0.5, times: [0, 0.18, 0.72, 1] } }} />)}
      <motion.div className="relative text-3xl font-semibold tracking-[-0.03em]" initial={{ opacity: 0, y: 24 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.5, delay: 0.4, ease: EASE }}>{now.practice ? "Practice catch" : "Caught"}</motion.div>
      <div ref={box} className="fit relative w-full max-w-[90rem]" style={{ "--n": Math.max(6, now.name.length), "--max": "12rem" } as React.CSSProperties}>
        <div className="flex justify-center leading-[1.25] font-[650] tracking-[-0.06em]">{[...now.name].map((c, i) => <motion.span key={i} className={i >= dot ? "opacity-45" : ""} initial={{ y: "70%", opacity: 0 }} animate={{ y: 0, opacity: i >= dot ? 0.45 : 1 }} transition={{ duration: 0.6, delay: 0.45 + i * 0.028, ease: EASE }}>{c}</motion.span>)}</div>
      </div>
      <motion.div className="relative text-lg font-medium" initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.4, delay: 1.1 }}>{now.practice ? "Simulated, so nothing was bought" : `Registered with ${now.by}`}</motion.div>
    </motion.div>
  );
}
