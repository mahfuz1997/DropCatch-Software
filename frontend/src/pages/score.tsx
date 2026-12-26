import { Gauge, Play, Trash2, Upload } from "lucide-react";
import { useMemo, useState } from "react";
import { toast } from "sonner";
import { Link, useLocation } from "wouter";
import { PageHead } from "@/shell";
import { api, refresh, useData } from "@/lib/api";
import { useFilters, usePrefs, useUi } from "@/lib/store";
import { cash, cn, fileB64, gradeOf, int, num, saveCsv, tldOf, uniq } from "@/lib/util";
import { Button, confirm, Empty, Field, FileButton, Input, SearchBox, Section, Select, Stats, SwitchRow, Tabs, Textarea, Tick, useEnter, type Opt } from "@/ui/controls";
import { DomainName, Ends, ScoreBadge, TldCount, Why, rank } from "@/ui/domain";
import { AccountSelect, ClearFilters, CsvButton, Found, useNames, ListPanel, NumFields, NumFilter, PriceFilters, RunLine, useAccount, useDraft } from "@/ui/list";
import { type Col, DataTable, useSelection, useSorted } from "@/ui/table";
import { ANY_ESTIMATE, priceCol, usePriced } from "@/ui/price";
import { DateFilter, EndedTick, NextPrice, useDates, useDays, useLive } from "@/ui/dates";
import { useWhole } from "@/ui/whole";
import { MinimumGuide } from "@/ui/minimum";
import { RACE } from "./race";

