import { BadgeCheck, BriefcaseBusiness, CloudDownload, FileSpreadsheet, FileUp, HandCoins, MessageSquareText, Pencil, Plus, RefreshCw, Tags, Trash2, TriangleAlert } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { PageHead, useSummary } from "@/shell";
import { api, refresh, useData } from "@/lib/api";
import { useFilters } from "@/lib/store";
import { cn, csvOf, day } from "@/lib/util";
import { Tick, Button, confirm, Empty, Field, Input, Panel, SearchBox, Section, Select, Sheet, Stats, Tabs, Textarea, Tip } from "@/ui/controls";
import { DomainName, ScoreBadge, Status } from "@/ui/domain";
import { ClearFilters, CsvButton, Found, PriceFilters, useDraft, useLabels, useNames } from "@/ui/list";
import { BulkPrice } from "@/ui/bulkprice";
import { AtomSheet, ImportSheet } from "@/ui/importer";
import { Selling } from "@/ui/selling";
import { Meters, stopBuying } from "@/ui/spending";
import { type Col, DataTable } from "@/ui/table";
import { BuyersPanel } from "@/ui/buyers";
import { ANY_ESTIMATE, PriceBox, priceCol, usePriced } from "@/ui/price";
import { ReportSheet } from "@/ui/report";
import { SalePanel } from "@/ui/sale";

