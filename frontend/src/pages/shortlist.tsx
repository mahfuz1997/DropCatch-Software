import { Plus, Star } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { PageHead } from "@/shell";
import { api, refresh, useData } from "@/lib/api";
import { useFilters } from "@/lib/store";
import { isFree, watchNames } from "@/lib/buy";
import { ago, CLOSED, DROPPING, int, dropDay, day, statusOf } from "@/lib/util";
import { Tabs, Button, Empty, Field, Panel, SearchBox, Section, Sheet, Textarea } from "@/ui/controls";
import { DomainName, rank, ScoreBadge, Status, Tag } from "@/ui/domain";
import { ClearFilters, Found, PriceFilters, useAccount, useNames } from "@/ui/list";
import { ANY_ESTIMATE, priceCol, usePriced, worthCol } from "@/ui/price";
import { showNames } from "@/ui/hide";
import { tellStates } from "@/lib/lists";
import { loadStars, star } from "@/ui/star";
import { type Col, DataTable, SelectionBar, useSelection } from "@/ui/table";
import { BuyActions, RegisterButton } from "@/ui/register";

const watching = (r: any) => !!r.watch && r.watch !== "practiced" && (!CLOSED.includes(r.watch) || r.watch === "needs_attention");
/** What matters most about a name now, in this order: it is yours, it is free, something is done about it, where it stands. */
const where = (r: any): [kind: string, text: string] => r.owned === "owned" ? ["owned", "Owned"] : isFree(r) ? ["state", "Free now"] : r.ordered ? ["busy", "Backordered"] : watching(r) ? ["busy", r.mode === "auto" ? "On auto-register" : "Watching"]
  : r.state ? ["state", statusOf(r.state)[0]] : ["", r.owned ? statusOf(r.owned)[0] : "Not checked"];
