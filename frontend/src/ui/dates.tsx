import { CalendarDays, ChevronDown } from "lucide-react";
import { useMemo } from "react";
import { cn, day, dropDay, int, num, utcMs } from "@/lib/util";
import { Button, Input, PopClose, Popover, Tick } from "./controls";

const D = 864e5, plus = (n: number) => new Date(Date.now() + n * D).toISOString().slice(0, 10);
/** Both shops lower an unsold closeout's price once a day. GoDaddy's file gives the time of the next step, Dynadot's list the time
 *  the offer ends (both checked on two real lists a day apart, Dec 2026). The same rule as pricedrops.py. */
const STEPS = { godaddy: [50, 40, 30, 11, 5], dynadot: [30, 15, 5] };
export type Shop = keyof typeof STEPS;
export function timetable(shop: Shop, r: any): { price: number; from: number; to: number }[] {
  if (r.table) return r.table;
  const steps = STEPS[shop], i = steps.indexOf(num(r.price) ?? 0), t = utcMs(r.ends), last = steps.length - 1;
  if (i < 0 || isNaN(t) || (r.currency ?? "USD") !== "USD") return [];
  const end = shop === "godaddy" ? t + (last - i) * D : t;
  return steps.slice(i).map((price, n) => ({ price, from: end - (last - i - n + 1) * D, to: end - (last - i - n) * D }));
}
/** The price now, the next one and the real end, however old the list is. */
function stepped(shop: Shop, r: any, now: number) {
  const table = timetable(shop, r);
  if (!table.length) return r;
  const k = Math.max(0, table.filter((s) => s.from <= now).length - 1), next = table[k + 1];
  return { ...r, table, price: `$${table[k].price}`, ends: new Date(table[table.length - 1].to).toISOString(), next: next ? { price: next.price, at: next.from } : null };
}
const shopOf = (r: any): Shop | null => (r.kind !== "closeout" ? null : r.source === "godaddy_closeouts" ? "godaddy" : r.source === "dynadot" ? "dynadot" : null);
/** Leaves out offers that have ended, unless you ask for them. `shop`: whose price steps a row follows. */
export function useLive<R extends { ends?: string | null }>(list: R[], ended: boolean, shop: (r: R) => Shop | null = shopOf): [live: R[], over: number] {
  const minute = Math.floor(Date.now() / 6e4);
  return useMemo(() => {
    const now = Date.now(), rows: R[] = list.map((r) => { const s = r.ends ? shop(r) : null; return s ? stepped(s, r, now) : r; }), live = rows.filter((r) => { const t = r.ends ? utcMs(r.ends) : NaN; return !(t <= now); });
    return [ended ? rows : live, rows.length - live.length];
  }, [list, ended, minute]); // eslint-disable-line
}
/** "$30, then $11 in 5h" */
export function NextPrice({ next }: { next?: { price: number; at: number } | null }) {
  if (!next) return null;
  const h = (next.at - Date.now()) / 36e5;
  return <span className="ml-2 text-xs font-normal text-ink-3">${next.price} in {h < 1 ? `${Math.max(1, Math.round(h * 60))}m` : `${Math.round(h)}h`}</span>;
}
export const EndedTick = ({ n, on, set }: { n: number; on: boolean; set: (v: boolean) => void }) => n > 0 ? <Tick checked={on} onChange={set}>{`Ended offers (${int(n)})`}</Tick> : null;

/** Kept as text so a page can remember it: "", "today", "tomorrow", "week", "none", a day, or "from..to" with either side empty.
 *  "today" and the like move along with the calendar. All days are UTC, as in the lists. */
