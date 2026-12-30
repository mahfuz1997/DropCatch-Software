import { CalendarDays, Play, Plus, Trash2, Upload } from "lucide-react";
import { useMemo, useState } from "react";
import { toast } from "sonner";
import { Link } from "wouter";
import { PageHead } from "@/shell";
import { api, refresh, setData, useData } from "@/lib/api";
import { watchNames } from "@/lib/buy";
import { tellStates } from "@/lib/lists";
import { useFilters } from "@/lib/store";
import { ago, cn, day, dropDay, fileB64, int, saveCsv, tldBonus, tldOf, uniq, DROPPING } from "@/lib/util";
import { Button, CheckMark, DropFile, Empty, Field, FileButton, Input, SearchBox, Select, Stats, Tabs, Tick, Tip } from "@/ui/controls";
import { DomainName, ScoreBadge, Status, Tag, TldCount, Why, Rivals, RIVALS_TIP, rank } from "@/ui/domain";
import { AccountSelect, ClearFilters, ConfigButton, ConfigSheet, CsvButton, ListPanel, NumFields, NumFilter, PriceFilters, RunLine, useAccount } from "@/ui/list";
import { type Col, DataTable, useSelection, useSorted } from "@/ui/table";
import { ANY_ESTIMATE, priceCol, usePriced, worthCol } from "@/ui/price";
import { DateFilter, useDates, useDays } from "@/ui/dates";
import { useWhole } from "@/ui/whole";
import { BuyActions, RegisterButton } from "@/ui/register";
import { MinimumGuide } from "@/ui/minimum";

const PATH = "/api/drops?rows=true";
const kindOf = (s: string): [string, string][] => [["dropped", `${s}dropped names`], ["expiring", `${s}expiring names`]];

