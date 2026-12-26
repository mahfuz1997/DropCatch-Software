import { ChevronLeft, ChevronRight, MapPin, Plus, RotateCcw, Trash2, Upload, X } from "lucide-react";
import { useMemo, useState } from "react";
import { toast } from "sonner";
import { PageHead } from "@/shell";
import { api, refresh, useData } from "@/lib/api";
import { useFilters } from "@/lib/store";
import { cn, csvOf, DROPPING, int, num, people, uniq } from "@/lib/util";
import { act, Button, CheckMark, Empty, Field, FileButton, Input, Panel, SearchBox, Section, Select, Stats, Tabs, Textarea, Tick, type Opt } from "@/ui/controls";
import { DomainName, Ends, ScoreBadge, Status, Tag, TldCount, ValueBadge, rank } from "@/ui/domain";
import { ClearFilters, ConfigButton, CsvButton, ListPanel, NumFilter, PriceFilters, useAccount } from "@/ui/list";
import { type Col, DataTable, useSelection, useSorted } from "@/ui/table";
import { ANY_ESTIMATE, priceCol, usePriced } from "@/ui/price";
import { DateFilter, EndedTick, useDates, useLive } from "@/ui/dates";
import { BuyActions, registerCol } from "@/ui/register";
import { FIND_STATUS, paidUpTo, PASTE_STATUS, PasteBox, ScanButton, ScanConfig, scanLine, where } from "./finder";

const place = (x: any) => x.place ? <span title={[x.place_kind, x.common && "also a common word", x.doubtful && "doubtful"].filter(Boolean).join(", ")}>{x.place} <span className="text-xs text-ink-3">{x.cc} {people(x.pop)}{x.common || x.doubtful ? " · doubtful" : ""}</span></span> : <span className="text-ink-3">No city + service</span>;
const sure = (x: any) => !x.common && !x.doubtful;

