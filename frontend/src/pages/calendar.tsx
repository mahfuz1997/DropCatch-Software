import { CalendarRange, ChevronLeft, ChevronRight, Download } from "lucide-react";
import { useMemo, useState } from "react";
import { PageHead } from "@/shell";
import { useData } from "@/lib/api";
import { useFilters } from "@/lib/store";
import { cn } from "@/lib/util";
import { Button, Empty, Panel, Skeleton, Tick } from "@/ui/controls";
import { DomainName } from "@/ui/domain";

const DOT: Record<string, string> = { renewal: "bg-warn", drop: "bg-ok", closeout: "bg-info", offer: "bg-(--dot,var(--accent))" };
const iso = (d: Date) => d.toISOString().slice(0, 10), utc = (y: number, m: number, d: number) => new Date(Date.UTC(y, m, d));
export default function CalendarPage() {
  const { data } = useData("/api/calendar", 60_000), [f, set] = useFilters("calendar", { off: [] as string[] }), today = iso(new Date()), [pick, setPick] = useState(today), [[y, m], go] = useState(() => [+today.slice(0, 4), +today.slice(5, 7) - 1]);
  const rows: any[] = useMemo(() => (data?.rows ?? []).filter((r: any) => !f.off.includes(r.kind)), [data, f.off]), by = useMemo(() => { const o: Record<string, any[]> = {}; rows.forEach((r) => (o[r.day] ??= []).push(r)); return o; }, [rows]);
  if (!data) return <><PageHead title="Calendar" /><Skeleton className="h-96" /></>;
  const first = utc(y, m, 1), lead = (first.getUTCDay() + 6) % 7, cells = Array.from({ length: Math.ceil((lead + utc(y, m + 1, 0).getUTCDate()) / 7) * 7 }, (_, i) => utc(y, m, 1 - lead + i)), step = (n: number) => { const d = utc(y, m + n, 1); go([d.getUTCFullYear(), d.getUTCMonth()]); };
  const kinds = Object.entries<string>(data.kinds), list = (by[pick] ?? []), next = rows.filter((r) => r.day > pick && r.day >= today).slice(0, 8), on = kinds.filter(([k]) => !f.off.includes(k)).map(([k]) => k);
  const Item = ({ r, date }: { r: any; date?: boolean }) => <li className="flex items-start gap-3 border-t border-line py-3"><i className={cn("mt-2 size-2 shrink-0 rounded-full", DOT[r.kind])} /><span className="min-w-0 flex-1"><DomainName name={r.domain} /><span className="block text-ink-3">{r.kind === "renewal" ? "Renew it" : r.kind === "drop" ? "Drops" : r.kind === "closeout" ? r.title.slice(r.domain.length + 1).replace(/^r/, "R") : "Come back to the buyer"}{r.text && !/^http/.test(r.text) ? `, ${r.text}` : ""}</span></span><span className="num shrink-0 text-right text-ink-2">{date && <span className="block">{new Date(r.at).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" })}</span>}{!r.all_day && <span className="block">{r.at.slice(11, 16)}</span>}</span></li>;
  return (
    <>
      <PageHead title="Calendar" sub="Renewals, drops, closeout prices and buyers to come back to. Times are UTC."><a href={`/api/calendar.ics?kinds=${on.join(",")}`} download className="inline-flex h-10 items-center gap-2 rounded-full border border-line-strong bg-hover px-4 font-medium hover:bg-line-strong"><Download className="size-4" />Save for my calendar</a></PageHead>
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_24rem]">
        <Panel className="p-4 sm:p-6">
          <div className="mb-4 flex flex-wrap items-center gap-x-6 gap-y-3"><h2 className="min-w-44 text-2xl font-semibold tracking-[-0.04em]">{first.toLocaleDateString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" })}</h2><span className="flex gap-1"><Button size="icon" variant="ghost" aria-label="Month before" onClick={() => step(-1)}><ChevronLeft className="size-4" /></Button><Button size="sm" variant="ghost" className="h-9" onClick={() => { go([+today.slice(0, 4), +today.slice(5, 7) - 1]); setPick(today); }}>Today</Button><Button size="icon" variant="ghost" aria-label="Month after" onClick={() => step(1)}><ChevronRight className="size-4" /></Button></span>
            <span className="flex flex-wrap gap-x-5 gap-y-2 sm:ml-auto">{kinds.map(([k, l]) => <Tick key={k} checked={!f.off.includes(k)} onChange={(v) => set({ off: v ? f.off.filter((x) => x !== k) : [...f.off, k] })}><span className="inline-flex items-center gap-2"><i className={cn("size-2 rounded-full", DOT[k])} />{l}</span></Tick>)}</span></div>
          <div className="grid grid-cols-7 text-xs text-ink-3">{["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => <span key={d} className="pb-2 pl-2">{d}</span>)}</div>
          <div className="grid grid-cols-7 overflow-hidden rounded-2xl border border-line">{cells.map((d, i) => { const k = iso(d), got = by[k] ?? [], out = d.getUTCMonth() !== m; return (
            <button key={k} type="button" aria-pressed={k === pick} aria-label={`${k}, ${got.length} ${got.length === 1 ? "entry" : "entries"}`} onClick={() => setPick(k)} className={cn("flex min-h-16 min-w-0 flex-col gap-1 border-line p-1.5 text-left transition-colors hover:bg-hover sm:min-h-24 sm:px-1.5 sm:py-2", i % 7 < 6 && "border-r", i < cells.length - 7 && "border-b", k === pick && "bg-hover")}>
              <span data-off={out || undefined} className={cn("num grid size-6 place-items-center rounded-full text-[0.8125rem]", k === today ? "bg-ink font-semibold text-bg" : out ? "text-ink-3/60" : "text-ink-2")}>{d.getUTCDate()}</span>
              {got.slice(0, 2).map((r) => { const [name, ...end] = r.domain.split("."); return <span key={r.id} className="flex min-w-0 gap-1 text-xs leading-[1.2] max-sm:hidden"><i className={cn("mt-1 size-1.5 shrink-0 rounded-full", DOT[r.kind])} /><span className="min-w-0 wrap-anywhere">{name}<wbr />.{end.join(".")}</span></span>; })}
              {got.length > 2 && <span className="num text-xs text-ink-3 max-sm:hidden">{got.length - 2} more</span>}
              {got.length > 0 && <span className="flex gap-1 sm:hidden">{[...new Set(got.map((r) => r.kind))].map((x) => <i key={x} className={cn("size-1.5 rounded-full", DOT[x])} />)}</span>}
            </button>); })}</div>
        </Panel>
        <Panel className="p-6"><h2 className="text-xl font-semibold tracking-[-0.03em]">{new Date(pick).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" })}</h2>
          {list.length ? <ul className="mt-3 max-h-[24rem] overflow-y-auto">{list.map((r) => <Item key={r.id} r={r} />)}</ul> : <p className="mt-2 text-ink-3">Nothing that day.</p>}
          {next.length > 0 && <><h3 className="mt-6 font-medium text-ink-2">Next</h3><ul className="mt-2">{next.map((r) => <Item key={r.id} r={r} date />)}</ul></>}
          {!rows.length && <Empty icon={CalendarRange} title="Nothing planned">Names you own, watch or race for show up here with their dates.</Empty>}
          <p className="mt-6 border-t border-line pt-4 text-[0.8125rem] text-ink-3">The saved file opens in Outlook and Apple Calendar. In Google Calendar use Settings, Import. Import a new file later and the same entries are moved, not doubled.</p></Panel>
      </div>
    </>);
}
