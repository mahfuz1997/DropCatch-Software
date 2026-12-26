import { RotateCcw, SlidersHorizontal } from "lucide-react";
import { useMemo, useState } from "react";
import { toast } from "sonner";
import { ClearFilters } from "@/ui/list";
import { PageHead } from "@/shell";
import { api, refresh, setData, useData } from "@/lib/api";
import { useFilters } from "@/lib/store";
import { act, Button, confirm, Empty, Panel, SearchBox, Select, Sheet, Stats, Switch, type Opt } from "@/ui/controls";
import { LearningPanel, times } from "@/ui/learning";
import { type Col, DataTable } from "@/ui/table";

const KINDS: Record<string, string> = { auto: "From the name", lookup: "Free registry lookup", import: "Imported number", manual: "Your own check" };
function Weight({ f, save }: { f: any; save: (id: string, b: any) => Promise<void> }) {
  const [v, setV] = useState<number>(f.weight);
  const send = act(async () => { if (v !== f.weight) { await save(f.id, { weight: v }); toast.success(`${f.name}: weight ${v}`); } });
  return (
    <span className="flex items-center gap-3"><input type="range" min={0} max={5} step={0.25} value={v} aria-label={`Weight of ${f.name}`} onChange={(e) => setV(+e.target.value)} onPointerUp={send} onKeyUp={send} onBlur={send} style={{ "--fill": `${v * 20}%` } as React.CSSProperties} className="w-24" />
      <b className={`num w-9 text-right font-semibold ${v === 1 ? "text-ink-3" : "text-accent-text"}`}>{v}×</b>{f.learned && f.learned !== 1 ? <span className="num text-xs text-ink-3" title="Corrected by daily learning. Set a weight yourself to override it.">learned {times(f.learned)}</span> : null}</span>
  );
}
export default function Rules() {
  const { data } = useData("/api/score/factors"), all: any[] = data?.factors ?? [], [f, set, filters] = useFilters("rules", { cat: "", kind: "", q: "", changed: "" }), [gen, bump] = useState(0), [read, setRead] = useState<any>(null);
  const cats = useMemo(() => [...new Set(all.map((x) => x.category))], [data]); // eslint-disable-line
  const shown = useMemo(() => all.filter((x) => (!f.cat || x.category === f.cat) && (!f.kind || x.kind === f.kind) && (!f.changed || (f.changed === "2" ? x.learned && x.learned !== 1 : x.scored && (!x.enabled || x.weight !== x.default))) && (!f.q || `${x.name} ${x.description}`.toLowerCase().includes(f.q))), [data, f]); // eslint-disable-line
  const save = async (id: string, body: any) => { await api(`/api/score/factors/${id}`, { method: "PUT", body }); setData("/api/score/factors", (o) => ({ ...o, factors: o.factors.map((x: any) => (x.id === id ? { ...x, ...body, ...(body.weight === undefined ? {} : { learned: null }) } : x)) })); };
  const cols: Col[] = [
    { id: "on", head: "Use", w: "76px", cell: (x) => x.scored ? <span className="flex"><Switch label={`Use ${x.name}`} checked={!!x.enabled} onChange={(enabled) => save(x.id, { enabled })} /></span> : null },
    { id: "name", head: "Parameter", w: "minmax(220px,1.2fr)", sort: (x) => x.name, cell: (x) => <div><div className="truncate font-medium">{x.name}</div><div className="truncate text-xs text-ink-3">{x.category}, {KINDS[x.kind]?.toLowerCase()}</div></div> },
    { id: "how", head: "How it's measured", w: "minmax(280px,2.4fr)", cell: (x) => <button type="button" title="Read all of it" onClick={() => setRead(x)} className="line-clamp-2 text-left text-xs whitespace-normal text-ink-2 hover:text-ink">{x.description}</button> },
    { id: "points", head: "Points", w: "116px", cell: (x) => <span className="num text-ink-2">{x.points}</span> },
    { id: "weight", head: "Weight", w: "250px", first: -1, sort: (x) => (x.scored ? x.weight : null), cell: (x) => x.scored ? <Weight key={`${x.id}${gen}`} f={x} save={save} /> : <span className="text-ink-3">Checklist only</span> },
    { id: "source", head: "Source", w: "90px", dim: true, cell: (x) => x.source },
  ];
  return (
    <>
      <PageHead title="Scoring rules" sub="Each parameter adds or removes points. The weight multiplies them: 0 turns one off, 2 doubles it. Changes apply everywhere, including the auto-buy limit.">
        <Button variant="danger" onClick={async () => { if (await confirm({ title: "Reset every weight to its default?", action: "Reset weights", danger: true })) { await api("/api/score/factors/reset", { method: "POST" }); await refresh("/api/score/factors"); bump(gen + 1); toast.success("Defaults restored"); } }}><RotateCcw className="size-4" />Reset all</Button>
      </PageHead>
      <Stats loading={!data} items={[{ label: "Parameters", value: all.length, ...filters.tile({}) }, ...Object.entries(KINDS).map(([k, label]) => ({ label, value: all.filter((x) => x.kind === k).length, ...filters.tile({ kind: k }) })), { label: "Changed by you", value: all.filter((x) => x.scored && (!x.enabled || x.weight !== x.default)).length, tone: "accent" as const, ...filters.tile({ changed: "1" }) }]} />
      <LearningPanel />
      <Panel className="flex h-0 min-h-[30rem] grow basis-0 flex-col overflow-hidden">
        <div className="flex flex-wrap items-center gap-2 border-b border-line px-6 py-4"><SearchBox value={f.q} onChange={(q) => set({ q })} placeholder="Search parameters" />
          <Select size="sm" prefix="Category" value={f.cat} onChange={(cat) => set({ cat })} options={[["", "All"], ...cats.map((c) => [c, c] as Opt)]} /><Select size="sm" prefix="Measured" value={f.kind} onChange={(kind) => set({ kind })} options={[["", "Any way"], ...Object.entries(KINDS)] as Opt[]} />
          <Select size="sm" prefix="Show" value={f.changed} onChange={(changed) => set({ changed })} options={[["", "All"], ["1", "Changed by you"], ["2", "Changed by learning"]]} /><ClearFilters of={filters} /><span className="num ml-auto text-ink-3">{shown.length} shown</span></div>
        <DataTable loading={!data} id="rules" className="flex-1" rowH={58} cols={cols} rows={shown} rowKey={(x) => x.id} dimRow={(x) => x.scored && !x.enabled} empty={<Empty icon={SlidersHorizontal} title="No parameters match" />} />
      </Panel>
      <Sheet open={!!read} onClose={() => setRead(null)} title={read?.name} sub={read && `${read.category}, ${KINDS[read.kind]?.toLowerCase()}`}>
        {read && <div className="space-y-4"><p>{read.description}</p><dl className="grid grid-cols-[6rem_1fr] gap-y-2 text-ink-2">{read.points && <><dt className="text-ink-3">Points</dt><dd className="num">{read.points}</dd></>}{read.source && <><dt className="text-ink-3">Source</dt><dd>{read.source}</dd></>}</dl></div>}</Sheet>
      <p className="text-xs text-ink-3">The name score weighs words and meaning 47%, extension 27%, length 13% and brandability 13%, and a weak extension scales down the rest. Company and brand fit adds up to 8, buyer demand up to 6, market signals up to 25, and risks subtract. A famous trademark caps the score at 10.</p>
    </>
  );
}