export function span(v: string): [from: string, to: string] {
  if (v === "today") return [plus(0), plus(0)];
  if (v === "tomorrow") return [plus(1), plus(1)];
  if (v === "week") return [plus(0), plus(6)];
  const [a, b] = v.split("..");
  return [a, b === undefined ? a : b];
}
type At = string | null | undefined;
function hit(v: string, at: At) {
  const d = day(at);
  if (!v) return true;
  if (v === "none") return !d;
  const [a, b] = span(v);
  return !!d && (!a || d >= a) && (!b || d <= b);
}
/** The filter in force, the test for one row, and the days in the list with how many names each has. */
export function useDates<R>(saved: string, rows: R[], at: (r: R) => At) {
  const days = useMemo(() => {
    const by = new Map<string, number>();
    for (const r of rows) { const d = day(at(r)); by.set(d, (by.get(d) ?? 0) + 1); }
    return [...by].sort(([a], [b]) => a.localeCompare(b));
  }, [rows]); // eslint-disable-line
  return useDays(saved, days, at);
}
/** The same for a list whose days were counted by the app: [[day, names]], "" for those without one. */
export function useDays<R>(saved: string, days: [string, number][], at: (r: R) => At) {
  const today = plus(0);
  return useMemo(() => {
    const count = (v: string) => days.reduce((n, [d, k]) => n + (hit(v, d) ? k : 0), 0);
    // a day chosen earlier that is over and no longer in the list would only hide everything
    const over = /^\d|^\.\./.test(saved) && !!span(saved)[1] && span(saved)[1] < today && !count(saved), value = over ? "" : saved;
    const [a, b] = value && value !== "none" ? span(value) : ["", ""];
    return { value, count, days: days.filter(([d]) => d), one: a && a === b ? a : "", from: a, to: b, test: (r: R) => hit(value, at(r)) };
  }, [saved, days, today]); // eslint-disable-line
}
const short = (d: string) => new Date(d).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
const NAMED: Record<string, string> = { "": "Any", today: "Today", tomorrow: "Tomorrow", week: "Next 7 days", none: "Not given" };
export function DateFilter({ label, dates, onChange }: { label: string; dates: ReturnType<typeof useDates<any>>; onChange: (v: string) => void }) {
  const { value: v, count, days, from, to } = dates, text = NAMED[v] ?? (from && from === to ? dropDay(from) : from && to ? `${short(from)} to ${short(to)}` : from ? `From ${short(from)}` : `Until ${short(to)}`);
  const later = days.filter(([d]) => d !== plus(0) && d !== plus(1)); // those two are above
  const range = (a: string, b: string) => onChange(!a && !b ? "" : a === b ? a : a && b && a > b ? `${b}..${a}` : `${a}..${b}`);
  const Pick = ({ k, children, n }: { k: string; children: React.ReactNode; n: number }) => (
    <PopClose asChild><button type="button" aria-pressed={k === v} onClick={() => onChange(k)} className={cn("flex h-9 w-full items-center justify-between gap-4 rounded-[0.625rem] px-2.5 text-left hover:bg-hover", k === v && "bg-accent/12 font-medium", !n && "text-ink-3")}>
      <span>{children}</span><span className="num text-xs text-ink-3">{int(n)}</span></button></PopClose>);
  return (
    <Popover className="w-76 p-4" trigger={
      <button type="button" aria-label={`${label}: ${text}`} className={cn("group flex h-9 items-center gap-1.5 rounded-full border bg-field px-3.5 whitespace-nowrap transition-colors hover:border-ink-3/50 focus-visible:ring-3 focus-visible:ring-accent/25 focus-visible:outline-none", v ? "border-accent/45 bg-accent/8" : "border-line-strong")}>
        <CalendarDays className="size-3.5 text-ink-3" /><span className="text-ink-3">{label}</span>{text}<ChevronDown className="ml-0.5 size-3.5 text-ink-3 transition-transform duration-200 group-data-[state=open]:rotate-180" />
      </button>}>
      <div className="-mx-1.5">{["", "today", "tomorrow", "week"].map((k) => <Pick key={k} k={k} n={count(k)}>{k ? NAMED[k] : "Any date"}</Pick>)}{count("none") > 0 && <Pick k="none" n={count("none")}>No date given</Pick>}</div>
      {later.length > 0 && <><div className="mt-3 mb-1 px-1 text-xs text-ink-3">Other days in this list</div>
        <div className="-mx-1.5 max-h-44 overflow-y-auto">{later.map(([d, n]) => <Pick key={d} k={d} n={n}>{dropDay(d)}</Pick>)}</div></>}
      <div className="mt-3 grid grid-cols-2 gap-2.5 border-t border-line pt-3">
        <label className="text-xs text-ink-3">From<Input type="date" className="mt-1 px-2.5 text-sm" value={from} onChange={(e) => range(e.target.value, to)} /></label>
        <label className="text-xs text-ink-3">To<Input type="date" className="mt-1 px-2.5 text-sm" value={to} onChange={(e) => range(from, e.target.value)} /></label>
      </div>
      <div className="mt-3 flex items-center justify-between"><span className="text-xs text-ink-3">Dates are in UTC</span>{v && <Button size="sm" variant="ghost" onClick={() => onChange("")}>Clear</Button>}</div>
    </Popover>
  );
}
