import { CalendarClock, Download, Pause, Play, ScrollText, Trash2 } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { PageHead, useSummary } from "@/shell";
import { api, refresh, useData } from "@/lib/api";
import { useFilters, useUi } from "@/lib/store";
import { inSt, clock, day, hms, int, until } from "@/lib/util";
import { Button, confirm, Empty, Field, Input, Panel, Section, Sheet, Stats, Switch, Tabs, Tip } from "@/ui/controls";
import { Coupon, DomainName, Status, Tag } from "@/ui/domain";
import { AccountSelect, useAccount, useCouponHint, useLabels } from "@/ui/list";
import { AttemptLog, Mix } from "@/ui/log";
import { DayRail, useNow } from "@/ui/rail";
import { type Col, DataTable } from "@/ui/table";
import { Price, priceCol } from "@/ui/price";

export function ServiceSwitch({ k, on, label }: { k: "schedule_enabled" | "watch_enabled" | "price_enabled"; on?: boolean; label: string }) {
  return (
    <span className="flex h-11 items-center gap-3 rounded-full border border-line bg-panel pr-2.5 pl-5"><span className="font-medium">{on ? `${label} on` : `${label} off`}</span>
      <Switch label={label} checked={!!on} onChange={async (v) => { await api("/api/settings", { method: "PUT", body: { [k]: v } }); await refresh("/api/summary"); }} /></span>
  );
}
const hm = (d: Date) => `${d.toISOString().slice(11, 16)}:00`;
export default function Schedule() {
  const { data: s } = useSummary(), { data } = useData<any[]>("/api/schedules", 1000), label = useLabels(), hint = useCouponHint(), account = useAccount(), now = useNow();
  const [all, setAll] = useState(false), { data: older } = useData<any[]>(all ? "/api/schedules?older=true" : null, 60_000), rows = useMemo(() => [...(data ?? []), ...(older ?? [])], [data, older]);
  const [f, set, filters] = useFilters("schedule", { st: "", reg: "" }, ["reg"]), [log, setLog] = useState<any>(null), [show, setShow] = useState(""), ui = useUi();
  const [w, setW] = useState({ domain: "", date: new Date().toISOString().slice(0, 10), start: "11:55:00", end: "13:00:00", interval_ms: 500 as number | "", coupon: "" });
  useEffect(() => {
    if (!ui.window) return;
    const { domain, drop } = ui.window, d = drop ? new Date(drop) : null;
    setW((o) => ({ ...o, domain, ...(d && { date: drop!.slice(0, 10), start: hm(new Date(+d - 5 * 6e4)), end: hm(new Date(+d + 60 * 6e4)) }) }));
    ui.set({ window: null });
  }, []); // eslint-disable-line
  // the list holds every window to come and the last ones that are over: how many there were in all is in the summary
  const have = (k: string) => rows.filter((r) => r.status === k).length, count = (...ks: string[]) => ks.reduce((n, k) => n + Math.max(have(k), ["caught", "missed", "practiced"].includes(k) ? (s?.schedules[k] ?? 0) : 0), 0);
  const states = ["running", "armed", "queued", "paused", "caught", "missed", ...(s?.schedules.practiced ? ["practiced"] : [])], total = count(...states), more = total - rows.length, live = rows.filter((r) => r.status === "running"), shown = rows.filter((r) => inSt(f.st, r.status));
  const next = rows.filter((r) => ["queued", "armed"].includes(r.status))[0], { data: a } = useData(log ? `/api/attempts/schedule/${log.id}?limit=1` : null, 1000);
  const pause = (r: any) => async () => { await api(`/api/schedules/${r.id}/pause`, { method: "POST", body: { paused: r.status !== "paused" } }); await refresh("/api/schedules"); };
  const buttons = (r: any) => <span className="flex justify-end gap-1">
    {!["caught", "missed"].includes(r.status) && <Tip text={r.status === "paused" ? "Resume" : "Pause"}><span><Button size="icon" variant="ghost" aria-label={r.status === "paused" ? "Resume" : "Pause"} onClick={pause(r)}>{r.status === "paused" ? <Play className="size-3.5" /> : <Pause className="size-3.5" />}</Button></span></Tip>}
    <Tip text="Request log"><span><Button size="icon" variant="ghost" aria-label="Request log" onClick={() => { setShow(""); setLog(r); }}><ScrollText className="size-3.5" /></Button></span></Tip>
    <Tip text="Delete"><span><Button size="icon" variant="ghost" aria-label="Delete" onClick={async () => { if (await confirm({ title: `Delete the window for ${r.domain}?`, action: "Delete window", danger: true })) { await api(`/api/schedules/${r.id}`, { method: "DELETE" }); await refresh("/api/schedules"); } }}><Trash2 className="size-3.5" /></Button></span></Tip></span>;
  const cols: Col[] = [
    { id: "domain", head: "Domain", w: "minmax(226px,1.5fr)", sort: (r) => r.domain, cell: (r) => <DomainName name={r.domain}>{r.source === "watch" && <Tag tone="accent" className="ml-1">auto</Tag>}<Coupon code={r.coupon} /></DomainName> },
    priceCol,
    { id: "status", head: "Status", w: "116px", sort: (r) => r.status, cell: (r) => <Status s={r.status} /> },
    { id: "window", head: "Window (UTC)", w: "240px", sort: (r) => r.start_at, cell: (r) => <span className="num text-ink-2" title={`A request every ${r.interval_ms} ms`}><span className="text-ink">{day(r.start_at)}</span>, {clock(r.start_at)} to {clock(r.end_at)}</span> },
    { id: "expect", head: "Should drop", tip: "Requests go out fastest around this moment", w: "112px", sort: (r) => r.expect?.at, cell: (r) => r.expect ? <Tip text={`Between ${r.expect.from.slice(11, 19)} and ${r.expect.to.slice(11, 19)} UTC: ${r.expect.how}`}><span className="num font-semibold">{r.expect.at.slice(11, 19)}</span></Tip> : <span className="text-ink-3">–</span> },
    { id: "registrar", head: "Registrar", w: "146px", sort: (r) => label(r.registrar), cell: (r) => label(r.registrar) },
    { id: "attempts", head: "Attempts", w: "96px", first: -1, sort: (r) => r.attempts, cell: (r) => <span className="num">{r.attempts.toLocaleString("en-US")}</span> },
    { id: "last", head: "Last answer", w: "minmax(120px,1fr)", dim: true, cell: (r) => <span title={r.last_response}>{r.last_response}</span> },
    { id: "act", head: "", w: "132px", right: true, cell: buttons },
  ];
  return (
    <>
      <PageHead title="Scheduled windows" sub="DropCatch fires at the registrar through each window, with this screen open or closed."><ServiceSwitch k="schedule_enabled" on={s?.switches.schedule_enabled} label="Windows" /></PageHead>
      {s && !s.switches.schedule_enabled && <p className="text-warn">Windows are off, so nothing fires until you switch them on.</p>}
      <Panel className="p-6"><DayRail windows={rows} /></Panel>
      <Stats loading={!data} items={[{ label: "Running", value: count("running"), tone: "accent", ...filters.tile({ st: "running" }) }, { label: "Scheduled", value: count("queued", "armed"), ...filters.tile({ st: "queued,armed" }) }, { label: "Caught", value: count("caught"), tone: "ok", ...filters.tile({ st: "caught" }, () => { if (more > 0) setAll(true); }) }, { label: "Missed", value: count("missed"), tone: "bad", ...filters.tile({ st: "missed" }, () => { if (more > 0) setAll(true); }) }, { label: "Next window in", value: next ? until(next.start_at) : "–", ...(next ? filters.tile({ st: "queued,armed" }) : {}) }]} />
      <Section title="Add a drop window" sub="All times are UTC. Registries delete .com and .net from about 12:00.">
        <div className="grid items-end gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Domain"><Input placeholder="example.com" value={w.domain} onChange={(e) => setW({ ...w, domain: e.target.value })} /></Field>
          <Field label="Drop date"><Input type="date" value={w.date} onChange={(e) => setW({ ...w, date: e.target.value })} /></Field>
          <Field label="Start"><Input placeholder="11:55:00" className="num" value={w.start} onChange={(e) => setW({ ...w, start: e.target.value })} /></Field>
          <Field label="End"><Input placeholder="13:00:00" className="num" value={w.end} onChange={(e) => setW({ ...w, end: e.target.value })} /></Field>
          <Field label="Request every (ms)"><Input type="number" min={20} value={w.interval_ms} onChange={(e) => setW({ ...w, interval_ms: e.target.value === "" ? "" : +e.target.value })} /></Field>
          <Field label="Registrar"><AccountSelect value={f.reg} onChange={(reg) => set({ reg })} /></Field>
          <Field label="Coupon code"><Input placeholder="Optional" title={hint} value={w.coupon} onChange={(e) => setW({ ...w, coupon: e.target.value })} /></Field>
          <Button variant="primary" disabled={!w.domain.trim()} onClick={async () => { await api("/api/schedules", { method: "POST", body: { ...w, domain: w.domain.trim(), interval_ms: Number(w.interval_ms) || 500, coupon: w.coupon.trim(), registrar: account(f.reg) } }); toast.success(`Window scheduled for ${w.domain.trim()}`); setW({ ...w, domain: "" }); await refresh("/api/schedules"); }}>Add window</Button>
        </div>
      </Section>
      <AnimatePresence initial={false}>
        {live.map((r) => { const from = Math.max(Date.parse(r.start_at), Date.parse(r.created_at)), end = Date.parse(r.end_at), el = Math.max(1, (now - from) / 1000); return (
          <motion.div key={r.id} layout initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, scale: 0.98 }}><Panel className="p-6">
            <div className="flex flex-wrap items-center justify-between gap-3"><div className="flex min-w-0 items-center gap-4 text-3xl font-semibold tracking-[-0.045em]"><DomainName name={r.domain} /><span className="text-base font-normal tracking-normal"><Status s={r.status} /></span></div>{buttons(r)}</div>
            <div className="mt-4 h-4 overflow-hidden rounded-full bg-line"><div className="h-full rounded-full bg-[image:var(--grad)] transition-[width] duration-1000 ease-linear" style={{ width: `${Math.min(100, ((now - from) / Math.max(1, end - from)) * 100)}%` }} /></div>
            <div className="num mt-3 flex flex-wrap gap-x-6 gap-y-1 text-ink-3"><Price domain={r.domain}>{(v) => <>est. price {v}</>}</Price><span><b className="text-ink">{r.attempts.toLocaleString("en-US")}</b> attempts</span><span><b className="text-ink">{(r.attempts / el).toFixed(1)}</b> a second</span><span><b className="text-ink">{hms((end - now) / 1000)}</b> left</span>{r.sharing > 1 && <span title="Names racing at the same registrar share its request limit. The ones due now get most of the requests."><b className="text-ink">{r.sharing}</b> names share its limit</span>}{r.expect && <span>should drop about <b className="text-ink">{r.expect.at.slice(11, 19)}</b></span>}<span className="truncate">{r.accounts?.length > 1 ? r.accounts.map(label).join(", ") : label(r.registrar)}{r.last_response ? `: ${r.last_response}` : ""}</span></div>
          </Panel></motion.div>); })}
      </AnimatePresence>
      <Panel className="flex h-0 min-h-[24rem] grow basis-0 flex-col overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-6 py-4"><Tabs className="inline-flex" value={f.st} onChange={(st) => set({ st })} options={[["", "All", total], ...(states.map((k) => [k, k[0].toUpperCase() + k.slice(1), count(k)]) as [string, string, number][])]} />
          {data && !older && more > 0 && <Button size="sm" variant="ghost" busy={all} onClick={() => setAll(true)}>Show {int(more)} older</Button>}</div>
        <DataTable loading={!data} id="schedule" className="flex-1" cols={cols} rows={shown} rowKey={(r) => String(r.id)} empty={<Empty icon={CalendarClock} title={rows.length ? "Nothing in this state" : "No windows yet"}>{rows.length ? "" : "Add one above. Auto-register also arms windows for the names it watches."}</Empty>} />
      </Panel>
      <Sheet wide open={!!log} onClose={() => setLog(null)} title={log && <span>Request log for <span className="domain-name select-text">{log.domain}</span></span>} sub={log && `Window ${log.id}, ${day(log.start_at)}`} footer={log && <a href={`/api/attempts/schedule/${log.id}.csv`} className="inline-flex h-10 items-center gap-1.5 rounded-full border border-line-strong bg-raised px-3.5 font-medium hover:bg-hover"><Download className="size-4" />Export CSV</a>}>
        {log && <div className="flex h-full flex-col gap-4">{a?.stats && <Mix s={a.stats} />}<AttemptLog className="flex-1" live={log.status === "running"} filter={show} onFilter={setShow} path={(q) => `/api/attempts/schedule/${log.id}?${q}`} /></div>}
      </Sheet>
    </>
  );
}
