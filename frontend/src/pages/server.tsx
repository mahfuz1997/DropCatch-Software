import { KeyRound, Server as ServerIcon, Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { PageHead } from "@/shell";
import { api, refresh, useData } from "@/lib/api";
import { inSt, ago, copyText, dt } from "@/lib/util";
import { Button, confirm, Empty, Field, Input, Panel, Section, Select, Skeleton, Stats, Textarea, Tip } from "@/ui/controls";
import { DomainName, ScoreBadge, Status } from "@/ui/domain";
import { Found, useLabels, useNames } from "@/ui/list";
import { SpeedPanel } from "@/ui/speed";
import { type Col, DataTable } from "@/ui/table";
import { priceCol } from "@/ui/price";

const again = () => refresh("/api/server", "/api/summary");
/** Hands names to the server. It watches them from then on, and this PC stops. */
export async function sendToServer(domains: string[] | string, n: number, opts: any = {}) {
  if (!(await confirm({ title: `Move ${n === 1 ? "this name" : `${n} names`} to your server?`, body: "Your server watches and buys them with its own accounts and limits. This PC stops watching them, so nothing is bought twice.", action: "Move to server" }))) return false;
  const r = await api("/api/server/watches", { method: "POST", body: { domains, ...opts } });
  await refresh("/api/server", "/api/watches", "/api/schedules", "/api/summary");
  if (r.held?.length) toast(`${r.held.length === 1 ? r.held[0] : `${r.held.length} names`} will only alert you`, { description: "On your never-buy list, so your server won't buy it by itself." });
  toast.success(`Your server now watches ${r.added} ${r.added === 1 ? "name" : "names"}`);
  return true;
}
export default function ServerPage() {
  const { data } = useData("/api/server", 10_000);
  if (!data) return <><PageHead title="My server" /><Skeleton className="h-64" /></>;
  return (
    <>
      <PageHead title="My server" sub="Let a DropCatch running on a VPS do the racing, and manage it from this PC. Optional: everything also works without a server.">{data.linked && <Button onClick={async () => { if (await confirm({ title: "Unlink your server?", body: "Your server carries on with the names it has. This PC no longer shows or controls it.", action: "Unlink", danger: true })) { await api("/api/server", { method: "DELETE" }); await again(); } }}>Unlink</Button>}</PageHead>
      {data.linked ? <Linked d={data} /> : <Join />}
      <Key made={data.key_made} />
    </>
  );
}
function Join() {
  const [url, setUrl] = useState(""), [key, setKey] = useState("");
  return (
    <Section title="Link this PC to your server" sub="On the server, open DropCatch in a browser, go to My server and create a link key. Then enter both here.">
      <form onSubmit={(e) => e.preventDefault()} className="grid items-end gap-4 md:grid-cols-[1fr_1fr_auto]"><Field label="Server address"><Input placeholder="https://drops.example.com" value={url} onChange={(e) => setUrl(e.target.value)} /></Field><Field label="Link key"><Input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} /></Field>
        <Button type="submit" variant="primary" disabled={!url || !key} onClick={async () => { await api("/api/server", { method: "PUT", body: { url, link_key: key } }); await again(); toast.success("Linked to your server"); }}>Link</Button></form>
    </Section>
  );
}
function Linked({ d }: { d: any }) {
  const s = d.server, label = useLabels(), [text, setText] = useState(""), [mode, setMode] = useState("auto"), [min, setMin] = useState(""), found = useNames(text), w: any[] = s?.watches ?? [], c = (...k: string[]) => w.filter((r) => k.includes(r.status)).length, [st, setSt] = useState(""), tile = (k: string) => ({ on: st === k, onClick: () => setSt(st === k ? "" : k), value: c(...k.split(",")) });
  const cols: Col[] = [
    { id: "domain", head: "Domain", w: "minmax(220px,1.5fr)", sort: (r) => r.domain, cell: (r) => <DomainName name={r.domain} /> },
    { id: "score", head: "Score", w: "80px", first: -1, sort: (r) => r.score, cell: (r) => <ScoreBadge score={r.score} domain={r.domain} /> },
    priceCol,
    { id: "status", head: "Status", w: "146px", sort: (r) => r.status, cell: (r) => <Status s={r.status} /> },
    { id: "drop", head: "Estimated drop", w: "142px", sort: (r) => r.estimated_drop, cell: (r) => <span className="num text-ink-2">{dt(r.estimated_drop)}</span> },
    { id: "mode", head: "Mode", w: "116px", sort: (r) => r.mode, cell: (r) => (r.mode === "auto" ? "Auto-register" : "Alert only") },
    { id: "note", head: "Note", w: "minmax(160px,1.2fr)", dim: true, cell: (r) => <span title={r.note}>{r.note}</span> },
    { id: "act", head: "", w: "60px", right: true, cell: (r) => <Tip text="Stop watching on the server"><span><Button size="icon" variant="ghost" aria-label={`Stop watching ${r.domain}`} onClick={async () => { await api(`/api/server/watches/${r.domain}`, { method: "DELETE" }); await again(); }}><Trash2 className="size-3.5" /></Button></span></Tip> }];
  return (
    <>
      {d.error && <p className="text-warn">{d.error[0].toUpperCase() + d.error.slice(1)}. {d.at ? `What you see is from ${ago(d.at)}.` : ""}</p>}
      <Stats loading={!s && !d.error} items={[{ label: "Watching", ...tile("queued,taken,expired,redemption,pending_delete,available,error") }, { label: "Registered", tone: "ok", ...tile("secured") }, { label: "Lost", tone: "bad", ...tile("lost") }, { label: "Bought today", value: s?.spending.day_names ?? 0 }, { label: "Spent today", value: `$${s?.spending.day ?? 0}` }]} />
      {s && <Section title={d.url.replace(/^https?:\/\//, "")} sub={<>DropCatch {s.version}, seen {ago(d.at)}. {s.accounts.length ? <>Buys through {s.accounts.map((a: any) => label(a.registrar)).join(", ")}.</> : <span className="text-warn">No registrar account is switched on there, so it can't buy names.</span>} {s.spending.stopped && <b className="text-bad">All buying is stopped there.</b>}</>}>
        <div className="grid gap-5 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]"><div><Field label="Names for the server"><Textarea value={text} onChange={(e) => setText(e.target.value)} /></Field><Found of={found} /></div>
          <div className="space-y-4"><Field label="When a name is free"><Select value={mode} onChange={setMode} options={[["auto", "Register it"], ["notify", "Only alert me"]]} /></Field>{mode === "auto" && <Field label="Minimum score" hint="Lower scores are not bought. Leave empty for the minimum set on this PC; 0 buys any."><Input type="number" min={0} max={100} value={min} onChange={(e) => setMin(e.target.value)} /></Field>}<Button variant="primary" disabled={!found.total || found.busy} onClick={async () => { if (await sendToServer(text, found.total, { mode, ...(min !== "" && { min_score: +min }) })) setText(""); }}>Move to server</Button></div></div></Section>}
      <SpeedPanel />
      <Panel className="flex h-0 min-h-[24rem] grow basis-0 flex-col overflow-hidden"><h2 className="px-6 pt-5 pb-3 text-xl font-semibold tracking-[-0.03em]">Watched by your server</h2><DataTable loading={!s && !d.error} id="server" className="flex-1" cols={cols} rows={w.filter((r) => inSt(st, r.status))} rowKey={(r) => r.domain} empty={<Empty icon={ServerIcon} title="Nothing yet">Move names here from Auto-register, or paste them above.</Empty>} /></Panel>
    </>
  );
}
function Key({ made }: { made?: string }) {
  const [key, setKey] = useState("");
  return (
    <Section title="Let another DropCatch control this one" sub="Only for the copy on your server. A linked copy can see its watches and spending, add or remove names, and stop buying. It can't see accounts or change settings."
      action={<div className="flex gap-2">{made && <Button variant="danger" onClick={async () => { await api("/api/link-key", { method: "DELETE" }); setKey(""); await again(); }}>Remove key</Button>}<Button onClick={async () => { if (made && !(await confirm({ title: "Create a new link key?", body: "The old key stops working at once.", action: "Create key" }))) return; setKey((await api("/api/link-key", { method: "POST" })).key); await again(); }}><KeyRound className="size-4" />{made ? "New key" : "Create link key"}</Button></div>}>
      {key ? <div className="flex flex-wrap items-center gap-3"><code className="min-w-0 rounded-xl border border-line-strong bg-field px-3.5 py-2.5 font-mono text-[0.8125rem] break-all select-text">{key}</code><Button size="sm" onClick={async () => { await copyText(key); toast.success("Link key copied"); }}>Copy</Button><span className="text-warn">Copy it now: it isn't shown again.</span></div> : made ? <p className="text-ink-2">A key was made {ago(made)}.</p> : null}
    </Section>
  );
}
