import { ArrowRight, BellRing, CalendarDays, CircleCheck, KeyRound, ShieldCheck, TriangleAlert } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { type ReactNode, useMemo } from "react";
import { Link } from "wouter";
import type { Orb } from "@/fx/drop-scene";
import { Water } from "@/fx/water";
import { openScore } from "@/lib/store";
import { useSummary } from "@/shell";
import { useData } from "@/lib/api";
import { ago, hms, int, until } from "@/lib/util";
import { Button, Empty, Panel, Skeleton, Stats } from "@/ui/controls";
import { DomainName, ScoreBadge } from "@/ui/domain";
import { useAccount, useAccounts, useLabels } from "@/ui/list";
import { DayRail, type Job, nextRun, useNow } from "@/ui/rail";
import { registerDrop, watchDrops } from "./drops";
import { register } from "./watch";

const More = ({ to, children }: { to: string; children: ReactNode }) => <Link href={to} className="group flex items-center gap-1 font-medium text-ink-2 hover:text-ink">{children}<ArrowRight className="size-3.5 transition-transform group-hover:translate-x-0.5" /></Link>;
function List({ title, to, more, rows, side, action, empty, loading }: { title: string; to: string; more: string; rows: any[]; side: (r: any) => ReactNode; action: (r: any) => ReactNode; empty: string; loading: boolean }) {
  return (
    <Panel className="min-w-0">
      <div className="flex items-center justify-between px-5 pt-4 pb-2"><h2 className="text-[0.9375rem] font-semibold tracking-tight">{title}</h2><More to={to}>{more}</More></div>
      {loading ? <div className="space-y-2 p-5 pt-2">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-9" />)}</div> : rows.length ? <div className="px-2 pb-2">{rows.map((r, i) => (
        <motion.div key={r.domain} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.05 + i * 0.025, duration: 0.25 }} className="group/row flex h-11 items-center gap-3 rounded-lg px-3 hover:bg-hover">
          <div className="min-w-0 flex-1"><DomainName name={r.domain} /></div><span className="num hidden text-xs text-ink-3 sm:block">{side(r)}</span><div className="flex w-24 justify-end"><ScoreBadge score={r.score} domain={r.domain} row={r} /></div>{action(r)}</motion.div>))}</div>
        : <Empty icon={CalendarDays} title={empty} />}
    </Panel>
  );
}
function Countdown() {
  const { tlds, left } = nextRun(useNow());
  return <><p className="text-ink-2"><b className="font-semibold text-ink">{tlds}</b> names start to drop in about</p>
    <div role="timer" className="num text-[clamp(3.5rem,8.5vw,8rem)] leading-[0.95] font-semibold tracking-[-0.06em]">{hms(left)}</div></>;
}
const DAY = 864e5;
/** Kept names as drops: free ones on the water, the rest hanging in the order they will fall. */
function orbs(rows: any[], watches: any[]): Orb[] {
  const falls = (at?: string | null, order = 0) => (at ? Date.parse(at) / DAY : 1e6) + order / 1e6, out = new Map<string, Orb>();
  for (const r of rows) {
    const free = r.kind === "dropped" && r.status === "available";
    if (free || (r.kind === "expiring" && r.status === "pending_delete")) out.set(r.domain, { name: r.domain, score: Math.round(r.score), free, lift: free ? 0 : falls(r.drop, r.drop_order) });
  }
  for (const w of watches) if (["available", "pending_delete"].includes(w.status)) out.set(w.domain, { name: w.domain, score: Math.round(w.score ?? out.get(w.domain)?.score ?? 60), free: w.status === "available", lift: falls(w.estimated_drop) });
  [...out.values()].filter((o) => !o.free).sort((a, b) => a.lift - b.lift).forEach((o, i, a) => (o.lift = i / Math.max(1, a.length - 1)));
  return [...out.values()].sort((a, b) => b.score - a.score);
}
export default function Today() {
  const { data: s } = useSummary(), { data: drops } = useData("/api/drops?rows=true", (d) => (d?.state.running ? 3000 : 60_000)), { data: co } = useData("/api/closeouts?rows=true", 60_000), { data: win } = useData<any[]>("/api/schedules", 5000), { data: watches } = useData<any[]>("/api/watches", 5000);
  const { data: geo } = useData("/api/geo", 60_000), { data: words } = useData("/api/words", 60_000), { data: feed } = useData("/api/feed", 60_000), acc = useAccounts(), label = useLabels(), acct = useAccount()(drops?.config.registrar);
  const st = drops?.state ?? {}, rows: any[] = st.rows ?? [], free = rows.filter((r) => r.kind === "dropped" && r.status === "available"), soon = rows.filter((r) => r.kind === "expiring" && r.status === "pending_delete");
  const jobs: Job[] = [[drops, "Daily drops"], [co, "Closeouts"], [geo, "City + service scan"], [words, "Dictionary scan"], [feed, "GoDaddy auctions"]].filter(([d]) => (d as any)?.config.enabled).map(([d, l]) => ({ hour: (d as any).config.hour_utc, label: l as string }));
  const ready = (watches ?? []).filter((w) => w.status === "available"), stuck = s?.watches.needs_attention ?? 0, next = (win ?? []).find((w) => ["queued", "armed"].includes(w.status));
  const names = useMemo(() => (drops && watches ? orbs(rows, watches) : undefined), [drops, watches]); // eslint-disable-line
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
      <Water names={names} onPick={openScore} labels={16} shift={0.15} className="-mx-4 -mt-4 flex min-h-[40rem] flex-col justify-between gap-8 p-4 data-[live=off]:min-h-0 sm:-mx-6 sm:-mt-6 sm:p-6 lg:min-h-[min(54rem,calc(100dvh-9rem))]">
        <div className="pointer-events-none relative max-w-[36rem]">
          <h1 className="text-xl leading-7 font-semibold tracking-tight">Today</h1>
          <p className="text-ink-3">{new Date().toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: "UTC" })}</p>
          <div className="mt-6 lg:mt-12"><Countdown /></div>
          <p className="mt-4 max-w-[38ch] text-ink-2 group-data-[live=off]/water:hidden">Every drop is a name on your lists. The lower it hangs, the sooner it falls. The ones on the water are free to register.</p>
        </div>
        <div data-solid className="relative rounded-2xl border border-line bg-panel/70 px-5 py-4 backdrop-blur-xl"><DayRail bare windows={win ?? []} jobs={jobs} /></div>
      </Water>
      <Stats loading={!s || !drops} items={[{ label: "Free to register now", value: free.length, tone: "ok" }, { label: "Pending delete, kept", value: soon.length }, { label: "Closeouts kept", value: Object.values<any>(co?.state ?? {}).reduce((n, x) => n + (x.rows?.length ?? 0), 0) }, { label: "Watching", value: s ? ["queued", "taken", "expired", "redemption", "pending_delete", "available", "error"].reduce((n, k) => n + s.watches[k], 0) : 0 }, { label: "Next window in", value: next ? until(next.start_at) : "–" }]} />
      <Panel className="px-5 py-4"><h2 className="text-[0.9375rem] font-semibold tracking-tight">Needs you</h2>
        <AnimatePresence initial={false} mode="popLayout">{todo.length ? todo.map((t) => <motion.div key={t.k} layout initial={{ opacity: 0, x: -8 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: 8 }} className="flex min-h-10 items-center gap-3 border-b border-line last:border-0"><t.icon className={`size-4 shrink-0 ${t.tone}`} /><span className="min-w-0 flex-1">{t.text}</span>{t.act ?? <More to={t.to!}>{t.go}</More>}</motion.div>)
          : s && <motion.p key="ok" initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="mt-1.5 flex items-center gap-2 text-ink-2"><CircleCheck className="size-4 text-ok" />Nothing right now. DropCatch keeps watching.</motion.p>}</AnimatePresence></Panel>
      <div className="grid items-start gap-4 xl:grid-cols-2">
        <List title="Best free names" to="/drops" more="All daily drops" loading={!drops} rows={free.slice(0, 8)} empty={rows.length ? "No kept name is free right now" : "Run Daily drops to see names"} side={(r) => r.type} action={(r) => <Button size="sm" onClick={() => registerDrop(r.domain, acct, label(acct))}>Register</Button>} />
        <List title="Best names about to drop" to="/drops" more="All daily drops" loading={!drops} rows={soon.slice(0, 8)} empty="No kept name is pending delete" side={(r) => (r.drop ? `${r.drop.slice(5, 10)}${r.drop_order ? `, place ${int(r.drop_order)}` : ""}` : "")} action={(r) => <Button size="sm" onClick={() => watchDrops([r.domain], acct)}>Watch</Button>} />
      </div>
    </>
  );
}
