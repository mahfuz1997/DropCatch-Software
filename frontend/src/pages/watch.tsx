import { RefreshCw, ShieldCheck, Trash2, TriangleAlert } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { toast } from "sonner";
import { Quote } from "@/ui/quote";
import { celebrate } from "@/fx/caught";
import { Link } from "wouter";
import { PageHead, useSummary } from "@/shell";
import { api, refresh, useData } from "@/lib/api";
import { openScore, useFilters, useUi } from "@/lib/store";
import { inSt, ago, CLOSED, cn, dt, statusOf, until } from "@/lib/util";
import { Button, confirm, Empty, Field, Fold, Input, Panel, SearchBox, Section, Select, Stats, Textarea, Tick, Tip } from "@/ui/controls";
import { Coupon, DomainName, ScoreBadge, Status } from "@/ui/domain";
import { ClearFilters, AccountSelect, Found, PriceFilters, useNames, useAccount, useCouponHint, useLabels } from "@/ui/list";
import { type Col, DataTable, SelectionBar, useSelection } from "@/ui/table";
import { ANY_ESTIMATE, Price, priceCol, usePriced } from "@/ui/price";
import { sendToServer } from "./server";
import { ServiceSwitch } from "./schedule";

const STATES = ["queued", "taken", "expired", "redemption", "pending_delete", "available", "registering", "secured", "lost", "needs_attention", "error"];
export const register = (r: any, account: string) => async () => {
  if (!(await confirm({ title: `Register ${r.domain} now?`, body: <>This buys the name through {account}.<Quote domain={r.domain} registrar={r.registrar} /></>, action: "Register name" }))) return;
  const x = await api(`/api/watches/${r.id}/register`, { method: "POST" });
  if (x.ok) celebrate(r.domain, r.registrar, account); else toast.error(`${r.domain} was not registered`, { description: x.message });
  await refresh("/api/watches");
};
const WATCHING = ["queued", "taken", "expired", "redemption", "pending_delete", "error"];
export default function Watch() {
  const { data: s } = useSummary(), { data } = useData<any[]>("/api/watches", 3000), { data: gate } = useData("/api/score/settings"), rows = data ?? [], label = useLabels(), hint = useCouponHint(), account = useAccount(), sel = useSelection();
  const [f, set, filters] = useFilters("watch", { st: "", q: "", every: 15 as number | "", reg: "", mode: "auto", max: "", coupon: "", minScore: "", win: true, ...ANY_ESTIMATE }, ["every", "reg", "mode", "max", "coupon", "minScore", "win"]);
  const [names, setNames] = useState(() => { const n = useUi.getState().watchNames; if (n) queueMicrotask(() => useUi.getState().set({ watchNames: "" })); return n; });
  const c = (...k: string[]) => rows.filter((r) => k.includes(r.status)).length, found = useNames(names), n = found.total, [priced, waiting] = usePriced(f, rows);
  const next = rows.filter((r) => !CLOSED.includes(r.status) && r.next_check).map((r) => r.next_check).sort()[0];
  const ready = rows.filter((r) => ["available", "registering"].includes(r.status)), stuck = c("needs_attention"), shown = rows.filter((r) => priced(r) && inSt(f.st, r.status) && (!f.q || r.domain.includes(f.q)));
  const check = async (id: number) => { await api(`/api/watches/${id}/check`, { method: "POST" }); };
  const drop = async (list: any[]) => { for (const r of list) await api(`/api/watches/${r.id}`, { method: "DELETE" }); await refresh("/api/watches"); };
  const picked = rows.filter((r) => sel.sel.has(r.domain));
  const cols: Col[] = [
    { id: "domain", head: "Domain", w: "minmax(220px,1.6fr)", sort: (r) => r.domain, cell: (r) => <DomainName name={r.domain}><Coupon code={r.coupon} /></DomainName> },
    { id: "score", head: "Score", w: "108px", first: -1, sort: (r) => r.score, cell: (r) => <span title={r.min_score != null ? `This watch buys from ${r.min_score}` : undefined}><ScoreBadge score={r.score} domain={r.domain} />{r.min_score != null && <span className="num ml-1.5 text-xs text-ink-3">min {r.min_score}</span>}</span> },
    priceCol,
    { id: "status", head: "Status", w: "146px", sort: (r) => r.status, cell: (r) => <Status s={r.status} /> },
    { id: "drop", head: "Estimated drop", w: "142px", sort: (r) => r.estimated_drop, cell: (r) => <span className="num text-ink-2" title={r.confidence ? `Confidence: ${String(r.confidence).toLowerCase()}` : undefined}>{dt(r.estimated_drop)}</span> },
    { id: "next", head: "Next check", w: "100px", sort: (r) => (CLOSED.includes(r.status) ? null : r.next_check), cell: (r) => <span className="num text-ink-2" title={`Every ${r.every_min} min. ${r.checks} checks, last ${ago(r.last_checked)}`}>{CLOSED.includes(r.status) ? "–" : ago(r.next_check)}</span> },
    { id: "registrar", head: "Registrar", w: "140px", sort: (r) => label(r.registrar), cell: (r) => label(r.registrar) },
    { id: "mode", head: "Mode", w: "116px", sort: (r) => r.mode, cell: (r) => (r.mode === "auto" ? "Auto-register" : "Alert only") },
    { id: "note", head: "Note", w: "minmax(180px,1.4fr)", dim: true, cell: (r) => <span title={r.note} className={cn(["error", "needs_attention"].includes(r.status) && "text-warn")}>{r.rejections ? `${r.rejections} of 5 account errors. ` : ""}{r.note}</span> },
    { id: "act", head: "", w: "178px", right: true, cell: (r) => <span className="flex justify-end gap-1">
      {r.status === "available" && <Button size="sm" variant="primary" onClick={register(r, label(r.registrar))}>Register</Button>}
      <Tip text="Check now"><span><Button size="icon" variant="ghost" aria-label={`Check ${r.domain} now`} onClick={async () => { await check(r.id); await refresh("/api/watches"); }}><RefreshCw className="size-3.5" /></Button></span></Tip>
      <Tip text="Stop watching"><span><Button size="icon" variant="ghost" aria-label={`Stop watching ${r.domain}`} onClick={() => drop([r])}><Trash2 className="size-3.5" /></Button></span></Tip></span> },
  ];
  return (
    <>
      <PageHead title="Auto-register" sub="Watch names that are about to drop. DropCatch registers them, or alerts you, as soon as they are free."><ServiceSwitch k="watch_enabled" on={s?.switches.watch_enabled} label="Service" /></PageHead>
      {s && !s.switches.watch_enabled && <p className="text-warn">The service is off: names are not checked until you switch it on.</p>}
      <Stats loading={!data} items={[{ label: "Watching", value: c(...WATCHING), ...filters.tile({ st: WATCHING.join() }, sel.clear) }, { label: "Free now", value: ready.length, tone: "ok", ...filters.tile({ st: "available,registering" }, sel.clear) }, { label: "Registered", value: c("secured"), tone: "ok", ...filters.tile({ st: "secured" }, sel.clear) }, { label: "Lost", value: c("lost"), tone: "bad", ...filters.tile({ st: "lost" }, sel.clear) }, { label: "Needs attention", value: stuck, tone: "warn", ...filters.tile({ st: "needs_attention" }, sel.clear) }, { label: "Next check in", value: next ? until(next) : "–" }]} />
      <AnimatePresence initial={false}>
        {stuck > 0 && <motion.div key="stuck" id="w-paused" initial={{ opacity: 0, y: -8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className="flex flex-wrap items-center gap-3 rounded-[1.75rem] border border-warn/35 bg-warn/8 px-5 py-3.5">
          <TriangleAlert className="size-5 shrink-0 text-warn" /><div className="min-w-0 flex-1 basis-56"><b className="font-semibold">{stuck} {stuck === 1 ? "name is" : "names are"} paused after five account errors.</b> <span className="text-ink-2">Check the account's credentials and balance, then add each name again to resume.</span></div>
          <Button size="sm" onClick={() => set({ st: "needs_attention", q: "", ...ANY_ESTIMATE })}>Show them</Button><Link href="/accounts" className="text-xs font-medium underline">Registrar accounts</Link></motion.div>}
        {ready.length > 0 && <motion.div key="ready" exit={{ opacity: 0 }} className="tiles grid gap-4 md:grid-cols-2">{ready.slice(0, 4).map((r, i) => <div key={r.id} data-tile className={cn("flex min-h-48 flex-col rounded-[1.75rem] p-7 last:odd:md:col-span-2", i % 4 === 0 || i % 4 === 3 ? "tile-pop" : "tile-grad")}>
          <span className="text-lg font-medium">{statusOf(r.status)[0]}</span><div className="fit my-auto" style={{ "--n": Math.max(9, r.domain.length), "--max": "4.25rem" } as React.CSSProperties}><div className="leading-[1.25] font-[650] tracking-[-0.05em]"><span title="Double-click to copy" className="domain-name whitespace-nowrap select-text">{r.domain}</span></div></div>
          <div className="flex flex-wrap items-center justify-between gap-3"><span className="min-w-0 flex-1 font-medium"><Price domain={r.domain} className="mr-4">{(v) => <>Est. price {v}</>}</Price>{r.score != null && <button type="button" className="underline decoration-current/40 underline-offset-4 hover:decoration-current" onClick={(e) => openScore(r.domain, e.currentTarget)}>Scores {r.score}</button>}{r.score != null && r.available_since && ", "}{r.available_since ? `free ${ago(r.available_since)}` : r.score == null ? r.note : ""}</span>
            {r.status === "available" && <Button size="lg" variant={i % 4 === 0 || i % 4 === 3 ? "dark" : "white"} onClick={register(r, label(r.registrar))}>Register now</Button>}</div></div>)}</motion.div>}
        {ready.slice(4).map((r) => <motion.div key={r.id} layout initial={{ opacity: 0, scale: 0.98 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0, scale: 0.98 }} className="flex flex-wrap items-center gap-x-5 gap-y-2 rounded-[1.75rem] border border-line bg-panel px-6 py-3.5">
          <Status s={r.status} /><span className="text-[0.9375rem]"><DomainName name={r.domain} /></span><ScoreBadge score={r.score} domain={r.domain} /><Price domain={r.domain} /><span className="min-w-0 flex-1 basis-32 truncate text-ink-2">{r.note || (r.available_since ? `Free ${ago(r.available_since)}` : "")}</span>
          {r.status === "available" && <Button variant="primary" onClick={register(r, label(r.registrar))}>Register now</Button>}</motion.div>)}
      </AnimatePresence>
      <Section title="Watch names">
        <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
          <div><Field label="Names"><Textarea className="min-h-36 flex-1" placeholder={"expired-brand.com\nretiredshop.net"} value={names} onChange={(e) => setNames(e.target.value)} /></Field><Found of={found} /></div>
          <div className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-3">
              <Field label="When it's free"><Select value={f.mode} onChange={(mode) => set({ mode })} options={[["auto", "Register it"], ["notify", "Only alert me"]]} /></Field>
              <Field label="Registrar"><AccountSelect value={f.reg} onChange={(reg) => set({ reg })} /></Field>
              <Field label="Check every (minutes)"><Input type="number" min={1} value={f.every} onChange={(e) => set({ every: e.target.value === "" ? "" : +e.target.value })} /></Field>
              <Field label="Maximum price"><Input type="number" step="0.01" placeholder="No limit" value={f.max} onChange={(e) => set({ max: e.target.value })} /></Field>
              <Field label="Minimum score"><Input type="number" min={0} max={100} placeholder={gate?.gate ? `${gate.min_score} (shared setting)` : "Off"} value={f.minScore} onChange={(e) => set({ minScore: e.target.value })} /></Field>
              <Field label="Coupon code"><Input placeholder="Optional" title={hint} value={f.coupon} onChange={(e) => set({ coupon: e.target.value })} /></Field>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-3"><Tick checked={f.win} onChange={(win) => set({ win })}>Also race a window at the predicted drop</Tick>
              <Button variant="primary" disabled={!n || found.busy} onClick={async () => {
                const r = await api("/api/watches", { method: "POST", body: { domains: names, every_min: Number(f.every) || 15, registrar: account(f.reg), mode: f.mode, auto_window: f.win, max_price: f.max, coupon: f.coupon.trim(), min_score: f.minScore } });
                setNames(""); toast.success(`Watching ${r.added} ${r.added === 1 ? "name" : "names"}`, r.skipped?.length ? { description: `Skipped ${r.skipped.length} that are not domain names: ${r.skipped.slice(0, 3).join(", ")}` } : undefined); await refresh("/api/watches", "/api/summary");
              }}>Watch {n > 1 ? `${n} names` : "name"}</Button></div>
          </div>
        </div>
        <div className="mt-5"><Fold title="How retries work"><p className="max-w-[80ch] text-ink-2">Checks use RDAP, then WHOIS, and a failed lookup never counts as free. While a name is free, automatic mode retries every 10 seconds: "taken" answers, rate limits and timeouts don't stop it. Five account errors in a row pause that name. A name only counts as lost once someone else holds it.</p></Fold></div>
      </Section>
      <Panel className="flex h-0 min-h-[26rem] grow basis-0 flex-col overflow-hidden">
        <div id="w-filters" className="flex flex-wrap items-center gap-2 border-b border-line px-6 py-4"><SearchBox value={f.q} onChange={(q) => set({ q })} />
          <Select size="sm" prefix="Status" value={f.st} onChange={(st) => set({ st })} options={[["", `All (${rows.length})`], ...(f.st.includes(",") ? [[f.st, f.st.startsWith("available") ? "Free now" : "Watching"] as [string, string]] : []), ...STATES.filter((k) => c(k) || f.st === k).map((k) => [k, `${statusOf(k)[0]} (${c(k)})`] as [string, string])]} /><PriceFilters f={f} set={set} /><ClearFilters of={filters} then={sel.clear} /></div>
        <DataTable loading={!data || waiting} id="watch" className="flex-1" cols={cols} rows={shown} rowKey={(r) => r.domain} selection={sel} empty={<Empty icon={ShieldCheck} title={rows.length ? "No names match" : "Nothing watched yet"} action={rows.length > 0 && <Button onClick={filters.clear ?? undefined}>Clear filters</Button>}>{rows.length ? "" : "Paste names above, or press Watch next to a name in any list."}</Empty>} />
      </Panel>
      <SelectionBar selection={sel}>
        <Button size="sm" onClick={async () => { for (const r of picked) await check(r.id); await refresh("/api/watches"); }}>Check now</Button>
        {s?.server.linked && <Button size="sm" onClick={async () => { if (await sendToServer(picked.map((r) => r.domain), picked.length)) sel.clear(); }}>Move to my server</Button>}
        <Button size="sm" variant="danger" onClick={async () => { if (await confirm({ title: `Stop watching ${picked.length} ${picked.length === 1 ? "name" : "names"}?`, action: "Stop watching", danger: true })) { await drop(picked); sel.clear(); } }}>Stop watching</Button>
      </SelectionBar>
    </>
  );
}
