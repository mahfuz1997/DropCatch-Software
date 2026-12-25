import { Trophy } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { dayName } from "@/ui/reports";
import { PageHead } from "@/shell";
import { api, refresh, useData } from "@/lib/api";
import { useFilters } from "@/lib/store";
import { ago, cn, int } from "@/lib/util";
import { Button, confirm, Empty, Panel, Section, Select, Stats, Tip } from "@/ui/controls";
import { DomainName, ScoreBadge, Status, Tag } from "@/ui/domain";
import { useLabels } from "@/ui/list";
import { LossSheet } from "@/ui/loss";
import { PacePanel } from "@/ui/pace";
import { SpeedPanel } from "@/ui/speed";
import { type Col, DataTable } from "@/ui/table";
import { priceCol } from "@/ui/price";

const GRID = "grid grid-cols-[4.5rem_6rem_minmax(7rem,1fr)_5.5rem_6rem] gap-x-3 px-3";
const secs = (g: number) => { const a = Math.abs(g); return a < 10 ? `${a.toFixed(1)} s` : a < 120 ? `${Math.round(a)} s` : a < 7200 ? `${Math.round(a / 60)} min` : `${Math.round(a / 3600)} h`; };
const off = (r: any) => (Date.parse(r.registered_at) - Date.parse(r.expected_at)) / 1000;
const WHY: Record<string, string> = { beaten: "Someone was faster", slow: "Between two requests", refused: "Registrar refused", late: "Asked too late" };
export default function Results() {
  const [loss, setLoss] = useState<string | null>(null);
  const [f, set] = useFilters("results", { days: "90" }), { data } = useData(`/api/results?days=${f.days}`, 30_000), label = useLabels(), regs: any[] = data?.registrars ?? [], lost: any[] = data?.losses ?? [];
  const caught = regs.reduce((n, r) => n + r.caught, 0), adv = data?.advice;
  const rc: Col[] = [
    { id: "registrar", head: "Registrar", w: "minmax(150px,1fr)", sort: (r) => label(r.registrar), cell: (r) => <b className="font-semibold">{label(r.registrar)}</b> },
    { id: "names", head: "Names tried", w: "104px", first: -1, sort: (r) => r.names, cell: (r) => <span className="num">{int(r.names)}</span> },
    { id: "caught", head: "Caught", w: "84px", first: -1, sort: (r) => r.caught, cell: (r) => <span className={cn("num font-semibold", r.caught ? "text-ok" : "text-ink-3")}>{int(r.caught)}</span> },
    { id: "requests", head: "Requests", w: "92px", first: -1, sort: (r) => r.requests, cell: (r) => <span className="num text-ink-2">{int(r.requests)}</span> },
    { id: "ms", head: "Answer time", tip: "Average time the registrar took to answer", w: "108px", sort: (r) => r.ms, cell: (r) => <span className="num text-ink-2">{r.ms === null ? "–" : `${int(r.ms)} ms`}</span> },
    { id: "refused", head: "Problems", tip: "Requests refused for a limit, an account problem or no answer. Taken names aren't counted.", w: "92px", first: -1, sort: (r) => (r.errors + r.rate_limited + r.timeouts) / r.requests, cell: (r) => { const p = (100 * (r.errors + r.rate_limited + r.timeouts)) / r.requests; return <span className={cn("num", p > 20 ? "text-bad" : p > 0 ? "text-warn" : "text-ink-3")}>{p > 0 && p < 1 ? "<1" : Math.round(p)}%</span>; } },
    { id: "why", head: "Most common problem", w: "minmax(220px,2fr)", cell: (r) => r.why.length ? <Tip text={<span className="block space-y-1">{r.why.map((w: any, i: number) => <span key={i} className="block">{int(w.n)}× {w.message || w.status}</span>)}</span>}><span className="block truncate text-ink-2">{r.why[0].message || r.why[0].status}</span></Tip> : <span className="text-ink-3">None</span> },
  ];
  const lc: Col[] = [
    { id: "domain", head: "Domain", w: "minmax(220px,1.6fr)", sort: (r) => r.domain, cell: (r) => <DomainName name={r.domain}>{!!r.for_sale && <Tag tone="info">For sale</Tag>}</DomainName> },
    { id: "score", head: "Score", w: "76px", first: -1, sort: (r) => r.score, cell: (r) => <ScoreBadge score={r.score} domain={r.domain} /> },
    priceCol,
    { id: "result", head: "What happened", w: "150px", sort: (r) => r.result, cell: (r) => <Status s={r.result ?? "checking"} /> },
    { id: "registrar", head: "Went to", tip: "The registrar it was registered through", w: "minmax(130px,1fr)", sort: (r) => r.registrar, cell: (r) => <span className="truncate text-ink-2">{r.registrar || "–"}</span> },
    { id: "why", head: "Why you missed it", w: "184px", sort: (r) => r.why ?? (r.gap > 0 ? "late" : null), cell: (r) => { const late = r.gap > 1, k = late ? "late" : r.why; return <button type="button" onClick={() => setLoss(r.domain)} className={cn("-mx-2 rounded-full px-2 leading-7 underline decoration-current/30 underline-offset-4 hover:bg-hover", late ? "num text-bad" : "text-ink-2")}>{late ? `Asked ${secs(r.gap)} too late` : k ? WHY[k] : r.gap === null ? "See what happened" : `Asked ${secs(r.gap)} before`}</button>; } },
    { id: "off", head: "Expected", tip: "How far the expected drop time was from the real one", w: "104px", sort: (r) => (r.expected_at ? Math.abs(off(r)) : null), cell: (r) => r.expected_at ? <span className="num text-ink-2">{secs(off(r))} {off(r) > 0 ? "early" : "late"}</span> : <span className="text-ink-3">–</span> },
    { id: "tries", head: "Requests", w: "92px", first: -1, sort: (r) => r.tries, cell: (r) => <span className="num text-ink-2">{int(r.tries)}</span> },
    { id: "when", head: "When", w: "104px", first: -1, sort: (r) => r.added_at, cell: (r) => <span className="num text-ink-2">{ago(r.added_at)}</span> },
  ];
  const [band, setBand] = useState<number | null>(null), use: any[] = data?.use ?? [], followed: any[] = data?.followed ?? [], top = (data?.bands ?? []).filter((b: any) => band !== null && b.from > band).reduce((m: number, b: any) => Math.min(m, b.from), 101);
  const [cause, setCause] = useState(""), test: Record<string, (r: any) => boolean> = { taken: (r) => r.result === "taken", late: (r) => r.gap !== null && r.gap > 0, in_time: (r) => r.gap !== null && r.gap <= 0 };
  const tile = (k: string) => ({ value: lost.filter(test[k]).length, on: cause === k, onClick: () => { setCause(cause === k ? "" : k); if (cause !== k) document.getElementById("lost")?.scrollIntoView({ behavior: "smooth", block: "center" }); } });
  const shownF = band === null ? followed : followed.filter((r) => r.score >= band && r.score < top);
  const fc: Col[] = [
    { id: "domain", head: "Domain", w: "minmax(220px,1.6fr)", sort: (r) => r.domain, cell: (r) => <DomainName name={r.domain}>{!!r.for_sale && <Tag tone="info">For sale</Tag>}</DomainName> },
    { id: "score", head: "Score", w: "92px", first: -1, sort: (r) => r.score, cell: (r) => <ScoreBadge score={r.score} domain={r.domain} /> },
    priceCol,
    { id: "result", head: "What happened", w: "150px", sort: (r) => r.result, cell: (r) => (r.result === "free" ? <Tag>Nobody took it</Tag> : <Tag tone="warn">Taken</Tag>) },
    { id: "after", head: "How soon", tip: "From the moment it should have dropped to its registration", w: "150px", sort: (r) => r.after, cell: (r) => <span className="num text-ink-2">{r.after === null ? "–" : Math.abs(r.after) <= 600 ? "At the drop" : r.after < 0 ? "Before it was due" : `${secs(r.after)} later`}</span> },
    { id: "registrar", head: "Went to", w: "minmax(150px,1fr)", sort: (r) => r.registrar, cell: (r) => <span className="truncate text-ink-2">{r.registrar || "–"}</span> },
    { id: "tlds", head: "Other TLDs", tip: "Extensions it was taken in when it was on your list", w: "104px", first: -1, sort: (r) => r.tlds, cell: (r) => <span className="num text-ink-2">{r.tlds ?? "–"}</span> },
  ];
  return (
    <>
      <PageHead title="Results" sub="Which registrars catch names, how close you were on the ones you lost, and whether your minimum score is right."><Select plain prefix="Registrars over" value={f.days} onChange={(days) => set({ days })} options={[["7", "7 days"], ["30", "30 days"], ["90", "90 days"], ["365", "a year"]]} /></PageHead>
      <Stats loading={!data} items={[{ label: "Caught", value: caught, tone: "ok", to: "/portfolio" }, { label: "Lost", ...tile("taken") }, { label: "Asked too late", ...tile("late"), tone: "bad", tip: "Someone had the name before your first request" }, { label: "Asked in time, lost", ...tile("in_time"), tone: "warn", tip: "Your requests were already running; another registrar was faster" }]} />
      <Section title="Would your minimum have worked?" sub="DropCatch looks up names it listed and didn't buy the day after they drop, and again three weeks later: did others want them?">
        <div className="grid items-start gap-x-12 gap-y-6 lg:grid-cols-[1.25fr_1fr]">
          <div role="table" aria-label="What became of the names at each score">
            <div role="row" className={cn(GRID, "pb-1.5 text-[0.8125rem] text-ink-3")}>{["Score", "Looked up", "Taken by others", "At the drop", "For sale now"].map((h) => <span key={h} role="columnheader">{h}</span>)}</div>
            {(data?.bands ?? []).map((b: any) => <button type="button" role="row" key={b.band} aria-pressed={band === b.from} onClick={() => setBand(band === b.from ? null : b.from)} className={cn(GRID, "h-10 w-full items-center rounded-[0.625rem] text-left transition-colors hover:bg-hover", band === b.from && "bg-accent/14")}>
              <span role="cell" className="num font-medium">{b.band}</span><span role="cell" className="num text-ink-2">{b.checked || (b.waiting ? `${b.waiting} waiting` : "–")}</span>
              <span role="cell" className="flex items-center gap-2">{b.checked ? <><b className="num w-12 font-semibold">{b.rate}%</b><i className="h-1.5 min-w-0 flex-1 overflow-hidden rounded-full bg-line"><i className="block h-full rounded-full bg-accent" style={{ width: `${b.rate}%` }} /></i></> : <span className="text-ink-3">–</span>}</span>
              <span role="cell" className="num text-ink-2">{b.timed ? b.at_drop : "–"}</span><span role="cell" className="num text-ink-2">{b.checked ? b.for_sale : "–"}</span></button>)}
          </div>
          <div><p className={cn("text-lg font-medium", adv?.level === "lower" && "text-warn")}>{adv?.text}</p>
            {adv?.level === "lower" && <Button className="mt-3" onClick={async () => { if (!(await confirm({ title: `Set your minimum to ${adv.minimum}?`, body: "Names scoring this or more can then be bought automatically where auto-buy is on. Your spending limits still apply.", action: `Use ${adv.minimum}` }))) return; await api("/api/score/settings", { method: "PUT", body: { min_score: adv.minimum } }); await refresh("/api/results", "/api/score", "/api/drops"); toast.success(`Minimum score is now ${adv.minimum}`); }}>Use {adv.minimum}</Button>}
            <p className="mt-2 text-ink-3">Being registered shows that someone wanted the name, not that it sells.</p>
            {use.some((u) => u.names > 0) && <div className="mt-5"><div className="font-medium">Good names, by use in other extensions</div>{use.map((u) => <div key={u.label} className="num mt-1.5 flex justify-between text-ink-2"><span>{u.label}</span><span>{u.names ? <><b className="font-semibold text-ink">{Math.round((100 * u.taken) / u.names)}%</b> of {int(u.names)} taken</> : "none yet"}</span></div>)}</div>}
          </div>
        </div>
      </Section>
      {followed.length > 0 && <Panel className="flex flex-col overflow-hidden"><h2 className="px-6 pt-5 pb-3 text-xl font-semibold tracking-[-0.03em]">What became of names you didn't buy</h2>
        <DataTable id="results-followed" className="h-96" cols={fc} rows={shownF} rowKey={(r) => r.domain} empty={<Empty icon={Trophy} title="None looked up yet at this score">Click the score again to see them all.</Empty>} /></Panel>}
      <Panel className="flex flex-col overflow-hidden"><h2 className="px-6 pt-5 pb-3 text-xl font-semibold tracking-[-0.03em]">Registrars</h2><DataTable loading={!data} id="results-reg" className={regs.length ? "" : "min-h-64"} cols={rc} rows={regs} rowKey={(r) => r.registrar} empty={<Empty icon={Trophy} title="No requests yet">Dry-run requests aren't counted.</Empty>} />{data?.best?.length > 0 && <div className="border-t border-line px-6 py-5"><h3 className="font-semibold">What "Best for the name" picks now</h3><p className="mt-0.5 max-w-[72ch] text-ink-3">Choose it as the registrar for a watch or window. Your own account order decides until another account has a clearly better record.</p>
        <div className="mt-3 grid gap-x-10 gap-y-2 md:grid-cols-2">{data.best.map((b: any) => <div key={b.tld} className="flex items-baseline gap-3"><b className="num w-16 shrink-0 font-medium">.{b.tld}</b><span className="min-w-0"><span className="font-medium">{label(b.registrar)}</span> <span className="text-ink-3">{b.why}</span></span></div>)}</div></div>}</Panel>
      <SpeedPanel />
      <PacePanel />
      {data?.catchers?.rows?.length > 0 && <Section title="Who caught the names" sub={<>{int(data.catchers.total)} .com names caught on {data.catchers.day ?? "the last day"}. Counted by <a className="underline" href="https://pendingdelete.net" target="_blank" rel="noopener noreferrer">PendingDelete.net</a>. A backorder with one of the services at the top uses the same connections.</>}>
        <div className="grid gap-x-12 md:grid-cols-2">{data.catchers.rows.slice(0, 12).map((r: any) => <div key={r.name} className="flex items-center gap-3 border-b border-line py-2"><span className="w-44 truncate font-medium">{r.name}</span><span className="h-1.5 min-w-0 flex-1 overflow-hidden rounded-full bg-line"><i className="block h-full rounded-full bg-accent" style={{ width: `${(100 * r.names) / data.catchers.rows[0].names}%` }} /></span><span className="num w-24 text-right text-ink-2">{int(r.names)} <span className="text-ink-3">{Math.round(r.share * 100)}%</span></span></div>)}</div></Section>}
      {data?.drop_times && <Section title="Drop times" sub=".com and .net names are deleted one after another from 12:00 UTC, in a published order.">
        <p className="max-w-[80ch] text-ink-2">{data.drop_times.runs ? <>Measured on {data.drop_times.runs === 1 ? "one run" : `the last ${data.drop_times.runs} runs`}: one name every <b className="num font-semibold text-ink">{data.drop_times.pace_ms} ms</b>. Each window for a .com or .net name aims at the moment its turn comes.</> : <>DropCatch hasn't measured a run itself yet, so it uses <b className="num font-semibold text-ink">{data.drop_times.pace_ms} ms</b> a name. It learns the real pace after 14:00 UTC each day it is running.</>}</p>
        {data.accuracy?.names > 0 && <p className="mt-2 max-w-[80ch] text-ink-2">On {data.accuracy.names} {data.accuracy.names === 1 ? "name" : "names"} you raced for, the expected time was {data.accuracy.names > 1 && "typically "}off by <b className="num font-semibold text-ink">{secs(data.accuracy.median)}</b>{data.accuracy.names > 1 && <>, at worst by {secs(data.accuracy.worst)}</>}.</p>}
        {data.drop_times.checks?.length > 0 && <div className="mt-5"><h3 className="font-semibold">How right it was while following each run</h3><p className="mt-0.5 max-w-[80ch] text-ink-3">After a run, DropCatch looks up short names that dropped while it was following, and compares the real moment with what it thought 15 seconds before.{data.drop_times.scale !== 1 && ` Windows are now ${Math.round(Math.abs(data.drop_times.scale - 1) * 100)}% ${data.drop_times.scale > 1 ? "wider" : "narrower"} than usual because of it.`}</p>
          <ul className="mt-2 max-w-3xl divide-y divide-line">{data.drop_times.checks.map((c: any) => <li key={c.day} className="flex flex-wrap items-baseline gap-x-6 gap-y-1 py-2"><b className="num w-16 font-medium">{dayName(c.day)}</b><span className="num"><b className="font-semibold">{c.inside} of {c.names}</b> {c.names === 1 ? "name" : "names"} inside the window</span><span className="num text-ink-2">typically off by {secs(c.median)}</span><span className="num text-ink-3">window {c.width} s</span></li>)}</ul></div>}</Section>}
      <Panel id="lost" className="flex h-0 min-h-[26rem] grow basis-0 flex-col overflow-hidden"><h2 className="flex items-center justify-between px-6 pt-5 pb-3 text-xl font-semibold tracking-[-0.03em]">Names you didn't get{cause && <Button size="sm" variant="ghost" onClick={() => setCause("")}>Show all</Button>}</h2>{data?.causes?.text && <p className="-mt-1 px-6 pb-4 text-ink-2">{data.causes.text}</p>}<DataTable loading={!data} id="results-lost" className="flex-1" cols={lc} rows={cause ? lost.filter(test[cause]) : lost} rowKey={(r) => r.domain} empty={<Empty icon={Trophy} title="Nothing lost">Names you raced for and didn't get are looked up here an hour later.</Empty>} /></Panel>
      <LossSheet domain={loss} onClose={() => setLoss(null)} />
    </>
  );
}
