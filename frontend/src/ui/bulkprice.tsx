import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { api, refresh } from "@/lib/api";
import { int, usd } from "@/lib/util";
import { Button, CheckMark, Field, Input, Select, Sheet, Skeleton, Tick, type Opt } from "@/ui/controls";
import { ScoreBadge } from "@/ui/domain";

type Row = { id: number; domain: string; score: number | null; old: number | null; asking: number; floor: number | null; paid: number; why: string; weak: boolean };
/** Prices for every name in one go. You see and change each one before anything is saved. */
export const BulkPrice = ({ open, onClose }: { open: boolean; onClose: () => void }) => <Sheet wide open={open} onClose={onClose} title="Price your names" sub="Nothing changes until you press Save.">{open && <Body close={onClose} />}</Sheet>;
function Body({ close }: { close: () => void }) {
  const [d, setD] = useState({ rule: "suggested", factor: "10", floor_pct: "60", only_empty: true }), set = (p: Partial<typeof d>) => setD({ ...d, ...p }), [res, setRes] = useState<any>(null), [off, setOff] = useState<Set<number>>(new Set()), [mine, setMine] = useState<Record<number, { asking?: string; floor?: string }>>({});
  const sig = JSON.stringify(d);
  useEffect(() => { let on = true; const t = setTimeout(() => api("/api/portfolio/prices/preview", { method: "POST", body: { ...d, factor: d.rule === "times" ? d.factor : 1 } }).then((r) => { if (on) { setRes(r); setMine({}); setOff(new Set(r.rows.filter((x: Row) => x.weak).map((x: Row) => x.id))); } }, (e) => on && toast.error(e.message)), 250); return () => { on = false; clearTimeout(t); }; }, [sig]); // eslint-disable-line
  const rows: Row[] = res?.rows ?? [], get = (r: Row, k: "asking" | "floor") => mine[r.id]?.[k] ?? String(r[k] ?? ""), on = rows.filter((r) => !off.has(r.id)), total = useMemo(() => on.reduce((n, r) => n + (+get(r, "asking") || 0), 0), [res, off, mine]); // eslint-disable-line
  const wrong = on.filter((r) => !(+get(r, "asking") > 0) || +get(r, "floor") > +get(r, "asking"));
  const save = async () => { const r = await api("/api/portfolio/prices", { method: "POST", body: { rows: on.map((x) => ({ id: x.id, asking: get(x, "asking"), floor: get(x, "floor") })) } }); await refresh("/api/portfolio", "/api/summary"); toast.success(`${int(r.saved)} ${r.saved === 1 ? "name has" : "names have"} a new price`, { description: "Change them where the names are listed too." }); close(); };
  return (
    <div className="flex h-full flex-col gap-5">
      <div className="grid gap-4 sm:grid-cols-3"><Field label="Price by"><Select value={d.rule} onChange={(rule) => set({ rule })} options={Object.entries<string>(res?.rules ?? { suggested: "Suggested price" }) as Opt[]} /></Field>
        {d.rule === "times" && <Field label="Times what you paid"><Input type="number" min={1} step="any" value={d.factor} onChange={(e) => set({ factor: e.target.value })} /></Field>}
        <Field label="Lowest price you'd take (%)"><Input type="number" min={0} max={100} value={d.floor_pct} onChange={(e) => set({ floor_pct: e.target.value })} /></Field></div>
      <Tick checked={d.only_empty} onChange={(only_empty) => set({ only_empty })}>Only names without a price</Tick>
      {!res ? <Skeleton className="h-64" /> : !rows.length ? <p className="rounded-2xl border border-line px-5 py-6 text-ink-2">{res.skipped.priced ? `All ${res.skipped.priced} names have a price already. Untick the box above to price them again.` : "There is nothing to go on yet: load sales figures under Scoring rules, or price by what you paid."}</p> :
        <div className="shrink-0 overflow-hidden rounded-2xl border border-line"><div className="grid grid-cols-[2rem_minmax(0,1fr)] items-center gap-x-3 border-b border-line px-4 py-2.5 text-xs text-ink-3 sm:grid-cols-[2rem_minmax(0,1fr)_5rem_7.5rem_7.5rem]"><CheckMark label="Every name" checked={on.length === rows.length ? true : on.length ? "indeterminate" : false} onChange={(v) => setOff(v ? new Set() : new Set(rows.map((r) => r.id)))} /><span>Name</span><span className="max-sm:hidden">Now</span><span className="max-sm:hidden">Asking ($)</span><span className="max-sm:hidden">Lowest ($)</span></div>
          <ul className="max-h-[52vh] overflow-y-auto">{rows.map((r) => <li key={r.id} className="grid grid-cols-[2rem_minmax(0,1fr)_minmax(0,1fr)] items-center gap-x-3 gap-y-2 border-b border-line px-4 py-2 [content-visibility:auto] last:border-0 sm:grid-cols-[2rem_minmax(0,1fr)_5rem_7.5rem_7.5rem]"><CheckMark label={r.domain} checked={!off.has(r.id)} onChange={(v) => { const s = new Set(off); if (v) s.delete(r.id); else s.add(r.id); setOff(s); }} />
            <span className="min-w-0 max-sm:col-span-2"><span className="flex items-center gap-2"><b className="domain-name truncate font-medium select-text">{r.domain}</b><ScoreBadge score={r.score} domain={r.domain} /></span><span className={`block truncate text-xs ${r.weak ? "text-warn" : "text-ink-3"}`} title={r.why}>{r.why || `You paid ${usd(r.paid)}`}</span></span><span className="num text-ink-2 max-sm:hidden">{usd(r.old)}</span>
            {(["asking", "floor"] as const).map((k) => <Input key={k} type="number" min={0} aria-label={`${k === "asking" ? "Asking price" : "Lowest price"} for ${r.domain}`} className={`num h-9 px-2.5 ${k === "asking" ? "max-sm:col-start-2" : ""}`} value={get(r, k)} onChange={(e) => setMine({ ...mine, [r.id]: { ...mine[r.id], [k]: e.target.value } })} />)}</li>)}</ul></div>}
      {res && (res.skipped.unknown > 0 || rows.some((r) => r.weak)) && <p className="text-ink-3">{rows.some((r) => r.weak) && "Names with few sales to go on are left unticked. "}{res.skipped.unknown > 0 && `${res.skipped.unknown} ${res.skipped.unknown === 1 ? "name has" : "names have"} nothing to go on.`}</p>}
      <div className="sticky bottom-0 mt-auto flex flex-wrap items-center justify-end gap-3 border-t border-line bg-panel pt-4"><span className={wrong.length ? "mr-auto text-bad" : "mr-auto text-ink-2"}>{wrong.length ? `Check ${wrong[0].domain}: the lowest price can't be above the asking price` : <>{int(on.length)} names, <b className="num font-semibold text-ink">{usd(total)}</b> in total</>}</span><Button onClick={close}>Cancel</Button><Button variant="primary" disabled={!on.length || !!wrong.length} onClick={save}>Save {int(on.length)} {on.length === 1 ? "price" : "prices"}</Button></div>
    </div>);
}
