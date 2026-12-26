import { BellRing, ChartLine, RefreshCw, Trash2 } from "lucide-react";
import { lazy, Suspense, useEffect, useState } from "react";
import { toast } from "sonner";
import { PageHead, useSummary } from "@/shell";
import { api, refresh, useData } from "@/lib/api";
import { useFilters } from "@/lib/store";
import { ago, cn } from "@/lib/util";
import { Button, Empty, Field, Input, Panel, Section, Select, Sheet, Stats, Tabs, Textarea, Tip, type Opt } from "@/ui/controls";
import { DomainName, Status } from "@/ui/domain";
import { Found, useNames } from "@/ui/list";
import { type Col, DataTable } from "@/ui/table";
import { priceCol } from "@/ui/price";
import { ServiceSwitch } from "./schedule";

export const fmt = (v: any, cur = "") => (v === null || v === undefined ? "–" : `${Number(v).toLocaleString("en-US", { maximumFractionDigits: 2 })} ${cur ?? ""}`.trim());
const change = (r: any) => (r.price != null && r.prev_price ? ((r.price - r.prev_price) / r.prev_price) * 100 : null);
export const Pct = ({ v }: { v: number | null }) => <span className={cn("num font-medium", v === null || v === 0 ? "text-ink-3" : v < 0 ? "text-bad" : "text-ok")}>{v === null ? "–" : `${v > 0 ? "+" : ""}${v.toFixed(1)}%`}</span>;
function Spark({ v }: { v: number[] }) {
  if (!v || v.length < 2) return <span className="text-ink-3">–</span>;
  const lo = Math.min(...v), d = Math.max(...v) - lo || 1, y = (p: number) => 21 - ((p - lo) / d) * 18;
  return <svg viewBox="0 0 90 24" className={cn("h-6 w-[90px]", v[v.length - 1] >= v[0] ? "text-ok" : "text-bad")}><polyline fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinejoin="round" strokeLinecap="round" points={v.map((p, i) => `${(i / (v.length - 1)) * 88 + 1},${y(p)}`).join(" ")} /></svg>;
}
/** The chart library is half as big as all the rest of the app, so it is read only for this page. */
const readChart = () => import("@/ui/price-chart").catch(() => ({ default: (_: { hist: any[]; currency?: string }) => <p className="text-ink-3">The chart could not be loaded. Reload the page to try again.</p> }));
const PriceChart = lazy(readChart);
export default function Prices() {
  useEffect(() => { readChart(); }, []);
  const { data: s } = useSummary(), { data: rowsD } = useData<any[]>("/api/prices", 5000), { data: alerts } = useData<any[]>("/api/alerts", 5000), { data: src } = useData<any[]>("/api/price-sources"), rows = rowsD ?? [];
  const [f, set, filters] = useFilters("prices", { st: "", source: "sedo", every: 60 as number | "", pct: 10 as number | "", dir: "both" }, ["source", "every", "pct", "dir"]), [names, setNames] = useState(""), [chart, setChart] = useState<any>(null);
  const { data: hist } = useData<any[]>(chart ? `/api/prices/${chart.id}/history` : null), c = (k: string) => rows.filter((r) => r.status === k).length, found = useNames(names), n = found.total;
  const cols: Col[] = [
    { id: "domain", head: "Domain", w: "minmax(220px,1.6fr)", sort: (r) => r.domain, cell: (r) => <DomainName name={r.domain} /> },
    priceCol,
    { id: "source", head: "Source", w: "168px", sort: (r) => r.source, cell: (r) => src?.find((x) => x.key === r.source)?.label ?? r.source },
    { id: "status", head: "Status", w: "112px", sort: (r) => r.status, cell: (r) => <span title={r.error}><Status s={r.status} /></span> },
    { id: "price", head: "Price", w: "130px", first: -1, sort: (r) => r.price, cell: (r) => <span className="num font-medium">{fmt(r.price, r.currency)}</span> },
    { id: "change", head: "Change", w: "96px", first: -1, sort: change, cell: (r) => <span title={`Was ${fmt(r.prev_price, r.currency)}`}><Pct v={change(r)} /></span> },
    { id: "at", head: "Alert at", w: "86px", cell: (r) => <span className="num text-ink-2">{r.direction === "up" ? "+" : r.direction === "down" ? "−" : "±"}{r.threshold_pct}%</span> },
    { id: "checked", head: "Checked", w: "104px", cell: (r) => <span className="num text-ink-2" title={`Every ${r.every_min} min`}>{ago(r.last_checked)}</span> },
    { id: "trend", head: "Trend", w: "118px", cell: (r) => <Spark v={r.trend} /> },
    { id: "act", head: "", w: "132px", right: true, cell: (r) => <span className="flex justify-end gap-1">
      <Tip text="Price history"><span><Button size="icon" variant="ghost" aria-label="Price history" onClick={() => setChart(r)}><ChartLine className="size-3.5" /></Button></span></Tip>
      <Tip text="Check now"><span><Button size="icon" variant="ghost" aria-label="Check now" onClick={async () => { await api(`/api/prices/${r.id}/check`, { method: "POST" }); await refresh("/api/prices"); }}><RefreshCw className="size-3.5" /></Button></span></Tip>
      <Tip text="Stop watching"><span><Button size="icon" variant="ghost" aria-label="Stop watching" onClick={async () => { await api(`/api/prices/${r.id}`, { method: "DELETE" }); await refresh("/api/prices"); }}><Trash2 className="size-3.5" /></Button></span></Tip></span> },
  ];
  return (
    <>
      <PageHead title="Price alerts" sub="Follow asking prices on the marketplaces. You're emailed about every change, and moves past your threshold are flagged."><ServiceSwitch k="price_enabled" on={s?.switches.price_enabled} label="Service" /></PageHead>
      <Stats loading={!rowsD} items={[{ label: "Watching", value: rows.length, ...filters.tile({}) }, { label: "Alerts", value: c("alert"), tone: "bad", ...filters.tile({ st: "alert" }) }, { label: "Rising", value: c("rising"), tone: "ok", ...filters.tile({ st: "rising" }) }, { label: "Falling", value: c("falling"), tone: "bad", ...filters.tile({ st: "falling" }) }, { label: "Errors", value: c("error"), tone: "warn", ...filters.tile({ st: "error" }) }]} />
      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        <Section title="Watch listings">
          <div className="grid gap-4 md:grid-cols-2"><div><Field label="Names"><Textarea className="min-h-32 flex-1" placeholder={"brandname.com\nanother.io"} value={names} onChange={(e) => setNames(e.target.value)} /></Field><Found of={found} /></div>
            <div className="grid grid-cols-2 content-start gap-4"><Field label="Marketplace"><Select value={f.source} onChange={(source) => set({ source })} options={(src ?? []).map((x) => { const [name, note] = x.label.split(/ \(|\)/); return [x.key, name, note] as Opt; })} /></Field><Field label="Check every (minutes)"><Input type="number" min={5} value={f.every} onChange={(e) => set({ every: e.target.value === "" ? "" : +e.target.value })} /></Field>
              <Field label="Flag moves from (%)"><Input type="number" step={0.5} value={f.pct} onChange={(e) => set({ pct: e.target.value === "" ? "" : +e.target.value })} /></Field><Field label="Flag"><Select value={f.dir} onChange={(dir) => set({ dir })} options={[["both", "Either way"], ["down", "Drops only"], ["up", "Rises only"]]} /></Field>
              <Button variant="primary" className="col-span-2" disabled={!n || found.busy} onClick={async () => { const r = await api("/api/prices", { method: "POST", body: { domains: names, source: f.source, every_min: Number(f.every) || 60, threshold_pct: Number(f.pct) || 10, direction: f.dir } }); setNames(""); toast.success(`Watching ${r.added} ${r.added === 1 ? "listing" : "listings"}`); await refresh("/api/prices"); }}>Watch prices</Button></div></div>
        </Section>
        <Section title="Recent alerts">{alerts?.length ? <div className="divide-y divide-line">{alerts.slice(0, 6).map((a) => <div key={a.id} className="flex items-center justify-between gap-3 py-2"><div className="min-w-0"><DomainName name={a.domain} /><div className="num text-xs text-ink-3">{fmt(a.prev_price)} to {fmt(a.price)}, {ago(a.at)}</div></div><Pct v={a.change_pct} /></div>)}</div> : <p className="text-ink-3">No price has passed your threshold yet.</p>}</Section>
      </div>
      <Panel className="flex h-0 min-h-[24rem] grow basis-0 flex-col overflow-hidden">
        <div className="border-b border-line px-6 py-4"><Tabs className="inline-flex" value={f.st} onChange={(st) => set({ st })} options={[["", "All", rows.length], ...(["alert", "rising", "falling", "stable", "queued", "unlisted", "error"].map((k) => [k, k[0].toUpperCase() + k.slice(1), c(k)]) as [string, string, number][])]} /></div>
        <DataTable loading={!rowsD} id="prices" className="flex-1" cols={cols} rows={rows.filter((r) => !f.st || r.status === f.st)} rowKey={(r) => String(r.id)} empty={<Empty icon={BellRing} title={rows.length ? "Nothing in this state" : "No listings watched"}>{rows.length ? "" : "Add names above. Sedo and GoDaddy need their keys under Settings."}</Empty>} />
      </Panel>
      <Sheet wide open={!!chart} onClose={() => setChart(null)} title={chart && <span className="domain-name select-text">{chart.domain}</span>} sub={chart && `${chart.source}, now ${fmt(chart.price, chart.currency)}`}>
        {(hist?.length ?? 0) < 2 ? <Empty icon={ChartLine} title="Not enough history yet">The chart appears after the second price check.</Empty> : <Suspense fallback={<div className="h-80" />}><PriceChart hist={hist!} currency={chart?.currency} /></Suspense>}
      </Sheet>
    </>
  );
}
