import { Undo2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { api, refresh, useData } from "@/lib/api";
import { cn, int } from "@/lib/util";
import { act, Button, confirm, Section, Sheet, Switch } from "@/ui/controls";

/** "14:00 UTC (15:00 on this PC)" */
const hours = (h: number) => { const utc = `${String(h).padStart(2, "0")}:00`, here = new Date(new Date().setUTCHours(h, 0, 0, 0)).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }); return `${utc} UTC${here === utc ? "" : ` (${here} on this PC)`}`; };
const day = (d: string) => new Date(`${d}T00:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
export const times = (m: number) => `${+m.toFixed(2)}×`;
const pct = (v: number) => `${(100 * v).toFixed(1)}%`;
const reload = () => refresh("/api/learning", "/api/score");
const SRC: Record<string, string> = { drops: "caught names", bids: "auctions", sales: "sold names" };
const why = (r: any) => {
  const worse = Object.keys(r.sources ?? {}).filter((k) => r.sources[k][1] < r.sources[k][0] - 0.0005);
  return worse.length ? `The best change it found ranked ${worse.map((k) => SRC[k] ?? k).join(" and ")} worse, so it was dropped.` : r.after > r.before ? "The best change it found did not clearly help, so it was dropped." : "It found no change that helps.";
};
const WHAT: Record<string, string> = { changed: "Weights changed", same: "Nothing changed", undone: "Change undone", reset: "Started over", update: "Started over after an app update improved the rules" };

function Moved({ rows }: { rows: any[] }) {
  return <ul className="grid gap-x-8 gap-y-1 sm:grid-cols-2">{rows.map((m) => <li key={m.id} className="flex items-baseline justify-between gap-3"><span className="min-w-0 truncate" title={m.name}>{m.name}</span><span className={cn("num shrink-0 font-medium", m.to > m.from ? "text-ok" : "text-warn")}>{times(m.from)} → {times(m.to)}</span></li>)}</ul>;
}
function History({ data, open, onClose }: { data: any; open: boolean; onClose: () => void }) {
  return (
    <Sheet open={open} onClose={onClose} wide title="What it learned" sub="Every daily check, newest first. A change is kept only if it ranks days it had not seen better.">
      <div className="space-y-6">
        {data.log.length === 0 && <p className="text-ink-2">No checks yet. The first one comes after {data.need} days of names.</p>}
        {data.log.map((x: any) => (
          <div key={x.id} className="border-b border-line pb-5 last:border-0">
            <div className="flex flex-wrap items-baseline justify-between gap-x-4"><h3 className="font-semibold">{WHAT[x.what]}{x.undone && <span className="font-normal text-ink-3">, undone later</span>}</h3><span className="num text-ink-3">{day(x.day)}</span></div>
            {x.result.tested_on > 0 && <p className="mt-1 text-ink-2">{x.what === "same" ? `${why(x.result)} ` : ""}Ranked right: {pct(x.result.before)} before, {pct(x.result.after)} with the change. Learned from {int(x.result.learned_from)} names, tested on {int(x.result.tested_on)} others.</p>}
            {x.moved.length > 0 && <div className="mt-3"><Moved rows={x.moved} /></div>}
          </div>))}
      </div>
    </Sheet>
  );
}
/** Daily learning: on or off, what it is doing, what it has changed so far, and the way back. */
export function LearningPanel() {
  const { data } = useData("/api/learning", 60_000), [open, setOpen] = useState(false);
  if (!data) return null;
  const waiting = data.have.drops < data.need || data.have.bids < data.need, last = data.days.find((d: any) => d.source === "drops" && d.caught + d.free > 0);
  const change = act(async (enabled: boolean) => { await api("/api/learning", { method: "PUT", body: { enabled } }); await reload(); toast.success(enabled ? "Daily learning is on" : "Daily learning is off. Scores use your own weights only."); });
  const undo = act(async () => { if (!(await confirm({ title: "Undo the last change?", body: "The weights go back to what they were before it, and stay there for a week.", action: "Undo change" }))) return; await api("/api/learning/undo", { method: "POST" }); await reload(); toast.success("Last change undone"); });
  const reset = act(async () => { if (!(await confirm({ title: "Forget everything it learned?", body: "Scores go back to the original weights. Weights you set yourself stay. It starts learning again tomorrow.", action: "Start over", danger: true }))) return; await api("/api/learning/reset", { method: "POST" }); await reload(); toast.success("Back to the original weights"); });
  return (
    <Section title="Daily learning" sub="DropCatch checks its scores against what really happened: which deleted names were caught, and which auctions drew bids. It then corrects the weights a little. It runs on this computer, without AI." action={<Switch label="Daily learning" checked={data.enabled} onChange={change} />}>
      {data.enabled ? <>
        <p className="max-w-[80ch] text-ink-2">{data.doing ? <>Now {data.doing}.</> : data.until ? <>Paused until {day(data.until)} because you {data.log[0]?.what === "reset" ? "started over" : "undid a change"}.</> : waiting ? <>Collecting names first: <b className="num font-semibold text-ink">{data.have.drops} of {data.need}</b> days of drops and <b className="num font-semibold text-ink">{data.have.bids} of {data.need}</b> days of auctions. The app has to run for a while each day after {hours(data.hour)}. In the tray is fine.</> : data.weights.length ? <><b className="num font-semibold text-ink">{data.weights.length}</b> {data.weights.length === 1 ? "weight is" : "weights are"} corrected so far.</> : <>It checks every day and has found nothing worth changing yet.</>}
          {last && <> On {day(last.day)}, <span className="num">{int(last.caught)}</span> of the <span className="num">{int(last.caught + last.free)}</span> names it followed were registered within a day{last.top >= 10 && <>, and <span className="num">{Math.round((100 * last.top_caught) / last.top)}%</span> of those scoring 70 or more</>}.</>}</p>
        {data.weights.length > 0 && <div className="mt-4"><Moved rows={data.weights.slice(0, 8).map((w: any) => ({ ...w, from: 1, to: w.times }))} /></div>}
        <div className="mt-4 flex flex-wrap gap-2"><Button size="sm" onClick={() => setOpen(true)}>History</Button>{data.can_undo && <Button size="sm" onClick={undo}><Undo2 className="size-4" />Undo last change</Button>}{data.weights.length > 0 && <Button size="sm" variant="danger" onClick={reset}>Start over</Button>}</div>
      </> : <p className="text-ink-2">Off. Scores use the original weights and your own changes.</p>}
      <History data={data} open={open} onClose={() => setOpen(false)} />
    </Section>
  );
}
