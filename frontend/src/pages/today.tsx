import { ArrowRight, BellRing, CircleCheck, KeyRound, ShieldCheck, TriangleAlert } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import type { ReactNode } from "react";
import { Link } from "wouter";
import { Departures, type Row } from "@/fx/board";
import { FlapClock, useWidth } from "@/fx/flaps";
import { useFilters } from "@/lib/store";
import { PageHead, useSummary } from "@/shell";
import { useData } from "@/lib/api";
import { ago, hms, until } from "@/lib/util";
import { Button, Panel, Stats, Tabs } from "@/ui/controls";
import { useAccount, useAccounts, useLabels } from "@/ui/list";
import { DayRail, type Job, nextRun, useNow } from "@/ui/rail";
import { registerDrop, watchDrops } from "./drops";
import { register } from "./watch";

const More = ({ to, children }: { to: string; children: ReactNode }) => <Link href={to} className="group flex items-center gap-1 font-medium text-ink-2 hover:text-ink">{children}<ArrowRight className="size-3.5 transition-transform group-hover:translate-x-0.5" /></Link>;
function Countdown() {
  const { tlds, left } = nextRun(useNow()), [ref, width] = useWidth<HTMLDivElement>();
  return <div ref={ref}><p className="mb-4 text-ink-2"><b className="font-semibold text-ink">{tlds}</b> names start to drop in about</p>{width > 0 && <FlapClock text={hms(left)} w={Math.min(62, Math.floor(width / 7.9))} />}</div>;
}
const date = (at: string) => { const d = new Date(at), days = Math.floor(d.getTime() / DAY) - Math.floor(Date.now() / DAY); return days <= 0 ? "Today" : days === 1 ? "Tomorrow" : d.toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" }); };
const DAY = 864e5, SHORT: Record<string, string> = { queued: "Queued", taken: "Taken", expired: "Grace", redemption: "Redeem", pending_delete: "Pending", available: "Free", registering: "Buying", error: "Error", needs_attention: "Paused" };
export default function Today() {
  const { data: s } = useSummary(), { data: drops } = useData("/api/drops?rows=true", (d) => (d?.state.running ? 3000 : 60_000)), { data: co } = useData("/api/closeouts?rows=true", 60_000), { data: win } = useData<any[]>("/api/schedules", 5000), { data: watches } = useData<any[]>("/api/watches", 5000);
  const { data: geo } = useData("/api/geo", 60_000), { data: words } = useData("/api/words", 60_000), { data: feed } = useData("/api/feed", 60_000), acc = useAccounts(), label = useLabels(), acct = useAccount()(drops?.config.registrar);
  const st = drops?.state ?? {}, rows: any[] = st.rows ?? [], free = rows.filter((r) => r.kind === "dropped" && r.status === "available"), soon = rows.filter((r) => r.kind === "expiring" && r.status === "pending_delete");
  const jobs: Job[] = [[drops, "Daily drops"], [co, "Closeouts"], [geo, "City + service scan"], [words, "Dictionary scan"], [feed, "GoDaddy auctions"]].filter(([d]) => (d as any)?.config.enabled).map(([d, l]) => ({ hour: (d as any).config.hour_utc, label: l as string }));
  const ready = (watches ?? []).filter((w) => w.status === "available"), stuck = s?.watches.needs_attention ?? 0, next = (win ?? []).find((w) => ["queued", "armed"].includes(w.status));
  const [{ board }, setBoard] = useFilters("today", { board: "soon" }), act = "w-[4.75rem]";
  const lists: Record<string, Row[]> = {
    soon: soon.map((r) => ({ domain: r.domain, score: Math.round(r.score), when: r.drop ? date(r.drop) : "Soon", say: r.drop ? `drops ${date(r.drop)}` : "drops soon", action: <Button size="sm" className={act} onClick={() => watchDrops([r.domain], acct)}>Watch</Button> })),
    free: free.map((r) => ({ domain: r.domain, score: Math.round(r.score), when: "Free", tone: "--ok", say: "free to register", action: <Button size="sm" className={act} onClick={() => registerDrop(r.domain, acct, label(acct))}>Register</Button> })),
    watching: (watches ?? []).filter((w) => SHORT[w.status]).map((w) => ({ domain: w.domain, score: w.score === null || w.score === undefined ? null : Math.round(w.score), when: SHORT[w.status], tone: w.status === "available" ? "--ok" : ["error", "needs_attention"].includes(w.status) ? "--bad" : w.status === "taken" || w.status === "queued" ? "--ink-3" : "--warn", say: SHORT[w.status], action: w.status === "available" ? <Button size="sm" variant="primary" className={act} onClick={register(w, label(w.registrar))}>Register</Button> : null })),
  };
  const failed = [["Daily drops", "/drops", st], ["GoDaddy closeouts", "/closeouts", co?.state.godaddy], ["City + service", "/geo", geo?.state.find], ["Dictionary words", "/words", words?.state.find]].filter(([, , x]) => (x as any)?.finished && (x as any).ok === false) as [string, string, any][];
  const todo: { k: string; icon: typeof KeyRound; tone: string; text: ReactNode; to?: string; go?: string; act?: ReactNode }[] = [
    ...ready.map((w) => ({ k: `w${w.id}`, icon: ShieldCheck, tone: "text-ok", text: <><b className="font-semibold">{w.domain}</b> is free to register</>, act: <Button size="sm" variant="primary" onClick={register(w, label(w.registrar))}>Register</Button> })),
    ...(stuck ? [{ k: "stuck", icon: TriangleAlert, tone: "text-warn", text: `${stuck} watched ${stuck === 1 ? "name is" : "names are"} paused after account errors`, to: "/watch", go: "Review" }] : []),
    ...(acc.loaded && !acc.real ? [{ k: "acc", icon: KeyRound, tone: "text-warn", text: "Add a registrar account to register names for real", to: "/accounts", go: "Add account" }] : []),
    ...(s && !s.switches.watch_enabled ? [{ k: "off", icon: TriangleAlert, tone: "text-warn", text: "Auto-register is switched off", to: "/watch", go: "Open" }] : []),
    ...(s && !s.switches.schedule_enabled ? [{ k: "off2", icon: TriangleAlert, tone: "text-warn", text: "Scheduled windows are switched off", to: "/schedule", go: "Open" }] : []),
    ...failed.map(([l, to, x]) => ({ k: l, icon: TriangleAlert, tone: "text-bad", text: `${l} failed ${ago(x.finished)}`, to, go: "See why" })),
    ...(s?.alerts_24h ? [{ k: "price", icon: BellRing, tone: "text-info", text: `${s.alerts_24h} price ${s.alerts_24h === 1 ? "alert" : "alerts"} in the last day`, to: "/prices", go: "View" }] : []),
  ];
  return (
    <>
      <PageHead title="Today" sub={new Date().toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: "UTC" })} />
      <Panel className="grid items-center gap-x-10 gap-y-6 p-5 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]"><Countdown /><DayRail bare windows={win ?? []} jobs={jobs} /></Panel>
      <Panel className="p-5">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3"><Tabs value={board} onChange={(b) => setBoard({ board: b })} options={[["soon", "About to drop", soon.length], ["free", "Free now", free.length], ["watching", "Watching", lists.watching.length]]} /><More to={board === "watching" ? "/watch" : "/drops"}>{board === "watching" ? "All watched names" : "All daily drops"}</More></div>
        <Departures id={board} rows={lists[board] ?? lists.soon} head={board === "soon" ? "Drops" : "Status"} empty={!drops || !watches ? "Loading names" : board === "watching" ? "No names watched yet" : rows.length ? "No kept name is in this state right now" : "Run Daily drops to see names here"} />
      </Panel>
      <Stats loading={!s || !drops} items={[{ label: "Free to register now", value: free.length, tone: "ok" }, { label: "Pending delete, kept", value: soon.length }, { label: "Closeouts kept", value: Object.values<any>(co?.state ?? {}).reduce((n, x) => n + (x.rows?.length ?? 0), 0) }, { label: "Watching", value: s ? ["queued", "taken", "expired", "redemption", "pending_delete", "available", "error"].reduce((n, k) => n + s.watches[k], 0) : 0 }, { label: "Next window in", value: next ? until(next.start_at) : "–" }]} />
      <Panel className="px-5 py-4"><h2 className="text-[0.9375rem] font-semibold tracking-tight">Needs you</h2>
        <AnimatePresence initial={false} mode="popLayout">{todo.length ? todo.map((t) => <motion.div key={t.k} layout initial={{ opacity: 0, x: -8 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: 8 }} className="flex min-h-10 items-center gap-3 border-b border-line last:border-0"><t.icon className={`size-4 shrink-0 ${t.tone}`} /><span className="min-w-0 flex-1">{t.text}</span>{t.act ?? <More to={t.to!}>{t.go}</More>}</motion.div>)
          : s && <motion.p key="ok" initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="mt-1.5 flex items-center gap-2 text-ink-2"><CircleCheck className="size-4 text-ok" />Nothing right now. DropCatch keeps watching.</motion.p>}</AnimatePresence></Panel>
    </>
  );
}
