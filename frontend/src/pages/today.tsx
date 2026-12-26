import { ArrowRight, BellRing, CalendarClock, CircleCheck, Clock, Download, FileSpreadsheet, Hourglass, KeyRound, OctagonX, ShieldCheck, TriangleAlert } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { type CSSProperties, type ReactNode, useMemo, useState } from "react";
import { toast } from "sonner";
import { Link, useLocation } from "wouter";
import { openScore, usePrefs, useUi } from "@/lib/store";
import { useSummary } from "@/shell";
import { api, refresh, useData } from "@/lib/api";
import { ago, hms, longDay, until } from "@/lib/util";
import { Button, Figure, Panel, Skeleton } from "@/ui/controls";
import { DomainName, ScoreBadge } from "@/ui/domain";
import { Price } from "@/ui/price";
import { useAccount, useAccounts, useLabels } from "@/ui/list";
import { DayRail, type Job, nextRun, useNow, type Win } from "@/ui/rail";
import { atLimit, stopBuying } from "@/ui/spending";
import { asked } from "@/ui/reports";
import { dismissResult, openUpdate } from "@/ui/update";
import { registerDrop, watchDrops } from "./drops";
import { register } from "./watch";

const More = ({ to, children }: { to: string; children: ReactNode }) => <Link href={to} className="group flex shrink-0 items-center gap-1 font-medium whitespace-nowrap text-ink-2 hover:text-ink">{children}<ArrowRight className="size-3.5 transition-transform group-hover:translate-x-0.5" /></Link>;
/** The time left, where only the digits that change move. */
function Countdown({ windows, jobs }: { windows: Win[]; jobs: Job[] }) {
  const { tlds, left } = nextRun(useNow()), text = hms(left).replace(/^0/, "");
  return (
    <Panel className="t-clock flex min-h-80 flex-col justify-between overflow-hidden p-6 sm:p-7">
      <div><p className="font-medium text-ink-2">{tlds} drop in about</p>
        <div className="@container"><div style={{ fontSize: "min(4.25rem, 23cqw)" }} className="num mt-1 leading-[1.1] font-[650] tracking-[-0.055em] whitespace-nowrap" role="timer">{[...text].map((c, i) => <span key={`${text.length - i}${c}`} className={/\d/.test(c) ? "digit" : ""}>{c}</span>)}</div></div></div>
      <DayRail bare windows={windows} jobs={jobs} />
    </Panel>
  );
}

