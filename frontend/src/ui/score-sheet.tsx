import { motion } from "motion/react";
import { useState } from "react";
import { useLocation } from "wouter";
import { api, refresh, useData } from "@/lib/api";
import { useUi } from "@/lib/store";
import { cn, gradeOf, gradeTone } from "@/lib/util";
import { Button, Sheet, Skeleton, Tabs, toneText } from "./controls";
import { DomainName, Tag } from "./domain";

export function Ring({ score, size = 112 }: { score: number; size?: number }) {
  const r = 44, c = 2 * Math.PI * r, g = gradeOf(score);
  return (
    <div className={cn("relative shrink-0", toneText(gradeTone(g)))} style={{ width: size, height: size }}>
      <svg viewBox="0 0 100 100" className="size-full -rotate-90">
        <circle cx="50" cy="50" r={r} fill="none" stroke="var(--line)" strokeWidth="7" />
        <motion.circle cx="50" cy="50" r={r} fill="none" stroke="currentColor" strokeWidth="7" strokeLinecap="round" strokeDasharray={c}
          initial={{ strokeDashoffset: c }} animate={{ strokeDashoffset: c * (1 - score / 100) }} transition={{ duration: 0.9, ease: [0.22, 1, 0.36, 1], delay: 0.1 }} />
      </svg>
      <div className="absolute inset-0 grid place-content-center text-center"><div className="num text-3xl leading-8 font-semibold tracking-tight text-ink">{score}</div><div className="text-xs font-semibold">{g}</div></div>
    </div>
  );
}

export function ScoreSheet() {
  const domain = useUi((s) => s.score), set = useUi((s) => s.set), [, go] = useLocation(), [show, setShow] = useState("counted");
  const { data: r, error } = useData(domain ? `/api/score/domain/${encodeURIComponent(domain)}` : null);
  const b = r?.breakdown, ready = r && r.domain === domain;
  const facts = ready ? [...Object.entries(r.lookup ?? {}).filter(([k]) => k !== "taken_list"), ...Object.entries(r.metrics ?? {})] : [];
  const factors: any[] = ready ? b.factors : [], counted = factors.filter((f) => f.points !== 0 && f.pillar !== "info");
  const list = show === "counted" ? [...counted].sort((x, y) => Math.abs(y.points) - Math.abs(x.points)) : factors;
  const top = Math.max(1, ...counted.map((f) => Math.abs(f.points)));
  const close = () => set({ score: null });
  return (
    <Sheet open={!!domain} onClose={close} wide title={domain ? <DomainName name={domain} /> : ""}
      footer={ready && <>
        <Button onClick={async () => { await api("/api/score/deep", { method: "POST", body: { domains: [domain] } }); await refresh("/api/score/domain"); }}>Deep check (free registry lookup)</Button>
        <Button variant="primary" onClick={() => { close(); set({ watchNames: domain! }); go("/watch"); }}>Watch and auto-register</Button></>}>
      {error ? <p className="text-bad">{error.message}</p> : !ready ? <div className="space-y-4"><Skeleton className="h-28" /><Skeleton className="h-40" /><Skeleton className="h-64" /></div> : (
        <div className="space-y-6">
          <div className="flex items-center gap-6">
            <Ring score={r.score} />
            <div className="min-w-0"><div className="text-[0.9375rem] font-semibold">{r.type}{r.words ? <span className="font-normal text-ink-3"> · {r.words.split(" ").join(" + ")}</span> : ""}</div>
              <p className="mt-1 text-ink-2">{r.verdict}</p>
              {b.offline_only && <p className="mt-1.5 text-xs text-ink-3">Scored from the name alone. A deep check adds free registry facts such as age and other extensions taken.</p>}</div>
          </div>
          <div className="grid gap-x-8 gap-y-3 sm:grid-cols-2">
            {Object.entries<any>(b.pillars).map(([k, p], i) => (
              <div key={k}>
                <div className="flex justify-between gap-3"><span className="text-ink-2">{p.label}</span><span className={cn("num font-semibold", p.points < 0 && "text-bad")}>{p.points}{p.max ? <span className="font-normal text-ink-3"> / {p.max}</span> : ""}</span></div>
                {!!p.max && <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-line"><motion.div className="h-full rounded-full bg-accent" initial={{ width: 0 }} animate={{ width: `${Math.max(0, Math.min(100, (p.points / p.max) * 100))}%` }} transition={{ duration: 0.7, delay: 0.12 + i * 0.05, ease: [0.22, 1, 0.36, 1] }} /></div>}
              </div>))}
          </div>
          {facts.length > 0 && <div className="flex flex-wrap gap-1.5">{facts.map(([k, v]) => <Tag key={k} className="h-6 max-w-full"><span className="mr-1 text-ink-3">{k.replace(/_/g, " ")}</span><span className="truncate text-ink">{Array.isArray(v) ? v.join(", ") || "–" : String(v)}</span></Tag>)}</div>}
          <div>
            <Tabs value={show} onChange={setShow} options={[["counted", "What moved the score", counted.length], ["all", "All parameters", factors.length]]} className="inline-flex" />
            <div className="mt-3 divide-y divide-line">
              {list.map((f, i) => (
                <div key={i} className="grid grid-cols-[minmax(0,1fr)_5.5rem_3rem] items-center gap-4 py-2.5">
                  <div className="min-w-0"><div className="font-medium">{f.name}</div><div className="text-xs text-ink-3">{f.note || f.category}</div></div>
                  <div className="relative h-1.5 rounded-full bg-line"><span className={cn("absolute inset-y-0 rounded-full", f.points < 0 ? "right-1/2 bg-bad" : "left-1/2 bg-ok")} style={{ width: f.pillar === "info" ? 0 : `${(Math.abs(f.points) / top) * 50}%` }} /></div>
                  <div className={cn("num text-right font-semibold", f.points > 0 ? "text-ok" : f.points < 0 ? "text-bad" : "text-ink-3")}>{f.pillar === "info" ? "" : (f.points > 0 ? "+" : "") + f.points}</div>
                </div>))}
            </div>
          </div>
        </div>)}
    </Sheet>
  );
}