export default function Geo() {
  const { data } = useData("/api/geo?rows=true", (d) => (d && (d.state.find.running || d.state.paste?.running) ? 2500 : 60_000));
  const [f, set, filters] = useFilters("geo", { view: "find", st: "", cat: "", kind: "", cc: "", mingeo: 0, min: 0, q: "", weak: false, all: false, pst: "", pq: "", day: "", pday: "", maxp: 0, ...ANY_ESTIMATE, ended: false }, ["view", "pst", "pq", "pday", "all"]);
  const [open, setOpen] = useState(false), sel = useSelection(), acct = useAccount()("auto");
  const find = data?.state.find ?? {}, paste = data?.state.paste ?? {}, saved = useMemo(() => find.rows ?? [], [data]), prow: any[] = useMemo(() => paste.rows ?? [], [data]), [rows, over] = useLive<any>(saved, f.ended);
  const form = { weak: f.weak, ended: f.ended }, seen = rows.filter((x) => f.weak || sure(x)); // doubtful places count while they are shown
  const at = (r: any) => r.drop || r.ends, dates = useDates(f.day, rows, at), pdates = useDates(f.pday, prow, at);
  const [priced, waiting] = usePriced(f, rows), [ppriced, pwaiting] = usePriced(f, prow);
  const shown = useMemo(() => rows.filter((x) => dates.test(x) && priced(x) && paidUpTo(x, f.maxp) && (f.weak || sure(x)) && x.score >= f.min && (x.geo ?? 0) >= f.mingeo && (!f.cat || x.category === f.cat) && (!f.kind || x.place_kind === f.kind) && (!f.cc || x.cc === f.cc) && (!f.q || x.domain.includes(f.q)) && (!f.st || (f.st === "dropping" ? DROPPING.includes(x.status) : x.status === f.st))), [rows, f, dates, priced]); // eslint-disable-line
  const pshown = useMemo(() => prow.filter((x) => pdates.test(x) && ppriced(x) && (f.all || x.place) && (f.weak || sure(x)) && (!f.pst || x.status === f.pst) && (!f.pq || x.domain.includes(f.pq))), [prow, f, pdates, ppriced]); // eslint-disable-line
  const base: Col[] = [
    { id: "domain", head: "Domain", w: "minmax(200px,2fr)", sort: (r) => r.domain, cell: (r) => <DomainName name={r.domain} link={r.link} /> },
    { id: "geo", head: "Geo value", tip: "Place size, service, extension and length", w: "116px", sort: (r) => r.geo ?? null, first: -1, cell: (r) => <ValueBadge v={r.place ? r.geo : null} /> },
    { id: "score", head: "Score", w: "112px", sort: rank, first: -1, cell: (r) => <ScoreBadge score={r.score} domain={r.domain} row={r} /> },
    priceCol,
    { id: "place", head: "Place", w: "minmax(140px,1.1fr)", sort: (r) => r.pop ?? null, first: -1, cell: place },
    { id: "service", head: "Service", w: "minmax(140px,1.1fr)", sort: (r) => r.service, cell: (r) => <span title={r.category}>{r.service} <span className="text-xs text-ink-3">{r.category}</span></span> },
    { id: "status", head: "Status", w: "128px", sort: (r) => r.status, cell: (r) => <Status s={r.status} /> },
    { id: "drop", head: "Drops / ends (UTC)", w: "176px", sort: (r) => r.drop || r.ends || null, cell: (r) => <Ends at={r.drop || r.ends} /> },
  ];
  const cols: Col[] = [...base.slice(0, 6), { id: "where", head: "Where", w: "160px", dim: true, sort: (r) => r.kind, cell: where }, ...base.slice(6), { id: "tlds", head: "TLDs", w: "76px", sort: (r) => r.tlds ?? null, first: -1, cell: (r) => <TldCount r={r} /> }, ...registerCol(shown, acct)];
  const sorted = useSorted("geo", cols, shown), psorted = useSorted("geo-paste", base, pshown);
  const actions = <BuyActions sel={sel} rows={f.view === "find" ? rows : prow} account={acct} />;
  return (
    <>
      <PageHead title="City + service" sub="Expired names built as a place and a service, such as KuwaitDiving.com, ranked by geo value whatever their general score.">
        {f.view === "find" && <><ConfigButton on={!!data?.config.enabled} onClick={() => setOpen(true)} /><ScanButton kind="geo" running={find.running} /></>}
      </PageHead>
      <div><Tabs className="inline-flex" value={f.view} onChange={(view) => { set({ view }); sel.clear(); }} options={[["find", "Found today", seen.length], ["paste", "Paste a list"], ["lists", "Places and services"]]} /></div>
      {f.view === "find" && <>
        <Stats loading={!data} items={[{ label: "Found in today's lists", value: seen.length, ...filters.tile(form, sel.clear) }, { label: "Free now", value: seen.filter((x) => x.status === "available").length, tone: "ok", ...filters.tile({ ...form, st: "available" }, sel.clear) }, { label: "Dropping soon", value: seen.filter((x) => DROPPING.includes(x.status)).length, ...filters.tile({ ...form, st: "dropping" }, sel.clear) }, { label: "Places in the database", value: data?.lists.places ?? 0, onClick: () => set({ view: "lists" }) }, { label: "Service words", value: data?.lists.services ?? 0, onClick: () => set({ view: "lists" }) }]} />
        <ListPanel selection={sel} actions={actions} status={data && scanLine(find, "city + service names")} toolbar={<>
          <SearchBox value={f.q} onChange={(q) => set({ q })} />
          <Select size="sm" prefix="Status" value={f.st} onChange={(st) => set({ st })} options={FIND_STATUS} />
          <DateFilter label="Drops or ends" dates={dates} onChange={(day) => { set({ day }); sel.clear(); }} />
          <Select size="sm" prefix="Service" value={f.cat} onChange={(cat) => set({ cat })} options={[["", "All"], ...uniq(rows.map((x) => x.category)).map((c) => [c, c] as Opt)]} />
          <Select size="sm" prefix="Place" value={f.kind} onChange={(kind) => set({ kind })} options={[["", "All"], ...(data?.kinds ?? []).map((c: string) => [c, c] as Opt)]} />
          <Select size="sm" prefix="Country" value={f.cc} onChange={(cc) => set({ cc })} options={[["", "All"], ...uniq(rows.map((x) => x.cc)).map((c) => [c, c] as Opt)]} />
          <NumFilter label="Geo from" value={f.mingeo} onChange={(mingeo) => set({ mingeo })} />
          <NumFilter label="Score from" value={f.min} onChange={(min) => set({ min })} />
          <PriceFilters f={f} set={set} />
          <Tick checked={f.weak} onChange={(weak) => set({ weak })} tip="Places that are also everyday words (Nice, Mobile), villages, and short town names that are mostly word fragments">Doubtful places</Tick>
          <NumFilter label="Price up to $" value={f.maxp} onChange={(maxp) => set({ maxp })} max={1e6} placeholder="any" />
          <EndedTick n={over} on={f.ended} set={(ended) => set({ ended })} />
          <ClearFilters of={filters} then={sel.clear} />
          <div className="ml-auto flex items-center gap-1"><span className="num mr-1 text-ink-3">{int(shown.length)} shown</span><CsvButton onClick={() => csvOf("city-service-names.csv", ["domain", "geo", "score", "place", "place_kind", "cc", "pop", "service", "category", "kind", "source", "price", "status", "drop", "ends", "link"], sorted)} /></div></>}>
          <DataTable loading={!data || waiting} id="geo" className="flex-1" cols={cols} rows={shown} rowKey={(r) => r.domain} selection={sel} empty={<Empty icon={MapPin} title={rows.length ? "No names match" : "No names yet"} action={!rows.length ? <ScanButton kind="geo" running={find.running} /> : <Button onClick={filters.clear ?? undefined}>Clear filters</Button>}>{rows.length ? "Loosen the filters to see more." : "Scan today's drop lists, closeouts and auctions for place and service names."}</Empty>} />
        </ListPanel></>}
      {f.view === "paste" && data && <>
        <PasteBox key={paste.finished ?? "new"} kind="geo" p={paste} found="city + service" checkTop={data.config.check_top} placeholder={"KuwaitDiving.com\ncaymancarrental.com\nMallorca photographer.com"} hint="One name a line, or the first column of a CSV. A name without an extension is read as .com." />
        {prow.length > 0 && <ListPanel selection={sel} actions={actions} toolbar={<>
          <SearchBox value={f.pq} onChange={(pq) => set({ pq })} />
          <Select size="sm" prefix="Status" value={f.pst} onChange={(pst) => set({ pst })} options={PASTE_STATUS} /><DateFilter label="Drops" dates={pdates} onChange={(pday) => { set({ pday }); sel.clear(); }} />
          <Tick checked={f.all} onChange={(all) => set({ all })}>Names with no city + service too</Tick>
          <Tick checked={f.weak} onChange={(weak) => set({ weak })}>Doubtful places</Tick>
          <PriceFilters f={f} set={set} />
          <div className="ml-auto flex items-center gap-1"><span className="num mr-1 text-ink-3">{int(pshown.length)} shown</span><CsvButton onClick={() => csvOf("pasted-list.csv", ["domain", "geo", "score", "place", "place_kind", "cc", "pop", "service", "category", "status", "drop"], psorted)} /></div></>}>
          <DataTable loading={pwaiting} id="geo-paste" className="flex-1" cols={[...base, ...registerCol(pshown, acct)]} rows={pshown} rowKey={(r) => r.domain} selection={sel} empty={<Empty icon={MapPin} title="No names match">Loosen the filters, or show names with no city + service.</Empty>} />
        </ListPanel>}</>}
      {f.view === "lists" && data && <Lists data={data} />}
      <ScanConfig kind="geo" open={open} onClose={() => setOpen(false)} data={data} />
    </>
  );
}

