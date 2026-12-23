import { useState } from "react";
import { api, refresh, useData } from "@/lib/api";
import { clock, cn, dropDay, int } from "@/lib/util";
import { Button, Sheet } from "@/ui/controls";
import { DomainName } from "@/ui/domain";
import { useLabels } from "@/ui/list";

const END: Record<string, [string, string]> = {
  free: ["Yours: nobody took it", "text-ok"], close: ["A real race", "text-ok"], late: ["Too late", "text-warn"], asleep: ["No requests sent", "text-bad"],
  kept: ["Never dropped", "text-ink-3"], unknown: ["The registry didn't answer", "text-ink-3"] };
const gap = (g: number) => `${Math.abs(g).toFixed(1)} s ${g < 0 ? "before" : "after"}`;
/** Starts a rehearsal of the next drop and shows how it went. */
export function Rehearse() {
  const [open, setOpen] = useState(false), { data: st } = useData(open ? "/api/rehearsal" : null, 5000), label = useLabels(), rep = st?.report;
  const on = st?.status === "planned" || st?.status === "running";
  const call = (method: string) => async () => { await api("/api/rehearsal", { method }); await refresh("/api/rehearsal"); };
  return (
    <>
      <Button onClick={() => setOpen(true)}>Rehearse a drop</Button>
      <Sheet open={open} onClose={() => setOpen(false)} title="Rehearse a drop" sub="The real drop at the real time, with a simulator in place of your registrar. Nothing can be bought.">
        <div className="space-y-6">
          <p className="text-ink-2">DropCatch takes up to 12 of the best names of the next drop and races for them at the speed your accounts allow. Afterwards it asks the registry who took each name and when, so you see whether your requests would have been in time. Keep the PC awake and DropCatch open from 11:50 to 13:10 UTC.</p>
          {st && (on ? <div className="space-y-3 rounded-xl border border-line p-4">
            <p className="font-medium">{st.status === "running" ? "The rehearsal is running" : `Set for ${dropDay(st.day)}`}</p>
            <ul className="space-y-1.5">{st.names.map((n: any) => <li key={n.domain} className="flex justify-between gap-3"><DomainName name={n.domain} /><span className="num text-ink-3">{clock(n.at)} UTC</span></li>)}</ul>
            <Button onClick={call("DELETE")}>{st.status === "running" ? "Stop" : "Cancel"}</Button></div>
            : <Button variant="primary" onClick={call("POST")}>{rep ? "Rehearse the next drop" : "Set it up for the next drop"}</Button>)}
          {st?.status === "missed" && <p className="text-warn">DropCatch wasn't open during the last drop, so the rehearsal didn't run. A real race would have been missed too.</p>}
          {st?.status === "failed" && <p className="text-bad">The last rehearsal stopped with an error. Try the next drop.</p>}
          {rep && <div className="space-y-3">
            <h3 className="font-semibold">How it went on {dropDay(st.day)}</h3>
            <ul className="space-y-1.5 text-ink-2">
              <li className={rep.asleep.length ? "text-bad" : undefined}>{rep.asleep.length ? `The PC was asleep or too busy ${rep.asleep.length} ${rep.asleep.length === 1 ? "time" : "times"}, up to ${int(Math.max(...rep.asleep))} seconds. Change its sleep setting before a real race.` : "The PC stayed awake the whole time."}</li>
              <li className={rep.clock.ok === false ? "text-warn" : undefined}>{rep.clock.ok === false ? "The time servers didn't answer, so the clock couldn't be checked." : rep.clock.wrong ? `The PC's clock is ${Math.abs(rep.clock.offset).toFixed(1)} s off. DropCatch corrects for it.` : "The clock is right."}</li>
              <li>{int(rep.sent)} requests, {rep.accounts.length ? `at the pace of ${rep.accounts.map((k: string) => label(k)).join(" and ")}` : "at the simulator's pace, because no registrar account is set up yet"}.</li></ul>
            <div className="divide-y divide-line rounded-xl border border-line px-4">{rep.rows.map((r: any) => <div key={r.domain} className="flex items-start justify-between gap-4 py-3"><div className="min-w-0"><DomainName name={r.domain} />
              <div className="num text-[0.8125rem] text-ink-3">{r.taken_at ? `Taken at ${clock(r.taken_at)}${r.gap !== undefined ? `, your nearest request ${gap(r.gap)}` : ""}` : `${int(r.sent)} requests`}</div></div><span className={cn("shrink-0 font-medium", END[r.end][1])}>{END[r.end][0]}</span></div>)}</div>
            <p className="text-ink-3">"A real race" means a request of yours would have arrived within 1.5 seconds of the moment it was taken. The registry gives whole seconds, so who would have won can't be told. Professionals send far more requests than one account may.</p>
          </div>}
        </div>
      </Sheet>
    </>
  );
}
