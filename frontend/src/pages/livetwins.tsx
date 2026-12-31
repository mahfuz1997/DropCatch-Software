import { ChevronDown, Globe, Search, Square } from "lucide-react";
import { useEffect, useMemo } from "react";
import { toast } from "sonner";
import { PageHead } from "@/shell";
import { api, refresh, useData } from "@/lib/api";
import { isFree, watchNames } from "@/lib/buy";
import { restate, tellStates } from "@/lib/lists";
import { useFilters } from "@/lib/store";
import { ago, cash, csvOf, day, dropDay, int, num, tldOf, uniq } from "@/lib/util";
import { Button, Empty, Panel, Popover, SearchBox, Select, Tabs, Tick, Tip, Working } from "@/ui/controls";
import { DateFilter, type Shop, useDates, useLive } from "@/ui/dates";
import { DomainName, Ends, rank, ScoreBadge } from "@/ui/domain";
import { AgeFilters, ANY_AGE, ClearFilters, CsvButton, fitsAge, ListPanel, NumFilter, PriceFilters, useAccount } from "@/ui/list";
import { ANY_ESTIMATE, priceCol, usePriced } from "@/ui/price";
import { BuyActions, RegisterButton } from "@/ui/register";
import { type Col, DataTable, useSelection, useSorted } from "@/ui/table";

/** What to search for. Sent to the app when you press Find names. */
const START = { own: ["com"], live: ["org", "net", "io", "ai", "app"], every: true, min_score: 50, most: 0, sources: [] as string[], min_len: 0, max_len: 0, max_price: 0, hyphens: true, digits: true, trust: true };
/** The same without any limit. The extensions and how they are asked for stay as you ticked them. */
const OPEN = { min_score: 0, most: 0, sources: [] as string[], min_len: 0, max_len: 0, max_price: 0, hyphens: true, digits: true };
/** What to show of the names found. Works at once. */
const SHOW = { q: "", when: "", min: 0, ...ANY_ESTIMATE, ...ANY_AGE, maxp: 0, kind: "", tld: "", twin: "", sites: 0, list: "" };
/** The extensions with the most sales in the year to December 2026 (without .top and .si, as asked), and .co.uk and .app. */
const FIRST = ["com", "org", "net", "ai", "co", "io", "cc", "vip", "de", "info", "xyz", "co.uk", "app"];
const STATUS: Record<string, string> = { expiring: "Dropping soon", dropped: "Free now", closeout: "Closeout", auction: "In auction" };
const dots = (l: string[]) => l.map((t) => "." + t).join(" ");
const flip = (l: string[], v: string) => (l.includes(v) ? l.filter((x) => x !== v) : [...l, v]);

/** Tick boxes for the common extensions and those you ticked. The rest are behind "More". */
function Extensions({ label, all, on, set }: { label: string; all: string[]; on: string[]; set: (v: string[]) => void }) {
  const shown = [...FIRST, ...on.filter((t) => !FIRST.includes(t))], rest = all.filter((t) => !FIRST.includes(t));
  return (
    <div role="group" aria-label={label} className="flex flex-wrap items-center gap-x-5 gap-y-2.5">
      {shown.map((t) => <Tick key={t} checked={on.includes(t)} onChange={() => set(flip(on, t))}>{"." + t}</Tick>)}
      <Popover className="w-80" trigger={<Button size="sm" variant="ghost" aria-label={`More extensions: ${label}`}>More<ChevronDown className="size-3.5" /></Button>}>
        <div className="grid grid-cols-4 gap-x-3 gap-y-2.5">{rest.map((t) => <Tick key={t} checked={on.includes(t)} onChange={() => set(flip(on, t))}>{"." + t}</Tick>)}</div>
      </Popover>
    </div>);
}
/** The live twins of a name. Each opens its website. */
const Sites = ({ r }: { r: any }) => (
  <span className="flex min-w-0 items-center gap-1.5">{r.live.slice(0, 5).map((s: any) => (
    <Tip key={s.tld} text={<>{s.title || "No title"}{s.to && `. Leads to ${s.to}`}</>}><a href={`https://${r.domain.split(".")[0]}.${s.tld}/`} target="_blank" rel="noopener noreferrer" onClick={(e) => e.stopPropagation()} className="rounded-full border border-line-strong bg-field px-2 py-0.5 text-xs font-medium hover:border-ink-3">{"." + s.tld}</a></Tip>))}
    {r.live.length > 5 && <Tip text={dots(r.live.slice(5).map((s: any) => s.tld))}><span className="num cursor-help text-xs text-ink-3">+{r.live.length - 5}</span></Tip>}</span>);

