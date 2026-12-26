import { PricePanel } from "@/ui/price";
import { X } from "lucide-react";
import { animate, AnimatePresence, motion } from "motion/react";
import { Dialog } from "radix-ui";
import { useEffect, useRef, useState } from "react";
import { useLocation } from "wouter";
import { Fingerprint } from "@/fx/print";
import { api, refresh, useData } from "@/lib/api";
import { useUi } from "@/lib/store";
import { calm, cn, gradeOf, statusOf } from "@/lib/util";
import { Button, Panel, Skeleton, Tabs } from "./controls";
import { BigName, Tag } from "./domain";
import { isFree, registerNames } from "@/lib/buy";
import { Trademark } from "./trademark";

const EASE = [0.16, 1, 0.3, 1] as const;
const rise = (i: number) => ({ initial: { opacity: 0, y: 36 }, animate: { opacity: 1, y: 0 }, transition: { duration: 0.55, delay: 0.12 + i * 0.06, ease: EASE } });
/** The big number's tile takes the grade's colour. */
const GRADE: Record<string, [ground: string, letters?: string]> = { "A+": ["var(--pop)", "var(--pop-ink)"], A: ["var(--pop)", "var(--pop-ink)"], B: ["#b99bff"], C: ["#ffb35a"] };
function Total({ score }: { score: number }) {
  const ref = useRef<HTMLSpanElement>(null);
  useEffect(() => { if (calm()) return; const c = animate(0, score, { duration: 1, delay: 0.15, ease: EASE, onUpdate: (v) => { if (ref.current) ref.current.textContent = String(Math.round(v)); }, onComplete: () => { if (ref.current) ref.current.textContent = String(score); } }); return () => c.stop(); }, [score]);
  return <span ref={ref}>{score}</span>;
}

