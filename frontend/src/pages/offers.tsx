import { MessageSquareText, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { PageHead } from "@/shell";
import { api, refresh, useData } from "@/lib/api";
import { useFilters } from "@/lib/store";
import { inSt, day, int } from "@/lib/util";
import { Button, confirm, Empty, Field, Input, Panel, SearchBox, Select, Sheet, Stats, Tabs, Textarea, Tip } from "@/ui/controls";
import { DomainName, Status } from "@/ui/domain";
import { BuyerSheet, Steps } from "@/ui/buyer";
import { DraftSheet } from "@/ui/drafts";
import { ClearFilters, useDraft } from "@/ui/list";
import { type Col, DataTable } from "@/ui/table";
import { priceCol } from "@/ui/price";

const again = () => refresh("/api/offers", "/api/portfolio", "/api/summary"), usd = (v?: number | null) => (v == null ? "–" : `$${int(v)}`);
const STATES: [string, string][] = [["open", "Needs an answer"], ["answered", "You answered"], ["accepted", "Agreed on a price"], ["paid", "Paid"], ["transferred", "Handed over"], ["declined", "Declined"], ["gone", "Went quiet"]];
export default function Offers() {
  const { data } = useData("/api/offers", 20_000), [f, set, filters] = useFilters("offers", { st: "", q: "" }), [edit, setEdit] = useState<any>(null), [reply, setReply] = useState<any>(null), [openId, setOpenId] = useState<number | null>(null), rows: any[] = data?.rows ?? [], c = (k: string) => rows.filter((r) => r.status === k).length;
  const top = [...rows].filter((r) => r.offer).sort((a, b) => b.offer - a.offer)[0];
  const shown = rows.filter((r) => inSt(f.st, r.status) && (!f.q || `${r.domain} ${r.who ?? ""}`.toLowerCase().includes(f.q.toLowerCase())));
  const cols: Col[] = [
    { id: "domain", head: "Domain", w: "minmax(210px,1.4fr)", sort: (r) => r.domain, cell: (r) => <DomainName name={r.domain} /> },
    priceCol,
    { id: "who", head: "From", w: "minmax(130px,1fr)", sort: (r) => r.who, cell: (r) => <span className="truncate text-ink-2" title={r.contact ?? undefined}>{r.who || r.contact || "–"}</span> },
    { id: "amount", head: "Offered", w: "100px", first: -1, sort: (r) => r.amount, cell: (r) => <span className="num font-semibold">{usd(r.amount)}</span> },
    { id: "reply", head: "You asked", w: "100px", first: -1, sort: (r) => r.reply, cell: (r) => <span className="num text-ink-2">{usd(r.reply)}</span> },
    { id: "asking", head: "Asking price", w: "116px", first: -1, sort: (r) => r.asking, cell: (r) => <span className="num text-ink-2">{usd(r.asking)}</span> },
    { id: "status", head: "Status", w: "minmax(180px,1.2fr)", sort: (r) => r.status, cell: (r) => <span className="block min-w-0"><Status s={`offer_${r.status}`} />{!r.due && <Steps small status={r.status} />}{r.due && <span className="block truncate text-[0.8125rem] text-warn" title={r.due}>{r.due}</span>}</span> },
    { id: "at", head: "Date", w: "112px", first: -1, sort: (r) => r.at, cell: (r) => <span className="num text-ink-2">{day(r.at)}</span> },
    { id: "act", head: "", w: "176px", right: true, cell: (r) => <span className="flex items-center justify-end gap-1"><Button size="sm" onClick={() => setOpenId(r.id)}>Open</Button>{["open", "answered"].includes(r.status) && <Button size="sm" variant={r.due ? "primary" : "plain"} onClick={() => setReply(r)}>Reply</Button>}<Tip text="Remove"><span><Button size="icon" variant="ghost" aria-label={`Remove offer for ${r.domain}`} onClick={async () => { if (await confirm({ title: `Remove this entry for ${r.domain}?`, body: "Suggested prices and renewal advice stop counting it.", action: "Remove", danger: true })) { await api(`/api/offers/${r.id}`, { method: "DELETE" }); await again(); } }}><Trash2 className="size-3.5" /></Button></span></Tip></span> }];
  return (
    <>
      <PageHead title="Offers" sub="Write down everyone who asks about a name, with or without an amount. Suggested prices and renewal advice use it. It stays on this computer."><Button variant="primary" onClick={() => setEdit({})}><Plus className="size-4" />Add an offer</Button></PageHead>
      <Stats loading={!data} items={[{ label: "Needs an answer", value: data?.summary.open ?? 0, tone: "warn", ...filters.tile({ st: "open" }) }, { label: "All enquiries", value: data?.summary.total ?? 0, ...filters.tile({}) }, { label: "Sales under way", value: data?.summary.moving ?? 0, tone: "ok", tip: data?.summary.due ? `${usd(data.summary.due)} agreed` : "Agreed or paid, not handed over yet", ...filters.tile({ st: "accepted,paid" }) }, { label: "Sold", value: c("transferred"), ...filters.tile({ st: "transferred" }) }, { label: "Highest offer", value: usd(data?.summary.best), ...(top ? filters.tile({ q: top.domain }) : {}) }]} />
      <Panel className="flex h-0 min-h-[26rem] grow basis-0 flex-col overflow-hidden">
        <div className="flex flex-wrap items-center gap-3 border-b border-line px-6 py-4"><Tabs className="inline-flex" value={f.st} onChange={(st) => set({ st })} options={[["", "All", rows.length], ["open", "Needs an answer", c("open")], ["answered", "Answered", c("answered")], ["accepted", "Agreed", c("accepted")], ["paid", "Paid", c("paid")]]} /><SearchBox value={f.q} onChange={(q) => set({ q })} /><ClearFilters of={filters} /></div>
        <DataTable rowH={58} loading={!data} id="offers" className="flex-1" cols={cols} rows={shown} rowKey={(r) => String(r.id)} empty={<Empty icon={MessageSquareText} title={rows.length ? "No offers match" : "No offers yet"}>{rows.length ? "" : "When someone writes to you about a name, add it here."}</Empty>} />
      </Panel>
      <BuyerSheet offer={rows.find((r) => r.id === openId) ?? null} onClose={() => setOpenId(null)} onReply={(r) => { setOpenId(null); setReply(r); }} onEdit={(r) => { setOpenId(null); setEdit(r); }} />
      <DraftSheet offer={reply} onClose={() => setReply(null)} />
      <Sheet open={!!edit} onClose={() => setEdit(null)} title={edit?.id ? edit.domain : "Add an offer"}>{edit && <Edit key={edit.id ?? "new"} r={edit} close={() => setEdit(null)} />}</Sheet>
    </>
  );
}
function Edit({ r, close }: { r: any; close: () => void }) {
  const [d, set] = useDraft<any>({ domain: "", who: "", contact: "", amount: "", reply: "", notes: "", status: "open", ...r, remind_at: day(r.remind_at), at: day(r.at) || new Date().toISOString().slice(0, 10) });
  const inp = (k: string, l: string, type = "text", hint?: string) => <Field label={l} hint={hint}><Input type={type} min={type === "number" ? 0 : undefined} step={type === "number" ? "any" : undefined} value={d[k] ?? ""} onChange={(e) => set({ [k]: e.target.value })} /></Field>;
  const save = async () => {
    const body: any = Object.fromEntries(["domain", "who", "contact", "amount", "reply", "agreed", "notes", "status", "at", "remind_at"].map((k) => [k, d[k]]));
    if (r.id && day(r.at) === d.at) delete body.at;
    await api(r.id ? `/api/offers/${r.id}` : "/api/offers", { method: r.id ? "PATCH" : "POST", body }); await again(); close();
  };
  return (
    <form className="space-y-5" onSubmit={(e) => { e.preventDefault(); }}>
      {!r.id && inp("domain", "Domain name")}
      <div className="grid gap-4 sm:grid-cols-2">{inp("amount", "They offered ($)", "number", "Leave empty if they only asked")}{inp("reply", "You asked ($)", "number")}{inp("who", "Who")}{inp("contact", "Email or link")}{inp("at", "Date", "date")}{inp("remind_at", "Remind me on", "date", "Empty: after 2 days without your answer, 5 without theirs")}<Field label="Status"><Select value={d.status} onChange={(status) => set({ status })} options={STATES} /></Field></div>
      <Field label="Notes"><Textarea className="font-sans" value={d.notes ?? ""} onChange={(e) => set({ notes: e.target.value })} /></Field>
      {["accepted", "paid", "transferred"].includes(d.status) && inp("agreed", "Agreed price ($)", "number")}
      <div className="flex justify-end gap-2 border-t border-line pt-4"><Button onClick={close}>Cancel</Button><Button type="submit" variant="primary" disabled={!d.domain} onClick={save}>Save</Button></div>
    </form>
  );
}
