import { useState } from "react";
import { toast } from "sonner";
import { Link } from "wouter";
import { api, refresh, useData } from "@/lib/api";
import { day, int } from "@/lib/util";
import { Button, CheckMark, Field, FileButton, Select, Sheet, Working, type Opt } from "@/ui/controls";

/** Names read from a registrar account. The account is only read. */
export const ImportSheet = ({ open, onClose }: { open: boolean; onClose: () => void }) => <Sheet open={open} onClose={onClose} title="Read names from an account" sub="DropCatch asks the registrar for your names and changes nothing there.">{open && <Body close={onClose} />}</Sheet>;
function Body({ close }: { close: () => void }) {
  const { data } = useData<any[]>("/api/accounts"), can = (data ?? []).filter((a) => a.lists_names), not = (data ?? []).filter((a) => !a.lists_names && a.registrar !== "dryrun"), [key, setKey] = useState(""), use = key || can[0]?.registrar, [res, setRes] = useState<any>(null), [off, setOff] = useState<Set<string>>(new Set()), [busy, setBusy] = useState(false);
  if (!data) return <Working />;
  const cant = not.length > 0 && <p className="text-ink-3">{not.map((a) => a.label).join(", ")} {not.length === 1 ? "has" : "have"} no such list here. Paste those names under Add names.</p>;
  if (!can.length) return <div className="space-y-4"><p className="text-ink-2">None of your accounts can list its names. Add one under <Link href="/accounts" className="underline">Registrar accounts</Link>, or paste the names under Add names.</p>{cant}</div>;
  const rows: any[] = res?.rows ?? [], on = rows.filter((r) => !off.has(r.domain));
  const read = async () => { setBusy(true); setRes(null); try { const r = await api(`/api/portfolio/import/${use}`); setRes(r); setOff(new Set(r.rows.filter((x: any) => x.have).map((x: any) => x.domain))); } finally { setBusy(false); } };
  return (
    <div className="space-y-5"><div className="flex items-end gap-3"><Field label="Account" className="flex-1"><Select value={use} onChange={(k) => { setKey(k); setRes(null); }} options={can.map((a) => [a.registrar, a.label] as Opt)} /></Field><Button variant={res ? "plain" : "primary"} disabled={busy} onClick={read}>Read names</Button></div>
      {busy && <Working />}{cant}
      {res && (rows.length ? <><p className="text-ink-2"><b className="num font-semibold text-ink">{int(rows.length)}</b> names in the account, {int(res.new)} not in your Portfolio yet.</p>
        <div className="overflow-hidden rounded-2xl border border-line"><label className="flex items-center gap-3 border-b border-line px-4 py-2.5 text-xs text-ink-3"><CheckMark label="Every name" checked={on.length === rows.length ? true : on.length ? "indeterminate" : false} onChange={(v) => setOff(v ? new Set() : new Set(rows.map((r) => r.domain)))} />Name<span className="ml-auto">Expires</span></label>
          <ul className="max-h-[50vh] overflow-y-auto">{rows.map((r) => <li key={r.domain} className="flex items-center gap-3 border-b border-line px-4 py-2 [content-visibility:auto] last:border-0"><CheckMark label={r.domain} checked={!off.has(r.domain)} onChange={(v) => { const s = new Set(off); if (v) s.delete(r.domain); else s.add(r.domain); setOff(s); }} /><span className="domain-name min-w-0 flex-1 truncate font-medium select-text">{r.domain}</span>{r.have && <span className="text-xs text-ink-3">In your Portfolio</span>}<span className="num text-ink-2">{day(r.expires) || "–"}</span></li>)}</ul></div>
        <div className="flex justify-end gap-2 border-t border-line pt-4"><Button onClick={close}>Cancel</Button><Button variant="primary" disabled={!on.length} onClick={async () => { const r = await api(`/api/portfolio/import/${use}`, { method: "POST", body: { rows: on } }); await refresh("/api/portfolio", "/api/summary", "/api/calendar"); toast.success(`${int(r.added)} added${r.updated ? `, ${int(r.updated)} brought up to date` : ""}`); close(); }}>Add {int(on.length)} {on.length === 1 ? "name" : "names"}</Button></div></> : <p className="text-ink-2">There are no names in this account.</p>)}
    </div>);
}

