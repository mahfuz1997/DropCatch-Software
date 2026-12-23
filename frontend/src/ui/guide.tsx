import { ArrowRight, Check, X } from "lucide-react";
import { Link } from "wouter";
import { api, refresh, useData } from "@/lib/api";
import { cn } from "@/lib/util";
import { Button, Panel } from "@/ui/controls";

/** The way to the first safe purchase. Leaves by itself once everything is done. */
export function Guide() {
  const { data: g } = useData("/api/guide", 30_000);
  if (!g || g.hidden || g.done === g.total) return null;
  const next = g.steps.find((s: any) => !s.done);
  return (
    <Panel className="p-6 sm:px-7"><div className="flex items-start justify-between gap-4"><div><h2 className="text-2xl font-semibold tracking-[-0.04em]">Set up DropCatch</h2><p className="mt-0.5 text-ink-2"><span className="num">{g.done} of {g.total}</span> done</p></div><Button size="icon" variant="ghost" aria-label="Hide the setup guide" title="Hide. You can bring it back in Settings." onClick={async () => { await api("/api/guide", { method: "PUT", body: { hidden: true } }); await refresh("/api/guide"); }}><X className="size-4" /></Button></div>
      <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-line"><div className="h-full origin-left rounded-full bg-[image:var(--grad)] transition-transform duration-500" style={{ transform: `scaleX(${g.done / g.total})` }} /></div>
      <ol className="mt-3 grid gap-x-10 md:grid-cols-2">{g.steps.map((s: any) => <li key={s.key}><Link href={`/${s.page}`} className={cn("group flex items-start gap-3 rounded-xl px-2 py-2.5 hover:bg-hover", s.done && "text-ink-3")}>
        <span className={cn("mt-0.5 grid size-5 shrink-0 place-items-center rounded-full border", s.done ? "border-ok bg-ok text-bg" : s === next ? "border-accent-text" : "border-line-strong")}>{s.done && <Check className="size-3" strokeWidth={3} />}</span>
        <span className="min-w-0 flex-1"><span className={cn("block font-medium", s.done && "line-through decoration-ink-3/50")}>{s.title}</span>{!s.done && <span className="block text-ink-3">{s.text}</span>}</span>{!s.done && <ArrowRight className="mt-1 size-3.5 shrink-0 text-ink-3 transition-transform group-hover:translate-x-0.5" />}</Link></li>)}</ol>
    </Panel>);
}
