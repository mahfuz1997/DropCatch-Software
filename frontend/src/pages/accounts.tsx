import { CircleAlert, CircleCheck, CircleX, GripVertical, KeyRound, Pencil, Plus, ShieldCheck, ShoppingCart } from "lucide-react";
import { AnimatePresence, motion, Reorder, useDragControls } from "motion/react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Link } from "wouter";
import { PageHead } from "@/shell";
import { api, refresh, useData } from "@/lib/api";
import { cn } from "@/lib/util";
import { Button, confirm, Empty, Field, Fold, Input, Panel, Popover, Section, Sheet, spring, Switch, Tick, Working } from "@/ui/controls";
import { Tag } from "@/ui/domain";

const again = () => refresh("/api/accounts", "/api/summary");
type Health = { level: "ok" | "warn" | "fail"; unsure?: boolean; notes: { level: "ok" | "warn" | "fail"; text: string; link?: string }[] };
const MARK = { ok: [CircleCheck, "text-ok"], warn: [CircleAlert, "text-warn"], fail: [CircleX, "text-bad"] } as const;
const VERDICT = { ok: "Ready to register names", warn: "Works. Read the notes below", fail: "Not ready: orders would fail" };
/** What the go-live check found, worst first. */
function Report({ h }: { h: Health | "busy" }) {
  if (h === "busy") return <div className="space-y-2 pb-4 pl-8"><Working /><p className="text-xs text-ink-3">Checking. Nothing is bought.</p></div>;
  const rank = { fail: 0, warn: 1, ok: 2 }, [Icon, tone] = MARK[h.level];
  return (
    <div className="space-y-2.5 pb-4 pl-8" role="status"><p className={cn("flex items-center gap-2 font-medium", tone)}><Icon className="size-4 shrink-0" />{h.unsure ? "No answer: orders can't go out right now" : VERDICT[h.level]}</p>
      <ul className="space-y-1.5">{[...h.notes].sort((x, y) => rank[x.level] - rank[y.level]).map((n, i) => { const [I, t] = MARK[n.level]; return <li key={i} className="flex items-start gap-2 text-ink-2"><I aria-label={n.level} className={cn("mt-0.5 size-3.5 shrink-0", t)} /><span className="max-w-[80ch] break-words">{n.text}{n.link && <> <Link href={n.link} className="font-medium text-ink underline underline-offset-2">Open Settings</Link></>}</span></li>; })}</ul></div>
  );
}
function Row({ a, h, onCheck, onEdit, onTrial, onDrop }: { onTrial: () => void; a: any; h?: Health | "busy"; onCheck: () => unknown; onEdit: () => void; onDrop: () => void }) {
  const drag = useDragControls(), [d, setD] = useState("example.com"), [out, setOut] = useState("");
  return (
    <Reorder.Item value={a} dragListener={false} dragControls={drag} onDragEnd={onDrop} transition={spring} whileDrag={{ scale: 1.01, zIndex: 5 }} className="relative border-b border-line bg-panel px-4 last:border-0">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3.5">
      <button type="button" aria-label={`Move ${a.label}`} onPointerDown={(e) => drag.start(e)} className="cursor-grab touch-none text-ink-3 hover:text-ink active:cursor-grabbing"><GripVertical className="size-4" /></button>
      <div data-off={!a.enabled || undefined} className={cn("min-w-0 flex-1 transition-opacity", !a.enabled && "opacity-55")}><div className="flex flex-wrap items-center gap-2 font-semibold">{a.label}{a.registrar !== "dryrun" && (a.proven ? <Tag tone="ok">Bought a name</Tag> : <Tag tone="warn">Never bought yet</Tag>)}{a.lost && <Tag tone="bad">Enter its key again</Tag>}{a.config.use_proxy && <Tag>Through your proxy</Tag>}</div><div className="truncate text-xs text-ink-3">{a.protocol}{a.rate_note ? `. ${a.rate_note}` : ""}</div></div>
      <Popover align="end" className="w-80" trigger={<Button size="sm">Look up a name</Button>}>
        <form onSubmit={(e) => e.preventDefault()}><Field label="Ask this registrar about"><Input value={d} onChange={(e) => setD(e.target.value)} /></Field>
          <Button type="submit" variant="primary" className="mt-3 w-full" onClick={async () => { setOut(""); const r = await api(`/api/accounts/${a.registrar}/test`, { method: "POST", body: { domain: d.trim() } }); setOut(r.available == null ? `Check failed: ${r.message}` : `The account works. ${d} is ${r.available ? "available" : "not available"}${r.price ? `, ${r.price} ${r.currency}` : ""}.`); }}>Check the name</Button>
          {out && <p className={cn("mt-3", out.startsWith("Check failed") ? "text-bad" : "text-ok")}>{out}</p>}</form>
      </Popover>
      <Button size="sm" onClick={onCheck}><ShieldCheck className="size-3.5" />Go-live check</Button>
      {a.registrar !== "dryrun" && <Button size="sm" disabled={!a.enabled} onClick={onTrial}><ShoppingCart className="size-3.5" />Test purchase</Button>}
      <Button size="sm" onClick={onEdit}><Pencil className="size-3.5" />Edit</Button>
      <Switch label={`Use ${a.label}`} checked={a.enabled} onChange={async (enabled) => { await api(`/api/accounts/${a.registrar}`, { method: "PUT", body: { config: a.config, enabled } }); await again(); }} />
      </div>
      <AnimatePresence initial={false}>{h && <motion.div key="report" initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={spring} className="overflow-hidden"><Report h={h} /></motion.div>}</AnimatePresence>
    </Reorder.Item>
  );
}
export default function Accounts() {
  const { data } = useData<any[]>("/api/accounts"), { data: regs } = useData<any[]>("/api/registrars"), [list, setList] = useState<any[]>([]), [edit, setEdit] = useState<string | null>(null), [trial, setTrial] = useState<string | null>(null), [health, setHealth] = useState<Record<string, Health | "busy">>({});
  useEffect(() => { if (data) setList(data); }, [data]);
  const check = async (key: string) => {
    setHealth((x) => ({ ...x, [key]: "busy" }));
    let h: Health;
    try { h = await api(`/api/accounts/${key}/ready`, { method: "POST" }); } catch (e: any) { h = { level: "fail", notes: [{ level: "fail", text: e.message }] }; }
    setHealth((x) => ({ ...x, [key]: h }));
  };
  const have = new Map((data ?? []).map((a) => [a.registrar, a])), r = regs?.find((x) => x.key === edit);
  return (
    <>
      <PageHead title="Registrar accounts" sub="Drag to set the order used in races and menus. Credentials stay in your own database on this machine.">
        {list.some((a) => a.enabled) && <Button variant="primary" onClick={() => Promise.all(list.filter((a) => a.enabled).map((a) => check(a.registrar)))}><ShieldCheck className="size-4" />Check every account</Button>}
      </PageHead>
      <Panel className="overflow-hidden">{list.length ? <Reorder.Group axis="y" values={list} onReorder={setList}>{list.map((a) => <Row key={a.registrar} a={a} h={health[a.registrar]} onCheck={() => check(a.registrar)} onEdit={() => setEdit(a.registrar)} onTrial={() => setTrial(a.registrar)} onDrop={() => { setList((l) => { api("/api/accounts/order", { method: "POST", body: { keys: l.map((x) => x.registrar) } }).then(again, (e) => toast.error(e.message)); return l; }); }} />)}</Reorder.Group>
        : data && <Empty icon={KeyRound} title="No accounts yet">Until you add one, races and windows use the simulator and buy nothing.</Empty>}</Panel>
      <Section title="Add an account"><div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">{(regs ?? []).filter((x) => !have.has(x.key)).map((x) => (
        <button key={x.key} type="button" onClick={() => setEdit(x.key)} className="group flex items-center gap-3 rounded-[1.25rem] border border-line bg-sunk px-5 py-4 text-left transition-[border,background,transform] hover:border-line-strong hover:bg-raised active:scale-[0.99]">
          <div className="min-w-0 flex-1"><div className="font-medium">{x.label}{x.supports_coupon && <Tag className="ml-2">coupons</Tag>}</div><div className="truncate text-xs text-ink-3">{x.protocol}</div></div><Plus className="size-4 text-ink-3 transition-transform duration-300 group-hover:rotate-90 group-hover:text-accent-text" /></button>))}</div></Section>
      <Proxy />
      <Sheet open={!!edit} onClose={() => setEdit(null)} title={r?.label ?? ""} sub={r && `${r.protocol}. ${r.rate_note ?? ""}`}>{r && <Form key={r.key} r={r} acct={have.get(r.key)} onDone={() => setEdit(null)} />}</Sheet>
      <Sheet open={!!trial} onClose={() => setTrial(null)} title="Test purchase" sub={have.get(trial ?? "")?.label}>{trial && <Trial key={trial} a={have.get(trial)} />}</Sheet>
    </>
  );
}
type Tried = { ok: boolean; message: string; ip: string; rows: { registrar: string; label: string; here: number | null; proxy: number | null }[] };
/** One proxy for the registrars that need it. Each account switches it on for itself. */
function Proxy() {
  const { data } = useData<{ place: string; ip: string; login: boolean; used_by: string[] }>("/api/proxy"), [url, setUrl] = useState(""), [res, setRes] = useState<Tried | null>(null), [busy, setBusy] = useState(false);
  if (!data) return null;
  const ms = (v: number | null) => v == null ? <span className="text-bad">No answer</span> : <span className="num">{v} ms</span>;
  const test = async () => { setBusy(true); setRes(null); try { const r: Tried = await api("/api/proxy/test", { method: "POST", body: { url } }); setRes(r); return r; } finally { setBusy(false); } };
  const save = async () => { const r = await test(); if (!r.ok && !(await confirm({ title: "Save it anyway?", body: `${r.message}. Accounts that use this proxy can't buy until it works.`, action: "Save anyway" }))) return; await api("/api/proxy", { method: "PUT", body: { url, ip: r.ip } }); setUrl(""); await refresh("/api/proxy"); toast.success("Proxy saved", { description: data.used_by.length ? undefined : "Now switch on Use my proxy in each account that needs it, under Edit." }); };
  return (
    <Section title="Your proxy" sub="For registrars that don't answer on your normal connection, or that only accept a fixed address. Set it up once here, then switch on Use my proxy in each account that needs it.">
      <form className="space-y-4" onSubmit={(e) => e.preventDefault()}>
        {data.place && <p className="text-ink-2"><b className="font-medium text-ink select-text">{data.place}</b>{data.login ? ", with a login" : ""}{data.ip && <>. Registrars see <b className="num font-medium text-ink select-text">{data.ip}</b>: put it on their allow lists</>}. {data.used_by.length ? `Used by ${data.used_by.length} ${data.used_by.length === 1 ? "account" : "accounts"}.` : "No account uses it yet."}</p>}
        <div className="flex flex-wrap items-end gap-3"><Field label={data.place ? "Replace it with" : "Proxy address"} hint="An HTTP or HTTPS proxy. With HTTP its login travels unencrypted; your registrar keys never do." className="min-w-64 flex-1"><Input type="password" autoComplete="off" placeholder="http://user:password@203.0.113.10:3128" value={url} onChange={(e) => { setUrl(e.target.value); setRes(null); }} /></Field></div>
        <div className="flex flex-wrap gap-2"><Button disabled={busy || (!url.trim() && !data.place)} onClick={test}>Test</Button><Button variant="primary" type="submit" disabled={busy || !url.trim()} onClick={save}>Test and save</Button>
          {data.place && <Button variant="danger" className="ml-auto" onClick={async () => { if (await confirm({ title: "Remove the proxy?", body: data.used_by.length ? "Accounts that use it go back to your normal connection." : "No account uses it.", action: "Remove proxy", danger: true })) { await api("/api/proxy", { method: "DELETE" }); setRes(null); await Promise.all([again(), refresh("/api/proxy")]); } }}>Remove proxy</Button>}</div>
        {busy && <Working />}
        {res && (res.ok ? <div role="status" className="space-y-3"><p className="flex items-center gap-2 font-medium text-ok"><CircleCheck className="size-4" />The proxy works{res.ip && <span className="num select-text">. Registrars see {res.ip}</span>}</p>
          {res.rows.length > 0 && <table className="w-full max-w-lg text-left"><thead className="text-xs text-ink-3"><tr><th className="py-1.5 font-normal">Round trip to</th><th className="font-normal">Normal connection</th><th className="font-normal">Your proxy</th></tr></thead><tbody>{res.rows.map((r) => <tr key={r.registrar} className="border-t border-line"><td className="py-2 font-medium">{r.label}</td><td>{ms(r.here)}</td><td>{ms(r.proxy)}</td></tr>)}</tbody></table>}</div>
          : <p role="status" className="flex items-center gap-2 text-bad"><CircleX className="size-4 shrink-0" />{res.message}</p>)}
      </form>
    </Section>);
}
function Form({ r, acct, onDone }: { r: any; acct: any; onDone: () => void }) {
  const [c, setC] = useState<any>(() => Object.fromEntries(r.fields.map((f: any) => [f.name, acct?.config?.[f.name] ?? f.default ?? (f.kind === "bool" ? false : "")])));
  const field = (f: any) => f.kind === "bool" ? <div key={f.name} className="space-y-1"><Tick checked={!!c[f.name]} onChange={(v) => setC({ ...c, [f.name]: v })}>{f.label}</Tick>{f.help && <p className="pl-7 text-xs text-ink-3">{f.help}</p>}</div>
    : <Field key={f.name} label={`${f.label}${f.required ? " (required)" : ""}`} hint={f.help}><Input data-field={f.name} type={f.secret ? "password" : f.kind === "number" ? "number" : "text"} step="any" autoComplete="off" value={c[f.name] ?? ""} onChange={(e) => setC({ ...c, [f.name]: e.target.value })} /></Field>;
  const by = Object.fromEntries(r.fields.map((f: any) => [f.name, f]));
  return (
    <form className="space-y-5" onSubmit={(e) => e.preventDefault()}>
      {r.needs_contact && <p className="text-ink-2">Uses the registrant contact from <Link href="/settings" className="underline">Settings</Link>.</p>}
      {r.supports_coupon && <p className="text-ink-2">A default coupon here applies to every registration through this account. A race, window or watch can set its own.</p>}
      {r.key === "godaddy" ? <>{field(by.pat)}<Fold title="Use an API key instead (v1)" open={!acct?.config?.pat && !!acct?.config?.api_key}><div className="space-y-4"><p className="text-ink-3">Leave the token empty and fill in all three.</p>{[by.api_key, by.api_secret, by.client_ip].map(field)}</div></Fold>
        {field(by.accept_agreements)}{field(by.ote)}{field(by.use_proxy)}</> : r.fields.map(field)}
      <div className="flex items-center justify-between gap-2 border-t border-line pt-5">
        {acct ? <Button variant="danger" onClick={async () => { if (await confirm({ title: `Remove ${r.label}?`, body: "Its saved credentials are deleted from this machine.", action: "Remove account", danger: true })) { await api(`/api/accounts/${r.key}`, { method: "DELETE" }); await again(); onDone(); } }}>Remove account</Button> : <span />}
        <Button type="submit" variant="primary" onClick={async () => { await api(`/api/accounts/${r.key}`, { method: "PUT", body: { config: c, enabled: acct?.enabled ?? true } }); await Promise.all([again(), refresh("/api/proxy")]); toast.success(`${r.label} saved`); onDone(); }}>Save account</Button>
      </div>
    </form>
  );
}
/** One cheap real purchase, a step at a time. Nothing is bought before the last button and its question. */
function Trial({ a }: { a: any }) {
  const [d, setD] = useState(""), [got, setGot] = useState<any>(null), [res, setRes] = useState<any>(null), name = d.trim().toLowerCase();
  const price = got?.price != null ? `${got.price} ${got.currency}` : "";
  const buy = async () => {
    if (!(await confirm({ title: `Buy ${got.domain} for real?`, body: `${a.label} charges your account ${price || "its normal price, which it doesn't tell in advance"}. A registration usually can't be refunded.`, action: price ? `Buy for ${price}` : "Buy it" }))) return;
    setRes(await api(`/api/accounts/${a.registrar}/trial`, { method: "POST", body: { domain: got.domain, price: got.price } }));
    await refresh("/api/accounts", "/api/portfolio", "/api/summary");
  };
  return (
    <div className="space-y-6">
      <p className="text-ink-2">The go-live check asks the registrar everything it will tell without buying. Only a real order shows that your balance, contact details and permissions are accepted. Pick any cheap name you wouldn't mind owning.</p>
      {a.proven && <p className="text-ok">This account has already bought {a.proven.domain}, on {a.proven.at.slice(0, 10)}. You don't need another test.</p>}
      <form onSubmit={(e) => e.preventDefault()} className="flex items-end gap-2"><Field label="1. A name to buy" className="flex-1"><Input value={d} placeholder="my-test-name.com" onChange={(e) => { setD(e.target.value); setGot(null); setRes(null); }} /></Field>
        <Button type="submit" disabled={!name.includes(".")} onClick={async () => { setRes(null); setGot({ domain: name, ...(await api(`/api/accounts/${a.registrar}/test`, { method: "POST", body: { domain: name } })) }); }}>Check price</Button></form>
      {got && (got.available && !got.premium ? <div className="space-y-3"><p><span className="text-ok">{got.domain} is available</span>{price ? <> for <b className="num font-semibold">{price}</b>.</> : ". The registrar doesn't tell its price."}</p>
        {!res?.ok && <Button variant="primary" onClick={buy}><ShoppingCart className="size-4" />2. Buy it as a test</Button>}</div>
        : <p className="text-warn">{got.available ? `${got.domain} is a premium name. Pick an ordinary one.` : got.available === false ? `${got.domain} isn't available. Pick another.` : `The check failed: ${got.message}`}</p>)}
      {res && (res.ok ? <p className="flex items-center gap-2 font-medium text-ok" role="status"><CircleCheck className="size-4" />It works. {res.domain} is yours, and this account is marked as tested.</p>
        : <div role="status"><p className="flex items-center gap-2 font-medium text-bad"><CircleX className="size-4" />The purchase didn't go through</p><p className="mt-1.5 text-ink-2">{res.message || res.status}</p><p className="mt-1.5 text-ink-3">The name is still on Auto-register. Remove it there if you don't want it.</p></div>)}
    </div>
  );
}
