import { CaseSensitive, Sparkles } from "lucide-react";
import { useMemo, useState } from "react";
import { PageHead } from "@/shell";
import { useData } from "@/lib/api";
import { useFilters } from "@/lib/store";
import { csvOf, DROPPING, int, tldOf, uniq } from "@/lib/util";
import { Button, Empty, SearchBox, Select, Stats, Tick, type Opt } from "@/ui/controls";
import { DomainName, Ends, ScoreBadge, Status, TldCount, ValueBadge, rank } from "@/ui/domain";
import { ClearFilters, ConfigButton, CsvButton, ListPanel, NumFilter, PriceFilters, useAccount } from "@/ui/list";
import { type Col, DataTable, useSelection, useSorted } from "@/ui/table";
import { ANY_ESTIMATE, priceCol, usePriced } from "@/ui/price";
import { DateFilter, EndedTick, useDates, useLive } from "@/ui/dates";
import { watchDrops } from "./drops";
import { FIND_STATUS, paidUpTo, ScanButton, ScanConfig, scanLine, where } from "./finder";

const KINDS = {
  short: { title: "Short names", sub: "Names of 2 or 3 letters, 4 letters, or numbers from today's lists. The value looks at the letters, the pattern and the extension.", v: "sv", head: "Name value", tip: "Fewer characters, letters people like, patterns that can be said, lucky numbers, and .com over other extensions", what: "short names", icon: CaseSensitive },
  brands: { title: "Brand names", sub: "Made-up names that are easy to say, such as Fallora or Rendris: no dictionary words, no odd letter groups.", v: "bv", head: "Brand value", tip: "How easily it is said, two or three syllables, few letters, a familiar ending, and .com over other extensions", what: "brand names", icon: Sparkles },
} as const;
function Kind({ kind }: { kind: keyof typeof KINDS }) {
  const K = KINDS[kind], path = `/api/${kind}`, { data } = useData(`${path}?rows=true`, (d) => (d?.state.find.running ? 2500 : 60_000));
  const [f, set, filters] = useFilters(kind, { k: "", st: "", tld: "", minv: 0, min: 0, maxp: 0, ...ANY_ESTIMATE, q: "", day: "", ended: false });
  const [open, setOpen] = useState(false), sel = useSelection(), acct = useAccount()(""), kinds: Record<string, string> = data?.lists.kinds ?? {};
  const find = data?.state.find ?? {}, saved = useMemo(() => find.rows ?? [], [data]), [rows, over] = useLive<any>(saved, f.ended); // eslint-disable-line
  const at = (r: any) => r.drop || r.ends, dates = useDates(f.day, rows, at), [priced, waiting] = usePriced(f, rows);
  const shown = useMemo(() => rows.filter((x) => dates.test(x) && priced(x) && paidUpTo(x, f.maxp) && x.score >= f.min && x[K.v] >= f.minv && (!f.k || x.nkind === f.k) && (!f.tld || tldOf(x.domain) === f.tld) && (!f.q || x.domain.includes(f.q)) && (!f.st || (f.st === "dropping" ? DROPPING.includes(x.status) : x.status === f.st))), [rows, f, dates, priced]); // eslint-disable-line
  const cols: Col[] = [
    { id: "domain", head: "Domain", w: "minmax(210px,2fr)", sort: (r) => r.domain, cell: (r) => <DomainName name={r.domain} link={r.link} /> },
    { id: "v", head: K.head, tip: K.tip, w: "116px", sort: (r) => r[K.v], first: -1, cell: (r) => <ValueBadge v={r[K.v]} /> },
    { id: "score", head: "Score", w: "112px", sort: rank, first: -1, cell: (r) => <ScoreBadge score={r.score} domain={r.domain} row={r} /> },
    priceCol,
    kind === "short" ? { id: "kind", head: "Kind", w: "minmax(150px,1fr)", sort: (r) => r.short, cell: (r) => <span className="text-ink-2">{r.short[0].toUpperCase() + r.short.slice(1)}</span> }
      : { id: "kind", head: "Kind", w: "minmax(170px,1fr)", sort: (r) => r.nkind, cell: (r) => <span className="text-ink-2">{kinds[r.nkind] ?? r.nkind}, {r.syllables} syllables</span> },
    { id: "where", head: "Where", w: "160px", dim: true, sort: (r) => r.kind, cell: where },
    { id: "status", head: "Status", w: "128px", sort: (r) => r.status, cell: (r) => <Status s={r.status} /> },
    { id: "drop", head: "Drops / ends (UTC)", w: "176px", sort: (r) => at(r) || null, cell: (r) => <Ends at={at(r)} /> },
    { id: "tlds", head: "TLDs", w: "76px", sort: (r) => r.tlds ?? null, first: -1, cell: (r) => <TldCount r={r} /> },
  ];
  const sorted = useSorted(kind, cols, shown), n = (k: string) => rows.filter((r) => r.nkind === k).length;
  return (
    <>
      <PageHead title={K.title} sub={K.sub}><ConfigButton on={!!data?.config.enabled} onClick={() => setOpen(true)} /><ScanButton kind={kind} running={find.running} /></PageHead>
      <Stats loading={!data} items={[...Object.entries(kinds).map(([k, l]) => ({ label: l, value: n(k), ...filters.tile({ k, ended: f.ended }, sel.clear) })), { label: "Free now", value: rows.filter((x) => x.status === "available").length, tone: "ok" as const, ...filters.tile({ st: "available", ended: f.ended }, sel.clear) }]} />
      <ListPanel selection={sel} status={data && scanLine(find, K.what)} actions={<Button size="sm" variant="primary" onClick={async () => { await watchDrops([...sel.sel], acct); sel.clear(); }}>Watch</Button>} toolbar={<>
        <SearchBox value={f.q} onChange={(q) => set({ q })} />
        <Select size="sm" prefix="Kind" value={f.k} onChange={(k) => set({ k })} options={[["", "All"], ...Object.entries(kinds) as Opt[]]} />
        <Select size="sm" prefix="Status" value={f.st} onChange={(st) => set({ st })} options={FIND_STATUS} />
        <Select size="sm" prefix="Extension" value={f.tld} onChange={(tld) => set({ tld })} options={[["", "All"], ...uniq(rows.map((r) => tldOf(r.domain))).map((t) => [t, "." + t] as Opt)]} />
        <DateFilter label="Drops or ends" dates={dates} onChange={(day) => { set({ day }); sel.clear(); }} />
        <NumFilter label={`${K.head} from`} value={f.minv} onChange={(minv) => set({ minv })} /><NumFilter label="Score from" value={f.min} onChange={(min) => set({ min })} />
        <PriceFilters f={f} set={set} />
          <NumFilter label="Price up to $" value={f.maxp} onChange={(maxp) => set({ maxp })} max={1e6} placeholder="any" />
          <EndedTick n={over} on={f.ended} set={(ended) => set({ ended })} />
          <ClearFilters of={filters} then={sel.clear} />
        <div className="ml-auto flex items-center gap-1"><span className="num mr-1 text-ink-3">{int(shown.length)} shown</span><CsvButton onClick={() => csvOf(`${kind}-names.csv`, ["domain", K.v, "score", "nkind", "kind", "source", "price", "status", "drop", "ends", "link"], sorted)} /></div></>}>
        <DataTable loading={!data || waiting} id={kind} className="flex-1" cols={cols} rows={shown} rowKey={(r) => r.domain} selection={sel} empty={<Empty icon={K.icon} title={rows.length ? "No names match" : "No names yet"} action={!rows.length ? <ScanButton kind={kind} running={find.running} /> : <Button onClick={filters.clear ?? undefined}>Clear filters</Button>}>{rows.length ? "Loosen the filters to see more." : `Scan today's drop lists, closeouts and auctions for ${K.what}.`}</Empty>} />
      </ListPanel>
      <ScanConfig kind={kind} open={open} onClose={() => setOpen(false)} data={data} extra={(d, s) => <div className="flex flex-col gap-2.5"><div className="font-medium">Look for</div>{Object.entries(kinds).map(([k, l]) => <Tick key={k} checked={!!d.kinds[k]} onChange={(on) => s({ kinds: { ...d.kinds, [k]: on } })}>{l}</Tick>)}</div>} />
    </>
  );
}
export const Short = () => <Kind key="short" kind="short" />;
export const Brands = () => <Kind key="brands" kind="brands" />;
