import { Search, SearchCheck } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { useLocation } from "wouter";
import { PageHead } from "@/shell";
import { api, refresh, useData } from "@/lib/api";
import { usePrefs, useUi } from "@/lib/store";
import { ago, cn, dt, statusOf } from "@/lib/util";
import { act, Button, confirm, Empty, Fold, Input, Panel, Skeleton, Stats, toneText } from "@/ui/controls";
import { DomainName, Status, Tag } from "@/ui/domain";
import { useAccount } from "@/ui/list";
import { type Col, DataTable } from "@/ui/table";
import { PricePanel, priceCol } from "@/ui/price";
import { registerNames, useBuy } from "@/lib/buy";
import { RegisterButton } from "@/ui/register";
import { RACE } from "./race";

const STAGES: Record<string, string> = {
  active: "Registered and in use. The owner can renew it any time.",
  grace: "Expired, but the owner can still renew at the normal price for up to about 45 days.",
  redemption: "Deleted by the registrar. Only the old owner can restore it, for a fee, for about 30 days.",
  pending_delete: "Locked for deletion. Nobody can renew it, and it drops to the public in about 5 days.",
  available: "Not registered. Anyone can register it now.",
};
const VERDICT: Record<string, string> = { available: "Available", active: "Taken", grace: "Expired (grace)", redemption: "Redemption", pending_delete: "Pending delete", error: "Lookup failed", unknown: "Unknown" };

