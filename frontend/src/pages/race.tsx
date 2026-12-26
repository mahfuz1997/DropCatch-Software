import { Download, Square, Zap } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Link } from "wouter";
import { celebrate } from "@/fx/caught";
import { RaceField } from "@/fx/race-field";
import { PageHead } from "@/shell";
import { api, refresh, useData } from "@/lib/api";
import { useFilters } from "@/lib/store";
import { CLOSED, cn, hms } from "@/lib/util";
import { Button, Empty, Field, Input, Panel, Section, Stats, Textarea } from "@/ui/controls";
import { Coupon, Status } from "@/ui/domain";
import { Found, useAccounts, useCouponHint, useLabels, useNames } from "@/ui/list";
import { AttemptLog, Mix } from "@/ui/log";

export const RACE = { domains: "", interval: 500 as number | "", max: 600 as number | "", coupon: "", off: [] as string[], run: 0 };
export default function Race() {
  const [f, set] = useFilters("race", RACE), [show, setShow] = useState(""), acc = useAccounts(), hint = useCouponHint(), label = useLabels(), caught = useRef<number | null>(null);
  const found = useNames(f.domains), { names } = found, regs = acc.on.filter((a) => !f.off.includes(a.registrar)), iv = Math.max(20, Number(f.interval) || 500);
  const { data: r } = useData(f.run ? `/api/races/${f.run}?limit=1` : null, (d) => (!d || d.status === "running" ? 1000 : 5000));
  const live = r?.id === f.run && r?.status === "running", s = r?.stats;
  useEffect(() => { // a catch while you watch; opening an old race stays quiet
    if (!s || r.id !== f.run) return;
    if (caught.current !== null && s.catches > caught.current) api(`/api/races/${r.id}?status=caught&limit=5`).then((x) => x.results.forEach((a: any) => celebrate(a.domain, a.registrar, label(a.registrar))), () => {});
    caught.current = s.catches;
  }, [r?.id, s?.catches]); // eslint-disable-line
  const start = async () => {
    const { id } = await api("/api/races", { method: "POST", body: { domains: f.domains, registrars: regs.map((a) => a.registrar), interval_ms: iv, max_seconds: Number(f.max) || 600, coupon: f.coupon.trim() } });
    caught.current = 0; set({ run: id }); setShow(""); toast.success(`Race ${id} started`); await refresh("/api/races", "/api/summary");
  };
  return (
    <>
      <PageHead title="Manual race" sub="Fire registration requests at every registrar you pick until one of them catches the name or time runs out.">
        {live ? <Button variant="danger" onClick={async () => { await api(`/api/races/${f.run}/stop`, { method: "POST" }); await refresh("/api/races", "/api/summary"); }}><Square className="size-3.5 fill-current" />Stop race</Button>
          : <Button variant="primary" disabled={!names.length || found.busy || !regs.length} onClick={start}><Zap className="size-4 fill-current" />Start race</Button>}
      </PageHead>
      {acc.loaded && !acc.real && <p className="text-warn">No registrar account is switched on, so races use the simulator and buy nothing. <Link href="/accounts" className="underline">Add an account</Link></p>}
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
        <Section title="Target names" action={<div className="flex gap-1.5">
          <Button size="sm" onClick={async () => { const w = await api<any[]>("/api/watches"); set({ domains: (f.domains + "\n" + w.filter((x) => !CLOSED.includes(x.status) && !names.includes(x.domain)).map((x) => x.domain).join("\n")).trim() }); }}>Add watched names</Button>
          <Button size="sm" variant="ghost" onClick={() => set({ domains: [...names].sort().join("\n") })}>Tidy up</Button><Button size="sm" variant="ghost" onClick={() => set({ domains: "" })}>Clear</Button></div>}>
          <Textarea aria-label="Target names" className="min-h-44" placeholder={"example.com\nanother.io"} value={f.domains} onChange={(e) => set({ domains: e.target.value })} /><Found of={found} />
        </Section>
        <Section title="Registrars and pace" sub={<>About <b className="num text-ink">{((1000 / iv) * names.length * regs.length).toFixed(1)}</b> requests a second across {regs.length} {regs.length === 1 ? "registrar" : "registrars"}</>}>
          <div className="flex flex-wrap gap-2">{acc.on.map((a) => { const on = !f.off.includes(a.registrar); return (
            <button key={a.registrar} type="button" aria-pressed={on} title={a.rate_note} onClick={() => set({ off: on ? [...f.off, a.registrar] : f.off.filter((k) => k !== a.registrar) })} className={cn("flex h-11 items-center gap-2.5 rounded-full border px-4.5 font-semibold transition-all active:scale-[0.95]", on ? "border-transparent bg-ink text-bg" : "border-line-strong text-ink-3 hover:text-ink")}>
              <span data-off={on ? undefined : ""} className={cn("size-2 rounded-full transition-colors", on ? "bg-(--dot-on,var(--g2))" : "bg-line-strong")} />{a.label}</button>); })}</div>
          <div className="mt-5 grid gap-4 sm:grid-cols-3">
            <Field label="Request every (ms)"><Input type="number" min={20} value={f.interval} onChange={(e) => set({ interval: e.target.value === "" ? "" : +e.target.value })} /></Field>
            <Field label="Stop after (seconds)"><Input type="number" min={5} value={f.max} onChange={(e) => set({ max: e.target.value === "" ? "" : +e.target.value })} /></Field>
            <Field label="Coupon code"><Input placeholder="Optional" title={hint} value={f.coupon} onChange={(e) => set({ coupon: e.target.value })} /></Field>
          </div>
        </Section>
      </div>
      {!f.run ? <Panel><Empty icon={Zap} title="No race yet">Start one and every answer from the registrars appears here live.</Empty></Panel> : s && <>
        <Stats loud={s.catches ? "Caught" : "Requests sent"} items={[{ label: "Requests sent", value: s.sent, on: !show, onClick: () => setShow("") }, { label: "Caught", value: s.catches, tone: "ok", on: show === "caught", onClick: () => setShow(show === "caught" ? "" : "caught") }, { label: "Requests a second", value: (s.sent / Math.max(1, ((r.ended_at ? Date.parse(r.ended_at) : Date.now()) - Date.parse(r.started_at)) / 1000)).toFixed(1) }, { label: "Elapsed", value: hms(((r.ended_at ? Date.parse(r.ended_at) : Date.now()) - Date.parse(r.started_at)) / 1000) }]} />
        {live && <Panel className="overflow-hidden px-2 py-3"><RaceField key={r.id} id={r.id} domains={r.domains} registrars={r.registrars} label={label} live={live} /></Panel>}
        <Panel className="flex h-0 min-h-[30rem] grow basis-0 flex-col p-5">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3"><div className="flex items-center gap-3"><h2 className="text-xl font-semibold tracking-[-0.03em]">Race {r.id}</h2><Status s={r.status} /><Coupon code={r.coupon} /></div>
            <div className="flex gap-1.5"><a href={`/api/attempts/race/${r.id}.csv`} className="inline-flex h-7 items-center gap-1.5 rounded-lg px-2.5 text-xs font-medium text-ink-2 hover:bg-hover hover:text-ink"><Download className="size-3.5" />Export CSV</a><Button size="sm" variant="ghost" disabled={live} onClick={() => set({ run: 0 })}>Clear results</Button></div></div>
          <Mix s={s} />
          <AttemptLog className="mt-4 flex-1" live={live} filter={show} onFilter={setShow} path={(q) => `/api/races/${f.run}?${q}`} />
        </Panel></>}
    </>
  );
}