/** A name's own page: the row you clicked grows into its big tile, and closing shrinks it back. */
export function ScoreSheet() {
  const domain = useUi((s) => s.score), set = useUi((s) => s.set);
  return (
    <Dialog.Root open={!!domain} onOpenChange={(o) => !o && set({ score: null })}>
      <AnimatePresence>{domain && <Dialog.Portal key="score" forceMount>
        <Dialog.Content forceMount asChild aria-describedby={undefined} onOpenAutoFocus={(e) => e.preventDefault()}>
          <motion.div exit={{ opacity: 0 }} transition={{ duration: 0.2, delay: 0.12 }} className="fixed inset-0 frameless:top-17 z-50 overflow-x-hidden overflow-y-auto outline-none"><Page domain={domain} /></motion.div>
        </Dialog.Content>
      </Dialog.Portal>}</AnimatePresence>
    </Dialog.Root>
  );
}
function Page({ domain }: { domain: string }) {
  const set = useUi((s) => s.set), [from] = useState(() => useUi.getState().from), [, go] = useLocation(), [show, setShow] = useState("counted"), hero = useRef<HTMLDivElement>(null);
  const { data: r, error } = useData(`/api/score/domain/${encodeURIComponent(domain)}`), ready = r && r.domain === domain, b = r?.breakdown;
  const close = () => {
    const el = hero.current, box = el?.getBoundingClientRect();
    if (el && box && from && !calm()) el.animate([{ transform: "none" }, { transform: `translate(${from.x - box.x}px, ${from.y - box.y}px) scale(${from.width / box.width}, ${from.height / box.height})` }], { duration: 280, easing: "cubic-bezier(0.5, 0, 0.2, 1)", fill: "forwards" });
    set({ score: null });
  };
  useEffect(() => {
    const el = hero.current; if (!el || !from || calm()) return;
    const box = el.getBoundingClientRect();
    el.animate([{ transform: `translate(${from.x - box.x}px, ${from.y - box.y}px) scale(${from.width / box.width}, ${from.height / box.height})` }, { transform: "none" }], { duration: 520, easing: "cubic-bezier(0.16, 1, 0.3, 1)" });
  }, []); // eslint-disable-line
  const facts = ready ? [...Object.entries(r.lookup ?? {}).filter(([k]) => k !== "taken_list"), ...Object.entries(r.metrics ?? {})] : [];
  const factors: any[] = ready ? b.factors : [], counted = factors.filter((f) => f.points !== 0 && f.pillar !== "info");
  const list = show === "counted" ? [...counted].sort((x, y) => Math.abs(y.points) - Math.abs(x.points)) : factors, top = Math.max(1, ...counted.map((f) => Math.abs(f.points)));
  const g = ready ? gradeOf(r.score) : "", may = ready && isFree(r) !== false;
  return (
    <>
      <motion.div className="glow fixed inset-0" initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.25 }} onClick={close} />
      <div className="relative mx-auto grid max-w-[96rem] grid-cols-[minmax(0,1fr)] gap-4 p-4 sm:p-6 frameless:pt-0 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)] xl:px-10">
        <div ref={hero} data-score-hero style={{ transformOrigin: "0 0" }} className="tile-grad flex min-h-88 flex-col rounded-[1.75rem] p-7 sm:p-8">
          <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.3, delay: 0.16 }} className="flex flex-1 flex-col">
            <div className="flex items-start justify-between gap-4 text-lg font-medium"><span>{ready ? <>{r.type}{r.words ? `: ${r.words.split(" ").join(" + ")}` : ""}{r.state && `. ${statusOf(r.state)[0]}`}</> : "Scoring"}</span><Button variant="shade" size="icon" className="size-11" aria-label="Close" onClick={close}><X className="size-5" /></Button></div>
            <Dialog.Title asChild><div className="mt-auto pt-6"><BigName key={domain} as="h2" dim name={domain} least={8} most="7rem" /></div></Dialog.Title>
            <p className="mt-2 min-h-14 max-w-[70ch] text-lg leading-7">{ready && r.verdict}</p>
            <div className="mt-6 flex flex-wrap gap-2.5">
              {may && <Button size="lg" variant="white" onClick={() => registerNames([r])}>Register</Button>}
              <Button size="lg" variant={may ? "shade" : "white"} onClick={() => { set({ score: null, watchNames: domain }); go("/watch"); }}>Watch and auto-register</Button>
              <Button size="lg" variant="shade" disabled={!ready} title="Free registry lookups: age, registrar, nameservers and other extensions taken" onClick={async () => { await api("/api/score/deep", { method: "POST", body: { domains: [domain] } }); await refresh("/api/score/domain"); }}>Deep check</Button>
            </div>
          </motion.div>
        </div>
        <motion.div {...rise(0)} className="relative flex min-h-64 flex-col justify-between rounded-[1.75rem] p-7 sm:p-8" style={ready ? { background: GRADE[g]?.[0] ?? "#ff8d9f", color: GRADE[g]?.[1] ?? "#141a02" } : { background: "var(--panel)" }}>
          {ready && <><div className="flex justify-between text-lg font-medium"><span>Score</span><span className="text-4xl leading-none font-[650] tracking-tight">{g}</span></div><div className="num text-[min(15rem,42vw)] leading-[0.86] font-[650] tracking-[-0.045em] lg:text-[min(15rem,17vw)]"><Total score={r.score} /></div></>}
        </motion.div>
        {error ? <p className="text-bad">{error.message}</p> : !ready ? <><Skeleton className="h-80 rounded-[1.75rem]" /><Skeleton className="h-80 rounded-[1.75rem]" /></> : <>
          <motion.div {...rise(1)}><Panel className="h-full p-6 sm:p-7">
            <h3 className="text-xl font-semibold tracking-[-0.03em]">Where the points come from</h3>
            <div className="mt-4 space-y-3.5">{Object.entries<any>(b.pillars).map(([k, p], i) => (
              <div key={k} className="grid grid-cols-[var(--names,8.5rem)_minmax(0,1fr)_4.75rem] items-center gap-4"><span className="truncate" title={p.label}>{p.label}</span>
                <span className="h-4 overflow-hidden rounded-full bg-line">{!!p.max && <motion.span className="block h-full origin-left rounded-full" style={{ width: `${Math.max(0, Math.min(100, (p.points / p.max) * 100))}%`, background: `color-mix(in oklab, var(--g2) ${Math.min(100, i * 25)}%, ${i > 4 ? "var(--g3)" : "var(--accent)"})` }} initial={{ scaleX: 0 }} animate={{ scaleX: 1 }} transition={{ duration: 0.9, delay: 0.35 + i * 0.06, ease: EASE }} />}</span>
                <span className={cn("num text-right font-semibold", p.points < 0 && "text-bad")}>{p.points}{p.max ? <span className="font-normal text-ink-3"> / {p.max}</span> : ""}</span></div>))}</div>
            {b.offline_only && <p className="mt-5 text-ink-3">Scored from the name alone. A deep check adds free registry facts such as age and other extensions taken.</p>}
            {facts.length > 0 && <div className="mt-5 flex flex-wrap gap-1.5">{facts.map(([k, v]) => <Tag key={k} className="h-7 max-w-full px-3 text-xs"><span className="mr-1 text-ink-3">{k.replace(/_/g, " ")}</span><span className="truncate text-ink">{Array.isArray(v) ? v.join(", ") || "–" : String(v)}</span></Tag>)}</div>}
            <PricePanel domain={domain} className="mt-6" />
            <Trademark domain={domain} />
          </Panel></motion.div>
          <motion.div {...rise(2)}><Panel className="grid h-full place-items-center p-6"><Fingerprint key={domain} size={290} score={r.score} factors={factors.filter((f) => f.pillar !== "info")} /></Panel></motion.div>
          <motion.div {...rise(3)} className="lg:col-span-2"><Panel className="p-6 sm:p-7">
            <Tabs value={show} onChange={setShow} options={[["counted", "What moved the score", counted.length], ["all", "All parameters", factors.length]]} className="inline-flex" />
            <div className="mt-3 grid gap-x-12 lg:grid-cols-2">
              {list.map((f, i) => (
                <div key={i} className="grid grid-cols-[minmax(0,1fr)_5.5rem_3.25rem] items-center gap-4 border-b border-line py-3">
                  <div className="min-w-0"><div className="font-medium">{f.name}</div><div className="text-[0.8125rem] text-ink-3">{f.note || f.category}</div></div>
                  <div className="relative h-2 rounded-full bg-line"><span className={cn("absolute inset-y-0 rounded-full", f.points < 0 ? "right-1/2 bg-bad" : "left-1/2 bg-ok")} style={{ width: f.pillar === "info" ? 0 : `${(Math.abs(f.points) / top) * 50}%` }} /></div>
                  <div className={cn("num text-right text-lg font-semibold", f.points > 0 ? "text-ok" : f.points < 0 ? "text-bad" : "text-ink-3")}>{f.pillar === "info" ? "" : (f.points > 0 ? "+" : "") + f.points}</div>
                </div>))}
            </div>
          </Panel></motion.div></>}
      </div>
    </>
  );
}