export default function Check() {
  const [q, setQ] = useState(""), [r, setR] = useState<any>(null), [busy, setBusy] = useState(false), [stage, setStage] = useState(""), { data: h } = useData(`/api/lookups?stage=${stage}`), [, go] = useLocation(), account = useAccount(), ui = useUi();
  const look = async (name: string) => {
    const d = name.trim().toLowerCase(); if (!d) return;
    setQ(d); setBusy(true);
    try { setR(await api(`/api/check?domain=${encodeURIComponent(d)}`)); await refresh("/api/lookups"); } finally { setBusy(false); }
  };
  useEffect(() => { if (ui.lookup) { const d = ui.lookup; ui.set({ lookup: "" }); act(look)(d); } }, [ui.lookup]); // eslint-disable-line
  const mine = useBuy((s) => !!r && s.lots.some((l) => l.rows.some((x) => x.domain === r.domain && x.step === "yours"))); // bought since it was looked up
  const tone = r && (r.stage === "error" ? "bad" : statusOf(r.stage)[1]);
  const cols: Col[] = [
    { id: "domain", head: "Domain", w: "minmax(220px,1.6fr)", sort: (x) => x.domain, cell: (x) => <DomainName name={x.domain} /> },
    priceCol,
    { id: "stage", head: "Result", w: "138px", sort: (x) => x.stage, cell: (x) => <Status s={x.stage} label={VERDICT[x.stage]} /> },
    { id: "expires", head: "Expires", w: "138px", sort: (x) => x.expires, cell: (x) => <span className="num text-ink-2">{dt(x.expires)}</span> },
    { id: "drop", head: "Estimated drop", w: "138px", sort: (x) => x.estimated_drop, cell: (x) => <span className="num text-ink-2">{dt(x.estimated_drop)}</span> },
    { id: "source", head: "Source", w: "90px", spare: true, dim: true, cell: (x) => String(x.source || "").toUpperCase() },
    { id: "at", head: "Checked", w: "112px", first: -1, sort: (x) => x.at, cell: (x) => <span className="num text-ink-2">{ago(x.at)}</span> },
    { id: "act", head: "", w: "172px", right: true, cell: (x) => <span className="flex justify-end gap-1.5"><Button size="sm" variant="ghost" onClick={() => look(x.domain)}>Again</Button><RegisterButton r={x} account={account("auto")} /></span> },
  ];
  const facts: [string, string][] | null = r && [["Registrar", r.registrar ? `${r.registrar}${r.registrar_iana_id ? ` (IANA ${r.registrar_iana_id})` : ""}` : "–"], ["Registered", dt(r.registered)], ["Expires", dt(r.expires)], ["Last changed", dt(r.last_changed)], ["Nameservers", (r.nameservers ?? []).join(", ") || "–"], ["DNSSEC", r.dnssec == null ? "–" : r.dnssec ? "Signed" : "Unsigned"], ["Answered by", `${r.server || "–"} (${String(r.source || "").toUpperCase()})`], ["Checked", `${dt(r.checked_at)} UTC`]];
  const tile = (k: string) => ({ on: stage === k, onClick: () => setStage(stage === k ? "" : k) });
  return (
    <>
      <PageHead title="Availability checker" sub="Asks the registry over RDAP, then WHOIS. A failed lookup is shown as failed, never as available." />
      <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); act(look)(q); }}>
        <div className="relative flex-1"><Search className="absolute top-1/2 left-5 size-5 -translate-y-1/2 text-ink-3" /><Input data-search autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="example.com" aria-label="Domain to look up" className="h-14 rounded-full bg-panel pl-12 text-lg" /></div>
        <Button type="submit" variant="primary" busy={busy} className="h-14 px-8 text-base">Look up</Button>
      </form>
      <AnimatePresence mode="wait">
        {busy && !r ? <Skeleton key="s" className="h-48" /> : r && <motion.div key={r.domain + r.checked_at} initial={{ opacity: 0, y: 12 }} animate={{ opacity: busy ? 0.5 : 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.28, ease: [0.22, 1, 0.36, 1] }}>
          <Panel className="p-7">
            <div className="flex flex-wrap items-start justify-between gap-6"><div><DomainName name={r.domain} /><div className={cn("text-6xl leading-[1.15] font-[650] tracking-[-0.055em]", tone === "neutral" ? "text-ink" : toneText(tone))}>{mine ? "Yours" : VERDICT[r.stage] || r.stage}</div><p className="mt-1 max-w-[60ch] text-ink-2">{mine ? "You have just registered it." : r.note || STAGES[r.stage]}</p></div>
              {r.estimated_drop && <div className="sm:text-right"><div className="text-xs text-ink-3">Estimated drop, {ago(r.estimated_drop)}</div><div className="num text-xl font-semibold">{dt(r.estimated_drop)} UTC</div>{r.confidence && <div className="text-xs text-ink-3">Confidence: {String(r.confidence).toLowerCase()}</div>}</div>}</div>
            <PricePanel domain={r.domain} className="mt-6" />
            {r.timeline?.length > 0 && <div className="mt-6 flex overflow-x-auto pb-1">{r.timeline.map((t: any, i: number) => <div key={t.stage} title={STAGES[t.stage]} className="relative min-w-32 flex-1 pr-3">
              <div className="flex items-center"><motion.span initial={{ scale: 0 }} animate={{ scale: 1 }} transition={{ delay: 0.1 + i * 0.07 }} className={cn("size-3 shrink-0 rounded-full", t.current ? "bg-accent ring-4 ring-accent/25" : "bg-line-strong")} />{i < r.timeline.length - 1 && <span className="ml-2 h-px flex-1 bg-line-strong" />}</div>
              <div className={cn("mt-2.5 font-medium", !t.current && "text-ink-2")}>{VERDICT[t.stage] || t.stage}</div><div className="num text-xs text-ink-3">{t.start ? dt(t.start) : ""}</div></div>)}</div>}
            {!mine && ["pending_delete", "redemption", "grace", "available"].includes(r.stage) && <div className="mt-6 flex flex-wrap gap-2">
              {r.stage === "available" && <Button variant="primary" onClick={() => registerNames([{ domain: r.domain }], account("auto"))}>Register</Button>}
              <Button variant={r.stage === "available" ? "plain" : "primary"} onClick={async () => { await api("/api/watches", { method: "POST", body: { domains: r.domain, every_min: 15, registrar: account("") } }); toast.success(`Watching ${r.domain}`, { description: "It is registered for you when it drops, if it passes your score limit." }); }}>Watch and auto-register</Button>
              <Button onClick={() => { ui.set({ window: { domain: r.domain, drop: r.estimated_drop } }); go("/schedule"); }}>Schedule a window</Button>
              <Button onClick={() => { const p = usePrefs.getState(), o = { ...RACE, ...p.filters.race }; p.set({ filters: { ...p.filters, race: { ...o, domains: `${o.domains}\n${r.domain}`.trim() } } }); go("/race"); }}>Add to manual race</Button></div>}
            {r.stage !== "error" && <div className="mt-6 border-t border-line pt-5"><dl className="grid gap-x-8 gap-y-3 sm:grid-cols-2 lg:grid-cols-4">{facts!.map(([k, v]) => <div key={k} className="min-w-0"><dt className="text-xs text-ink-3">{k}</dt><dd className="num break-words">{v}</dd></div>)}</dl>
              {r.statuses?.length > 0 && <div className="mt-4 flex flex-wrap gap-1.5">{r.statuses.map((x: string) => <Tag key={x}>{x}</Tag>)}</div>}
              <div className="mt-5"><Fold title="Raw answer"><pre className="max-h-80 overflow-auto rounded-lg bg-sunk p-3 font-mono text-xs select-text">{typeof r.raw === "string" ? r.raw : JSON.stringify(r.raw, null, 2)}</pre></Fold></div></div>}
          </Panel></motion.div>}
      </AnimatePresence>
      <Stats loading={!h} items={[{ label: "Lookups", value: h?.stats.lookups ?? 0, ...tile("") }, { label: "Available", value: h?.stats.available ?? 0, tone: "ok", ...tile("available") }, { label: "Pending delete", value: h?.stats.dropping ?? 0, tone: "warn", ...tile("pending_delete") }]} />
      <Panel className="flex h-0 min-h-[22rem] grow basis-0 flex-col overflow-hidden"><div className="flex items-center justify-between border-b border-line px-6 py-4"><h2 className="text-xl font-semibold tracking-[-0.03em]">Lookup history</h2><Button size="sm" variant="ghost" disabled={!h?.rows.length} onClick={async () => { if (await confirm({ title: "Clear the lookup history?", action: "Clear history", danger: true })) { await api("/api/lookups", { method: "DELETE" }); await refresh("/api/lookups"); } }}>Clear history</Button></div>
        <DataTable loading={!h} id="lookups" className="flex-1" cols={cols} rows={h?.rows ?? []} rowKey={(x) => String(x.id)} empty={<Empty icon={SearchCheck} title="No lookups yet">Type a name above to ask its registry.</Empty>} /></Panel>
    </>
  );
}