function Lists({ data }: { data: any }) {
  const L = data.lists, [p, setP] = useState({ q: "", kind: "", cc: "", min: 0, show: "", off: 0 }), [s, setS] = useState({ q: "", cat: "" });
  const [add, setAdd] = useState({ text: "", kind: "destination", cc: "" }), [svc, setSvc] = useState({ text: "", cat: "" });
  const qs = new URLSearchParams({ q: p.q, kind: p.kind, cc: p.cc, min_pop: String(p.min), limit: "200", offset: String(p.off), ...({ on: { enabled: "1" }, off: { enabled: "0" }, common: { common: "1" }, custom: { custom: "true" } } as Record<string, Record<string, string>>)[p.show] });
  const { data: pl } = useData(`/api/geo/places?${qs}`), { data: sv } = useData(`/api/geo/services?${new URLSearchParams({ q: s.q, category: s.cat })}`);
  const cats: string[] = [...new Set<string>([...data.categories, ...(sv?.rows ?? []).map((x: any) => x.category)])];
  const again = () => refresh("/api/geo");
  const f = (x: Partial<typeof p>) => setP({ ...p, off: 0, ...x });
  const patch = (path: string, body: any) => async () => { await api(path, { method: "PATCH", body }); await again(); };
  const addPlaces = async (text: string) => { const r = await api("/api/geo/places", { method: "POST", body: { text, kind: add.kind, cc: add.cc } }); toast.success(`${r.added} added, ${r.updated} updated${r.bad.length ? `, ${r.bad.length} skipped` : ""}`); setAdd({ ...add, text: "" }); await again(); };
  const at = (x: any) => `/api/geo/places/${encodeURIComponent(x.name)}`;
  const cols: Col[] = [
    { id: "name", head: "Place", w: "minmax(180px,1.4fr)", cell: (x) => <span className="font-medium">{x.name}{!!x.custom && <Tag tone="accent" className="ml-2">yours</Tag>}</span> },
    { id: "kind", head: "Kind", w: "120px", cell: (x) => x.kind }, { id: "cc", head: "Country", w: "84px", cell: (x) => x.cc },
    { id: "pop", head: "People", w: "120px", right: true, cell: (x) => <span className="num">{x.pop ? int(x.pop) : ""}</span> },
    { id: "region", head: "Region", w: "minmax(120px,1fr)", dim: true, cell: (x) => x.region },
    { id: "common", head: "Common word", tip: "Also an everyday word: its matches are hidden unless you show doubtful places", w: "124px", cell: (x) => <CheckMark label={`${x.name} is a common word`} checked={!!x.common} onChange={(v) => patch(at(x), { common: v })()} /> },
    { id: "on", head: "On", w: "60px", cell: (x) => <CheckMark label={`Use ${x.name}`} checked={!!x.enabled} onChange={(v) => patch(at(x), { enabled: v })()} /> },
    { id: "del", head: "", w: "60px", right: true, cell: (x) => <Button size="icon" variant="ghost" className="opacity-0 group-hover/row:opacity-100 focus-visible:opacity-100" title={x.custom ? "Delete" : "Switch off (built in)"} aria-label={`Remove ${x.name}`} onClick={async () => { const r = await api(at(x), { method: "DELETE" }); toast(`${x.name}: ${r.result}`); await again(); }}><Trash2 className="size-3.5" /></Button> },
  ];
  return (
    <>
      <Panel>
        <div className="flex flex-wrap items-start justify-between gap-3 px-5 pt-4">
          <div><h2 className="text-xl font-semibold tracking-[-0.03em]">Places</h2><p className="text-ink-3">{int(L.places)} on, {int(L.places_off)} off, {int(L.places_custom)} yours. {Object.entries<number>(L.kinds).map(([k, n]) => `${k} ${int(n)}`).join(", ")}.</p></div>
          <Button size="sm" title="Adds back built-in entries you deleted and switches every built-in entry on again. Your own entries stay." onClick={async () => { const r = await api("/api/geo/restore", { method: "POST" }); toast.success(`Built-in lists restored: ${r.places} places and ${r.services} services added back`); await again(); }}><RotateCcw className="size-3.5" />Restore built-in lists</Button>
        </div>
        <div className="flex flex-wrap items-center gap-2 border-b border-line px-6 py-4">
          <SearchBox value={p.q} onChange={(q) => f({ q })} placeholder="Search places" />
          <Select size="sm" prefix="Kind" value={p.kind} onChange={(kind) => f({ kind })} options={[["", "Any"], ...data.kinds.map((k: string) => [k, k] as Opt)]} />
          <Select size="sm" prefix="Country" value={p.cc} onChange={(cc) => f({ cc })} options={[["", "Any"], ...L.countries.map((k: string) => [k, k] as Opt)]} />
          <Select size="sm" prefix="Show" value={p.show} onChange={(show) => f({ show })} options={[["", "All"], ["on", "Switched on"], ["off", "Switched off"], ["common", "Common words"], ["custom", "Added by you"]]} />
          <NumFilter label="People from" value={p.min} onChange={(min) => f({ min })} max={1e9} />
          <div className="ml-auto flex items-center gap-1"><span className="num mr-1 text-ink-3">{int(pl?.total)} match</span>
            <Button size="icon" variant="ghost" aria-label="Previous 200" disabled={!p.off} onClick={() => setP({ ...p, off: Math.max(0, p.off - 200) })}><ChevronLeft className="size-4" /></Button>
            <Button size="icon" variant="ghost" aria-label="Next 200" disabled={p.off + 200 >= (pl?.total ?? 0)} onClick={() => setP({ ...p, off: p.off + 200 })}><ChevronRight className="size-4" /></Button></div>
        </div>
        <DataTable loading={!pl} id="places" className="h-[26rem]" rowH={42} cols={cols} rows={pl?.rows ?? []} rowKey={(x) => x.name} dimRow={(x) => !x.enabled} empty={<Empty icon={MapPin} title="No places match" />} />
        <div className="grid gap-4 border-t border-line p-5 md:grid-cols-[1fr_14rem]">
          <Field label="Add places, one a line"><Textarea value={add.text} onChange={(e) => setAdd({ ...add, text: e.target.value })} placeholder={"name, kind, country code, people\nMallorca, destination, ES\nGrand Cayman"} /></Field>
          <div className="space-y-3">
            <Field label="Kind when a line has none"><Select value={add.kind} onChange={(kind) => setAdd({ ...add, kind })} options={data.kinds.map((k: string) => [k, k] as Opt)} /></Field>
            <Input placeholder="Country code (optional)" value={add.cc} onChange={(e) => setAdd({ ...add, cc: e.target.value })} aria-label="Country code" />
            <div className="flex flex-wrap gap-2"><Button variant="primary" className="flex-1" disabled={!add.text.trim()} onClick={() => addPlaces(add.text)}><Plus className="size-4" />Add places</Button><FileButton accept=".csv,.txt" onFiles={async ([x]) => addPlaces(await x.text())}><Upload className="size-4" />CSV</FileButton></div>
          </div>
        </div>
      </Panel>
      <Section title="Service words" sub={`${int(L.services)} on, ${int(L.services_off)} off, ${int(L.services_custom)} yours. The last word of a service: "diving" matches scuba diving. Add a whole phrase (pest control) when its last word alone is too broad.`}>
        <div className="flex flex-wrap items-center gap-2"><SearchBox value={s.q} onChange={(q) => setS({ ...s, q })} placeholder="Search services" /><Select size="sm" prefix="Category" value={s.cat} onChange={(cat) => setS({ ...s, cat })} options={[["", "All"], ...cats.map((c) => [c, c] as Opt)]} /><span className="num ml-auto text-ink-3">{int(sv?.rows.length)} words</span></div>
        <div className="mt-4 max-h-96 space-y-4 overflow-y-auto pr-2">
          {cats.map((c) => { const w = (sv?.rows ?? []).filter((x: any) => x.category === c); return w.length > 0 && (
            <div key={c}><div className="mb-2 font-medium">{c} <span className="num font-normal text-ink-3">{w.length}</span></div>
              <div className="flex flex-wrap gap-1.5">{w.map((x: any) => (
                <span key={x.word} className={cn("inline-flex h-7 items-center rounded-lg border transition-colors", x.enabled ? "border-line-strong bg-raised" : "border-line text-ink-3 line-through")}>
                  <button type="button" aria-pressed={!!x.enabled} title={x.enabled ? "Switch off" : "Switch on"} className="h-full px-2.5" onClick={act(patch(`/api/geo/services/${encodeURIComponent(x.word)}`, { enabled: !x.enabled }))}>{x.word}</button>
                  {!!x.custom && <button type="button" aria-label={`Delete ${x.word}`} className="pr-2 text-ink-3 hover:text-bad" onClick={act(async () => { await api(`/api/geo/services/${encodeURIComponent(x.word)}`, { method: "DELETE" }); await again(); })}><X className="size-3" /></button>}
                </span>))}</div></div>); })}
        </div>
        <div className="mt-5 grid gap-4 md:grid-cols-[1fr_14rem]">
          <Field label="Add services, one a line"><Textarea value={svc.text} onChange={(e) => setSvc({ ...svc, text: e.target.value })} placeholder={"ghost tours, Travel & activities\nnotary"} className="min-h-20" /></Field>
          <div className="space-y-3"><Field label="Category when a line has none"><Select value={svc.cat || cats[0]} onChange={(cat) => setSvc({ ...svc, cat })} options={cats.map((c) => [c, c] as Opt)} /></Field>
            <Button variant="primary" className="w-full" disabled={!svc.text.trim()} onClick={async () => { const r = await api("/api/geo/services", { method: "POST", body: { text: svc.text, category: svc.cat || cats[0] } }); toast.success(`${r.added} services added`); setSvc({ ...svc, text: "" }); await again(); }}><Plus className="size-4" />Add services</Button></div>
        </div>
      </Section>
    </>
  );
}
