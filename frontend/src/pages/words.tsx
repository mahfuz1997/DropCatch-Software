import { BookOpenText } from "lucide-react";
import { useMemo, useState } from "react";
import { PageHead } from "@/shell";
import { useData } from "@/lib/api";
import { useFilters } from "@/lib/store";
import { csvOf, DROPPING, int, uniq } from "@/lib/util";
import { Button, Empty, SearchBox, Select, Stats, Tabs, Tick, type Opt } from "@/ui/controls";
import { DomainName, Ends, ScoreBadge, Status, TldCount, ValueBadge, rank } from "@/ui/domain";
import { ClearFilters, ConfigButton, CsvButton, ListPanel, NumFilter, PriceFilters, useAccount } from "@/ui/list";
import { type Col, DataTable, useSelection, useSorted } from "@/ui/table";
import { ANY_ESTIMATE, priceCol, usePriced } from "@/ui/price";
import { DateFilter, EndedTick, useDates, useLive } from "@/ui/dates";
import { BuyActions, registerCol } from "@/ui/register";
import { FIND_STATUS, paidUpTo, PASTE_STATUS, PasteBox, ScanButton, ScanConfig, scanLine, where } from "./finder";

export default function Words() {
  const { data } = useData("/api/words?rows=true", (d) => (d && (d.state.find.running || d.state.paste?.running) ? 2500 : 60_000));
  const [f, set, filters] = useFilters("words", { view: "find", st: "", lang: "", wk: "", minwv: 0, min: 0, q: "", infl: false, all: false, pst: "", pq: "", day: "", pday: "", maxp: 0, ...ANY_ESTIMATE, ended: false }, ["view", "pst", "pq", "pday", "all"]);
  const [open, setOpen] = useState(false), sel = useSelection(), acct = useAccount()("auto"), langs = data?.langs ?? {};
  const find = data?.state.find ?? {}, paste = data?.state.paste ?? {}, saved = useMemo(() => find.rows ?? [], [data]), prow: any[] = useMemo(() => paste.rows ?? [], [data]), [rows, over] = useLive<any>(saved, f.ended), base = rows.filter((x) => f.infl || !x.inflected);
  const ok = (x: any) => (f.infl || !x.inflected) && (!f.lang || x.lang === f.lang) && (!f.wk || x.wkind === f.wk);
  const form = { infl: f.infl, ended: f.ended }; // the tiles count with or without these, as ticked
  const at = (r: any) => r.drop || r.ends, dates = useDates(f.day, rows, at), pdates = useDates(f.pday, prow, at);
  const [priced, waiting] = usePriced(f, rows), [ppriced, pwaiting] = usePriced(f, prow);
  const shown = useMemo(() => rows.filter((x) => dates.test(x) && priced(x) && paidUpTo(x, f.maxp) && ok(x) && x.score >= f.min && (x.wv ?? 0) >= f.minwv && (!f.q || x.domain.includes(f.q)) && (!f.st || (f.st === "dropping" ? DROPPING.includes(x.status) : x.status === f.st))), [rows, f, dates, priced]); // eslint-disable-line
  const pshown = useMemo(() => prow.filter((x) => pdates.test(x) && ppriced(x) && (x.word ? ok(x) : f.all) && (!f.pst || x.status === f.pst) && (!f.pq || x.domain.includes(f.pq))), [prow, f, pdates, ppriced]); // eslint-disable-line
  const cols0: Col[] = [
    { id: "domain", head: "Domain", w: "minmax(200px,2fr)", sort: (r) => r.domain, cell: (r) => <DomainName name={r.domain} link={r.link} /> },
    { id: "wv", head: "Word value", tip: "One word over two, English, how common the words are, length and extension", w: "116px", sort: (r) => r.wv ?? null, first: -1, cell: (r) => <ValueBadge v={r.word ? r.wv : null} /> },
    { id: "score", head: "Score", w: "112px", sort: rank, first: -1, cell: (r) => <ScoreBadge score={r.score} domain={r.domain} row={r} /> },
    priceCol,
    { id: "word", head: "Word", w: "minmax(200px,1.6fr)", sort: (r) => r.word || null, cell: (r) => r.word ? <span>{r.word} <span className="text-xs text-ink-3">{langs[r.lang] || r.lang}, {r.wkind}{r.inflected ? ", word form" : ""}</span></span> : <span className="text-ink-3">Not a dictionary word</span> },
    { id: "status", head: "Status", w: "128px", sort: (r) => r.status, cell: (r) => <Status s={r.status} /> },
    { id: "drop", head: "Drops / ends (UTC)", w: "176px", sort: (r) => r.drop || r.ends || null, cell: (r) => <Ends at={r.drop || r.ends} /> },
    { id: "length", head: "Length", w: "78px", sort: (r) => r.domain.split(".")[0].length, cell: (r) => <span className="num text-ink-2">{r.domain.split(".")[0].length}</span> },
  ];
  const cols: Col[] = [...cols0.slice(0, 5), { id: "where", head: "Where", w: "160px", dim: true, sort: (r) => r.kind, cell: where }, ...cols0.slice(5), { id: "tlds", head: "TLDs", w: "76px", sort: (r) => r.tlds ?? null, first: -1, cell: (r) => <TldCount r={r} /> }, ...registerCol(shown, acct)];
  const sorted = useSorted("words", cols, shown), psorted = useSorted("words-paste", cols0, pshown);
  const actions = <BuyActions sel={sel} rows={f.view === "paste" ? prow : rows} account={acct} />;
  const common = (list: any[]) => <>
    <Select size="sm" prefix="Language" value={f.lang} onChange={(lang) => set({ lang })} options={[["", "All"], ...uniq(list.map((x) => x.lang)).map((k) => [k, langs[k] || k] as Opt)]} />
    <Select size="sm" prefix="Words" value={f.wk} onChange={(wk) => set({ wk })} options={[["", "One or two"], ["one word", "One word"], ["two words", "Two words"]]} />
    <Tick checked={f.infl} onChange={(infl) => set({ infl })} tip="gardens, wedding (wed), baked (bake): word forms rather than dictionary entries">Plurals, -ing and -ed forms</Tick></>;
  return (
    <>
      <PageHead title="Dictionary words" sub="Expired names that are one real word (Harbor.com) or two joined (BlueFox.com), ranked by word value.">
        {f.view === "find" && <><ConfigButton on={!!data?.config.enabled} onClick={() => setOpen(true)} /><ScanButton kind="words" running={find.running} /></>}
      </PageHead>
      <div><Tabs className="inline-flex" value={f.view} onChange={(view) => { set({ view }); sel.clear(); }} options={[["find", "Found today", base.length], ["paste", "Paste a list"]]} /></div>
      {f.view !== "paste" && <>
        <Stats loading={!data} items={[{ label: "Found in today's lists", value: base.length, ...filters.tile(form, sel.clear) }, { label: "One word", value: base.filter((x) => x.wkind === "one word").length, ...filters.tile({ ...form, wk: "one word" }, sel.clear) }, { label: "Two words", value: base.filter((x) => x.wkind === "two words").length, ...filters.tile({ ...form, wk: "two words" }, sel.clear) }, { label: "Free now", value: base.filter((x) => x.status === "available").length, tone: "ok", ...filters.tile({ ...form, st: "available" }, sel.clear) }, { label: "Dropping soon", value: base.filter((x) => DROPPING.includes(x.status)).length, ...filters.tile({ ...form, st: "dropping" }, sel.clear) }]} />
        <ListPanel selection={sel} actions={actions} status={data && scanLine(find, "dictionary words")} toolbar={<>
          <SearchBox value={f.q} onChange={(q) => set({ q })} />
          <Select size="sm" prefix="Status" value={f.st} onChange={(st) => set({ st })} options={FIND_STATUS} />
          <DateFilter label="Drops or ends" dates={dates} onChange={(day) => { set({ day }); sel.clear(); }} />
          <NumFilter label="Word value from" value={f.minwv} onChange={(minwv) => set({ minwv })} /><NumFilter label="Score from" value={f.min} onChange={(min) => set({ min })} />
          <PriceFilters f={f} set={set} />
          {common(rows)}
          <NumFilter label="Price up to $" value={f.maxp} onChange={(maxp) => set({ maxp })} max={1e6} placeholder="any" />
          <EndedTick n={over} on={f.ended} set={(ended) => set({ ended })} />
          <ClearFilters of={filters} then={sel.clear} />
          <div className="ml-auto flex items-center gap-1"><span className="num mr-1 text-ink-3">{int(shown.length)} shown</span><CsvButton onClick={() => csvOf("dictionary-word-names.csv", ["domain", "wv", "score", "word", "lang", "wkind", "inflected", "kind", "source", "price", "status", "drop", "ends", "link"], sorted)} /></div></>}>
          <DataTable loading={!data || waiting} id="words" className="flex-1" cols={cols} rows={shown} rowKey={(r) => r.domain} selection={sel} empty={<Empty icon={BookOpenText} title={rows.length ? "No names match" : "No names yet"} action={!rows.length ? <ScanButton kind="words" running={find.running} /> : <Button onClick={filters.clear ?? undefined}>Clear filters</Button>}>{rows.length ? "Loosen the filters to see more." : "Scan today's drop lists, closeouts and auctions for dictionary words."}</Empty>} />
        </ListPanel></>}
      {f.view === "paste" && data && <>
        <PasteBox key={paste.finished ?? "new"} kind="words" p={paste} found="dictionary words" checkTop={data.config.check_top} placeholder={"harbor.com\nbluefox.com\ncasabonita.com"} hint="One name a line, or the first column of a CSV. A name without an extension is read as .com." />
        {prow.length > 0 && <ListPanel selection={sel} actions={actions} toolbar={<>
          <SearchBox value={f.pq} onChange={(pq) => set({ pq })} /><Select size="sm" prefix="Status" value={f.pst} onChange={(pst) => set({ pst })} options={PASTE_STATUS} /><DateFilter label="Drops" dates={pdates} onChange={(pday) => { set({ pday }); sel.clear(); }} />{common(prow.filter((x) => x.word))}
          <Tick checked={f.all} onChange={(all) => set({ all })}>Other names too</Tick>
          <PriceFilters f={f} set={set} />
          <div className="ml-auto flex items-center gap-1"><span className="num mr-1 text-ink-3">{int(pshown.length)} shown</span><CsvButton onClick={() => csvOf("pasted-words.csv", ["domain", "wv", "score", "word", "lang", "wkind", "inflected", "status", "drop"], psorted)} /></div></>}>
          <DataTable loading={pwaiting} id="words-paste" className="flex-1" cols={[...cols0, ...registerCol(pshown, acct)]} rows={pshown} rowKey={(r) => r.domain} selection={sel} empty={<Empty icon={BookOpenText} title="No names match">Loosen the filters, or show other names too.</Empty>} />
        </ListPanel>}</>}
      <ScanConfig kind="words" open={open} onClose={() => setOpen(false)} data={data} extra={(d, s) => (
        <div className="flex flex-col gap-2.5"><div className="font-medium">Languages</div>
          {Object.entries<any>(data.lists.languages).map(([k, x]) => <div key={k} className="flex justify-between gap-3"><Tick checked={!!d.langs[k]} onChange={(on) => s({ langs: { ...d.langs, [k]: on } })}>{x.name}</Tick><span className="num text-xs text-ink-3">{int(x.words)} words, {int(x.base)} base forms</span></div>)}
          <Tick checked={d.two_words} onChange={(two_words) => s({ two_words })}>Also find two words joined (BlueFox, SmartLane)</Tick>
          <p className="text-xs text-ink-3">English comes from a dictionary (WordNet). The other languages use common-word lists, so a few names and loan words get through.</p></div>)} />
    </>
  );
}
