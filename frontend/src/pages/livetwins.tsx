import { ChevronDown, Globe, Search, Square } from "lucide-react";
import { useMemo } from "react";
import { toast } from "sonner";
import { PageHead } from "@/shell";
import { api, refresh, useData } from "@/lib/api";
import { isFree } from "@/lib/buy";
import { useFilters } from "@/lib/store";
import { ago, csvOf, day, dropDay, int } from "@/lib/util";
import { Button, Empty, Panel, Popover, SearchBox, Select, Tabs, Tick, Tip, Working } from "@/ui/controls";
import { DomainName, Ends, rank, ScoreBadge } from "@/ui/domain";
import { CsvButton, ListPanel, NumFilter, useAccount } from "@/ui/list";
import { priceCol } from "@/ui/price";
import { BuyActions, registerCol } from "@/ui/register";
import { type Col, DataTable, useSelection, useSorted } from "@/ui/table";

const START = { own: ["com"], live: ["org", "net", "io", "ai", "app"], every: true, min_score: 50, most: 10000, kinds: [] as string[], q: "" };
/** The extensions with the most sales in the year to December 2026 (without .top and .si, as asked), and .app. */
const FIRST = ["com", "org", "net", "ai", "co", "io", "cc", "vip", "de", "info", "xyz", "app"];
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