export default function Drops() {
  const { data } = useData(PATH, (d) => (d?.state.running ? 3000 : 60_000));
  const [f, set, filters] = useFilters("drops", { view: "free", day: "", min: 0, tld: "", mintld: 0, kind: "", ...ANY_ESTIMATE, q: "", reg: "" }, ["view", "reg"]);
  const [cfgOpen, setCfg] = useState(false), sel = useSelection();
  const c = data?.config, st = data?.state ?? {}, rows: any[] = st.rows ?? [];
  const free = rows.filter((r) => r.kind === "dropped" && ["available", "secured", "registering"].includes(r.status)), soon = rows.filter((r) => r.kind === "expiring" && !r.hidden), left = free.filter((r) => r.left), hidden = rows.filter((r) => r.hidden);
  const dayAfter = new Date(Date.now() + 864e5).toISOString().slice(0, 10);
  const all = useWhole(data ? "drops" : null, st.version, "drops", { ...f, mintld: 0, ended: true }, [{}]), every = f.view === "every", whole = every && all.ready; // every name on the lists, not only the best
  const base = ({ free, left, expiring: soon, hidden, every: all.here ? rows : [] } as Record<string, any[]>)[f.view] ?? rows, now = f.view === "free" || f.view === "left", dropOf = (r: any) => day(r.drop_day || r.drop);
  const today = new Date().toISOString().slice(0, 10), ownDates = useDates(now ? "" : f.day, base, dropOf), allDates = useDays(f.day, all.days, dropOf), dates = whole ? allDates : ownDates, days = now ? [] : dates.days.filter(([d]) => d >= today); // free names have dropped already
  const dayOpts: [string, string, number][] = [["", "All days", whole ? all.total : base.length], ...days.map(([d, n]) => [d, dropDay(d), n] as [string, string, number])];
  const [priced, waiting] = usePriced(whole ? ANY_ESTIMATE : f, base);
  const own = useMemo(() => base.filter((r) => dates.test(r) && priced(r) && (!every || !f.kind || r.kind === f.kind) && r.score >= f.min && (every || !f.mintld || (r.tlds ?? -1) >= f.mintld) && (!f.tld || r.domain.endsWith("." + f.tld)) && (!f.q || r.domain.includes(f.q))), [data, f, dates, priced]), shown = whole ? all.rows : own; // eslint-disable-line
  const reg = useAccount()(f.reg || c?.registrar);
  const recheck = async (domains: string[]) => {
    const out = await api<any[]>("/api/drops/recheck", { method: "POST", body: { domains: domains.slice(0, 300) } });
    const by = Object.fromEntries(out.map((r) => [r.domain, r]));
    setData(PATH, (o) => o && { ...o, state: { ...o.state, rows: o.state.rows.map((r: any) => by[r.domain] ?? r) } });
    if (out.length) tellStates(out.map((r) => r.domain), Object.fromEntries(out.map((r) => [r.domain, r.status])));
  };
  const cols: Col[] = [
    { id: "domain", head: "Domain", w: "minmax(186px,2fr)", sort: (r) => r.domain, cell: (r) => <DomainName name={r.domain}>{r.note?.startsWith("Auto-register") && <Tag tone="ok">Catching</Tag>}</DomainName> },
    { id: "score", head: "Score", w: "112px", sort: rank, first: -1, cell: (r) => <ScoreBadge score={r.score} domain={r.domain} row={r} /> },
    priceCol,
    { id: "tlds", head: "TLDs", tip: "The same name registered in other extensions", w: "78px", sort: (r) => r.tlds ?? null, first: -1, cell: (r) => <TldCount r={r} /> },
    { id: "status", head: "Registry", w: "138px", sort: (r) => r.status, cell: (r) => <span title={r.checked ? `Checked ${ago(r.checked)}` : r.drop_day ? "On the registry's deletion list. Checked again on its own day" : undefined}><Status s={r.status} /></span> },
    { id: "drop", head: "Drops", w: "96px", sort: (r) => dropOf(r) || null, cell: (r) => dropOf(r) && <span className={cn("num whitespace-nowrap", dropOf(r) <= dayAfter ? "font-medium text-ink" : "text-ink-2")} title={`${dropOf(r)}${r.drop_order ? `, number ${int(r.drop_order)} in that day's run (NameBio.com)` : ""}`}>{dropDay(dropOf(r))}</span> },
    worthCol(),
    { id: "rivals", head: "Rivals", tip: RIVALS_TIP, w: "80px", sort: (r) => r.rivals ?? null, cell: (r) => <Rivals p={r.rivals} /> },
    { id: "type", head: "Type", w: "136px", sort: (r) => r.type, cell: (r) => r.type },
    { id: "verdict", head: "Why", w: "minmax(150px,1.6fr)", dim: true, cell: (r) => <Why r={r} /> },
    { id: "act", head: "", w: "168px", right: true, cell: (r) => (
      <span className="flex justify-end gap-1.5">
        {r.kind === "expiring" && DROPPING.concat("unknown", "not checked").includes(r.status) && <Button size="sm" onClick={() => watchNames([r.domain], reg)}>Watch</Button>}
        <Button size="sm" variant="ghost" className="opacity-0 max-sm:hidden group-hover/row:opacity-100 disabled:hidden focus-visible:opacity-100" disabled={!r.source} onClick={() => recheck([r.domain])}>Recheck</Button>
        <RegisterButton r={r} account={reg} />
      </span>) },
  ];
  const view = now ? cols.filter((x) => !["drop", "rivals"].includes(x.id)) : cols.filter((x) => x.id !== "type"), sorted = useSorted("drops", cols, shown, whole);
  // NameBio's file, which you can bring yourself on a day it refuses the app
  const failed = (st.sources ?? []).filter((x: any) => !x.ok), byHand = (x: any) => x.bring || x.message?.includes("verisign-download"), refused = !st.brought && failed.find(byHand);
  const bring = async (file: File) => {
    const r = await api("/api/drops/import", { method: "POST", body: { b64: await fileB64(file), filename: file.name, order: true } });
    toast.success(r.names ? `${int(r.names)} names, dropping ${r.days.length > 1 ? `${dropDay(r.days[0])} to ${dropDay(r.days.at(-1))}` : dropDay(r.days[0])}. ${r.waits ? "They are added when the run that is going on is over." : "Adding them to the list…"}` : `Scoring ${file.name}…`);
    await refresh("/api/drops");
  };
  const run = async () => { await api("/api/drops/run", { method: "POST" }); toast("Downloading today's drop lists…"); await refresh("/api/drops"); };
  return (
    <>
      <PageHead title="Daily drops" sub="Names that dropped and are free to register at the normal price, and names that will drop soon.">
        <ConfigButton on={!!c?.enabled} onClick={() => setCfg(true)} />
        <Button variant="primary" busy={st.running} onClick={run}>{!st.running && <Play className="size-3.5 fill-current" />}{st.running ? "Running" : "Run now"}</Button>
      </PageHead>
      <Stats loading={!data} items={[
        { label: "Names on today's lists", value: all.here ? all.tiles[0] ?? 0 : st.total ?? 0, ...filters.tile({ view: "every" }, sel.clear) },
        { label: c ? `Best names, ${c.min_score}+` : "Best names", value: rows.length, tip: c ? `The best ${int(c.top)} of each drop day, looked up at the registry` : undefined, ...filters.tile({ view: "all" }, sel.clear) },
        { label: "Free to register now", value: free.length, tone: "ok", ...filters.tile({ view: "free" }, sel.clear) }, { label: "Expiring soon", value: soon.length, ...filters.tile({ view: "expiring" }, sel.clear) },
        { label: "Registered for you", value: st.bought ?? 0, to: "/portfolio" }]} />
      <ListPanel selection={sel} actions={<>
        <BuyActions sel={sel} rows={whole ? all.rows : rows} account={reg} />
        <Button size="sm" onClick={() => recheck([...sel.sel])}>Recheck</Button></>}
        status={data && <div className="space-y-3"><RunLine daily st={st} errors={failed.filter((x: any) => !byHand(x))} working={st.progress || "Downloading the lists."} idle="No lists yet. Run now, or import a list under List settings." done={st.imported ? `Imported ${st.imported}.` : f.view === "free" ? "Anyone can take these at any moment, so recheck before you buy from an older list." : f.view === "left" ? (st.after ? `On ${dropDay(st.after.day)}, ${int(st.after.taken)} of ${int(st.after.asked)} names were taken at the drop and ${int(st.after.left)} were left at the normal price.` : `The registry is asked again once the .com run is over, at ${c?.after_hour ?? 14}:00 UTC.`) : every && !all.here && st.total ? "Run the lists again to see every name on them." : every && !whole && all.here ? "The prices of the whole list are still being worked out. Until then this shows the best names." : f.view === "hidden" ? "These score too low for the list, but others already use them in two or more extensions." : ""} />
          {refused && <DropFile accept=".csv,.txt,.zip" onFile={bring}>
            <div className="font-medium">{refused.message?.includes("429") ? "NameBio is limiting downloads right now, so the coming .com and .net names are missing." : "NameBio's file could not be read, so the coming .com and .net names are missing."}</div>
            <div className="text-ink-2" title={refused.message}><a className="underline" href="https://api.namebio.com/verisign-download" target="_blank" rel="noopener noreferrer">Download the Verisign file</a> in your browser, then drop it here.</div>
          </DropFile>}</div>}
        toolbar={<>
          <Tabs value={f.view} onChange={(view) => { set({ view }); sel.clear(); }} options={[["free", "Free now", free.length], ["left", "Left after the drop", left.length], ["expiring", "Expiring soon", soon.length], ["hidden", "Used elsewhere", hidden.length], ["all", "Best names", rows.length], ["every", "Every name", all.here ? all.tiles[0] : undefined]]} />
          <SearchBox value={f.q} onChange={(q) => set({ q })} />
          {!now && <DateFilter label="Drops" dates={dates} onChange={(day) => { set({ day }); sel.clear(); }} />}
          <NumFilter label="Score from" value={f.min} onChange={(min) => set({ min })} />
          <PriceFilters f={f} set={set} />
          {every ? <Select size="sm" prefix="Kind" value={f.kind} onChange={(kind) => set({ kind })} options={[["", "All"], ["dropped", "Dropped"], ["expiring", "Expiring"]]} /> : <NumFilter label="TLDs from" value={f.mintld} onChange={(mintld) => set({ mintld })} max={50} />}
          <Select size="sm" prefix="Extension" value={f.tld} onChange={(tld) => set({ tld })} options={[["", "All"], ...(whole ? all.tlds : uniq(rows.map((r) => tldOf(r.domain)))).map((t) => [t, "." + t] as [string, string])]} />
          <AccountSelect size="sm" prefix="Buy with" value={reg} onChange={(reg) => set({ reg })} />
          <ClearFilters of={filters} then={sel.clear} />
          <div className="ml-auto flex items-center gap-1"><span className="num mr-1 text-ink-3">{int(whole ? all.shown : shown.length)} shown</span>
            {!whole && <Button size="sm" variant="ghost" className="h-8" disabled={!shown.length} onClick={() => recheck(sorted.map((r) => r.domain))}>Recheck shown</Button>}
            <CsvButton onClick={() => whole ? all.csv() : saveCsv("daily-drops.csv", ["domain", "score", "grade", "bonus", "tlds_taken", "tlds_answered", "tlds_list", "type", "registry", "drops", "place_in_run", "list", "verdict"], sorted.map((r) => [r.domain, r.score, r.grade, tldBonus(r) ?? "", r.tlds, r.all_checked ?? r.tld_checked ?? "", (r.all_list || r.tld_list || []).join(" "), r.type, r.status, r.drop_day || r.drop, r.drop_order, r.source, r.verdict]))} /></div></>}>
        {days.length > 1 && <div className="flex flex-wrap items-center gap-2.5 px-6 pt-4 pb-2"><span className="text-ink-3">Drops on</span><Tabs value={dates.value ? dates.one || "-" : ""} onChange={(day) => { set({ day }); sel.clear(); }} options={dayOpts} /></div>}
        <DataTable loading={!data || waiting || (every && all.loading)} remote={whole ? all.remote : undefined} id="drops" className="flex-1" cols={view} rows={shown} rowKey={(r) => r.domain} selection={sel}
          empty={<Empty icon={CalendarDays} title={rows.length ? "No names match" : "No names yet"} action={rows.length ? (f.view === "free" && !free.length && soon.length ? <Button onClick={() => set({ view: "expiring" })}>See {soon.length} expiring names</Button> : every && !all.here ? <Button variant="primary" onClick={run}>Run now</Button> : filters.clear ? <Button onClick={filters.clear}>Clear filters</Button> : null) : <Button variant="primary" onClick={run}>Run now</Button>}>{rows.length ? "Loosen the filters, or look at another tab." : "DropCatch downloads the day's lists, scores every name and keeps the best."}</Empty>} />
      </ListPanel>
      <DropConfig open={cfgOpen} onClose={() => setCfg(false)} cfg={c && { ...c, amin: data.auto_min }} />
    </>
  );
}

function DropConfig({ open, onClose, cfg }: { open: boolean; onClose: () => void; cfg: any }) {
  const [add, setAdd] = useState({ name: "", url: "", kind: "dropped" }), [kind, setKind] = useState("dropped"), account = useAccount(), { data: accts } = useData<any[]>("/api/accounts");
  const untested = !!accts?.some((a) => a.enabled && a.registrar !== "dryrun") && !accts.some((a) => a.enabled && a.proven);
  const save = async ({ amin, ...d }: any) => {
    await api("/api/drops", { method: "PUT", body: { ...d, registrar: account(d.registrar) } });
    if (amin !== cfg.amin && amin !== "") await api("/api/score/settings", { method: "PUT", body: { min_score: Math.min(100, Math.max(0, Math.round(amin))) } });
    await refresh("/api/drops", "/api/score/settings"); toast.success("Settings saved");
  };
  return (
    <ConfigSheet open={open} onClose={onClose} title="Drop list settings" cfg={cfg} onSave={save} daily="Run every day">
      {(d, set) => <>
        <div>
          <div className="mb-2 font-medium">Lists</div>
          <div className="divide-y divide-line rounded-xl border border-line">
            {d.sources.map((s: any, i: number) => (
              <div key={s.url + i} className="flex items-center gap-3 px-3.5 py-2.5">
                <CheckMark label={`Use ${s.name}`} checked={s.enabled} onChange={(enabled) => set({ sources: d.sources.map((x: any, j: number) => (j === i ? { ...x, enabled } : x)) })} />
                <div className="min-w-0 flex-1"><div className="truncate font-medium">{s.name}</div><div className="truncate text-xs text-ink-3" title={s.url}>{s.kind === "dropped" ? "Dropped names" : "Expiring names"} · {s.url.replace(/^https?:\/\//, "")}</div></div>
                <Tip text="Remove this list"><span><Button size="icon" variant="ghost" aria-label={`Remove ${s.name}`} onClick={() => set({ sources: d.sources.filter((_: any, j: number) => j !== i) })}><Trash2 className="size-3.5" /></Button></span></Tip>
              </div>))}
            <div className="space-y-2 p-3.5">
              <div className="flex gap-2"><Input placeholder="Name" value={add.name} onChange={(e) => setAdd({ ...add, name: e.target.value })} className="w-2/5" /><Input placeholder="https://…/list.csv" value={add.url} onChange={(e) => setAdd({ ...add, url: e.target.value })} /></div>
              <div className="flex gap-2"><Select label="Kind of list" className="flex-1" value={add.kind} onChange={(kind) => setAdd({ ...add, kind })} options={kindOf("A list of ")} /><Button disabled={!add.url.trim()} onClick={() => { set({ sources: [...d.sources, { ...add, name: add.name.trim(), url: add.url.trim(), enabled: true }] }); setAdd({ name: "", url: "", kind: "dropped" }); }}><Plus className="size-4" />Add list</Button></div>
              <p className="text-xs text-ink-3">Any address that serves a CSV or TXT list of names, such as a drop-list service you subscribe to.</p>
            </div>
          </div>
        </div>
        <div>
          <div className="mb-2 font-medium">Import a file</div>
          <div className="flex gap-2"><Select label="What the file holds" className="flex-1" value={kind} onChange={setKind} options={kindOf("It holds ")} />
            <FileButton accept=".csv,.txt,.zip" onFiles={async ([file]) => { await api("/api/drops/import", { method: "POST", body: { b64: await fileB64(file), filename: file.name, kind } }); toast(`Reading ${file.name}…`); await refresh("/api/drops"); onClose(); }}><Upload className="size-4" />Choose file</FileButton></div>
          <p className="mt-1.5 text-xs text-ink-3">An ExpiredDomains.net member export works as downloaded. NameBio's Verisign file takes the place of that day's download.</p>
        </div>
        <NumFields d={d} set={set} rows={[{ k: "hour_utc", label: "Run at (UTC hour)", max: 23 }, { k: "min_score", label: "Keep names scoring from" }, { k: "top", label: "Keep at most, each drop day", max: 5000, min: 1 }, { k: "check_top", label: "Ask the registry about the best", max: 2000 }, { k: "tld_top", label: "Count other extensions for the best", max: 1000 }, { k: "wider", label: "Names below the cut to check in other extensions", max: 20000, hint: "Finds the ones under Used elsewhere. 0 switches it off" }, { k: "watch_min", label: "Watch expiring names from" }]} />
        <Field label="Account for registering"><AccountSelect value={d.registrar} onChange={(registrar) => set({ registrar })} /></Field>
        <div className="flex flex-col gap-2.5">
          <Tick checked={d.email} onChange={(email) => set({ email })}>Email me the list</Tick>
          <Tick checked={d.after_drop} onChange={(after_drop) => set({ after_drop })}>Look again after the .com run and tell me which good names are left</Tick>
          <Tick checked={d.watch_expiring} onChange={(watch_expiring) => set({ watch_expiring })}>Watch the best expiring names and alert me when they drop</Tick>
          <Tick checked={d.buy_dropping} onChange={(buy_dropping) => set({ buy_dropping })}>Catch dropping names by themselves when they reach the auto-buy minimum</Tick>
          <Tick checked={d.auto_register} onChange={(auto_register) => set({ auto_register })}>Register free names by themselves when they reach the auto-buy minimum</Tick>
        </div>
        {d.after_drop && <NumFields d={d} set={set} rows={[{ k: "after_hour", label: "Look again at (UTC hour)", min: 13, max: 23 }, { k: "after_min", label: "Tell me about names from", hint: "Score with its bonus" }]} />}
        {(d.buy_dropping || d.auto_register) && untested && <p className="text-warn">None of your accounts has bought a name yet. Do one <Link href="/accounts" className="underline">test purchase</Link> first, so the first catch doesn't fail.</p>}
        {d.buy_dropping && <div className="space-y-3 rounded-xl border border-line p-4">
          <p className="text-ink-2">Each day the best names of the next drop go to Auto-register, which spends real money when a catch succeeds. Your spending limits, the never-buy list and the Stop button still apply.</p>
          <NumFields d={d} set={set} rows={[{ k: "buy_tlds", label: "Only if taken in this many other extensions", max: 10, hint: "Others want such names about twice as often. 0 ignores it" }, { k: "buy_a_day", label: "Names to try a day at most", min: 1, max: 50 }]} />
        </div>}
        <Field label="Auto-buy minimum score" hint="Shared with Auto-register. The bonus for other extensions counts too, unless you switch that off under Score settings."><Input type="number" min={0} max={100} value={d.amin} onChange={(e) => set({ amin: e.target.value === "" ? "" : +e.target.value })} /></Field>
        <MinimumGuide value={d.amin} onPick={(amin) => set({ amin })} />
      </>}
    </ConfigSheet>
  );
}
