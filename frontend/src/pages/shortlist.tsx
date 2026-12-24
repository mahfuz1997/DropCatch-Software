import { Plus, Star } from "lucide-react";
import { useMemo, useState } from "react";
import { toast } from "sonner";
import { PageHead } from "@/shell";
import { api, refresh, useData } from "@/lib/api";
import { useFilters } from "@/lib/store";
import { ago, int, dropDay, day, statusOf } from "@/lib/util";
import { Tabs, Button, Empty, Field, Panel, SearchBox, Section, Sheet, Textarea } from "@/ui/controls";
import { DomainName, rank, ScoreBadge, Tag } from "@/ui/domain";
import { ClearFilters, Found, PriceFilters, useAccount, useNames } from "@/ui/list";
import { ANY_ESTIMATE, priceCol, usePriced, worthCol } from "@/ui/price";
import { showNames } from "@/ui/hide";
import { loadStars, star } from "@/ui/star";
import { type Col, DataTable, SelectionBar, useSelection } from "@/ui/table";
import { watchDrops } from "./drops";

const where = (r: any) => r.owned ? ["owned", statusOf(r.owned)[0]] : r.ordered ? ["ordered", "Backordered"] : r.watch ? ["watch", r.mode === "auto" ? "On auto-register" : "Watching"] : r.listed ? ["list", statusOf(r.listed)[0]] : ["", "–"];
export default function Shortlist() {
  const { data } = useData("/api/shortlist", 60_000), [f, set, filters] = useFilters("shortlist", { q: "", tab: "stars", ...ANY_ESTIMATE }, ["tab"]), sel = useSelection(), acct = useAccount()("auto"), [note, setNote] = useState<any>(null), [adding, setAdding] = useState(false);
  const rows: any[] = data?.rows ?? [], [priced, waiting] = usePriced(f, rows), q = f.q.toLowerCase(), shown = useMemo(() => rows.filter((r) => priced(r) && (!q || `${r.domain} ${r.note}`.toLowerCase().includes(q))), [data, q, priced]), t = data?.taste; // eslint-disable-line
  const cols: Col[] = [
    { id: "domain", head: "Domain", w: "minmax(220px,1.4fr)", sort: (r) => r.domain, cell: (r) => <DomainName name={r.domain} /> },
    { id: "score", head: "Score", w: "112px", first: -1, sort: rank, cell: (r) => <ScoreBadge score={r.score} domain={r.domain} row={r} /> },
    priceCol, worthCol(),
    { id: "where", head: "Status", w: "140px", sort: (r) => where(r)[1], cell: (r) => { const [k, l] = where(r); return k === "owned" ? <Tag tone="ok">{l}</Tag> : k === "watch" || k === "ordered" ? <Tag tone="info">{l}</Tag> : <span className="text-ink-2">{l}</span>; } },
    { id: "drops", head: "Drops", w: "110px", sort: (r) => r.drops ?? null, cell: (r) => <span className="num text-ink-2">{r.drops && day(r.drops) >= new Date().toISOString().slice(0, 10) ? dropDay(day(r.drops)) : "–"}</span> },
    { id: "note", head: "Note", w: "minmax(180px,1.4fr)", sort: (r) => r.note || null, cell: (r) => <button type="button" className="block w-full truncate rounded-md py-1 text-left text-ink-2 hover:text-ink" onClick={() => setNote(r)}>{r.note || <span className="text-ink-3">Add a note</span>}</button> },
    { id: "added", head: "Starred", w: "96px", first: -1, sort: (r) => r.added_at, cell: (r) => <span className="num text-ink-3">{ago(r.added_at)}</span> },
  ];
  const { data: hid } = useData("/api/rejected"), gone: any[] = (hid?.rows ?? []).filter((r: any) => !q || r.domain.includes(q)), tabs = <Tabs className="inline-flex" value={f.tab} onChange={(tab) => { set({ tab }); sel.clear(); }} options={[["stars", "Starred", rows.length], ["hidden", "Hidden", hid?.rows.length]]} />;
  if (f.tab === "hidden") return (
    <>
      <PageHead title="Shortlist" sub="Names you hid. They stay off every list, and DropCatch never buys them by itself." />
      <Panel className="flex h-0 min-h-[26rem] grow basis-0 flex-col overflow-hidden"><div className="flex flex-wrap items-center gap-3 border-b border-line px-6 py-4">{tabs}<SearchBox value={f.q} onChange={(q) => set({ q })} />{gone.length > 0 && <span className="ml-auto text-ink-3">{int(gone.length)} hidden</span>}</div>
        <DataTable loading={!hid} id="hidden" className="flex-1" rows={gone} rowKey={(r) => r.domain} cols={[{ id: "domain", head: "Domain", w: "minmax(220px,2fr)", sort: (r) => r.domain, cell: (r) => <span className="domain-name truncate font-medium select-text">{r.domain}</span> }, { id: "score", head: "Score", w: "112px", first: -1, sort: rank, cell: (r) => <ScoreBadge score={r.score} domain={r.domain} /> }, { id: "type", head: "Type", w: "minmax(120px,1fr)", dim: true, sort: (r) => r.type, cell: (r) => r.type }, { id: "at", head: "Hidden", w: "110px", first: -1, sort: (r) => r.at, cell: (r) => <span className="num text-ink-3">{ago(r.at)}</span> }, { id: "act", head: "", w: "120px", right: true, cell: (r) => <Button size="sm" onClick={() => showNames([r.domain])}>Show again</Button> }]} empty={<Empty icon={Star} title={hid?.rows.length ? "No names match" : "Nothing hidden"}>{hid?.rows.length ? "" : "Point at a name on any list and press the crossed-out eye to leave it out everywhere."}</Empty>} /></Panel>
    </>);
  return (
    <>
      <PageHead title="Shortlist" sub="The names you starred on any list. Tick two to five of them to compare."><Button onClick={() => setAdding(true)}><Plus className="size-4" />Add names</Button></PageHead>
      {t?.likes.length > 0 && <Section title="What you go for" sub="Names like the ones you starred or bought get a small mark beside their score. It only adds, and automatic buying doesn't count it."><div className="flex flex-wrap gap-2">{t.likes.map((l: any) => <Tag key={l.what}>{l.what} <span className="num ml-1.5 text-ok">+{l.points}</span></Tag>)}</div></Section>}
      <Panel className="flex h-0 min-h-[26rem] grow basis-0 flex-col overflow-hidden">
        <div className="flex flex-wrap items-center gap-3 border-b border-line px-6 py-4">{tabs}<SearchBox value={f.q} onChange={(q) => set({ q })} placeholder="Filter names and notes" /><PriceFilters f={f} set={set} /><ClearFilters of={filters} then={sel.clear} />{t && t.on && t.names < t.need && <span className="text-ink-3">Star {t.need - t.names} more and DropCatch starts to mark names like them.</span>}</div>
        <DataTable loading={!data || waiting} id="shortlist" className="flex-1" cols={cols} rows={shown} rowKey={(r) => r.domain} selection={sel} empty={<Empty icon={Star} title={rows.length ? "No names match" : "Nothing starred yet"} action={rows.length > 0 && <Button onClick={filters.clear ?? undefined}>Clear filters</Button>}>{rows.length ? "" : "Point at a name on any list and press the star beside it."}</Empty>} />
      </Panel>
      <SelectionBar selection={sel}><Button size="sm" variant="primary" onClick={async () => { await watchDrops([...sel.sel], acct); sel.clear(); await refresh("/api/shortlist"); }}>Watch</Button><Button size="sm" onClick={async () => { await star([...sel.sel], false); sel.clear(); }}>Remove</Button></SelectionBar>
      <Sheet open={!!note} onClose={() => setNote(null)} title={note?.domain}>{note && <Note key={note.domain} r={note} close={() => setNote(null)} />}</Sheet>
      <Sheet open={adding} onClose={() => setAdding(false)} title="Add to the shortlist">{adding && <Add close={() => setAdding(false)} />}</Sheet>
    </>);
}
function Note({ r, close }: { r: any; close: () => void }) {
  const [text, setText] = useState(r.note);
  return <div className="space-y-4"><Field label="Note"><Textarea autoFocus className="min-h-40 font-sans" value={text} onChange={(e) => setText(e.target.value)} /></Field><div className="flex justify-end gap-2"><Button onClick={close}>Cancel</Button><Button variant="primary" onClick={async () => { await api(`/api/shortlist/${r.domain}`, { method: "PATCH", body: { note: text } }); await refresh("/api/shortlist"); close(); }}>Save</Button></div></div>;
}
function Add({ close }: { close: () => void }) {
  const [text, setText] = useState(""), found = useNames(text);
  return <div className="space-y-4"><div><Field label="Names"><Textarea className="min-h-48" value={text} onChange={(e) => setText(e.target.value)} /></Field><Found of={found} /></div><div className="flex justify-end gap-2"><Button onClick={close}>Cancel</Button><Button variant="primary" disabled={!found.total || found.busy} onClick={async () => { const r = await api("/api/shortlist", { method: "POST", body: { domains: text } }); await loadStars(); await refresh("/api/shortlist"); toast.success(`${r.added} added`); close(); }}>Add</Button></div></div>;
}