const wordsOf = (r: any): string[] => (Array.isArray(r.words) ? r.words : String(r.words || "").split(" ").filter(Boolean));
/** GoDaddy's word for the kind of sale -> ours. */
const SALE: Record<string, [string, string]> = { Bid: ["auction", "Auction"], BuyNow: ["closeout", "Closeout"], Closeout: ["closeout", "Closeout"], Offer: ["offer", "Offer"] };
const shopOf = (r: any) => (SALE[r.auction]?.[0] === "closeout" ? "godaddy" as const : null);
const TILES: [string, { min?: number; max?: number }, ("ok" | "info" | "warn")?][] = [["Scored", {}], ["A+ and A", { min: 75 }, "ok"], ["B", { min: 62, max: 74 }, "info"], ["C", { min: 50, max: 61 }, "warn"], ["D and F", { max: 49 }]];
export default function ScorePage() {
  const { data: cfg } = useData("/api/score/settings"), { scored, set: ui } = useUi(), [, go] = useLocation(), sel = useSelection();
  const [f, set, filters] = useFilters("score", { view: "score", min: 0, max: 0, type: "", tld: "", q: "", maxp: 0, sale: "", mintld: 0, day: "", ...ANY_ESTIMATE, ended: false }, ["view"]), [text, setText] = useState(""), found = useNames(text);
  // every name of a long list, or the rows at hand when they are all there is
  const all = useWhole(scored.whole ?? null, scored.version, "score", f, TILES.map(([, x]) => x)), whole = all.ready, deep = scored.deep;
  const [best, bestOver] = useLive<any>(scored.rows, f.ended, shopOf), [pages] = useLive<any>(all.rows, f.ended, shopOf), rows = useMemo(() => (deep && whole ? pages.map((r) => (deep[r.domain] ? { ...r, ...deep[r.domain] } : r)) : whole ? pages : best), [whole, pages, best, deep]);
  const [priced, waiting] = usePriced(whole ? ANY_ESTIMATE : f, best), at = (r: any) => r.ends, bestDates = useDates(f.day, best, at), allDates = useDays(f.day, all.days, at), dates = whole ? allDates : bestDates;
  const show = (r: any, list?: string) => { ui({ scored: { rows: r.rows ?? [], total: r.total ?? r.rows?.length ?? 0, grades: r.grades ?? null, whole: list ?? r.whole ?? null, version: r.version } }); sel.clear(); };
  const fits = (r: any, x: Partial<typeof f>) => r.score >= (x.min ?? 0) && (!x.max || r.score <= x.max);
  const own = useMemo(() => best.filter((r) => dates.test(r) && priced(r) && fits(r, f) && (!f.type || r.type === f.type) && (!f.tld || r.domain.endsWith("." + f.tld)) && (!f.q || r.domain.includes(f.q)) && (!f.maxp || (num(r.price) ?? Infinity) <= f.maxp) && (!f.sale || SALE[r.auction]?.[0] === f.sale) && (!f.mintld || (r.tlds ?? -1) >= f.mintld)), [best, f, priced, dates]); // eslint-disable-line
  const shown = whole ? rows : own, over = whole ? all.over : bestOver, some = whole ? all.total : best.length;
  const auction = rows.some((r) => r.auction !== undefined), tlds = rows.some((r) => r.tlds !== undefined && r.tlds !== null), names = () => [...sel.sel], shop = scored.whole === "godaddy_auctions" || best.some((r) => r.auction !== undefined);
  const cols: Col[] = [
    { id: "domain", head: "Domain", w: "minmax(230px,1.8fr)", sort: (r) => r.domain, cell: (r) => <DomainName name={r.domain} link={r.link} /> },
    { id: "score", head: "Score", w: "112px", first: -1, sort: rank, cell: (r) => <ScoreBadge score={r.score} domain={r.domain} row={r} /> },
    priceCol,
    { id: "type", head: "Type", w: "146px", sort: (r) => r.type, cell: (r) => r.type },
    { id: "words", head: "Words", w: "minmax(130px,1fr)", sort: (r) => wordsOf(r).length, cell: (r) => <span className="text-ink-2">{wordsOf(r).join(" + ")}</span> },
    ...(tlds ? [{ id: "tlds", head: "TLDs", w: "76px", first: -1 as const, sort: (r: any) => r.tlds ?? null, cell: (r: any) => <TldCount r={r} /> }] : []),
    ...(auction ? [{ id: "price", head: "Price", w: "138px", sort: (r: any) => (r.price ? parseFloat(String(r.price).replace(/[^0-9.]/g, "")) : null), cell: (r: any) => <span className="num font-medium">{cash(r.price)}<NextPrice next={r.next} /></span> },
      { id: "sale", head: "Sale", tip: "An auction goes to the highest bid. A closeout is sold at once, at a price that drops each day", w: "104px", sort: (r: any) => SALE[r.auction]?.[1] ?? null, cell: (r: any) => <span className={cn("rounded-full px-2.5 py-1 text-[0.8125rem] font-medium", SALE[r.auction]?.[0] === "closeout" ? "bg-ok/14 text-ok" : "bg-accent/14 text-accent-text")}>{SALE[r.auction]?.[1] ?? r.auction}</span> },
      { id: "bids", head: "Bids", w: "70px", first: -1 as const, sort: (r: any) => r.bids ?? null, cell: (r: any) => <span className="num">{r.bids ?? 0}</span> },
      { id: "value", head: "GoDaddy value", w: "122px", first: -1 as const, sort: (r: any) => num(r.value), cell: (r: any) => <span className="num text-ink-2">{r.value}</span> },
      { id: "ends", head: "Ends (UTC)", w: "176px", sort: (r: any) => r.ends || null, cell: (r: any) => <Ends at={r.ends} /> }] : []),
    { id: "verdict", head: "Why", w: "minmax(200px,1.8fr)", dim: true, cell: (r) => <Why r={r} /> },
  ];
  const sorted = useSorted("score", cols, shown, whole);
  const enter = useEnter(!found.busy, !!found.total);
  const score = async (body: object) => { show(await api("/api/score", { method: "POST", body: { ...body, limit: 5000 } })); };
  return (
    <>
      <PageHead title="Domain scoring" sub={<>Scores names from 0 to 100 on {cfg?.factors ?? "all"} investor parameters, offline. <Link href="/rules" className="underline decoration-line-strong underline-offset-2 hover:text-ink">Change the weights</Link></>} />
      <div><Tabs className="inline-flex" value={f.view} onChange={(view) => set({ view })} options={[["score", "Score a list"], ["feed", "GoDaddy auctions"], ["data", "Data and limits"]]} /></div>
      {f.view === "score" && <Section title="Score a list" sub="Type or paste names and press Enter. Shift + Enter starts a new line. You can also open a .txt, .csv, .json or .zip of up to 2 million.">
        <Textarea aria-label="Names to score" onKeyDown={enter.onKeyDown} value={text} onChange={(e) => setText(e.target.value)} placeholder={"carinsurance.com\ndallasroofing.com\nzorvex.io"} /><Found of={found} />
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <Button ref={enter.button} variant="primary" disabled={!found.total || found.busy} onClick={() => score({ text })}>Score names</Button>
          <FileButton accept=".txt,.csv,.json,.zip,.tsv,text/plain" onFiles={async ([x]) => { const id = toast.loading(`Scoring ${x.name}. A million names takes about a minute.`); try { await score({ b64: await fileB64(x), filename: x.name }); } finally { toast.dismiss(id); } }}><Upload className="size-4" />Open a file</FileButton>
          <span className="flex-1" />
          <Button variant="ghost" onClick={async () => { const r = await api<any[]>("/api/score/history?limit=5000"); show({ rows: r, total: r.length }); filters.clear?.(); }}>Show saved scores</Button>
          <Button variant="ghost" onClick={async () => { if (await confirm({ title: "Delete all saved scores?", action: "Delete scores", danger: true })) { await api("/api/score/history", { method: "DELETE" }); show({ rows: [] }); toast.success("Saved scores deleted"); } }}><Trash2 className="size-4" />Clear saved</Button>
        </div></Section>}
      {f.view === "feed" && <Feed onShow={async () => { const r = await api("/api/feed?rows=true"); show(r.state, "godaddy_auctions"); filters.clear?.(); }} />}
      {f.view === "data" ? cfg && <DataTab cfg={cfg} /> : <>
        {(some > 0 || all.here) && <Stats loading={all.loading && !all.here} loud="A+ and A" items={TILES.map(([label, x, tone], i) => ({ label, tone, value: all.here ? all.tiles[i] ?? 0 : best.filter((r) => fits(r, x)).length, ...filters.tile(x, sel.clear) }))} />}
        <ListPanel selection={sel} actions={<>
          <Button size="sm" variant="primary" onClick={() => { ui({ watchNames: names().join("\n") }); go("/watch"); }}>Watch</Button>
          <Button size="sm" onClick={() => { const p = usePrefs.getState(); p.set({ filters: { ...p.filters, race: { ...RACE, ...p.filters.race, domains: names().join("\n") } } }); go("/race"); }}>Race</Button>
          <Button size="sm" title="Free registry lookups: age, registrar, nameservers and which other extensions are taken (first 50 names)" onClick={async () => {
            const out = await api<any[]>("/api/score/deep", { method: "POST", body: { domains: names().slice(0, 50) } }), by = Object.fromEntries(out.map((r) => [r.domain, r]));
            ui({ scored: { ...scored, deep: { ...scored.deep, ...by }, rows: scored.rows.map((r) => (by[r.domain] ? { ...r, ...by[r.domain] } : r)).sort((a, b) => b.score - a.score) } }); toast.success(`Deep-checked ${out.length} ${out.length === 1 ? "name" : "names"}`);
          }}>Deep check</Button></>}
          status={scored.whole && !all.loading && !whole ? <p className="text-ink-2">{all.here ? "The prices of the whole list are still being worked out. Until then this shows the best names." : `Only the best ${int(best.length)} of ${int(scored.total)} names are here. Run the list again to see every name.`}</p> : undefined}
          toolbar={<>
            <SearchBox value={f.q} onChange={(q) => set({ q })} /><NumFilter label="Score from" value={f.min} onChange={(min) => set({ min })} /><NumFilter label="to" value={f.max} onChange={(max) => set({ max })} placeholder="100" /><PriceFilters f={f} set={set} />
            {shop && <><NumFilter label="Price up to $" value={f.maxp} onChange={(maxp) => set({ maxp })} max={1e6} placeholder="any" />
              <Select size="sm" prefix="Sale" value={f.sale} onChange={(sale) => set({ sale })} options={[["", "All"], ["auction", "Auctions", "highest bid wins"], ["closeout", "Closeouts", "fixed price"]]} />
              <DateFilter label="Ends" dates={dates} onChange={(day) => { set({ day }); sel.clear(); }} />
              <NumFilter label="TLDs from" value={f.mintld} onChange={(mintld) => set({ mintld })} max={50} /></>}
            <Select size="sm" prefix="Type" value={f.type} onChange={(type) => set({ type })} options={[["", "All"], ...(whole ? all.types : uniq(best.map((r) => r.type))).map((t) => [t, t] as Opt)]} />
            <Select size="sm" prefix="Extension" value={f.tld} onChange={(tld) => set({ tld })} options={[["", "All"], ...(whole ? all.tlds : uniq(best.map((r) => tldOf(r.domain)))).map((t) => [t, "." + t] as Opt)]} />
            <EndedTick n={over} on={f.ended} set={(ended) => set({ ended })} /><ClearFilters of={filters} then={sel.clear} />
            <div className="ml-auto flex items-center gap-1"><span className="num mr-1 text-ink-3">{int(whole ? all.shown : shown.length)} shown{!whole && scored.total > scored.rows.length ? `, best ${int(scored.rows.length)} of ${int(scored.total)} listed` : ""}</span>
              <CsvButton onClick={() => whole ? all.csv() : saveCsv("scored-domains.csv", ["domain", "score", "grade", "type", "words", "verdict", "auction", "price", "bids", "ends", "value", "link"], sorted.map((r) => [r.domain, r.score, r.grade || gradeOf(r.score), r.type, wordsOf(r).join(" "), r.verdict, r.auction, r.price, r.bids, r.ends, r.value, r.link]))} /></div></>}>
          <DataTable loading={waiting || all.loading} remote={whole ? all.remote : undefined} id="score" className="flex-1" cols={cols} rows={shown} rowKey={(r) => r.domain} selection={sel} empty={<Empty icon={Gauge} title={filters.clear && some ? "No names match" : over ? "Every offer in this list has ended" : "No names scored yet"} action={filters.clear && some > 0 && <Button onClick={filters.clear}>Clear filters</Button>}>{some ? "" : "Score a list, or show today's GoDaddy auctions."}</Empty>} />
        </ListPanel></>}
    </>
  );
}

