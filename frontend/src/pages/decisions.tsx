import { ListChecks } from "lucide-react";
import { useDeferredValue , useState } from "react";
import { toast } from "sonner";
import { PageHead } from "@/shell";
import { api, refresh, useData } from "@/lib/api";
import { useFilters } from "@/lib/store";
import { ago, dtm, int, usd, type Tone } from "@/lib/util";
import { Tick, Button, confirm, Empty, Panel, SearchBox, Section, Select, Stats, SwitchRow, Tabs, type Opt } from "@/ui/controls";
import { DomainName, ScoreBadge, Tag } from "@/ui/domain";
import { ClearFilters, CsvButton, useLabels } from "@/ui/list";
import { type Col, DataTable } from "@/ui/table";

const DO: Record<string, [string, Tone]> = { chosen: ["Chosen", "info"], planned: ["Planned", "info"], bought: ["Bought", "ok"], practice: ["Practice", "accent"], waiting: ["Next in line", "neutral"], replaced: ["Replaced", "warn"], switched: ["Changed account", "warn"], resumed: ["Went on", "info"], held: ["Held back", "warn"], skipped: ["Left alone", "neutral"], missed: ["Missed", "bad"], lost: ["Lost", "bad"], failed: ["Failed", "bad"] };
const OUT: Record<string, [string, Tone]> = { free: ["Still free: yours", "ok"], stayed: ["Was free: yours", "ok"], taken: ["Someone took it", "warn"] };
export async function setPractice(on: boolean) {
  if (!(await confirm({ title: on ? "Start practice mode?" : "Leave practice mode?", action: on ? "Start practising" : "Buy for real",
    body: on ? "DropCatch goes on choosing and planning, but buys nothing by itself. It writes down what it would have bought and checks afterwards whether you would have got it. Races running now are stopped. The Register button and Manual race still buy." : "From now on DropCatch buys for real again, inside your limits." }))) return;
  await api("/api/practice", { method: "PUT", body: { on } }); await refresh("/api/practice", "/api/summary", "/api/watches", "/api/schedules"); toast.success(on ? "Practice mode is on" : "DropCatch buys for real again");
}
const PRACTICE: Record<string, (r: any) => boolean> = { "": () => true, sure: (r) => r.how === "free" || ["free", "stayed"].includes(r.outcome), contested: (r) => r.how === "race" && r.outcome === "taken", waiting: (r) => r.how === "race" && !r.outcome };
export default function Decisions() {
  const [only, setOnly] = useState(""), ptile = (k: string) => ({ on: only === k, onClick: () => setOnly(only === k ? "" : k) });
  const [f, set, filters] = useFilters("decisions", { tab: "log", q: "", do: "", days: 0 }, ["tab"]), q = useDeferredValue(f.q.trim()), path = `/api/decisions?q=${encodeURIComponent(q)}&do=${f.do}&days=${f.days}`, { data } = useData(path, 10_000), { data: pr } = useData("/api/practice", 15_000), label = useLabels(), c = data?.counts ?? {};
  const cols: Col[] = [
    { id: "at", head: "When (UTC)", w: "130px", first: -1, sort: (r) => r.at, cell: (r) => <span className="num text-ink-2" title={ago(r.at)}>{dtm(r.at)}</span> },
    { id: "domain", head: "Domain", w: "minmax(180px,1.2fr)", sort: (r) => r.domain, cell: (r) => <DomainName name={r.domain} /> },
    { id: "do", head: "Decision", w: "142px", sort: (r) => r.do, cell: (r) => <Tag tone={DO[r.do]?.[1]}>{DO[r.do]?.[0] ?? r.do}</Tag> },
    { id: "why", head: "Reason", w: "minmax(260px,3fr)", cell: (r) => <span className="line-clamp-2 whitespace-normal text-ink-2" title={r.why}>{r.why.charAt(0).toUpperCase() + r.why.slice(1)}{r.n > 1 && <span className="text-ink-3">, {r.n} times</span>}</span> },
    { id: "score", head: "Score", w: "84px", first: -1, sort: (r) => r.score, cell: (r) => <ScoreBadge score={r.score == null ? null : Math.round(r.score)} domain={r.domain} /> },
    { id: "registrar", head: "Account", w: "130px", sort: (r) => r.registrar || null, cell: (r) => <span className="truncate text-ink-2">{r.registrar ? label(r.registrar) : "–"}</span> }];
  const pcols: Col[] = [
    { id: "domain", head: "Domain", w: "minmax(180px,1.4fr)", sort: (r) => r.domain, cell: (r) => <DomainName name={r.domain} /> },
    { id: "score", head: "Score", w: "84px", first: -1, sort: (r) => r.score, cell: (r) => <ScoreBadge score={r.score == null ? null : Math.round(r.score)} domain={r.domain} /> },
    { id: "at", head: "When (UTC)", w: "130px", first: -1, sort: (r) => r.at, cell: (r) => <span className="num text-ink-2">{dtm(r.at)}</span> },
    { id: "how", head: "How", w: "150px", sort: (r) => r.how, cell: (r) => <span className="text-ink-2">{r.how === "free" ? "Was free" : "Race at the drop"}</span> },
    { id: "out", head: "Would you have it?", w: "minmax(170px,1fr)", sort: (r) => r.outcome, cell: (r) => { const o = r.how === "free" && !r.outcome ? OUT.free : OUT[r.outcome]; return o ? <span className="flex items-center gap-2"><Tag tone={o[1]}>{o[0]}</Tag>{r.by_whom && <span className="truncate text-xs text-ink-3">{r.by_whom}</span>}</span> : <span className="text-ink-3">Checked after the drop</span>; } },
    { id: "price", head: "Price", w: "96px", first: -1, sort: (r) => r.price, cell: (r) => <span className="num">{usd(r.price)}</span> },
    { id: "registrar", head: "Account", w: "130px", sort: (r) => r.registrar, cell: (r) => <span className="truncate text-ink-2">{label(r.registrar)}</span> }];
  return (
    <>
      <PageHead title="Decisions" sub="What DropCatch did by itself, and why. Kept for half a year.">{f.tab === "log" && <CsvButton onClick={() => { location.href = `${path}&csv_file=true`; }} />}{f.tab === "practice" && pr?.names > 0 && <Button variant="ghost" onClick={async () => { if (await confirm({ title: "Clear the practice list?", action: "Clear", danger: true })) { await api("/api/practice", { method: "DELETE" }); await refresh("/api/practice"); } }}>Clear the list</Button>}</PageHead>
      <div><Tabs className="inline-flex" value={f.tab} onChange={(tab) => set({ tab })} options={[["log", "What it did"], ["practice", "Practice mode", pr?.on ? "on" : undefined]]} /></div>
      {f.tab === "log" ? <>
        <Stats loading={!data} items={[{ label: "Chosen or planned", value: (c.chosen ?? 0) + (c.planned ?? 0), ...filters.tile({ do: "chosen,planned", days: 30 }) }, { label: "Bought", value: c.bought ?? 0, tone: "ok", ...filters.tile({ do: "bought", days: 30 }) }, { label: "Missed or lost", value: (c.missed ?? 0) + (c.lost ?? 0), ...filters.tile({ do: "missed,lost", days: 30 }) }, { label: "Left alone", value: (c.skipped ?? 0) + (c.held ?? 0), ...filters.tile({ do: "skipped,held", days: 30 }) }, { label: "Failed", value: c.failed ?? 0, tone: "bad", ...filters.tile({ do: "failed", days: 30 }) }]} />
        <Panel className="flex h-0 min-h-[28rem] grow basis-0 flex-col overflow-hidden"><div className="flex flex-wrap items-center gap-3 border-b border-line px-6 py-4"><SearchBox value={f.q} onChange={(q) => set({ q })} /><Select size="sm" prefix="Decision" value={f.do} onChange={(v) => set({ do: v })} options={[["", "All"], ...(f.do.includes(",") ? [[f.do, f.do.split(",").map((k) => DO[k as keyof typeof DO]?.[0]).join(" or ")] as Opt] : []), ...Object.entries(DO).map(([k, [l]]) => [k, l] as Opt)]} />{f.days > 0 && <Tick checked onChange={() => set({ days: 0 })}>Last 30 days</Tick>}<ClearFilters of={filters} /><span className="ml-auto text-ink-3">The figures above count the last 30 days</span></div>
          <DataTable rowH={58} loading={!data} id="decisions" className="flex-1" cols={cols} rows={data?.rows ?? []} rowKey={(r) => String(r.id)} empty={<Empty icon={ListChecks} title={f.q || f.do ? "Nothing matches" : "No decisions yet"}>{f.q || f.do ? "" : "Once a daily list chooses names, or a name on Auto-register drops, each step is written down here."}</Empty>} /></Panel></>
      : <>
        <Section title="Practice mode"><SwitchRow title="Choose and plan, but buy nothing by itself" checked={!!pr?.on} onChange={setPractice}>{pr?.on ? "On. Your spending limits count as if it had bought." : "Off: DropCatch buys for real."}</SwitchRow></Section>
        <Stats loading={!pr} items={[{ label: "Would have tried", value: pr?.names ?? 0, ...ptile("") }, { label: "Would be yours", value: pr?.sure ?? 0, tone: "ok", ...ptile("sure") }, { label: "Someone else took it", value: pr?.contested ?? 0, tip: "In a real race you might have been faster", ...ptile("contested") }, { label: "Waiting for the drop", value: pr?.waiting ?? 0, ...ptile("waiting") }, { label: "Would have cost", value: usd(pr?.cost ?? 0), onClick: ptile("sure").onClick }]} />
        <Panel className="flex h-0 min-h-[24rem] grow basis-0 flex-col overflow-hidden"><DataTable loading={!pr} id="practice" className="flex-1" cols={pcols} rows={(pr?.rows ?? []).filter(PRACTICE[only])} rowKey={(r) => r.domain} empty={<Empty icon={ListChecks} title="Nothing practised yet">{pr?.on ? "Names appear here when DropCatch would have bought them." : "Switch practice mode on for a few days to see what it would buy."}</Empty>} /></Panel></>}
    </>);
}
