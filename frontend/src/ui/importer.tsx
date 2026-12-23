import { useState } from "react";
import { toast } from "sonner";
import { Link } from "wouter";
import { api, refresh, useData } from "@/lib/api";
import { day, int } from "@/lib/util";
import { Button, CheckMark, Field, Select, Sheet, Working, type Opt } from "@/ui/controls";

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