export default function LiveTwins() {
  const { data } = useData("/api/livetwins", (d) => (d?.state.running ? 2000 : 60_000)), [f, set] = useFilters("livetwins", START), sel = useSelection(), acct = useAccount()("auto");
  const st = data?.state ?? {}, rows: any[] = st.rows ?? [], used = st.used, free = rows.some(isFree);
  const { q, ...ask } = f, most = data?.ticks ?? 12, needs = f.live.filter((t) => f.own.length !== 1 || t !== f.own[0]);
  const wrong = !needs.length ? "Tick at least one other extension that needs a live website." : f.live.length > most ? `Tick at most ${most} extensions that need a live website.` : "";
  const changed = used && Object.keys(ask).some((k) => JSON.stringify([(ask as any)[k]].flat().sort()) !== JSON.stringify([used[k]].flat().sort()));
  const run = async () => { await api("/api/livetwins/run", { method: "POST", body: ask }); sel.clear(); await refresh("/api/livetwins"); };
  const stop = async () => { await api("/api/livetwins/stop", { method: "POST" }); toast("Stopping. What was found stays."); };
  const cols: Col[] = useMemo(() => [
    { id: "domain", head: "Domain", w: "minmax(190px,2fr)", sort: (r) => r.domain, cell: (r) => <DomainName name={r.domain} link={r.link} /> },
    { id: "live", head: "Live websites", tip: "The same name with these extensions is a website. Press one to open it", w: "minmax(250px,1.4fr)", first: -1, sort: (r) => r.live.length, cell: (r) => <Sites r={r} /> },
    { id: "score", head: "Score", w: "112px", first: -1, sort: rank, cell: (r) => <ScoreBadge score={r.score} domain={r.domain} row={r} /> },
    priceCol,
    { id: "kind", head: "Status", w: "130px", sort: (r) => r.kind, cell: (r) => <span className={isFree(r) ? "text-ok" : "text-ink-2"}>{r.kind === "dropped" && !isFree(r) ? "Dropped" : STATUS[r.kind]}</span> },
    { id: "list", head: "Found in", w: "150px", dim: true, sort: (r) => r.list, cell: (r) => r.list },
    { id: "price", head: "Price", w: "84px", sort: (r) => (r.price ? +String(r.price).replace(/[^\d.]/g, "") : null), cell: (r) => <span className="num text-ink-2">{r.price ?? "–"}</span> },
    { id: "when", head: "Drops / ends (UTC)", w: "176px", sort: (r) => r.ends || r.drops || null, cell: (r) => (r.ends ? <Ends at={r.ends} /> : <span className="num text-ink-2">{r.drops && !isFree(r) ? dropDay(day(r.drops)) : "–"}</span>) },
    ...registerCol(free ? [{ status: "available" }] : [], acct)], [free, acct]);
  const shown = useMemo(() => rows.filter((r) => !q || r.domain.includes(q)), [data, q]), sorted = useSorted("livetwins", cols, shown); // eslint-disable-line
  const what = used && `${used.own.length ? dots(used.own) : "Any extension"}, live in ${used.live.length > 1 ? (used.every ? "all of " : "any of ") : ""}${dots(used.live)}`;
  return (
    <>
      <PageHead title="Live Twins" sub="Names you can get whose twins, the same name with other extensions, are live websites. Every list is searched.">
        {st.running ? <Button onClick={stop}><Square className="size-3.5 fill-current" />Stop</Button> : <Button variant="primary" disabled={!data || !!wrong} onClick={run}><Search className="size-4" />Find names</Button>}
      </PageHead>
      <Panel className="space-y-5 p-6">
        <div className="grid gap-x-8 gap-y-5 lg:grid-cols-2">
          <div><div className="mb-2.5 font-medium">Names ending in <span className="font-normal text-ink-3">{f.own.length ? "" : "any extension"}</span></div><Extensions label="Names ending in" all={data?.exts ?? []} on={f.own} set={(own) => set({ own })} /></div>
          <div><div className="mb-2.5 font-medium">Must have a live website in</div><Extensions label="Must have a live website in" all={data?.exts ?? []} on={f.live} set={(live) => set({ live })} />
            <p className="mt-2.5 text-xs text-ink-3">A name's own extension is left out, so .com and .net can both be ticked on both sides.</p></div>
        </div>
        <div className="flex flex-wrap items-center gap-x-5 gap-y-3">
          <Tabs value={f.every ? "all" : "any"} onChange={(v) => set({ every: v === "all" })} options={[["all", "Live in all of them"], ["any", "Live in any of them"]]} />
          <NumFilter label="Score from" value={f.min_score} onChange={(min_score) => set({ min_score })} />
          <Select plain size="sm" prefix="Check the best" value={String(f.most)} onChange={(v) => set({ most: +v })} options={[2000, 10000, 50000, 100000].map((n) => [String(n), `${int(n)} names`])} />
          {Object.entries<string>(data?.kinds ?? {}).map(([k, l]) => <Tick key={k} checked={!f.kinds.length || f.kinds.includes(k)} onChange={() => { const now = flip(f.kinds.length ? f.kinds : Object.keys(data.kinds), k); set({ kinds: now.length === Object.keys(data.kinds).length ? [] : now }); }}>{l}</Tick>)}
        </div>
        {wrong && <p className="text-warn">{wrong}</p>}
      </Panel>
      <ListPanel selection={sel} actions={<BuyActions sel={sel} rows={rows} account={acct} />}
        status={data && <div className="space-y-1.5 text-ink-2">
          {st.running ? <><div>{st.progress || <>Checked <span className="num">{int(st.done)}</span> of <span className="num">{int(st.total)}</span> names. The ones that fit appear below as they are found.</>}</div><Working /></>
            : !st.finished ? <div>Tick the extensions and press Find names.</div>
            : !st.ok ? <div className="text-bad">The search {ago(st.finished)} failed: {st.message}.</div>
            : <div>{what}. {st.stopped ? "Stopped" : "Checked"} {ago(st.finished)}: {int(st.done)} of {int(st.total)} names{st.silent ? `, ${int(st.silent)} without an answer` : ""}.{st.full ? " The list is full, so tick more extensions to narrow it down." : ""}{!st.total ? " No name on your lists fits. Run the lists first, or lower the score." : ""}</div>}
          {!st.running && st.ok && changed && <div className="text-warn">You changed the choices. Press Find names to use them.</div>}</div>}
        toolbar={<><SearchBox value={q} onChange={(v) => set({ q: v })} /><div className="ml-auto flex items-center gap-1"><span className="num mr-1 text-ink-3">{int(shown.length)} shown</span>
          <CsvButton onClick={() => csvOf("live-twins.csv", ["domain", "live", "score", "kind", "price", "drops", "ends", "list", "link"], sorted.map((r) => ({ ...r, live: r.live.map((s: any) => s.tld).join(" ") })))} /></div></>}>
        <DataTable loading={!data} id="livetwins" className="flex-1" cols={cols} rows={shown} rowKey={(r) => r.domain} selection={sel}
          empty={<Empty icon={Globe} title={st.running ? "Nothing found yet" : rows.length ? "No names match" : st.finished ? "No live twins found" : "No search yet"}>{st.running ? "The best names are checked first." : rows.length ? "Look for something else." : st.finished ? "Few names are live in many extensions at once. Tick fewer, choose any of them, or check more names." : "DropCatch looks through every list for names that others already use."}</Empty>} />
      </ListPanel>
    </>);
}
