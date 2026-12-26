import { useQuery } from "@tanstack/react-query";
import { Bell, BellOff, Filter, Plus, Trash2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { PageHead } from "@/shell";
import { api, refresh, useData } from "@/lib/api";
import { isFree } from "@/lib/buy";
import { useFilters } from "@/lib/store";
import { cn, csvOf, day, dropDay, int } from "@/lib/util";
import { Button, confirm, Empty, Field, Input, Panel, SearchBox, Select, Skeleton, Tick } from "@/ui/controls";
import { DomainName, Ends, ScoreBadge, TldCount, rank } from "@/ui/domain";
import { CsvButton, ListPanel, STRENGTHS, useAccount, useDraft } from "@/ui/list";
import { priceCol, worthCol } from "@/ui/price";
import { type Col, DataTable, useSelection, useSorted } from "@/ui/table";
import { BuyActions, registerCol } from "@/ui/register";

const NEW = { name: "", notify: true, rules: { tlds: ["com"], words: [2], min_len: null, max_len: 12, min_score: 80, max_price: null, kinds: [], contains: [], starts: "", ends: "", min_tlds: null, hyphens: false, digits: false, avoid: true, strength: 0 } };
const WORDS: [number, string][] = [[1, "One word"], [2, "Two words"], [3, "Three or more"], [0, "Not words"]];
const say = (r: any) => [r.tlds.length ? r.tlds.map((t: string) => "." + t).join(" ") : "", r.words.length ? WORDS.filter(([k]) => r.words.includes(k)).map(([, l]) => l.toLowerCase()).join(" or ") : "", r.min_len ? `from ${r.min_len} letters` : "", r.max_len ? `up to ${r.max_len} letters` : "", r.min_score ? `${r.min_score}+` : "", r.contains.length ? `with ${r.contains.slice(0, 3).join(", ")}` : "", r.max_price ? `up to $${r.max_price}` : "", ["", "", "a fair or strong estimate", "a strong estimate"][r.strength]].filter(Boolean).join(", ") || "Every name";
export default function Filters() {
  const { data } = useData("/api/filters", 60_000), [f, set] = useFilters("filters", { id: 0, q: "" }), [draft, setDraft] = useState<any>(null), rows: any[] = data?.rows ?? [], on = draft ? null : rows.find((r) => r.id === f.id) ?? rows[0], acct = useAccount()("auto");
  const flip = async (r: any) => { await api(`/api/filters/${r.id}`, { method: "PUT", body: { ...r, notify: !r.notify } }); await refresh("/api/filters"); toast.success(r.notify ? `No more messages for ${r.name}` : `You get a message when a new name fits ${r.name}`); };
  if (!data) return <><PageHead title="My filters" /><Skeleton className="h-96" /></>;
  const edit = draft ?? on;
  return (
    <>
      <PageHead title="My filters" sub="Describe the names you want once. DropCatch looks for them on every list and tells you when a new one appears."><Button variant="primary" onClick={() => setDraft(structuredClone(NEW))}><Plus className="size-4" />New filter</Button></PageHead>
      {rows.length > 0 && <div className="flex flex-wrap gap-3">{rows.map((r) => (
        <div key={r.id} className={cn("flex items-center gap-2 rounded-2xl border bg-panel py-2.5 pr-2.5 pl-4 transition-colors", edit === r ? "border-accent-text" : "border-line hover:border-line-strong")}>
          <button type="button" aria-pressed={edit === r} onClick={() => { setDraft(null); set({ id: r.id }); }} className="min-w-0 text-left"><span className="flex items-baseline gap-2"><b className="font-semibold">{r.name}</b><span className="num text-ink-2">{int(r.count)}</span></span><span className="block max-w-72 truncate text-xs text-ink-3">{say(r.rules)}</span></button>
          <Button size="icon" variant="ghost" aria-label={r.notify ? `Stop messages for ${r.name}` : `Send messages for ${r.name}`} title={r.notify ? "You are told about new names" : "No messages"} onClick={() => flip(r)}>{r.notify ? <Bell className="size-4 text-accent-text" /> : <BellOff className="size-4" />}</Button></div>))}</div>}
      {edit ? <Editor key={edit.id ?? "new"} f={edit} kinds={data.kinds} acct={acct} q={f.q} setQ={(q) => set({ q })} done={async (id) => { await refresh("/api/filters"); setDraft(null); if (id) set({ id }); }} cancel={draft && rows.length ? () => setDraft(null) : undefined} />
        : <Panel><Empty icon={Filter} title="No filters yet" action={<Button variant="primary" onClick={() => setDraft(structuredClone(NEW))}>Make one</Button>}>For example: .com, two words, up to 12 letters, score 80 or more.</Empty></Panel>}
    </>);
}
function Editor({ f, kinds, acct, q, setQ, done, cancel }: { f: any; kinds: Record<string, string>; acct: string; q: string; setQ: (q: string) => void; done: (id?: number) => Promise<void>; cancel?: () => void }) {
  const [d, set, dirty] = useDraft<any>(f), r = d.rules, rule = (p: any) => set({ rules: { ...r, ...p } }), sig = JSON.stringify(r), [asked, ask] = useState(sig), sel = useSelection();
  useEffect(() => { const t = setTimeout(() => ask(sig), 250); return () => clearTimeout(t); }, [sig]);
  const { data, error } = useQuery<any>({ queryKey: [`/api/filters/try?${asked}`], queryFn: () => api("/api/filters/try", { method: "POST", body: { rules: JSON.parse(asked) } }), retry: false, gcTime: 60_000, refetchInterval: 60_000, refetchIntervalInBackground: true });
  const res = error ? { total: 0, rows: [], error: error.message } : data, free = !!res?.rows.some(isFree);
  const cols: Col[] = useMemo(() => [
    { id: "domain", head: "Domain", w: "minmax(200px,2fr)", sort: (x) => x.domain, cell: (x) => <DomainName name={x.domain} link={x.link} /> },
    { id: "score", head: "Score", w: "112px", first: -1, sort: rank, cell: (x) => <ScoreBadge score={x.score} domain={x.domain} row={x} /> },
    priceCol, worthCol(),
    { id: "kind", head: "Status", w: "130px", sort: (x) => x.kind, cell: (x) => <span className={x.kind === "dropped" ? "text-ok" : "text-ink-2"}>{{ expiring: "Dropping soon", dropped: "Free now", closeout: "Closeout", auction: "In auction" }[x.kind as string]}</span> },
    { id: "price", head: "Price", w: "84px", sort: (x) => x.price ? +String(x.price).replace(/[^\d.]/g, "") : null, cell: (x) => <span className="num text-ink-2">{x.price ?? "–"}</span> },
    { id: "when", head: "Drops / ends (UTC)", w: "176px", sort: (x) => x.ends || x.drops || null, cell: (x) => x.ends ? <Ends at={x.ends} /> : <span className="num text-ink-2">{x.drops ? dropDay(day(x.drops)) : "–"}</span> },
    { id: "list", head: "List", w: "150px", dim: true, sort: (x) => x.list, cell: (x) => x.list },
    { id: "tlds", head: "TLDs", w: "76px", first: -1, sort: (x) => x.tlds ?? null, cell: (x) => <TldCount r={x} /> }, ...registerCol(free ? [{ status: "available" }] : [], acct)], [free, acct]);
  const rows: any[] = res?.rows ?? [], shown = useMemo(() => rows.filter((x) => !q || x.domain.includes(q)), [res, q]), sorted = useSorted("filters", cols, shown); // eslint-disable-line
  const text = (k: string, l: string, hint?: string, list?: boolean) => <Field label={l} hint={hint}><Text value={list ? r[k].join(", ") : r[k]} onChange={(v) => rule({ [k]: list ? v.split(/[\s,]+/).filter(Boolean) : v })} /></Field>;
  const num = (k: string, l: string, max = 100) => <Field label={l}><Input type="number" min={0} max={max} placeholder="any" value={r[k] ?? ""} onChange={(e) => rule({ [k]: e.target.value === "" ? null : +e.target.value })} /></Field>;
  const save = async () => { const x = await api(f.id ? `/api/filters/${f.id}` : "/api/filters", { method: f.id ? "PUT" : "POST", body: { name: d.name, notify: d.notify, rules: r } }); toast.success(`${d.name} is saved`, { description: d.notify ? "You get a message when a new name fits." : undefined }); await done(x.id); };
  const pick = (k: string, v: any) => rule({ [k]: r[k].includes(v) ? r[k].filter((x: any) => x !== v) : [...r[k], v] });
  return (
    <>
      <Panel className="space-y-5 p-6">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-6"><Field label="Name of the filter"><Input placeholder="Two-word .com" value={d.name} onChange={(e) => set({ name: e.target.value })} /></Field>{text("tlds", "Extensions", undefined, true)}{num("min_score", "Score from")}{num("min_len", "Letters from", 63)}{num("max_len", "Letters up to", 63)}{num("max_price", "Costs up to ($)", 1e6)}<Field label="Estimate"><Select value={r.strength ? String(r.strength) : ""} onChange={(v) => rule({ strength: +v })} options={STRENGTHS} /></Field>{text("contains", "Has one of these", undefined, true)}{text("starts", "Starts with")}{text("ends", "Ends with")}{num("min_tlds", "Taken in other extensions, from", 50)}</div>
        <div className="flex flex-wrap items-center gap-x-6 gap-y-3"><span className="text-ink-3">Words</span>{WORDS.map(([k, l]) => <Tick key={k} checked={r.words.includes(k)} onChange={() => pick("words", k)}>{l}</Tick>)}<span className="text-ink-3 sm:ml-4">Lists</span>{Object.entries(kinds).map(([k, l]) => <Tick key={k} checked={r.kinds.includes(k)} onChange={() => pick("kinds", k)}>{l}</Tick>)}</div>
        <div className="flex flex-wrap items-center gap-x-6 gap-y-3"><Tick checked={r.hyphens} onChange={(hyphens) => rule({ hyphens })}>Hyphens allowed</Tick><Tick checked={r.digits} onChange={(digits) => rule({ digits })}>Digits allowed</Tick><Tick checked={r.avoid} onChange={(avoid) => rule({ avoid })}>Leave out names on my never-buy list</Tick><Tick checked={d.notify} onChange={(notify) => set({ notify })}>Tell me about new names</Tick>
          <span className="ml-auto flex gap-2">{f.id && <Button variant="ghost" onClick={async () => { if (await confirm({ title: `Delete ${f.name}?`, action: "Delete", danger: true })) { await api(`/api/filters/${f.id}`, { method: "DELETE" }); await done(); } }}><Trash2 className="size-4" />Delete</Button>}{cancel && <Button onClick={cancel}>Cancel</Button>}<Button variant="primary" disabled={!d.name.trim() || (!!f.id && !dirty)} onClick={save}>{f.id ? "Save changes" : "Save filter"}</Button></span></div>
        {res?.error && <p className="text-bad">{res.error}</p>}
      </Panel>
      <ListPanel selection={sel} actions={<BuyActions sel={sel} rows={rows} account={acct} />} toolbar={<><SearchBox value={q} onChange={setQ} /><div className="ml-auto flex items-center gap-1"><span className="num mr-1 text-ink-3">{int(q ? shown.length : res?.total)} fit{res && res.total > rows.length ? `, the best ${int(rows.length)} shown` : ""}</span><CsvButton onClick={() => csvOf("filter.csv", ["domain", "score", "kind", "price", "drops", "ends", "list", "link"], sorted)} /></div></>}>
        <DataTable loading={!res} id="filters" className="flex-1" cols={cols} rows={shown} rowKey={(x) => x.domain} selection={sel} empty={<Empty icon={Filter} title="No name fits today">Loosen the rules, or save the filter and wait for the next lists.</Empty>} />
      </ListPanel>
    </>);
}
/** Keeps what you type as you typed it, commas included. */
function Text({ value, onChange }: { value: string; onChange: (v: string) => void }) { const [t, setT] = useState(value); return <Input placeholder="any" value={t} onChange={(e) => { setT(e.target.value); onChange(e.target.value); }} />; }