function Feed({ onShow }: { onShow: () => Promise<void> }) {
  const { data } = useData("/api/feed", (d) => (d?.state.running ? 3000 : 60_000)), c = data?.config, st = data?.state ?? {}, [d, set] = useDraft<any>(c), account = useAccount();
  if (!d) return null;
  const save = async (x: any = {}) => { await api("/api/feed", { method: "PUT", body: { ...d, ...x, watch_registrar: account(d.watch_registrar) } }); await refresh("/api/feed"); };
  return (
    <Section title="GoDaddy expired auctions" sub="Downloads GoDaddy's public list of more than a million auctions, scores it and keeps the best. No account needed."
      action={<div className="flex gap-2"><Button disabled={!st.kept} onClick={onShow}>Show today's list</Button><Button variant="primary" busy={st.running} onClick={async () => { await save(); await api("/api/feed/run", { method: "POST" }); toast("Downloading today's list…"); await refresh("/api/feed"); }}>{!st.running && <Play className="size-3.5 fill-current" />}{st.running ? "Running" : "Run now"}</Button></div>}>
      <div className="space-y-5">
        <RunLine daily st={st} working={st.progress || "Downloading GoDaddy's list, about 85 MB."} idle="Not run yet." done={<>Scored {int(st.total)} names, {int(st.kept)} at {c.min_score}+{st.watched ? `, ${st.watched} added to Auto-register` : ""}.</>} />
        <SwitchRow title="Run every day" checked={d.enabled} onChange={async (enabled) => { await save({ enabled }); set({ enabled }); }}>{d.enabled ? `Runs at ${String(d.hour_utc).padStart(2, "0")}:00 UTC` : "Off"}</SwitchRow>
        <div className="grid gap-4 md:grid-cols-2"><NumFields d={d} set={set} rows={[{ k: "hour_utc", label: "Run at (UTC hour)", max: 23 }, { k: "min_score", label: "Keep names scoring from" }, { k: "top", label: "Keep at most", min: 1, max: 5000 }]} />
          <div className="flex flex-col gap-3 md:pt-6"><Tick checked={d.email} onChange={(email) => set({ email })}>Email me the list</Tick><Tick checked={d.auto_watch} onChange={(auto_watch) => set({ auto_watch })}>Add them to Auto-register, in case they go unsold and drop</Tick>
            {d.auto_watch && <Field label="Using"><AccountSelect value={d.watch_registrar} onChange={(watch_registrar) => set({ watch_registrar })} /></Field>}</div></div>
        <Button onClick={async () => { await save(); toast.success("Settings saved"); }}>Save settings</Button>
      </div>
    </Section>
  );
}

function DataTab({ cfg }: { cfg: any }) {
  const [min, setMin] = useState<number | "">(cfg.min_score), has = cfg.sales?.keywords || cfg.sales?.extensions, nb = cfg.namebio, again = () => refresh("/api/score/settings");
  return (
    <div className="grid items-start gap-4 lg:grid-cols-2">
      <Section title="Auto-buy limit">
        <SwitchRow title="Only register good names" checked={cfg.gate} onChange={async (gate) => { await api("/api/score/settings", { method: "PUT", body: { gate } }); await again(); }}>Automatic registration skips names under the minimum. Each watch can set its own.</SwitchRow>
        <SwitchRow title="Count the bonus for other extensions" checked={cfg.count_bonus !== false} onChange={async (count_bonus) => { await api("/api/score/settings", { method: "PUT", body: { count_bonus } }); await again(); await refresh("/api/score/minimum"); }}>Up to 12 points when others already use the name in another extension. The score itself stays the same.</SwitchRow>
        <div className="mt-5 flex items-end gap-2"><Field label="Minimum score to buy without you" className="flex-1"><Input type="number" min={0} max={100} value={min} onChange={(e) => setMin(e.target.value === "" ? "" : +e.target.value)} /></Field><Button disabled={min === "" || min === cfg.min_score} onClick={async () => { await api("/api/score/settings", { method: "PUT", body: { min_score: min } }); await again(); toast.success(`Auto-buy minimum is now ${min}`); }}>Save</Button></div>
        <MinimumGuide className="mt-5" value={min} onPick={setMin} />
      </Section>
      <Section title="Real sales statistics" sub="Every word in a name is scored on what names with that word sold for.">
        <div className="space-y-4">
          {has ? <div className="grid grid-cols-2 gap-4"><div><div className="text-xs text-ink-3">Keywords</div><div className="num text-xl font-semibold">{int(cfg.sales.keywords)}</div></div><div><div className="text-xs text-ink-3">Extensions</div><div className="num text-xl font-semibold">{int(cfg.sales.extensions)}</div></div></div> : <p className="text-ink-2">Nothing loaded yet.</p>}
          <p className="text-ink-2">{nb?.enabled ? "Updated daily" : "Daily updates are off"}. Sales data: <a href="https://namebio.com" target="_blank" rel="noopener noreferrer" className="font-medium text-ink underline decoration-line-strong underline-offset-2">NameBio.com</a>{nb?.updated ? `, last fetched ${nb.updated.slice(0, 10)}` : ""}{nb?.message && <span className="mt-1 block text-bad">{nb.message}</span>}</p>
          <div className="flex flex-wrap gap-2"><Button variant="primary" onClick={async () => { await api("/api/score/sales/namebio", { method: "POST" }); await again(); toast.success("Sales statistics updated"); }}>Update from NameBio</Button>
            <FileButton accept=".csv" multiple onFiles={async (files) => { for (const x of files) { const r = await api("/api/score/sales", { method: "POST", body: { b64: await fileB64(x) } }); toast.success(`Imported ${int(r.rows)} ${r.kind} from ${x.name}`); } await again(); }}><Upload className="size-4" />Import CSV</FileButton>
            {!!has && <Button variant="ghost" onClick={async () => { if (await confirm({ title: "Remove the sales statistics?", body: "Scores stop using real sales, and the daily download is switched off.", action: "Remove statistics", danger: true })) { await api("/api/score/sales", { method: "DELETE" }); await again(); } }}>Remove</Button>}</div>
        </div>
      </Section>
      <Section title="Numbers from other tools" sub="Import a CSV with a domain column and any of: backlinks, referring domains, search volume, CPC, Wayback year, snapshots, comps, TLD count, traffic, appraisal, end users, DA/DR, last sale, backorders, spam score, blacklisted, trademark." className="lg:col-span-2">
        <FileButton accept=".csv,.tsv,.txt" onFiles={async ([x]) => { const r = await api("/api/score/metrics", { method: "POST", body: { b64: await fileB64(x) } }); toast.success(`Imported numbers for ${int(r.imported)} names. Score the list again to use them.`); }}><Upload className="size-4" />Import CSV</FileButton>
      </Section>
    </div>
  );
}