type Pick = { domain: string; score: number; verdict: string; drop?: string; free: boolean };
/** The best name of the day on the big tile; the squares step through the next ones. */
function Hero({ picks, loading, onBuy }: { picks: Pick[]; loading: boolean; onBuy: (d: string) => unknown }) {
  const [at, setAt] = useState(0), [, go] = useLocation(), p = picks[Math.min(at, picks.length - 1)], dot = p?.domain.indexOf(".");
  return (
    <div data-tile className="t-hero tile-grad relative flex min-h-80 flex-col overflow-hidden rounded-[1.75rem] p-7 sm:p-8">
      {p ? <>
        <div className="flex items-center justify-between gap-4"><span className="text-lg font-medium">{at ? "Also " : "Best name "}{p.free ? "free to register now" : p.drop ? `dropping ${longDay(p.drop)}` : "about to drop"}</span>
          {picks.length > 1 && <span className="flex">{picks.map((x, i) => <button key={x.domain} type="button" aria-label={`Show ${x.domain}`} aria-pressed={i === at} onClick={() => setAt(i)} className="t-dot group grid h-8 w-7 place-items-center"><motion.i animate={{ width: i === at ? 22 : 10, opacity: i === at ? 1 : 0.5 }} className="h-2.5 rounded-full bg-white group-hover:opacity-100!" /></button>)}</span>}</div>
        <AnimatePresence mode="wait" initial={false}>
          <motion.div key={p.domain} initial={{ opacity: 0, x: 44 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: -44 }} transition={{ duration: 0.24, ease: [0.3, 0, 0.1, 1] }} className="my-auto py-4">
            <div className="fit" style={{ "--n": Math.max(9, p.domain.length), "--max": "6.25rem" } as CSSProperties}><h1 className="leading-[1.15] font-[650] tracking-[-0.055em]"><span title="Double-click to copy" className="domain-name whitespace-nowrap select-text">{p.domain.slice(0, dot)}<span className="opacity-60">{p.domain.slice(dot)}</span></span></h1></div>
          </motion.div>
        </AnimatePresence>
        <div className="flex flex-wrap gap-2.5">
          <Button size="lg" variant="white" onClick={() => { if (p.free) return onBuy(p.domain); useUi.getState().set({ watchNames: p.domain }); go("/watch"); }}>{p.free ? "Register it" : "Catch it"}</Button>
          <Button size="lg" variant="shade" onClick={(e) => openScore(p.domain, e.currentTarget)}>Why it scores {Math.round(p.score)}</Button>
          <span className="flex h-12 items-center gap-2 px-2 text-lg empty:hidden"><Price domain={p.domain}>{(v) => <>Est. price <b className="num font-semibold">{v}</b></>}</Price></span>
        </div></>
        : <><div className="mt-auto text-[min(4.5rem,11vw)] leading-none font-[650] tracking-[-0.055em]">{loading ? "Loading names" : "No names yet"}</div>
          {!loading && <><p className="mt-3 text-lg">DropCatch downloads the day's drop lists, scores every name and shows the best here.</p><div className="mt-6"><Button size="lg" variant="white" onClick={async () => { await api("/api/drops/run", { method: "POST" }); toast("Downloading today's drop lists…"); await refresh("/api/drops"); }}>Run Daily drops</Button></div></>}</>}
    </div>
  );
}
function List({ title, rows, to, loading, empty, action }: { title: string; rows: any[]; to: string; loading: boolean; empty: string; action: (r: any) => ReactNode }) {
  return (
    <Panel className="t-list min-w-0 p-6 pb-3 sm:px-7">
      <div className="mb-3 flex items-center justify-between"><h2 className="whitespace-nowrap text-2xl font-semibold tracking-[-0.04em]">{title}</h2><More to={to}>{rows.length ? `See all ${rows.length}` : "Open"}</More></div>
      {loading ? Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="mb-3 h-8" />) : !rows.length ? <p className="border-t border-line py-6 text-ink-2">{empty}</p> :
        <AnimatePresence initial={false} mode="popLayout">{rows.slice(0, 8).map((r) => (
          <motion.div key={r.domain} data-tile layout="position" initial={{ opacity: 0, x: -16 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: 24 }} transition={{ duration: 0.3, ease: [0.16, 1, 0.3, 1] }} className="t-row flex h-12 items-center gap-4 border-t border-line">
            <span className="t-score w-16 shrink-0"><ScoreBadge score={r.score} domain={r.domain} /></span><span className="min-w-0 flex-1 text-[1.0625rem]"><DomainName name={r.domain} /></span><span className="t-est w-16 shrink-0 text-right max-sm:hidden"><Price domain={r.domain} /></span><span className="w-28 shrink-0 text-ink-3 max-2xl:hidden">{r.type}</span>{action(r)}
          </motion.div>))}</AnimatePresence>}
    </Panel>
  );
}

export default function Today() {
  const { data: s } = useSummary(), { data: drops } = useData("/api/drops?rows=true", (d) => (d?.state.running ? 3000 : 60_000)), { data: co } = useData("/api/closeouts?rows=true", 60_000), { data: win } = useData<any[]>("/api/schedules", 5000), { data: watches } = useData<any[]>("/api/watches", 5000);
  const { data: geo } = useData("/api/geo", 60_000), { data: words } = useData("/api/words", 60_000), { data: feed } = useData("/api/feed", 60_000), acc = useAccounts(), label = useLabels(), acct = useAccount()(drops?.config.registrar);
  const st = drops?.state ?? {}, [free, soon] = useMemo(() => {
    const rows: any[] = [...(st.rows ?? [])].sort((a, b) => b.score - a.score);
    return [rows.filter((r) => r.kind === "dropped" && r.status === "available"), rows.filter((r) => r.kind === "expiring" && r.status === "pending_delete")];
  }, [st.rows]);
  const picks: Pick[] = (soon.length ? soon : free).slice(0, 5).map((r) => ({ domain: r.domain, score: r.score, verdict: r.verdict, drop: r.drop, free: !soon.length }));
  const jobs: Job[] = [[drops, "Daily drops"], [co, "Closeouts"], [geo, "City + service scan"], [words, "Dictionary scan"], [feed, "GoDaddy auctions"]].filter(([d]) => (d as any)?.config.enabled).map(([d, l]) => ({ hour: (d as any).config.hour_utc, label: l as string }));
  const [, go] = useLocation(), { data: cheap } = useData(`/api/whole/godaddy_closeouts/counts?f=${encodeURIComponent('[{"min":70}]')}`, 60_000);
  /** A page with only these filters on, so it shows what the tile counts. */
  const open = (page: string, own: object) => { const p = usePrefs.getState(); p.set({ filters: { ...p.filters, [page]: { ...p.filters[page], q: "", day: "", tld: "", st: "", kind: "", sure: "", min: 0, mintld: 0, maxp: 0, minest: 0, ended: false, ...own } } }); go(`/${page}`); };
  const ready = (watches ?? []).filter((w) => w.status === "available"), stuck = s?.watches.needs_attention ?? 0, next = (win ?? []).find((w) => ["queued", "armed"].includes(w.status));
  const failed = [["Daily drops", "/drops", st], ["GoDaddy closeouts", "/closeouts", co?.state.godaddy], ["City + service", "/geo", geo?.state.find], ["Dictionary words", "/words", words?.state.find]].filter(([, , x]) => (x as any)?.finished && (x as any).ok === false) as [string, string, any][];
  const todo: { k: string; icon: typeof KeyRound; tone: string; text: ReactNode; to?: string; go?: string; act?: ReactNode }[] = [
    ...ready.map((w) => ({ k: `w${w.id}`, icon: ShieldCheck, tone: "text-ok", text: <><b className="domain-name font-semibold select-text">{w.domain}</b> is free to register</>, act: <Button size="sm" variant="primary" onClick={register(w, label(w.registrar))}>Register</Button> })),
    ...(s?.update.result && !s.update.result.seen ? [{ k: "upd-res", icon: s.update.result.ok ? CircleCheck : TriangleAlert, tone: s.update.result.ok ? "text-ok" : "text-warn", text: s.update.result.ok ? `DropCatch was updated to ${s.update.result.version}` : `The update to ${s.update.result.version} was not installed: ${s.update.result.message}`, act: <Button size="sm" variant="ghost" onClick={dismissResult}>OK</Button> }] : []),
    ...(s?.update.ready ? [{ k: "upd", icon: Download, tone: "text-info", text: `DropCatch ${s.update.latest} is out`, act: <Button size="sm" onClick={openUpdate}>See what's new</Button> }] : []),
    ...(s?.spending.stopped ? [{ k: "stop", icon: OctagonX, tone: "text-bad", text: "All buying is stopped", act: <Button size="sm" onClick={() => stopBuying(false)}>Resume</Button> }] : []),
    ...(s && !s.spending.stopped && atLimit(s.spending) ? [{ k: "limit", icon: OctagonX, tone: "text-warn", text: atLimit(s.spending), to: "/settings", go: "Change limits" }] : []),
    ...(s?.clock.wrong ? [{ k: "clock", icon: Clock, tone: "text-warn", text: `This PC's clock is ${Math.abs(s.clock.offset).toFixed(1)} seconds ${s.clock.offset > 0 ? "behind" : "ahead"}. DropCatch corrects for it; turn on "Set time automatically" in Windows.` }] : []),
    ...(s?.backorders ? [{ k: "bo", icon: Hourglass, tone: "text-ok", text: `${s.backorders} backordered ${s.backorders === 1 ? "name was" : "names were"} caught: see whether you won`, to: "/backorders", go: "Review" }] : []),
    ...(s?.backup.ok === false ? [{ k: "bak", icon: TriangleAlert, tone: "text-warn", text: `Backup problem: ${s.backup.message}`, to: "/settings", go: "Settings" }] : []),
    ...(s?.server.error ? [{ k: "srv", icon: TriangleAlert, tone: "text-warn", text: `My server: ${s.server.error}`, to: "/server", go: "Open" }] : []),
    ...(s?.renewals ? [{ k: "renew", icon: CalendarClock, tone: "text-warn", text: `${s.renewals} of your ${s.renewals === 1 ? "names expires" : "names expire"} within 30 days`, to: "/portfolio", go: "Review" }] : []),
    ...(s?.reports.days.length ? [{ k: "report", icon: FileSpreadsheet, tone: "text-info", text: asked(s.reports), to: "/sales", go: "Paste them" }] : []),
    ...(stuck ? [{ k: "stuck", icon: TriangleAlert, tone: "text-warn", text: `${stuck} watched ${stuck === 1 ? "name is" : "names are"} paused after account errors`, to: "/watch", go: "Review" }] : []),
    ...(acc.loaded && !acc.real ? [{ k: "acc", icon: KeyRound, tone: "text-warn", text: "Add a registrar account to register names for real", to: "/accounts", go: "Add account" }] : []),
    ...(s && !s.switches.watch_enabled ? [{ k: "off", icon: TriangleAlert, tone: "text-warn", text: "Auto-register is switched off", to: "/watch", go: "Open" }] : []),
    ...(s && !s.switches.schedule_enabled ? [{ k: "off2", icon: TriangleAlert, tone: "text-warn", text: "Scheduled windows are switched off", to: "/schedule", go: "Open" }] : []),
    ...failed.map(([l, to, x]) => ({ k: l, icon: TriangleAlert, tone: "text-bad", text: `${l} failed ${ago(x.finished)}`, to, go: "See why" })),
    ...(s?.alerts_24h ? [{ k: "price", icon: BellRing, tone: "text-info", text: `${s.alerts_24h} price ${s.alerts_24h === 1 ? "alert" : "alerts"} in the last day`, to: "/prices", go: "View" }] : []),
  ];
  const watching = s ? ["queued", "taken", "expired", "redemption", "pending_delete", "available", "error"].reduce((n, k) => n + s.watches[k], 0) : 0, wait = !s || !drops, small = "rounded-[1.5rem] px-5 py-3.5 sm:min-w-0";
  return (
    <>
      <div className="tiles grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)] xl:grid-cols-[minmax(0,2.05fr)_minmax(0,1.1fr)_minmax(0,1fr)]">
        <Hero picks={picks} loading={!drops} onBuy={(d) => registerDrop(d, acct, label(acct))} />
        <Countdown windows={win ?? []} jobs={jobs} />
        <div className="t-figs grid grid-cols-2 gap-4 lg:col-span-2 lg:grid-cols-6 xl:col-span-1 xl:grid-cols-2 xl:grid-rows-[1.25fr_1fr_1fr]">
          <Figure loud big className="col-span-2" loading={wait} label="Free to register now" value={free.length} onClick={() => open("drops", { view: "free" })} />
          <Figure className={small} loading={wait} label="About to drop" value={soon.length} onClick={() => open("drops", { view: "expiring" })} /><Figure className={small} loading={wait} label="Watching" value={watching} onClick={() => open("watch", { st: "queued,taken,expired,redemption,pending_delete,available,error" })} />
          <Figure className={small} loading={!co} label="Closeouts 70+" value={cheap?.here ? cheap.counts[0] : (co?.state.godaddy?.rows ?? []).filter((r: any) => r.score >= 70).length} onClick={() => open("closeouts", { src: "godaddy", min: 70 })} /><Figure className={small} loading={!win} label="Next window" tip="Time until your next scheduled drop window" value={next ? until(next.start_at) : "–"} onClick={() => open("schedule", {})} />
        </div>
      </div>
      {todo.length > 0 && <Panel className={`t-todo grid gap-x-12 px-6 py-2 sm:px-7 ${todo.length > 1 ? "lg:grid-cols-2" : ""}`}><AnimatePresence initial={false} mode="popLayout">{todo.map((t) => <motion.div key={t.k} layout initial={{ opacity: 0, x: -12 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: 16 }} className="flex min-h-12 items-center gap-3.5 border-line not-last:border-b lg:border-b-0!"><t.icon className={`size-4.5 shrink-0 ${t.tone}`} /><span className="min-w-0 flex-1">{t.text}</span>{t.act ?? (t.to && <More to={t.to}>{t.go}</More>)}</motion.div>)}</AnimatePresence></Panel>}
      <div className="tiles grid grid-cols-1 gap-4 lg:grid-cols-2">
        <List title="Free now" to="/drops" rows={free} loading={!drops} empty="No kept name is free right now." action={(r) => <Button size="sm" className="w-22" variant="primary" onClick={() => registerDrop(r.domain, acct, label(acct))}>Register</Button>} />
        <List title="Dropping next" to="/drops" rows={soon} loading={!drops} empty="No kept name is about to drop." action={(r) => <Button size="sm" className="w-22" onClick={() => watchDrops([r.domain], acct)}>Watch</Button>} />
      </div>
    </>
  );
}
