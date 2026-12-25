import { ClipboardList, Users } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Link } from "wouter";
import { PageHead } from "@/shell";
import { api, refresh, useData } from "@/lib/api";
import { useFilters } from "@/lib/store";
import { clock, dropDay, int } from "@/lib/util";
import { Button, confirm, Empty, Panel, SearchBox, Stats, Tabs, Tip } from "@/ui/controls";
import { DomainName, Rivals, RIVALS_TIP, ScoreBadge, Tag, rank } from "@/ui/domain";
import { ClearFilters, PriceFilters, useAccount } from "@/ui/list";
import { type Col, DataTable, SelectionBar, useSelection } from "@/ui/table";
import { ANY_ESTIMATE, priceCol, profitOf, usePriced, usePrices, wantPrices, worthCol } from "@/ui/price";
import { Crowds } from "@/ui/crowds";
import { PreCheck } from "@/ui/precheck";
import { Rehearse } from "@/ui/rehearsal";
import { Order, type Service } from "./backorders";

const DO: Record<string, [string, string, number]> = { both: ["Race and backorder", "text-ok", 0], race: ["Race it yourself", "text-ok", 1], backorder: ["Backorder it", "text-warn", 2], skip: ["Skip", "text-ink-3", 3] };
export default function Plan() {
  const { data } = useData("/api/plan", 20_000), { data: bo } = useData("/api/backorders?min_score=75", 60_000), [f, set, filters] = useFilters("plan", { tab: "good", q: "", ...ANY_ESTIMATE }, ["tab"]), sel = useSelection(), [crowds, setCrowds] = useState(false), account = useAccount();
  const rows: any[] = data?.rows ?? [], good = rows.filter((r) => r.do !== "skip"), services: Service[] = bo?.services ?? [], room = data?.room, rec = data?.record;
  const [priced, waiting] = usePriced(f, rows), fits = (r: any) => priced(r) && (!f.q || r.domain.includes(f.q)), done = rows.filter((r) => r.racing || r.ordered), tab = f.tab === "good" ? good : f.tab === "set" ? done : rows, shown = tab.filter(fits);
  const race = async (list: any[]) => {
    const low = list.filter((r) => r.score < data.minimum).length, what = list.length === 1 ? list[0].domain : `${list.length} names`;
    if (!(await confirm({ title: `Race for ${what}?`, body: `DropCatch sends registration requests around the drop and buys ${list.length === 1 ? "it" : "them"} if it gets there first, inside your spending limits.${low ? ` ${low === 1 ? "One scores" : `${low} score`} under your minimum of ${data.minimum} and would be bought anyway.` : ""}`, action: "Race" }))) return;
    for (const part of [list.filter((r) => r.score >= data.minimum), list.filter((r) => r.score < data.minimum)]) if (part.length) await api("/api/watches", { method: "POST", body: { domains: part.map((r) => r.domain), every_min: 15, registrar: account("auto"), mode: "auto", auto_window: true, ...(part[0].score < data.minimum && { min_score: 0 }) } });
    await refresh("/api/plan", "/api/watches", "/api/schedules", "/api/summary"); sel.clear();
    toast.success(`Racing for ${what}`, { description: "The window is set as soon as the registry confirms the drop date." });
  };
  useEffect(() => wantPrices(rows.map((r) => r.domain)), [data]); // eslint-disable-line
  const pick = () => { // the likely profit decides, inside what your limits leave for that day
    const best = good.filter((r) => fits(r) && !r.racing && (profitOf(r.domain) ?? -1) > 0).sort((a, b) => profitOf(b.domain)! - profitOf(a.domain)!);
    const n = Math.min(room?.names ?? 10, room?.money != null ? Math.floor(room.money / (usePrices.getState().by[best[0]?.domain]?.[6] || 12)) : 1e9);
    if (!best.length || n < 1) { toast(best.length ? "Your limits leave no room for that day" : "No name here is likely to earn back what it costs"); return; }
    sel.setSel(new Set(best.slice(0, n).map((r) => r.domain)));
    toast.success(`${Math.min(n, best.length)} picked by likely profit`, { description: "Nothing is bought yet. Press Race to go for them." });
  };
  const cols: Col[] = [
    { id: "domain", head: "Domain", w: "minmax(168px,1.3fr)", sort: (r) => r.domain, cell: (r) => <DomainName name={r.domain} /> },
    { id: "score", head: "Score", w: "84px", first: -1, sort: rank, cell: (r) => <ScoreBadge score={r.score} domain={r.domain} row={r} /> },
    priceCol,
    worthCol(),
    { id: "rivals", head: "Rivals", tip: RIVALS_TIP, w: "80px", sort: (r) => r.rivals ?? null, cell: (r) => <Rivals p={r.rivals} /> },
    { id: "at", head: "Drops (UTC)", tip: "For .com and .net names, from their place in the day's deletion order", w: "124px", sort: (r) => r.at, cell: (r) => <span className="num text-ink-2">{r.at ? clock(r.at) : "–"}{r.crowd > 0 && <button type="button" aria-label={`${r.crowd} other ${r.crowd === 1 ? "name drops" : "names drop"} at about the same time`} className="ml-1 inline-flex items-center gap-1 rounded-full px-1.5 align-middle text-warn hover:bg-hover" onClick={() => setCrowds(true)}><Users className="size-3.5" />{r.crowd}</button>}</span> },
    { id: "do", head: "Suggestion", w: "minmax(196px,2.4fr)", sort: (r) => DO[r.do][2], cell: (r) => { const why = r.why[0].toUpperCase() + r.why.slice(1); return <Tip text={why + "."}><span className="block min-w-0"><span className={`block font-medium ${DO[r.do][1]}`}>{DO[r.do][0]}</span><span className="block truncate text-[0.8125rem] text-ink-3">{why}</span></span></Tip>; } },
    { id: "act", head: "", w: "clamp(84px,18.8vw,206px)", right: true, cell: (r) => <span className="flex items-center justify-end gap-1.5">{r.racing ? <Tag tone="ok">Racing</Tag> : <Button size="sm" variant={["race", "both"].includes(r.do) ? "primary" : "ghost"} onClick={() => race([r])}>Race</Button>}{r.ordered ? <Tag tone="info">Ordered</Tag> : <span className="max-lg:hidden"><Order name={r.domain} services={services} api={!!bo?.api} variant={r.do === "backorder" ? "primary" : "plain"} /></span>}</span> }];
  return (
    <>
      <PageHead title="Day plan" sub="The best names of the next drop, and what to do about each one. Nothing here is bought until you press Race or Backorder."><PreCheck /><Rehearse /></PageHead>
      {room?.stopped && <p className="text-bad">All buying is stopped, so nothing will be bought.</p>}
      <Stats loading={!data} loud="Worth a try" items={[{ label: "Next drop", value: data?.day ? dropDay(data.day) : "–", ...filters.tile({ tab: "all" }, sel.clear) }, { label: "Worth a try", value: good.length, ...filters.tile({ tab: "good" }, sel.clear) }, { label: "Already set up", value: done.length, tone: "ok", ...filters.tile({ tab: "set" }, sel.clear) }, { label: "Room in limits", value: room?.names ?? "–", tip: room?.money != null ? `Names you can still buy that day, for up to $${int(room.money)}` : "Names you can still buy that day", to: "/settings" }, { label: "Caught, 90 days", value: rec?.tried ? `${rec.caught} of ${rec.tried}` : "–", tip: "Of the names you raced for yourself. After 10 names with an extension, the suggestions use it.", to: "/results" }]} />
      <Crowds list={data?.crowds ?? []} rows={rows} open={crowds} setOpen={setCrowds} />
      <Panel className="flex h-0 min-h-[28rem] grow basis-0 flex-col overflow-hidden">
        <div className="flex flex-wrap items-center gap-3 border-b border-line px-6 py-4"><Tabs className="inline-flex" value={f.tab} onChange={(tab) => { sel.clear(); set({ tab }); }} options={[["good", "Worth a try", good.length], ["set", "Already set up", done.length], ["all", "All", rows.length]]} /><SearchBox value={f.q} onChange={(q) => set({ q })} /><PriceFilters f={f} set={set} /><ClearFilters of={filters} then={sel.clear} />{good.length > 0 && <Button className="ml-auto" onClick={pick}>Pick for my budget</Button>}</div>
        <DataTable rowH={62} loading={!data || waiting} id="plan" className="flex-1" cols={cols} rows={shown} rowKey={(r) => r.domain} selection={sel} empty={tab.length ? <Empty icon={ClipboardList} title="No names match" action={<Button onClick={filters.clear ?? undefined}>Clear filters</Button>}>Loosen the filters to see more.</Empty> : <Empty icon={ClipboardList} title={rows.length ? "Nothing worth a try" : "No plan yet"}>{rows.length ? `No name in the next drop scores ${data.minimum} or more. See them all under All.` : <>The plan appears once <Link className="underline" href="/drops">Daily drops</Link> has read the pending-delete list.</>}</Empty>} />
      </Panel>
      <SelectionBar selection={sel}><Button size="sm" variant="primary" onClick={() => race(rows.filter((r) => sel.sel.has(r.domain) && !r.racing))}>Race</Button></SelectionBar>
    </>
  );
}
