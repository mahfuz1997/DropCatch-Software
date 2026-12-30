import { Bell, Play, Tag as TagIcon } from "lucide-react";
import { useMemo, useState } from "react";
import { toast } from "sonner";
import { Link } from "wouter";
import { PageHead } from "@/shell";
import { api, refresh, useData } from "@/lib/api";
import { useFilters } from "@/lib/store";
import { cash, csvOf, int, num, tldOf, uniq } from "@/lib/util";
import { Button, Empty, SearchBox, Select, Stats, Tabs, Tick } from "@/ui/controls";
import { DomainName, Ends, ScoreBadge, TldCount, Why, rank } from "@/ui/domain";
import { AgeFilters, ANY_AGE, ClearFilters, ConfigButton, ConfigSheet, CsvButton, fitsAge, ListPanel, NumFields, NumFilter, PriceFilters, RunLine } from "@/ui/list";
import { type Col, DataTable, useSelection, useSorted } from "@/ui/table";
import { useWhole } from "@/ui/whole";
import { ANY_ESTIMATE, priceCol, usePriced, worthCol } from "@/ui/price";
import { AlertButton, AlertList, AlertSheet, useCloseoutAlerts } from "@/ui/closealert";
import { DateFilter, EndedTick, NextPrice, type Shop, useDates, useDays, useLive } from "@/ui/dates";