const usd = (v: number | null | undefined) => (v === null || v === undefined ? "–" : `${v < 0 ? "−" : ""}$${Math.abs(v).toLocaleString("en-US", { maximumFractionDigits: 2 })}`);
const ADVICE: Record<string, [string, string, number]> = { drop: ["Let go", "text-bad", 0], think: ["Unsure", "text-warn", 1], keep: ["Renew", "text-ok", 2] };
/** What DropCatch saw when it looked for a bought name in the account. */
const SEEN: Record<string, [string, string]> = { yes: ["Seen in your registrar account after the purchase", "text-ok"], registry: ["The registry shows it at your registrar", "text-ok"], no: ["Bought, but not seen in your account. Ask the registrar", "text-bad"] };
export default function Portfolio() {
  const { data } = useData("/api/portfolio", 10_000), { data: sum } = useSummary(), rows: any[] = data?.rows ?? [], s = data?.summary, label = useLabels();
  const [f, set, filters] = useFilters("portfolio", { q: "", st: "owned", due: false, ...ANY_ESTIMATE }, ["st"]), [edit, setEdit] = useState<any>(null), [adding, setAdding] = useState(false), [selling, setSelling] = useState(false), [report, setReport] = useState(false), [pricing, setPricing] = useState(false), [reading, setReading] = useState(false), [atom, setAtom] = useState(false), cuts = rows.filter((r) => r.cut);
  const lower = async (r: any) => { if (!(await confirm({ title: `Lower ${r.domain} to ${usd(r.cut.price)}?`, body: `${r.cut.why}. ${r.listed || r.sale_page ? "Change the price where it is listed too." : ""}`, action: `Ask ${usd(r.cut.price)}` }))) return; await api(`/api/portfolio/${r.id}`, { method: "PATCH", body: { asking: r.cut.price } }); await refresh("/api/portfolio", "/api/summary"); toast.success(`Asking price is now ${usd(r.cut.price)}`); };
  const c = (k: string) => rows.filter((r) => r.status === k).length, [priced, waiting] = usePriced(f, rows), shown = rows.filter((r) => priced(r) && (!f.due || (r.days_left ?? 99) <= 30) && (!f.st || r.status === f.st) && (!f.q || r.domain.includes(f.q)));
  const hide = f.st === "owned" ? ["status", "profit"] : f.st ? ["status", "advice"] : [], cols: Col[] = ([
    { id: "domain", head: "Domain", w: "minmax(190px,1.6fr)", sort: (r) => r.domain, cell: (r) => <DomainName name={r.domain}>{r.asked > 0 && <Tip text={`${r.asked} ${r.asked === 1 ? "person" : "people"} asked about it${r.offer ? `, best offer ${usd(r.offer)}` : ""}`}><span className="ml-2 inline-flex align-middle text-info" aria-label={r.offer ? `Offer ${usd(r.offer)}` : "Someone asked"}><MessageSquareText className="size-4" /></span></Tip>}{r.registry && r.status === "owned" && <Tip text={r.registry[0].toUpperCase() + r.registry.slice(1)}><span className="ml-2 inline-flex align-middle text-warn" aria-label={r.registry}><TriangleAlert className="size-4" /></span></Tip>}{SEEN[r.confirmed] && <Tip text={SEEN[r.confirmed][0]}><span className={cn("ml-2 inline-flex align-middle", SEEN[r.confirmed][1])} aria-label={SEEN[r.confirmed][0]}>{r.confirmed === "no" ? <TriangleAlert className="size-4" /> : <BadgeCheck className="size-4" />}</span></Tip>}</DomainName> },
    { id: "score", head: "Score", w: "76px", first: -1, sort: (r) => r.score, cell: (r) => <ScoreBadge score={r.score} domain={r.domain} /> },
    priceCol,
    { id: "status", head: "Status", w: "104px", sort: (r) => r.status, cell: (r) => <Status s={r.status} /> },
    { id: "registrar", head: "Registrar", w: "108px", sort: (r) => r.registrar, cell: (r) => <span className="truncate text-ink-2">{r.registrar ? label(r.registrar) : "–"}</span> },
    { id: "registered", head: "Registered", w: "108px", first: -1, sort: (r) => r.registered_at, cell: (r) => <span className="num text-ink-2">{day(r.registered_at) || "–"}</span> },
    { id: "expires", head: "Renew by", w: "142px", sort: (r) => (r.status === "owned" ? r.expires : null), cell: (r) => r.status !== "owned" || !r.expires ? <span className="text-ink-3">–</span> : <span className={cn("num", r.days_left <= 7 ? "text-bad" : r.days_left <= 30 ? "text-warn" : "text-ink-2")}>{day(r.expires)}, {r.days_left < 0 ? "past" : `${r.days_left}d`}</span> },
    { id: "paid", head: "Paid", w: "92px", first: -1, sort: (r) => r.paid, cell: (r) => <span className="num" title={r.estimated ? "The registrar didn't report the price: this is your usual price" : ""}>{r.cost === null ? "–" : `${r.estimated ? "~" : ""}${usd(r.paid)}`}</span> },
    { id: "asking", head: "Asking", w: "146px", first: -1, sort: (r) => r.asking, cell: (r) => <span className="num inline-flex items-center gap-2 font-medium">{usd(r.asking)}{r.cut && <button type="button" onClick={() => lower(r)} className="rounded-full bg-warn/13 px-2 text-2xs leading-5.5 text-warn hover:bg-warn/25">Try {usd(r.cut.price)}</button>}</span> },
    { id: "advice", head: "Renew?", tip: "What another year costs against what it is likely to bring in", w: "104px", sort: (r) => (r.advice ? ADVICE[r.advice.do][2] : null), cell: (r) => r.advice ? <Tip text={r.advice.why[0].toUpperCase() + r.advice.why.slice(1) + "."}><span className={cn("font-medium", ADVICE[r.advice.do][1])}>{ADVICE[r.advice.do][0]}</span></Tip> : <span className="text-ink-3">–</span> },
    { id: "profit", head: "Profit", w: "96px", first: -1, sort: (r) => r.profit, cell: (r) => <span className={cn("num font-medium", r.profit > 0 ? "text-ok" : r.profit < 0 ? "text-bad" : "text-ink-3")}>{usd(r.profit)}</span> },
    { id: "act", head: "", w: "104px", right: true, cell: (r) => <span className="flex justify-end gap-1">
      <Tip text="Edit"><span><Button size="icon" variant="ghost" aria-label={`Edit ${r.domain}`} onClick={() => setEdit(r)}><Pencil className="size-3.5" /></Button></span></Tip>
      <Tip text="Read the registry's expiry date"><span><Button size="icon" variant="ghost" aria-label={`Check ${r.domain}`} onClick={async () => { const x = await api(`/api/portfolio/${r.id}/check`, { method: "POST" }); await refresh("/api/portfolio"); if (!x.ok) toast.error("The registry didn't answer"); }}><RefreshCw className="size-3.5" /></Button></span></Tip>
      <Tip text="Remove from this list"><span><Button size="icon" variant="ghost" aria-label={`Remove ${r.domain}`} onClick={async () => { if (await confirm({ title: `Remove ${r.domain} from this list?`, body: "It stays registered in your account. To keep its costs in your profit, mark it Sold or Let go instead.", action: "Remove", danger: true })) { await api(`/api/portfolio/${r.id}`, { method: "DELETE" }); await refresh("/api/portfolio", "/api/summary"); } }}><Trash2 className="size-3.5" /></Button></span></Tip></span> },
  ] as Col[]).filter((x) => !hide.includes(x.id));
  return (
    <>
      <PageHead title="Portfolio" sub="Every name DropCatch registers is added here. You're reminded 30, 7 and 1 day before each one expires."><Button onClick={() => setReport(true)}><FileSpreadsheet className="size-4" />Profit report</Button><Button onClick={() => setSelling(true)}><HandCoins className="size-4" />Sell names</Button><Button onClick={() => setPricing(true)}><Tags className="size-4" />Price names</Button><Button onClick={() => setReading(true)}><CloudDownload className="size-4" />From an account</Button><Button onClick={() => setAtom(true)}><FileUp className="size-4" />Import from Atom</Button><Button onClick={() => setAdding(true)}><Plus className="size-4" />Add names</Button>{sum && !sum.spending.stopped && <Button variant="danger" onClick={() => stopBuying(true)}>Stop all buying</Button>}</PageHead>
      <Stats loading={!data} loud="Profit so far" items={[{ label: "Owned", value: s?.owned ?? 0, ...filters.tile({ st: "owned" }) }, { label: "Paid for them", value: usd(s?.invested), onClick: () => setReport(true) }, { label: "Asking in total", value: usd(s?.asking), onClick: () => setPricing(true) }, { label: "Sold", value: s?.sold ?? 0, ...filters.tile({ st: "sold" }) }, { label: "Profit so far", value: usd(s?.profit), tip: "Sales, less what sold and let-go names cost", onClick: () => setReport(true) }, { label: "Due in 30 days", value: s?.due ?? 0, tone: "warn", tip: s?.due_cost ? `About ${usd(s.due_cost)} to renew them all` : "", ...filters.tile({ st: "owned", due: true }) }]} />
      <Section title="Spending"><Meters /></Section>
      {data?.learned.sales > 0 && <p className="px-1 text-ink-3">{data.learned.factor ? `Suggested prices are adjusted to ${Math.round(data.learned.factor * 100)}% from your own ${data.learned.sales} sales.` : `${data.learned.sales} of ${data.learned.need} sales recorded. From ${data.learned.need} on, your own prices correct the suggestions.`}</p>}
      {cuts.length > 0 && <p className="px-1 text-ink-2">{cuts.length} {cuts.length === 1 ? "name has" : "names have"} had no offer for half a year or more. Press the suggested price beside the asking price to lower it.</p>}
      <Panel className="flex h-0 min-h-[26rem] grow basis-0 flex-col overflow-hidden">
        <div className="flex flex-wrap items-center gap-3 border-b border-line px-6 py-4"><Tabs className="inline-flex" value={f.st} onChange={(st) => set({ st })} options={[["owned", "Owned", c("owned")], ["sold", "Sold", c("sold")], ["gone", "Let go", c("gone")], ["", "All", rows.length]]} /><SearchBox value={f.q} onChange={(q) => set({ q })} /><PriceFilters f={f} set={set} />{f.due && <Tick checked onChange={() => set({ due: false })}>Due in 30 days</Tick>}<ClearFilters of={filters} /><span className="ml-auto"><CsvButton onClick={() => csvOf("portfolio.csv", ["domain", "status", "registrar", "registered_at", "expires", "cost", "renewals", "renewal", "asking", "sold_price", "sold_at", "profit", "score", "notes"], shown)} /></span></div>
        <DataTable loading={!data || waiting} id="portfolio" className="flex-1" cols={cols} rows={shown} rowKey={(r) => String(r.id)} empty={<Empty icon={BriefcaseBusiness} title={rows.length ? "No names match" : "No names yet"} action={rows.length ? <Button onClick={() => { filters.clear?.(); set({ st: "" }); }}>Clear filters</Button> : <Button onClick={() => setAdding(true)}>Add names you own</Button>}>{rows.length ? "" : "Names appear here when DropCatch registers them. You can also add the ones you already have."}</Empty>} />
      </Panel>
      <Sheet open={!!edit} onClose={() => setEdit(null)} title={edit?.domain}>{edit && <Edit key={edit.id} r={edit} close={() => setEdit(null)} />}</Sheet>
      <BulkPrice open={pricing} onClose={() => setPricing(false)} />
      <ImportSheet open={reading} onClose={() => setReading(false)} />
      <AtomSheet open={atom} onClose={() => setAtom(false)} />
      <ReportSheet open={report} onClose={() => setReport(false)} />
      <Sheet open={selling} onClose={() => setSelling(false)} title="Sell your names">{selling && <Selling rows={rows} />}</Sheet>
      <Sheet open={adding} onClose={() => setAdding(false)} title="Add names you own" sub="Expiry dates are read from the registry.">{adding && <Add close={() => setAdding(false)} />}</Sheet>
    </>
  );
}
function Edit({ r, close }: { r: any; close: () => void }) {
  const [d, set] = useDraft<any>({ ...r, registered_at: day(r.registered_at), expires: day(r.expires), sold_at: day(r.sold_at) });
  const inp = (k: string, l: string, type = "number", hint?: string) => <Field label={l} hint={hint}><Input type={type} min={type === "number" ? 0 : undefined} step={type === "number" ? "any" : undefined} value={d[k] ?? ""} onChange={(e) => set({ [k]: e.target.value })} /></Field>;
  const save = async () => {
    const was: any = { ...r, registered_at: day(r.registered_at), expires: day(r.expires), sold_at: day(r.sold_at) };
    const body = Object.fromEntries(["status", "sold_price", "sold_at", "asking", "floor", "cost", "renewals", "renewal", "registrar", "registered_at", "expires", "notes"].filter((k) => String(d[k] ?? "") !== String(was[k] ?? "")).map((k) => [k, d[k]]));
    await api(`/api/portfolio/${r.id}`, { method: "PATCH", body });
    await refresh("/api/portfolio", "/api/summary"); close();
  };
  return (
    <div className="space-y-5">
      <Field label="Status"><Select value={d.status} onChange={(status) => set({ status })} options={[["owned", "Owned"], ["sold", "Sold"], ["gone", "Let go (not renewed)"]]} /></Field>
      <div className="grid gap-4 sm:grid-cols-2">
        {d.status === "sold" && <>{inp("sold_price", "Sold for ($, after fees)")}{inp("sold_at", "Sold on", "date")}</>}
        {inp("asking", "Asking price ($)")}{inp("floor", "Lowest price you'd take ($)", "number", "For marketplaces that ask for a floor or minimum")}{inp("cost", "Paid at registration ($)")}{inp("renewals", "Paid for renewals ($)")}{inp("renewal", "Renewal price a year ($)", "number", "Added to renewals when the registry shows a renewal")}{inp("registered_at", "Registered on", "date")}{inp("expires", "Expires on", "date")}{inp("registrar", "Registrar", "text")}
      </div>
      {r.suggest && d.status === "owned" && <PriceBox s={r.suggest} action={<Button size="sm" onClick={() => set({ asking: String(r.suggest.price) })}>Use it</Button>} />}
      {r.advice && d.status === "owned" && <p className="text-ink-2"><b className={ADVICE[r.advice.do][1]}>{{ keep: "Renew it", think: "Renewing is your call", drop: "Let it go" }[r.advice.do as string]}</b>: {r.advice.why}.</p>}
      {r.cut && d.status === "owned" && <p className="text-ink-2"><b className="text-warn">Lower the price to {usd(r.cut.price)}?</b> {r.cut.why}. <button type="button" className="underline" onClick={() => set({ asking: String(r.cut.price) })}>Use it</button></p>}
      {d.status === "owned" && <SalePanel r={r} />}
      {d.status === "owned" && <BuyersPanel domain={r.domain} />}
      <Field label="Notes"><Textarea className="font-sans" value={d.notes ?? ""} onChange={(e) => set({ notes: e.target.value })} /></Field>
      <div className="flex justify-end gap-2 border-t border-line pt-4"><Button onClick={close}>Cancel</Button><Button variant="primary" onClick={save}>Save</Button></div>
    </div>
  );
}
function Add({ close }: { close: () => void }) {
  const [text, setText] = useState(""), [cost, setCost] = useState(""), [reg, setReg] = useState(""), found = useNames(text);
  return (
    <div className="space-y-5">
      <div><Field label="Names"><Textarea className="min-h-48" placeholder={"brandname.com\nanother.io"} value={text} onChange={(e) => setText(e.target.value)} /></Field><Found of={found} /></div>
      <div className="grid gap-4 sm:grid-cols-2"><Field label="Paid for each ($)"><Input type="number" min={0} step="any" value={cost} onChange={(e) => setCost(e.target.value)} /></Field><Field label="Registrar"><Input value={reg} onChange={(e) => setReg(e.target.value)} /></Field></div>
      <div className="flex justify-end gap-2 border-t border-line pt-4"><Button onClick={close}>Cancel</Button><Button variant="primary" disabled={!found.total || found.busy} onClick={async () => { const r = await api("/api/portfolio", { method: "POST", body: { domains: text, cost, registrar: reg } }); await refresh("/api/portfolio"); toast.success(`${r.added} ${r.added === 1 ? "name" : "names"} added`); close(); }}>Add names</Button></div>
    </div>
  );
}
