import { ArrowUpRight, Check, Hourglass, RefreshCw, Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { PageHead } from "@/shell";
import { api, refresh, useData } from "@/lib/api";
import { useFilters } from "@/lib/store";
import { inSt, ago, copyText, dropDay, dtm } from "@/lib/util";
import { Button, confirm, Empty, Field, Input, Panel, Popover, SearchBox, Select, Sheet, Stats, Tabs, Textarea, Tip } from "@/ui/controls";
import { DomainName, ScoreBadge, Status } from "@/ui/domain";
import { ClearFilters, Found, NumFilter, PriceFilters, useNames } from "@/ui/list";
import { type Col, DataTable, SelectionBar, useSelection } from "@/ui/table";
import { ANY_ESTIMATE, priceCol, usePriced } from "@/ui/price";

export type Service = { key: string; label: string; link: string };
const again = () => refresh("/api/backorders", "/api/plan", "/api/summary");
const track = async (names: string[], s: Service) => { await api("/api/backorders", { method: "POST", body: { domains: names, service: s.key } }); await again(); toast.success(`${names.length === 1 ? names[0] : `${names.length} names`} tracked at ${s.label}`, { description: "After the drop, DropCatch looks up who got it." }); };
/** Orders for real, through your Dynadot account. */
const place = async (names: string[]) => {
  const what = names.length === 1 ? names[0] : `${names.length} names`;
  if (!(await confirm({ title: `Backorder ${what} at Dynadot?`, body: "Dynadot charges your account for each name it catches. If others ordered the same name, it goes to an auction instead. It counts in your spending limits on the day the name drops, at your usual backorder price.", action: "Place backorder" }))) return;
  const { placed } = await api("/api/backorders", { method: "POST", body: { domains: names, place: true } }), bad = placed.filter((x: any) => !x.ok);
  await again();
  if (bad.length < placed.length) toast.success(`Dynadot accepted ${placed.length - bad.length} of ${placed.length}`);
  if (bad.length) toast.error(`${bad[0].domain} was not accepted`, { description: bad[0].message + (bad.length > 1 ? ` (and ${bad.length - 1} more)` : "") });
};
export function Order({ name, services, api: ready, variant = "primary" }: { name: string; services: Service[]; api: boolean; variant?: "primary" | "plain" }) {
  return (
    <Popover align="end" className="w-92" trigger={<Button size="sm" variant={variant}>Backorder</Button>}>
      <p className="text-ink-2">Open a service, order the name there, then press Ordered. Ordering at several raises your chances. Check there what each one charges, and when.</p>
      <div className="mt-3 divide-y divide-line">{services.map((s) => (
        <div key={s.key} className="flex items-center gap-2 py-2.5"><b className="min-w-0 flex-1 truncate font-medium">{s.label}</b>
          {s.key === "dynadot" && ready ? <Button size="sm" variant="primary" onClick={() => place([name])}>Order now</Button> : <>
            <a href={s.link.replace("{d}", name)} target="_blank" rel="noopener noreferrer" onClick={() => { copyText(name).catch(() => {}); }} className="inline-flex h-8.5 items-center gap-1 rounded-full border border-line-strong bg-hover px-3.5 text-[0.8125rem] font-medium hover:bg-line-strong">Open<ArrowUpRight className="size-3.5" /></a>
            <Button size="sm" variant="ghost" onClick={() => track([name], s)}><Check className="size-3.5" />Ordered</Button></>}
        </div>))}</div>
    </Popover>
  );
}
export default function Backorders() {
  const [f, set, filters] = useFilters("backorders", { tab: "pick", q: "", min: 75, st: "", ...ANY_ESTIMATE }, ["tab"]), { data } = useData(`/api/backorders?min_score=${f.min}`, 20_000), services: Service[] = data?.services ?? [], sel = useSelection();
  const [adding, setAdding] = useState(false), [won, setWon] = useState<any>(null), rows: any[] = data?.rows ?? [], picks: any[] = data?.candidates ?? [];
  const name = (k: string) => services.find((s) => s.key === k)?.label ?? k, c = (...k: string[]) => rows.filter((r) => k.includes(r.status)).length;
  const mark = async (r: any, status: string) => { await api(`/api/backorders/${r.id}`, { method: "PATCH", body: { status } }); await again(); };
  const domain: Col = { id: "domain", head: "Domain", w: "minmax(220px,1.6fr)", sort: (r) => r.domain, cell: (r) => <DomainName name={r.domain} link={r.link} /> };
  const score: Col = { id: "score", head: "Score", w: "80px", first: -1, sort: (r) => r.score, cell: (r) => <ScoreBadge score={r.score} domain={r.domain} /> };
  const pickCols: Col[] = [domain, score, priceCol,
    { id: "drop", head: "Drops", w: "170px", sort: (r) => r.drop, cell: (r) => <span className="num text-ink-2">{!r.drop ? "–" : r.drop.length > 10 ? dtm(r.drop) : dropDay(r.drop)}</span> },
    { id: "from", head: "From", w: "120px", sort: (r) => r.from, cell: (r) => <span className="text-ink-2">{r.from === "watched" ? "Your watches" : "Daily drops"}</span> },
    { id: "act", head: "", w: "130px", right: true, cell: (r) => <Order name={r.domain} services={services} api={!!data?.api} /> }];
  const rowCols: Col[] = [domain, score, priceCol,
    { id: "service", head: "Service", w: "132px", sort: (r) => name(r.service), cell: (r) => name(r.service) },
    { id: "status", head: "Status", w: "150px", sort: (r) => r.status, cell: (r) => <Status s={`bo_${r.status}`} /> },
    { id: "drop", head: "Drops", w: "136px", sort: (r) => r.drop_at, cell: (r) => <span className="num text-ink-2">{r.drop_at ? dtm(r.drop_at) : "–"}</span> },
    { id: "who", head: "Registered at", w: "minmax(150px,1fr)", sort: (r) => r.registrar, cell: (r) => <span className="truncate text-ink-2">{r.registrar || (r.checked_at ? `Checked ${ago(r.checked_at)}` : "–")}</span> },
    { id: "act", head: "", w: "190px", right: true, cell: (r) => <span className="flex justify-end gap-1">
      {r.status === "caught" && <><Button size="sm" variant="primary" onClick={() => setWon(r)}>Won</Button><Button size="sm" onClick={() => mark(r, "lost")}>Lost</Button></>}
      {r.status === "placed" && <><Tip text="Ask the registry now"><span><Button size="icon" variant="ghost" aria-label={`Check ${r.domain}`} onClick={async () => { const x = await api(`/api/backorders/${r.id}/check`, { method: "POST" }); await again(); if (!x.status) toast(`${r.domain} hasn't changed hands yet`); }}><RefreshCw className="size-3.5" /></Button></span></Tip>
        <Button size="sm" variant="ghost" onClick={async () => { const api_ = r.via === "api"; if (!(await confirm({ title: `Cancel the backorder for ${r.domain}?`, body: api_ ? "It is cancelled at Dynadot." : `This only changes your list. Cancel it at ${name(r.service)} too.`, action: "Cancel backorder", danger: true }))) return; const x = await api(`/api/backorders/${r.id}/cancel`, { method: "POST" }); if (!x.ok) toast.error("Dynadot didn't cancel it", { description: x.message }); await again(); }}>Cancel</Button></>}
      {!["placed", "caught"].includes(r.status) && <Tip text="Remove from this list"><span><Button size="icon" variant="ghost" aria-label={`Remove ${r.domain}`} onClick={async () => { await api(`/api/backorders/${r.id}`, { method: "DELETE" }); await again(); }}><Trash2 className="size-3.5" /></Button></span></Tip>}</span> }];
  const pick = f.tab === "pick", [priced, waiting] = usePriced(pick ? f : ANY_ESTIMATE, picks), shown = (pick ? picks : rows).filter((r) => priced(r) && (pick || inSt(f.st, r.status)) && (!f.q || r.domain.includes(f.q)));
  return (
    <>
      <PageHead title="Backorders" sub="For names many people want, a drop-catching service has the best chance. Order them there and keep track here.">
        {data?.api && <Button onClick={async () => { const x = await api("/api/backorders/sync", { method: "POST" }); await again(); toast.success(x.added ? `${x.added} added from Dynadot` : "Nothing new at Dynadot"); }}><RefreshCw className="size-4" />Read from Dynadot</Button>}
        <Button onClick={() => setAdding(true)}>Add an order</Button></PageHead>
      <Stats loading={!data} items={[{ label: "Worth ordering", value: picks.length, ...filters.tile({ tab: "pick", min: f.min }, sel.clear) }, { label: "Waiting for the drop", value: c("placed"), ...filters.tile({ tab: "mine", st: "placed", min: f.min }, sel.clear) }, { label: "Caught by a service", value: c("caught"), tone: "warn", tip: "See at the service whether it's yours or goes to an auction", ...filters.tile({ tab: "mine", st: "caught", min: f.min }, sel.clear) }, { label: "Won", value: c("won"), tone: "ok", ...filters.tile({ tab: "mine", st: "won", min: f.min }, sel.clear) }, { label: "Lost", value: c("lost"), tone: "bad", ...filters.tile({ tab: "mine", st: "lost", min: f.min }, sel.clear) }]} />
      <Panel className="flex h-0 min-h-[29rem] grow basis-0 flex-col overflow-hidden">
        <div className="flex flex-wrap items-center gap-3 border-b border-line px-6 py-4"><Tabs className="inline-flex" value={f.tab} onChange={(tab) => { sel.clear(); set({ tab }); }} options={[["pick", "Worth ordering", picks.length], ["mine", "Your backorders", rows.length]]} /><SearchBox value={f.q} onChange={(q) => set({ q })} />{pick && <><NumFilter label="Score from" value={f.min} onChange={(min) => set({ min })} /><PriceFilters f={f} set={set} /></>}<ClearFilters of={filters} then={sel.clear} /></div>
        {pick ? <DataTable key="p" loading={!data || waiting} id="bo-pick" className="flex-1" cols={pickCols} rows={shown} rowKey={(r) => r.domain} selection={sel} empty={<Empty icon={Hourglass} title="No names about to drop">Names that score {f.min} or more and are about to be deleted appear here after Daily drops has run.</Empty>} />
          : <DataTable key="m" loading={!data} id="bo-mine" className="flex-1" cols={rowCols} rows={shown} rowKey={(r) => String(r.id)} empty={<Empty icon={Hourglass} title="No backorders yet">Order a name from the first tab, or add one you already placed.</Empty>} />}
      </Panel>
      {pick && <SelectionBar selection={sel}>{data?.api && <Button size="sm" variant="primary" onClick={async () => { await place([...sel.sel]); sel.clear(); }}>Backorder at Dynadot</Button>}
        {services.map((s) => <Button key={s.key} size="sm" onClick={async () => { await track([...sel.sel], s); sel.clear(); }}>Ordered at {s.label}</Button>)}</SelectionBar>}
      <Sheet open={adding} onClose={() => setAdding(false)} title="Add an order" sub="For backorders you placed yourself.">{adding && <Add services={services} close={() => setAdding(false)} />}</Sheet>
      <Sheet open={!!won} onClose={() => setWon(null)} title={`You won ${won?.domain}`} sub="It is added to your portfolio.">{won && <Won r={won} close={() => setWon(null)} />}</Sheet>
    </>
  );
}
function Add({ services, close }: { services: Service[]; close: () => void }) {
  const [text, setText] = useState(""), [at, setAt] = useState(services[0]?.key ?? ""), found = useNames(text), s = services.find((x) => x.key === at)!;
  return (
    <div className="space-y-5"><div><Field label="Names"><Textarea className="min-h-40" value={text} onChange={(e) => setText(e.target.value)} /></Field><Found of={found} /></div>
      <Field label="Ordered at"><Select value={at} onChange={setAt} options={services.map((x) => [x.key, x.label])} /></Field>
      <div className="flex justify-end gap-2 border-t border-line pt-4"><Button onClick={close}>Cancel</Button><Button variant="primary" disabled={!found.total || found.busy} onClick={async () => { await track([text], s); close(); }}>Keep track</Button></div></div>
  );
}
function Won({ r, close }: { r: any; close: () => void }) {
  const [price, setPrice] = useState("");
  return (
    <div className="space-y-5"><Field label="What it cost you ($)"><Input type="number" min={0} step="any" value={price} onChange={(e) => setPrice(e.target.value)} /></Field>
      <div className="flex justify-end gap-2 border-t border-line pt-4"><Button onClick={close}>Cancel</Button><Button variant="primary" disabled={price === ""} onClick={async () => { await api(`/api/backorders/${r.id}`, { method: "PATCH", body: { status: "won", price } }); await again(); await refresh("/api/portfolio"); close(); }}>Add to portfolio</Button></div></div>
  );
}