export default function Closeouts() {
  const { data } = useData("/api/closeouts?rows=true", (d) => (d && Object.values<any>(d.state).some((x) => x.running) ? 3000 : 60_000));
  const [f, set, filters] = useFilters("closeouts", { src: "godaddy", min: 0, tld: "", mintld: 0, maxp: 0, ...ANY_AGE, ...ANY_ESTIMATE, q: "", day: "", ended: false }, ["src"]), [open, setOpen] = useState(false), sel = useSelection(), alerts = useCloseoutAlerts(), [ask, setAsk] = useState<any>(null), [listed, setListed] = useState(false);
  const alertOf = (d?: string) => alerts.find((a) => a.domain === d && a.source === f.src), waiting = alerts.filter((a) => a.status === "waiting").length;
  const c = data?.config, st = data?.state[f.src] ?? {}, gd = f.src === "godaddy";
  // every name of the list, or the best ones while the list has not run yet or can't answer the filter
  const kept = useMemo(() => st.rows ?? [], [data, f.src]), key = `${f.src}_closeouts`, inWhole = gd || !f.mintld; // eslint-disable-line
  const all = useWhole(data ? key : null, st.version, "closeouts", f, [{}, { min: 50 }, { min: 70 }, { mintld: 5 }]), whole = all.ready && inWhole;
  const at = (r: any) => r.ends, shop = () => f.src as Shop, [best, bestOver] = useLive<any>(kept, f.ended, shop), [found] = useLive<any>(all.rows, f.ended, shop);
  const [priced, pricing] = usePriced(whole ? ANY_ESTIMATE : f, best), bestDates = useDates(f.day, best, at), allDates = useDays(f.day, all.days, at), dates = whole ? allDates : bestDates;
  const own = useMemo(() => best.filter((x) => dates.test(x) && priced(x) && fitsAge(x, f) && x.score >= f.min && (!f.tld || x.domain.endsWith("." + f.tld)) && (!f.q || x.domain.includes(f.q)) && (!f.maxp || (num(x.price) ?? 0) <= f.maxp) && (!f.mintld || (x.tlds ?? -1) >= f.mintld)), [best, f, dates, priced]); // eslint-disable-line
  const shown = whole ? found : own, over = whole ? all.over : bestOver, count = whole ? all.shown : own.length, some = whole ? all.total : best.length;
  const n = (i: number, test: (x: any) => boolean) => (all.here ? all.tiles[i] ?? 0 : best.filter(test).length), many = (x: any) => (x.tlds ?? 0) >= 5;
  const cols: Col[] = [
    { id: "domain", head: "Domain", w: "minmax(210px,2fr)", sort: (r) => r.domain, cell: (r) => <DomainName name={r.domain} link={r.link} /> },
    { id: "score", head: "Score", w: "112px", sort: rank, first: -1, cell: (r) => <ScoreBadge score={r.score} domain={r.domain} row={r} /> },
    priceCol,
    { id: "price", head: "Price", w: "138px", sort: (r) => num(r.price), cell: (r) => <span className="num font-medium">{cash(r.price)}{r.currency && r.currency !== "USD" ? ` ${r.currency}` : ""}<NextPrice next={r.next} /></span> },
    worthCol((r) => num(r.price) ?? 0),
    { id: "alert", head: "Alert", tip: "Be told before the price drops to what you want to pay", w: "78px", first: -1, sort: (r) => (alertOf(r.domain)?.status === "waiting" ? 1 : 0), cell: (r) => <AlertButton alert={alertOf(r.domain)} name={r.domain} onClick={() => setAsk(r)} /> },
    { id: "tlds", head: "TLDs", tip: "The same name registered in other extensions", w: "78px", sort: (r) => r.tlds ?? null, first: -1, cell: (r) => <TldCount r={r} /> },
    { id: "value", head: gd ? "GoDaddy value" : "Estibot value", tip: "The appraisal the list comes with", w: "122px", sort: (r) => num(r.value), first: -1, cell: (r) => <span className="num text-ink-2">{r.value ? cash(r.value) : ""}</span> },
    { id: "age", head: "Age", w: "70px", sort: (r) => num(r.age), first: -1, cell: (r) => <span className="num text-ink-2">{r.age ? `${r.age}y` : ""}</span> },
    { id: "ends", head: "Ends (UTC)", tip: "Date and time the offer ends, in UTC. Point at it for your own time", w: "176px", sort: (r) => r.ends || null, cell: (r) => <Ends at={r.ends} /> },
    { id: "verdict", head: "Why", w: "minmax(180px,1.6fr)", dim: true, cell: (r) => <Why r={r} /> },
  ];
  const sorted = useSorted("closeouts", cols, shown, whole), missing = !gd && data && !data.dynadot_account;
  const run = async () => { await api("/api/closeouts/run", { method: "POST", body: { source: f.src } }); toast(`Loading ${data.sources[f.src]}…`); await refresh("/api/closeouts"); };
  return (
    <>
      <PageHead title="Expired closeouts" sub={gd ? "Names nobody bid on at GoDaddy, sold at a fixed price that drops each day ($50, $40, $30, $11, $5), plus registration. First come, first served." : "Names nobody bid on at Dynadot. The price drops each day ($30, $15, $5). First come, first served."}>
        <Button onClick={() => setListed(true)}><Bell className="size-4" />Alerts{waiting ? <span className="num text-ink-3">{waiting}</span> : null}</Button>
        <ConfigButton on={!!c?.enabled} onClick={() => setOpen(true)} />
        <Button variant="primary" busy={st.running} disabled={missing} onClick={run}>{!st.running && <Play className="size-3.5 fill-current" />}{st.running ? "Running" : "Run now"}</Button>
      </PageHead>
      <Stats loading={!data || (all.loading && !all.here)} loud="Scoring 70+" items={[
        { label: all.here ? "In the list" : "Best names", value: n(0, () => true), ...filters.tile({}, sel.clear) },
        { label: "Scoring 50+", value: n(1, (x) => x.score >= 50), ...filters.tile({ min: 50 }, sel.clear) },
        { label: "Scoring 70+", value: n(2, (x) => x.score >= 70), tone: "ok", ...filters.tile({ min: 70 }, sel.clear) },
        { label: "Taken in 5+ other extensions", value: gd ? n(3, many) : best.filter(many).length, tip: gd ? undefined : "Counted for the best names of this list", ...filters.tile({ mintld: 5 }, sel.clear) }]} />
      <ListPanel selection={sel} status={missing ? <p className="text-warn">Add your Dynadot API key under <Link href="/accounts" className="underline">Registrar accounts</Link> to load this list.</p>
        : data && <RunLine daily st={st} working={st.progress || (gd ? "Downloading GoDaddy's list, about 25 MB." : "Reading Dynadot's closeout list.")} idle="Not run yet." done={!all.here && st.total ? `Only the best ${int(kept.length)} of ${int(st.total)} names are here. Run it again to see every name.` : all.here && !whole ? (f.mintld ? "Dynadot doesn't say where else a name is taken, so only the best names are counted and shown." : "The prices of the whole list are still being worked out. Until then this shows the best names.") : ""} />}
        toolbar={<>
          <Tabs value={f.src} onChange={(src) => { set({ src }); sel.clear(); }} options={Object.entries<string>(data?.sources ?? { godaddy: "GoDaddy", dynadot: "Dynadot" }).map(([k, l]) => [k, l, k === f.src ? n(0, () => true) : data?.state[k]?.total])} />
          <SearchBox value={f.q} onChange={(q) => set({ q })} />
          <DateFilter label="Ends" dates={dates} onChange={(day) => { set({ day }); sel.clear(); }} />
          <NumFilter label="Score from" value={f.min} onChange={(min) => set({ min })} />
          <PriceFilters f={f} set={set} />
          <NumFilter label="Price up to $" value={f.maxp} onChange={(maxp) => set({ maxp })} max={1e6} placeholder="any" />
          <NumFilter label="TLDs from" value={f.mintld} onChange={(mintld) => set({ mintld })} max={50} />
          <AgeFilters f={f} set={set} />
          <Select size="sm" prefix="Extension" value={f.tld} onChange={(tld) => set({ tld })} options={[["", "All"], ...(whole ? all.tlds : uniq(best.map((r) => tldOf(r.domain)))).map((t) => [t, "." + t] as [string, string])]} />
          <EndedTick n={over} on={f.ended} set={(ended) => set({ ended })} />
          <ClearFilters of={filters} then={sel.clear} />
          <div className="ml-auto flex items-center gap-1"><span className="num mr-1 text-ink-3">{int(count)} shown</span><CsvButton onClick={() => whole ? all.csv() : csvOf(`${f.src}-closeouts.csv`, ["domain", "score", "grade", "price", "tlds", "value", "age", "ends", "type", "link", "verdict"], sorted)} /></div></>}>
        <DataTable loading={!data || pricing || all.loading} remote={whole ? all.remote : undefined} id="closeouts" className="flex-1" cols={cols} rows={shown} rowKey={(r) => r.domain} selection={sel}
          empty={<Empty icon={TagIcon} title={filters.clear && some ? "No names match" : over ? "Every offer in this list has ended" : "No names yet"} action={filters.clear && some ? <Button onClick={filters.clear}>Clear filters</Button> : !missing && <Button variant="primary" onClick={run}>Run now</Button>}>{filters.clear && some ? "Loosen the filters to see more." : over ? "Run it again for today's names." : "Load the list to score it."}</Empty>} />
      </ListPanel>
      <AlertSheet row={ask} shop={f.src as Shop} alert={alertOf(ask?.domain)} onClose={() => setAsk(null)} />
      <AlertList open={listed} onClose={() => setListed(false)} alerts={alerts} />
      <ConfigSheet open={open} onClose={() => setOpen(false)} title="Closeout settings" cfg={c} daily="Run every day"
        onSave={async (d) => { await api("/api/closeouts", { method: "PUT", body: d }); await refresh("/api/closeouts"); toast.success("Settings saved"); }}>
        {(d, s) => <>
          <NumFields d={d} set={s} rows={[{ k: "hour_utc", label: "Run at (UTC hour)", max: 23, hint: "GoDaddy publishes around 14:40 UTC" }, { k: "min_score", label: "Keep names scoring from" }, { k: "top", label: "Keep at most, each list", min: 1, max: 5000 }, { k: "tld_top", label: "Count other extensions for the best", max: 1000, hint: "Dynadot only" }]} />
          <div className="flex flex-col gap-2.5">
            <Tick checked={d.godaddy} onChange={(godaddy) => s({ godaddy })}>GoDaddy closeouts (public list, no account needed)</Tick>
            <Tick checked={d.dynadot} onChange={(dynadot) => s({ dynadot })}>Dynadot closeouts (uses your Dynadot API key)</Tick>
            <Tick checked={d.email} onChange={(email) => s({ email })}>Email me each list</Tick>
          </div>
          <p className="text-xs text-ink-3">The app never buys closeouts by itself.</p>
        </>}
      </ConfigSheet>
    </>
  );
}