/** Asks the registry about these names, or about every one whose state may have changed since it was asked. */
async function look(names?: string[]) {
  const { answered, states } = await api("/api/shortlist/check", { method: "POST", body: { domains: names } });
  if (answered) await refresh("/api/shortlist");
  return states as Record<string, string>;
}
export default function Shortlist() {
  const [asking, setAsking] = useState(false), { data } = useData("/api/shortlist", asking ? 2500 : 60_000), [f, set, filters] = useFilters("shortlist", { q: "", tab: "stars", ...ANY_ESTIMATE }, ["tab"]), sel = useSelection(), acct = useAccount()("auto"), [note, setNote] = useState<any>(null), [adding, setAdding] = useState(false);
  const rows: any[] = data?.rows ?? [], [priced, waiting] = usePriced(f, rows), q = f.q.toLowerCase(), shown = useMemo(() => rows.filter((r) => priced(r) && (!q || `${r.domain} ${r.note}`.toLowerCase().includes(q))), [data, q, priced]), t = data?.taste; // eslint-disable-line
  const check = useCallback(() => { setAsking(true); look().catch(() => {}).finally(() => setAsking(false)); }, []);
  useEffect(() => { check(); const t = setInterval(check, 600_000); return () => clearInterval(t); }, [check]);
  const recheck = async (names: string[]) => {
    const now = await look(names);
    for (const r of rows) if (r.owned === "owned" && now[r.domain]) now[r.domain] = "secured";
    tellStates(names, now);
  };
  const cols: Col[] = [
    { id: "domain", head: "Domain", w: "minmax(178px,1.4fr)", sort: (r) => r.domain, cell: (r) => <DomainName name={r.domain} link={r.link} /> },
    { id: "score", head: "Score", w: "112px", first: -1, sort: rank, cell: (r) => <ScoreBadge score={r.score} domain={r.domain} row={r} /> },
    priceCol, worthCol(),
    { id: "where", head: "Status", w: "132px", sort: (r) => where(r)[1], cell: (r) => { const [k, l] = where(r); return <div className="leading-tight">{k === "owned" ? <Tag tone="ok">{l}</Tag> : k === "busy" ? <Tag tone="info">{l}</Tag> : k === "state" ? <Status s={r.state} /> : <span className="text-ink-3">{asking ? "Asking" : l}</span>}{r.checked && k !== "owned" && <div className="num mt-0.5 text-xs text-ink-3">Checked {ago(r.checked)}</div>}</div>; } },
    { id: "drops", head: "Drops", w: "100px", sort: (r) => r.drops ?? null, cell: (r) => <span className="num text-ink-2">{r.drops && day(r.drops) >= new Date().toISOString().slice(0, 10) ? dropDay(day(r.drops)) : "–"}</span> },
    { id: "note", head: "Note", w: "minmax(94px,1.4fr)", sort: (r) => r.note || null, cell: (r) => <button type="button" className="block w-full truncate rounded-md py-1 text-left text-ink-2 hover:text-ink" onClick={() => setNote(r)}>{r.note || <span className="text-ink-3">Add a note</span>}</button> },
    { id: "added", head: "Starred", w: "88px", spare: true, first: -1, sort: (r) => r.added_at, cell: (r) => <span className="num text-ink-3">{ago(r.added_at)}</span> },
    { id: "act", head: "", w: "176px", right: true, cell: (r) => <div className="flex justify-end gap-1.5">{r.owned !== "owned" && <Button size="sm" onClick={() => recheck([r.domain])}>Recheck</Button>}{isFree(r) ? <RegisterButton r={r} account={acct} /> : DROPPING.includes(r.state) && !r.ordered && !watching(r) && <Button size="sm" onClick={async () => { await watchNames([r.domain], acct); await refresh("/api/shortlist"); }}>Watch</Button>}</div> },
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
      <PageHead title="Shortlist" sub="The names you starred on any list. Tick some to register, watch or compare them."><Button onClick={() => setAdding(true)}><Plus className="size-4" />Add names</Button></PageHead>
      {t?.likes.length > 0 && <Section title="What you go for" sub="Names like the ones you starred or bought get a small mark beside their score. It only adds, and automatic buying doesn't count it."><div className="flex flex-wrap gap-2">{t.likes.map((l: any) => <Tag key={l.what}>{l.what} <span className="num ml-1.5 text-ok">+{l.points}</span></Tag>)}</div></Section>}
      <Panel className="flex h-0 min-h-[26rem] grow basis-0 flex-col overflow-hidden">
        <div className="flex flex-wrap items-center gap-3 border-b border-line px-6 py-4">{tabs}<SearchBox value={f.q} onChange={(q) => set({ q })} placeholder="Filter names and notes" /><PriceFilters f={f} set={set} /><ClearFilters of={filters} then={sel.clear} />{t && t.on && t.names < t.need && <span className="text-ink-3">Star {t.need - t.names} more and DropCatch starts to mark names like them.</span>}</div>
        <DataTable loading={!data || waiting} id="shortlist" className="flex-1" cols={cols} rows={shown} rowKey={(r) => r.domain} selection={sel} empty={<Empty icon={Star} title={rows.length ? "No names match" : "Nothing starred yet"} action={rows.length > 0 && <Button onClick={filters.clear ?? undefined}>Clear filters</Button>}>{rows.length ? "" : "Point at a name on any list and press the star beside it."}</Empty>} />
      </Panel>
      <SelectionBar starred selection={sel}><BuyActions sel={sel} rows={rows} account={acct} then={() => refresh("/api/shortlist")} /><Button size="sm" onClick={() => recheck([...sel.sel].slice(0, 200))}>Recheck</Button><Button size="sm" onClick={async () => { await star([...sel.sel], false); sel.clear(); }}>Remove</Button></SelectionBar>
      <Sheet open={!!note} onClose={() => setNote(null)} title={note?.domain}>{note && <Note key={note.domain} r={note} close={() => setNote(null)} />}</Sheet>
      <Sheet open={adding} onClose={() => setAdding(false)} title="Add to the shortlist">{adding && <Add close={() => { setAdding(false); check(); }} />}</Sheet>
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