const NAMES: Record<string, string> = { status: "status", registrar: "registrar", registered_at: "bought on", expires: "expiry", cost: "paid", renewals: "renewals", renewal: "yearly renewal", asking: "asking price", sold_price: "sold for", sold_at: "sold on", notes: "notes" };
const IS: Record<string, string> = { owned: "Owned", sold: "Sold", gone: "Let go" };
/** Names with their costs, dates and prices from Atom's own portfolio file. */
export const AtomSheet = ({ open, onClose }: { open: boolean; onClose: () => void }) => <Sheet open={open} onClose={onClose} title="Import from Atom" sub="Choose the portfolio CSV you downloaded from Atom. It is read on this computer and sent nowhere.">{open && <Atom close={onClose} />}</Sheet>;
function Atom({ close }: { close: () => void }) {
  const [text, setText] = useState(""), [res, setRes] = useState<any>(null), [off, setOff] = useState<Set<string>>(new Set()), [busy, setBusy] = useState(false);
  const rows: any[] = res?.rows ?? [], same = (r: any) => r.have && !r.changes.length, on = rows.filter((r) => !off.has(r.domain)), cash = (v: number) => `$${v.toLocaleString("en-US", { minimumFractionDigits: v % 1 ? 2 : 0, maximumFractionDigits: 2 })}`;
  const read = async ([file]: File[]) => { setRes(null); const t = await file.text(), r = await api("/api/portfolio/atom", { method: "POST", body: { text: t } }); setText(t); setRes(r); setOff(new Set(r.rows.filter((x: any) => same(x) || x.older).map((x: any) => x.domain))); };
  const add = async () => { setBusy(true); try { const r = await api("/api/portfolio/atom", { method: "POST", body: { text, domains: on.map((x) => x.domain) } }); await refresh("/api/portfolio", "/api/summary", "/api/calendar"); toast.success(`${int(r.added)} added${r.updated ? `, ${int(r.updated)} brought up to date` : ""}`); close(); } finally { setBusy(false); } };
  return (
    <div className="space-y-5"><FileButton accept=".csv,text/csv" variant={res ? "plain" : "primary"} onFiles={read}>{res ? "Choose another file" : "Choose the file"}</FileButton>
      {!res && <p className="text-ink-3">It brings in each name's status, registrar, purchase date and price, renewals, expiry date, list price, sale and notes. Fees are added to what you paid, and selling fees are taken off the sale price.</p>}
      {res && <><p className="text-ink-2"><b className="num font-semibold text-ink">{int(rows.length)}</b> {rows.length === 1 ? "name" : "names"} in the file, {int(res.new)} not in your Portfolio yet.{res.lease > 0 && ` The Portfolio has no place for lease income, so ${cash(res.lease)} of it is left out.`}</p>
        {res.bad.length > 0 && <div className="rounded-2xl bg-warn/10 px-4 py-3"><p className="font-medium">{int(res.bad.length)} {res.bad.length === 1 ? "line was" : "lines were"} left out</p><ul className="mt-1 max-h-32 overflow-y-auto text-ink-2">{res.bad.map((b: any, i: number) => <li key={i}>{b.domain || "No name"}: {b.why}</li>)}</ul></div>}
        {rows.length > 0 && <div className="overflow-hidden rounded-2xl border border-line"><label className="flex items-center gap-3 border-b border-line px-4 py-2.5 text-xs text-ink-3"><CheckMark label="Every name" checked={on.length === rows.length ? true : on.length ? "indeterminate" : false} onChange={(v) => setOff(v ? new Set() : new Set(rows.map((r) => r.domain)))} />Name<span className="ml-auto">Expires</span></label>
          <ul className="max-h-[50vh] overflow-y-auto">{rows.map((r) => <li key={r.domain} className="flex items-center gap-3 border-b border-line px-4 py-2 [content-visibility:auto] last:border-0"><CheckMark label={r.domain} checked={!off.has(r.domain)} onChange={(v) => { const s = new Set(off); if (v) s.delete(r.domain); else s.add(r.domain); setOff(s); }} />
            <span className="min-w-0 flex-1"><span className="domain-name block truncate font-medium select-text">{r.domain}</span><span className="block text-xs text-ink-3">{r.older ? `${IS[r.have]} in your Portfolio, still held in the file` : same(r) ? "Already in your Portfolio" : r.have ? `Changes ${r.changes.map((k: string) => NAMES[k]).join(", ")}` : r.status === "sold" ? `Sold${r.sold_price ? ` for ${cash(r.sold_price)} after fees` : ""}` : [IS[r.status], r.cost && `paid ${cash(r.cost)}`, r.asking && `asking ${cash(r.asking)}`].filter(Boolean).join(", ")}</span></span>
            <span className="num shrink-0 text-ink-2">{day(r.expires) || "–"}</span></li>)}</ul></div>}
        <div className="flex justify-end gap-2 border-t border-line pt-4"><Button onClick={close}>Cancel</Button><Button variant="primary" busy={busy} disabled={!on.length} onClick={add}>Import {int(on.length)} {on.length === 1 ? "name" : "names"}</Button></div></>}
    </div>);
}