const shopOf = (r: any): Shop | null => (r.kind !== "closeout" ? null : r.shop ?? (String(r.link).includes("dynadot") ? "dynadot" : "godaddy")), whenOf = (r: any) => r.ends || (isFree(r) ? null : r.drops);
const NONE: any[] = [], ASK = 100, MOST = 500;
const minutes = (s: number) => (s < 90 ? "about a minute" : `about ${Math.round(s / 60)} minutes`);
/** Asks the registry whether these names are still free. What it says shows on every list. */
async function recheck(names: string[]) {
  const now: Record<string, string> = {}, those = names.slice(0, MOST);
  for (let i = 0; i < those.length; i += ASK) Object.assign(now, (await api("/api/shortlist/check", { method: "POST", body: { domains: those.slice(i, i + ASK) } })).states);
  tellStates(those, now);
  restate(now);
}

export default function LiveTwins() {
  const { data } = useData("/api/livetwins", (d) => (d?.state.running ? 1500 : 60_000)), on = !!data?.state.running, { data: got } = useData("/api/livetwins/rows", on ? 4000 : 60_000);
  const [f, set] = useFilters("livetwins-search", START), [v, show, filters] = useFilters("livetwins-shown", SHOW), sel = useSelection(), acct = useAccount()("auto");
  useEffect(() => { refresh("/api/livetwins/rows"); }, [on, data?.state.finished]);
  const st = data?.state ?? {}, used = st.used, [rows] = useLive<any>(got?.rows ?? NONE, false, shopOf), sources: any[] = data?.sources ?? NONE, ids = sources.map((s) => s.id);
  const most = data?.ticks ?? 12, needs = f.live.filter((t) => f.own.length !== 1 || t !== f.own[0]);
  const wrong = !needs.length ? "Tick at least one other extension that needs a live website." : f.live.length > most ? `Tick at most ${most} extensions that need a live website.` : f.min_len && f.max_len && f.min_len > f.max_len ? "The shortest length is longer than the longest." : "";
  const same = (x: any) => JSON.stringify(Array.isArray(x) ? [...x].sort() : x || 0), changed = used && Object.keys(START).some((k) => same((f as any)[k]) !== same(used[k]));
  const limits = (Object.keys(OPEN) as (keyof typeof OPEN)[]).some((k) => same(f[k]) !== same(OPEN[k]));
  const open = () => {
    const had = Object.fromEntries(Object.keys(OPEN).map((k) => [k, (f as any)[k]]));
    set(OPEN);
    toast("Search filters cleared. Your extensions stay ticked.", { action: { label: "Undo", onClick: () => set(had) } });
  };
  const run = async () => { await api("/api/livetwins/run", { method: "POST", body: Object.fromEntries(Object.keys(START).map((k) => [k, (f as any)[k]])) }); sel.clear(); await refresh("/api/livetwins"); };
  const stop = async () => { await api("/api/livetwins/stop", { method: "POST" }); toast("Stopping. What was found stays."); };
  const cols: Col[] = useMemo(() => [
    { id: "domain", head: "Domain", w: "minmax(180px,2fr)", sort: (r) => r.domain, cell: (r) => <DomainName name={r.domain} link={r.link} /> },
    { id: "live", head: "Live websites", tip: "The same name with these extensions is a website. Press one to open it", w: "minmax(204px,1.4fr)", first: -1, sort: (r) => r.live.length, cell: (r) => <Sites r={r} /> },
    { id: "score", head: "Score", w: "96px", first: -1, sort: rank, cell: (r) => <ScoreBadge score={r.score} domain={r.domain} row={r} /> },
    priceCol,
    { id: "kind", head: "Status", w: "131px", sort: (r) => r.kind + (shopOf(r) ?? ""), cell: (r) => <span title={r.checked ? `Checked ${ago(r.checked)}` : undefined} className={isFree(r) ? "text-ok" : "text-ink-2"}>{r.kind === "dropped" && !isFree(r) ? "Dropped" : shopOf(r) ? `${shopOf(r) === "dynadot" ? "Dynadot" : "GoDaddy"} closeout` : STATUS[r.kind]}</span> },
    { id: "list", head: "Found in", w: "144px", dim: true, spare: true, sort: (r) => r.list, cell: (r) => r.list },
    { id: "price", head: "Price", w: "74px", sort: (r) => num(r.price), cell: (r) => <span className="num text-ink-2">{!r.price ? "–" : r.currency && r.currency !== "USD" ? `${r.price} ${r.currency}` : cash(r.price)}</span> },
    { id: "age", head: "Age", w: "58px", first: -1, sort: (r) => num(r.age), cell: (r) => <span className="num text-ink-2">{r.age ? `${int(num(r.age)!)}y` : "–"}</span> },
    { id: "when", head: "Drops / ends (UTC)", w: "153px", sort: (r) => whenOf(r) || null, cell: (r) => (r.ends ? <Ends at={r.ends} /> : <span className="num text-ink-2">{whenOf(r) ? dropDay(day(r.drops)) : "–"}</span>) },
    { id: "act", head: "", w: "174px", right: true, cell: (r) => <span className="flex justify-end gap-1.5">
      {["dropped", "expiring"].includes(r.kind) && <Button size="sm" onClick={() => recheck([r.domain])}>Recheck</Button>}
      {r.kind === "expiring" ? <Button size="sm" onClick={() => watchNames([r.domain], acct)}>Watch</Button> : <RegisterButton r={r} account={acct} />}</span> }], [acct]);
  const dates = useDates(v.when, rows, whenOf), [priced, waiting] = usePriced(v, rows);
  const shown = useMemo(() => rows.filter((r) => (!v.q || r.domain.includes(v.q)) && dates.test(r) && priced(r) && fitsAge(r, v) && (r.score ?? 0) >= v.min && (!v.maxp || (num(r.price) ?? 0) <= v.maxp) && (!v.kind || r.kind === v.kind) && (!v.tld || tldOf(r.domain) === v.tld)
    && (!v.twin || r.live.some((s: any) => s.tld === v.twin)) && r.live.length >= v.sites && (!v.list || r.list === v.list)), [rows, v, dates, priced]), sorted = useSorted("livetwins", cols, shown);
  const askable = useMemo(() => sorted.filter((r) => ["dropped", "expiring"].includes(r.kind)).map((r) => r.domain), [sorted]);
  const some = (all: string, l: string[], name = (x: string) => x) => [["", all], ...uniq(l).map((x) => [x, name(x)])] as [string, string][];
  const what = used && `${used.own.length ? dots(used.own) : "Any extension"}, live in ${used.live.length > 1 ? (used.every ? "all of " : "any of ") : ""}${dots(used.live)}`;
  const aside = [st.passed && `${int(st.passed)} passed over by GoDaddy's count`, st.silent && `${int(st.silent)} without an answer`].filter(Boolean).join(", ");
  return (
    <>
      <PageHead title="Live Twins" sub="Names you can get whose twins, the same name with other extensions, are live websites. Every list is searched.">
        {on ? <Button onClick={stop}><Square className="size-3.5 fill-current" />Stop</Button> : <Button variant="primary" disabled={!data || !!wrong} onClick={run}><Search className="size-4" />Find names</Button>}
      </PageHead>
      <Panel className="space-y-5 p-6">
        <div className="grid gap-x-8 gap-y-5 lg:grid-cols-2">
          <div><div className="mb-2.5 font-medium">Names ending in <span className="font-normal text-ink-3">{f.own.length ? "" : "any extension"}</span></div><Extensions label="Names ending in" all={data?.exts ?? []} on={f.own} set={(own) => set({ own })} /></div>
          <div><div className="mb-2.5 font-medium">Must have a live website in</div><Extensions label="Must have a live website in" all={data?.exts ?? []} on={f.live} set={(live) => set({ live })} />
            <p className="mt-2.5 text-xs text-ink-3">A name's own extension is left out, so .com and .net can both be ticked on both sides.</p></div>
        </div>
        <div><div className="mb-1 flex items-center justify-between font-medium">Search in<ClearFilters always of={{ clear: limits ? open : null }} /></div>
          <div role="group" aria-label="Search in" className="flex flex-wrap items-center gap-x-5 gap-y-2.5">
            {sources.map((s) => <span key={s.id} className="inline-flex items-baseline gap-1.5"><Tick checked={!f.sources.length || f.sources.includes(s.id)} onChange={() => { const now = flip(f.sources.length ? f.sources : ids, s.id); set({ sources: now.length === ids.length ? [] : now }); }}>{s.label}</Tick>
              {s.names ? <span className="num text-xs text-ink-3">{int(s.names)}</span> : <Tip text="This list is switched off, or hasn't run yet. It is searched once it has names."><span className="cursor-help text-xs text-warn">no names yet</span></Tip>}</span>)}
          </div></div>
        <div className="flex flex-wrap items-center gap-x-5 gap-y-3">
          <Tabs value={f.every ? "all" : "any"} onChange={(x) => set({ every: x === "all" })} options={[["all", "Live in all of them"], ["any", "Live in any of them"]]} />
          <div className="flex flex-wrap items-center gap-2">
            <NumFilter label="Score from" value={f.min_score} onChange={(min_score) => set({ min_score })} />
            <NumFilter label="Letters from" value={f.min_len} onChange={(min_len) => set({ min_len })} max={63} placeholder="any" />
            <NumFilter label="up to" value={f.max_len} onChange={(max_len) => set({ max_len })} max={63} placeholder="any" />
            <NumFilter label="Costs up to $" value={f.max_price} onChange={(max_price) => set({ max_price })} max={1e6} placeholder="any" tip="Closeouts and auctions only" />
            <Select plain size="sm" prefix="Check" value={String(f.most)} onChange={(x) => set({ most: +x })} options={[["0", "every name"], ...[10000, 100000, 500000, 1000000].map((n) => [String(n), `the best ${int(n)}`] as [string, string])]} />
          </div>
          <Tick checked={f.hyphens} onChange={(hyphens) => set({ hyphens })}>Hyphens</Tick>
          <Tick checked={f.digits} onChange={(digits) => set({ digits })}>Digits</Tick>
          <Tick checked={f.trust} onChange={(trust) => set({ trust })} tip="GoDaddy's lists say in how many extensions a name is taken. Names with too few are passed over without a look, which is much faster. Untick this to look at every one.">Use GoDaddy's count</Tick>
        </div>
        {wrong && <p className="text-warn">{wrong}</p>}
      </Panel>
      <ListPanel selection={sel} actions={<><BuyActions sel={sel} rows={rows} account={acct} /><Button size="sm" onClick={() => recheck([...sel.sel])}>Recheck</Button></>}
        status={data && <div className="space-y-1.5 text-ink-2">
          {on ? <><div>{st.progress || (st.total && st.done >= st.total && st.opening ? <>All {int(st.total)} names are checked. Opening the last websites of <span className="num">{int(st.opening)}</span> names.</>
            : <>Checked <span className="num">{int(st.done)}</span> of <span className="num">{int(st.total)}</span> names, <span className="num">{int(st.found)}</span> found{st.left ? `, ${minutes(st.left)} left` : ""}. The best names come first.</>)}</div><Working /></>
            : !st.finished ? <div>Tick the extensions and press Find names.</div>
            : !st.ok ? <div className="text-bad">The search {ago(st.finished)} failed: {st.message}.</div>
            : <div>{what}. {st.stopped ? "Stopped" : "Checked"} {ago(st.finished)}: {int(st.done)} of {int(st.total)} names{aside && ` (${aside})`}.{st.full ? " The list is full, so tick more extensions to narrow it down." : ""}{!st.total ? " No name on your lists fits. Run the lists first, or loosen the search." : ""}</div>}
          {!on && st.ok && st.message && <div className="text-bad">It ended early: {st.message}.</div>}
          {st.https && <div>Your network doesn't let the quick questions to name servers through, so this search takes the slower way.</div>}
          {!on && st.ok && changed && <div className="text-warn">You changed the choices. Press Find names to use them.</div>}</div>}
        toolbar={<><SearchBox value={v.q} onChange={(q) => show({ q })} />
          <DateFilter label="Drops / ends" dates={dates} onChange={(when) => { show({ when }); sel.clear(); }} />
          <NumFilter label="Score from" value={v.min} onChange={(min) => show({ min })} />
          <PriceFilters f={v} set={show} />
          <NumFilter label="Costs up to $" value={v.maxp} onChange={(maxp) => show({ maxp })} max={1e6} placeholder="any" />
          <AgeFilters f={v} set={show} />
          <NumFilter label="Live sites from" value={v.sites} onChange={(sites) => show({ sites })} max={12} />
          <Select size="sm" prefix="Live in" value={v.twin} onChange={(twin) => show({ twin })} options={some("Any", rows.flatMap((r) => r.live.map((s: any) => s.tld)), (t) => "." + t)} />
          <Select size="sm" prefix="Status" value={v.kind} onChange={(kind) => show({ kind })} options={some("All", rows.map((r) => r.kind), (k) => STATUS[k])} />
          <Select size="sm" prefix="Found in" value={v.list} onChange={(list) => show({ list })} options={some("All", rows.map((r) => r.list))} />
          <Select size="sm" prefix="Extension" value={v.tld} onChange={(tld) => show({ tld })} options={some("All", rows.map((r) => tldOf(r.domain)), (t) => "." + t)} />
          <ClearFilters always of={filters} then={sel.clear} />
          <div className="ml-auto flex items-center gap-1"><span className="num mr-1 text-ink-3">{int(shown.length)} shown</span>
            <Tip text={`Asks the registry again about the names below that dropped or will drop${askable.length > MOST ? `, the first ${MOST}` : ""}`}><Button size="sm" variant="ghost" className="h-9" disabled={!askable.length} onClick={() => recheck(askable)}>Recheck shown</Button></Tip>
            <CsvButton onClick={() => csvOf("live-twins.csv", ["domain", "live", "score", "kind", "price", "age", "drops", "ends", "list", "link"], sorted.map((r) => ({ ...r, live: r.live.map((s: any) => s.tld).join(" ") })))} /></div></>}>
        <DataTable loading={!data || !got || waiting} id="livetwins" className="flex-1" cols={cols} rows={shown} rowKey={(r) => r.domain} selection={sel}
          empty={<Empty icon={Globe} title={rows.length ? "No names match" : on ? "Nothing found yet" : st.finished ? "No live twins found" : "No search yet"} action={rows.length && filters.clear ? <Button onClick={filters.clear}>Clear filters</Button> : null}>{rows.length ? "Loosen the filters." : on ? "The best names are checked first." : st.finished ? "Few names are live in many extensions at once. Tick fewer, choose any of them, or lower the score." : "DropCatch looks through every list for names that others already use."}</Empty>} />
      </ListPanel>
    </>);
}
