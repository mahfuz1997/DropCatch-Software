import { useVirtualizer } from "@tanstack/react-virtual";
import { ArrowDown, ArrowUp, ClipboardCopy, Star, X, EyeOff } from "lucide-react";
import { canHide, hideNames } from "./hide";
import { AnimatePresence, motion } from "motion/react";
import { memo, type ReactNode, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { usePrefs } from "@/lib/store";
import { cn, copyText } from "@/lib/util";
import { CompareButton } from "./compare";
import { usePrices, wantPrices } from "./price";
import { star } from "./star";
import { Button, CheckMark, Skeleton, spring, Tip } from "./controls";

export type Col<R = any> = {
  id: string; head: string; tip?: string; w: string; cell: (r: R) => ReactNode;
  sort?: (r: R) => unknown; first?: 1 | -1; right?: boolean; dim?: boolean;
  /** Left out where the window is too narrow for all columns: the others are there without scrolling sideways then. */
  spare?: boolean;
};
/** Column widths are written for the small type size of old; the text is larger now. */
const wide = (w: string) => w.replace(/(\d+)px/g, (_, n) => `${Math.round(+n * 1.13)}px`);
const letters = new Intl.Collator().compare; // the order of localeCompare, many times quicker
const blank = (v: unknown) => v === null || v === undefined || v === "";
/** A page and its table ask for the same order: worked out once. */
const orders = new WeakMap<object, { by: unknown; prices: unknown; key: string; out: any[] }>();
export function useSorted<R>(key: string, cols: Col<R>[], rows: R[], asIs = false) {
  const s = usePrefs((p) => (asIs ? null : p.sorts[key])), priced = s?.col === "suggest" || s?.col === "worth", prices = usePrices((p) => (priced ? p.by : null)), at = usePrices((p) => p.at);
  useEffect(() => { if (priced) wantPrices(rows.map((r: any) => r.domain)); }, [priced, rows, at]);
  return useMemo(() => {
    const f = s && cols.find((c) => c.id === s.col)?.sort;
    if (!f) return rows;
    const had = orders.get(rows);
    if (had && had.by === s && had.prices === prices && had.key === key) return had.out as R[];
    const out = rows.map((r) => [f(r), r] as const).sort(([x], [y]) => {
      if (blank(x) || blank(y)) return Number(blank(x)) - Number(blank(y)); // blanks last either way
      return (typeof x === "number" && typeof y === "number" ? x - y : letters(String(x), String(y))) * s!.dir;
    }).map(([, r]) => r);
    orders.set(rows, { by: s, prices, key, out });
    return out;
  }, [rows, s, prices]); // eslint-disable-line
}
export function useSelection() {
  const [sel, setSel] = useState<Set<string>>(new Set()), last = useRef<number | null>(null);
  return { sel, setSel, last, clear: () => setSel(new Set()) };
}
type Selection = ReturnType<typeof useSelection>;

/** Drawn again only when its own name, its tick or the columns change, not on every step of a scroll. */
const Row = memo(function Row({ k, r, on, index, start, grid, rowH, cols, dim, act }: { k: string; r: any; on: boolean; index: number; start: number; grid: string; rowH: number; cols: Col[]; dim: boolean; act?: (i: number, on: boolean, range: boolean) => void }) {
  const shift = useRef(false);
  return (
    <div role="row" data-off={dim || undefined} style={{ gridTemplateColumns: grid, height: rowH, transform: `translateY(${start}px)` }}
      className={cn("group/row absolute inset-x-0 top-0 grid items-center border-b border-line px-3 hover:bg-hover", on && "bg-accent/16 hover:bg-accent/22", dim && "opacity-50")}>
      {act && <div className="px-3"><CheckMark label={`Select ${k}`} checked={on} onClick={(e) => { shift.current = e.shiftKey; }} onChange={(x) => act(index, x, shift.current)} /></div>}
      {cols.map((c) => <div key={c.id} role="cell" className={cn("min-w-0 truncate px-3", c.id === "act" && "sticky right-0 grid max-sm:justify-self-end max-sm:pl-2 h-[calc(100%-1px)] items-center bg-panel group-hover/row:bg-[image:linear-gradient(var(--hover),var(--hover))]", c.id === "act" && on && "group-hover/row:bg-[image:linear-gradient(color-mix(in_oklab,var(--accent)_22%,transparent),color-mix(in_oklab,var(--accent)_22%,transparent))] bg-[image:linear-gradient(color-mix(in_oklab,var(--accent)_16%,transparent),color-mix(in_oklab,var(--accent)_16%,transparent))]", c.right && "text-right", c.dim && "text-xs text-ink-3")}>{c.cell(r)}</div>)}
    </div>
  );
});

export type Remote = { more?: () => void; sorts: string[]; total: number; query: string };
/** Was a table too narrow for all its columns when it was last shown? Then it starts that way, and isn't drawn twice. */
const wasTight = new Map<string, boolean>();
/** Every row is in the table, only those in view are drawn: thousands of names scroll and filter without a pause. */
export function DataTable<R extends Record<string, any>>({ id, cols: all, rows, rowKey, selection, empty, rowH = 50, className, dimRow, loading, remote }: {
  /** The rows come sorted, a page at a time: `more` gets the next one. Only the columns in `sorts` can sort. */
  remote?: Remote;
  id: string; cols: Col<R>[]; rows: R[]; rowKey: (r: R) => string; selection?: Selection; empty: ReactNode; rowH?: number; className?: string; dimRow?: (r: R) => boolean; loading?: boolean;
}) {
  const box = useRef<HTMLDivElement>(null), s = usePrefs((p) => p.sorts[id]);
  const list = useSorted(id, all, rows, !!remote);
  const least = (c: Col<R>[]) => (selection ? 72 : 24) + c.reduce((n, x) => n + parseInt(wide(x.w).replace("minmax(", "")), 0);
  const full = all.some((c) => c.spare) ? least(all) : 0, [tight, setTight] = useState(() => wasTight.get(id) ?? false), cols = full && tight ? all.filter((c) => !c.spare) : all;
  useLayoutEffect(() => {
    if (!full) return;
    const see = () => { const now = box.current!.clientWidth < full; wasTight.set(id, now); setTight(now); }, o = new ResizeObserver(see);
    see(); o.observe(box.current!);
    return () => o.disconnect();
  }, [full]);
  const v = useVirtualizer({ count: list.length, getScrollElement: () => box.current, estimateSize: () => rowH, overscan: 8 });
  const items = v.getVirtualItems(), end = items[items.length - 1]?.index ?? 0;
  useEffect(() => { if (remote?.more && end >= list.length - 150) remote.more(); }, [end, list.length, remote?.more]);
  useEffect(() => { box.current?.scrollTo({ top: 0 }); }, [remote?.query]);
  const grid = (selection ? "3rem " : "") + cols.map((c) => wide(c.w)).join(" ");
  const minWidth = least(cols);
  const sortBy = (c: Col<R>) => {
    const p = usePrefs.getState(), first = c.first ?? 1;
    const next = s?.col !== c.id ? { col: c.id, dir: first } : s.dir === first ? { col: c.id, dir: -first as 1 | -1 } : null;
    p.set({ sorts: { ...p.sorts, [id]: next } });
    box.current?.scrollTo({ top: 0 });
  };
  const pick = (i: number, on: boolean, range: boolean) => {
    const { last, setSel } = selection!, from = range && last.current !== null ? last.current : i;
    const keys = list.slice(Math.min(from, i), Math.max(from, i) + 1).map(rowKey);
    setSel((o) => { const n = new Set(o); keys.forEach((k) => (on ? n.add(k) : n.delete(k))); return n; });
    last.current = i;
  };
  const pickNow = useRef(pick); pickNow.current = pick;
  const act = useCallback((i: number, on: boolean, range: boolean) => pickNow.current(i, on, range), []); // one function for good, so rows needn't be drawn again
  const picked = selection ? list.reduce((n, r) => n + Number(selection.sel.has(rowKey(r))), 0) : 0;
  return (
    <div ref={box} role="table" aria-rowcount={remote?.total ?? list.length} className={cn("relative overflow-auto overscroll-contain", className, "max-sm:h-[70vh] max-sm:flex-none")}>
      <div style={{ minWidth }}>
        <div role="row" style={{ gridTemplateColumns: grid }} className="sticky top-0 z-10 grid h-10 items-center border-b border-line bg-panel px-3 text-[0.8125rem] text-ink-3">
          {selection && <div className="px-3"><CheckMark label="Select all shown" checked={picked === 0 ? false : picked === list.length ? true : "indeterminate"} onChange={(on) => selection.setSel(on ? new Set(list.map(rowKey)) : new Set())} /></div>}
          {cols.map((c) => {
            const on = s?.col === c.id;
            const head = (remote ? remote.sorts.includes(c.id) : c.sort) ? (
              <button type="button" onClick={() => sortBy(c)} className={cn("group inline-flex items-center gap-1 rounded font-medium hover:text-ink", on && "text-ink")}>
                {c.head}{on ? (s!.dir === 1 ? <ArrowUp className="size-3" /> : <ArrowDown className="size-3" />) : null}
              </button>
            ) : <span className="font-medium">{c.head}</span>;
            return <div key={c.id} role="columnheader" aria-sort={on ? (s!.dir === 1 ? "ascending" : "descending") : undefined} className={cn("overflow-hidden px-3 whitespace-nowrap", c.right && "text-right")}>{c.tip ? <Tip text={c.tip}>{head}</Tip> : head}</div>;
          })}
        </div>
        {list.length ? (
          <div className="relative" style={{ height: v.getTotalSize() }}>
            {items.map((it) => {
              const r = list[it.index], k = rowKey(r), on = selection?.sel.has(k);
              return <Row key={k} k={k} r={r} on={!!on} index={it.index} start={it.start} grid={grid} rowH={rowH} cols={cols} dim={!!dimRow?.(r)} act={selection ? act : undefined} />;
            })}
          </div>
        ) : loading ? <div aria-busy="true" aria-label="Loading">{Array.from({ length: 9 }, (_, i) => <div key={i} style={{ height: rowH, opacity: 1 - i / 9 }} className="flex items-center gap-10 border-b border-line px-5"><Skeleton className="h-3.5 w-52" /><Skeleton className="h-3.5 w-12" /><Skeleton className="h-3.5 flex-1" /></div>)}</div>
          : <div className="sticky left-0 max-w-[calc(100vw-2rem)]">{empty}</div>}
      </div>
    </div>
  );
}

/** Slides up once names are ticked, with everything you can do to them. */
/** `starred`: these names are on the Shortlist already. */
export function SelectionBar({ selection, children, starred }: { selection: Selection; children?: ReactNode; starred?: boolean }) {
  const n = selection.sel.size, { clear } = selection, names = [...selection.sel].filter((k) => k.includes("."));
  useEffect(() => {
    if (!n) return;
    const esc = (e: KeyboardEvent) => e.key === "Escape" && !document.querySelector("[role=dialog]") && clear();
    addEventListener("keydown", esc);
    return () => removeEventListener("keydown", esc);
  }, [n]); // eslint-disable-line
  return (
    <AnimatePresence>
      {n > 0 && (
        <motion.div initial={{ y: 72, opacity: 0, x: "-50%" }} animate={{ y: 0, opacity: 1, x: "-50%" }} exit={{ y: 72, opacity: 0, x: "-50%" }} transition={spring}
          className="bar fixed bottom-6 left-1/2 z-30 flex max-w-[calc(100vw-2rem)] items-center gap-1.5 overflow-x-auto rounded-full border border-line-strong bg-raised p-2.5 pl-6 shadow-pop">
          <span className="num mr-3 font-semibold whitespace-nowrap">{n.toLocaleString("en-US")} selected</span>
          {children}
          {names.length > 0 && <>{!starred && <Button size="sm" onClick={async () => { await star(names); toast.success(`${names.length.toLocaleString("en-US")} on your shortlist`); }}><Star className="size-3.5" />Shortlist</Button>}<CompareButton names={names} />{canHide() && <Button size="sm" onClick={async () => { await hideNames(names); clear(); }}><EyeOff className="size-3.5" />Hide</Button>}</>}
          <Button size="sm" onClick={async () => { await copyText([...selection.sel].join("\n")); toast.success(`Copied ${n.toLocaleString("en-US")} ${n === 1 ? "name" : "names"}`); }}><ClipboardCopy className="size-3.5" />Copy names</Button>
          <Button size="icon" variant="ghost" aria-label="Clear selection" onClick={clear}><X className="size-4" /></Button>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
