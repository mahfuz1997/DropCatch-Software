import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Link, useLocation } from "wouter";
import { api, refresh, setData } from "@/lib/api";
import { usePrefs } from "@/lib/store";
import { cn, dateText, shortDay } from "@/lib/util";
import { act, Button, Input, Section, Switch } from "./controls";

const PATH = "/api/reports";
type Wanted = { days: string[]; latest: string; source: string };
const withYear = dateText({ day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }, "en-GB");
export const dayName = (d: string, year = false) => (year ? withYear : shortDay)(new Date(`${d}T00:00:00Z`));
/** "21, 22 and 23 Dec": the month stands once. */
const list = (days: string[]) => {
  const d = days.map((x, i) => (x.slice(0, 7) === days[i + 1]?.slice(0, 7) ? String(+x.slice(8)) : dayName(x)));
  return d.length < 2 ? d.join("") : `${d.slice(0, -1).join(", ")} and ${d.at(-1)}`;
};
const which = (r: Wanted) => `${r.source}'s sales for ${list(r.days)}`;
export const asked = (r: Wanted) => `Paste ${which(r)}`;

/** Asks once for each new report, in a bar above the page where it covers nothing. The menu and Today go on asking until its sales are in. */
export function ReportBar({ r }: { r?: Wanted }) {
  const [at] = useLocation(), day = r?.latest, seen = usePrefs((p) => p.reminded), here = at === "/sales";
  const done = () => usePrefs.getState().set({ reminded: day });
  useEffect(() => { if (day && here) done(); }, [day, here]); // eslint-disable-line
  if (!r || !day || here || day <= seen) return null;
  return (
    <div role="status" className="t-report mx-4 mb-3 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-[1.25rem] border border-line-strong bg-raised px-5 py-3 sm:mx-6 xl:mx-10">
      <p className="min-w-0 grow"><b className="font-semibold">{which(r)}.</b> <span className="text-ink-2">The {r.days.length > 1 ? "latest " : ""}report should be out now.</span></p>
      <Button size="sm" variant="ghost" onClick={done}>Later</Button><Link href="/sales" onClick={done} className="inline-flex h-8 items-center rounded-full bg-accent px-3.5 text-[0.8125rem] font-semibold text-accent-ink">Paste them</Link>
    </div>
  );
}

const send = async (path: string, method: string, body: unknown) => { const s = await api(`${PATH}/${path}`, { method, body }); setData(PATH, () => s); await refresh("/api/summary"); return s; };
/** The days whose sales are still missing: a click says which one you are pasting. A day without a report can be left out. */
export function Missing({ days, day, onPick }: { days: string[]; day: string; onPick: (d: string) => void }) {
  if (!days.length) return null;
  const skip = act(async (day: string) => { await send("skip", "POST", { day }); toast(`${dayName(day)} is left out`, { action: { label: "Undo", onClick: act(() => send("skip", "POST", { day, skip: false })) } }); });
  return (
    <div className="mb-3 flex flex-wrap items-center gap-2 text-ink-2">Still to paste
      {days.map((d) => <span key={d} className={cn("inline-flex h-8 items-center rounded-full border pr-1", d === day ? "border-accent/50 bg-accent/14" : "border-line-strong")}>
        <button type="button" aria-pressed={d === day} aria-label={`Paste ${dayName(d)}`} className="num h-full rounded-full pr-2 pl-3.5 font-medium text-ink" onClick={() => onPick(d)}>{dayName(d)}</button>
        <button type="button" aria-label={`Leave out ${dayName(d)}`} className="h-6 rounded-full px-2 text-xs text-ink-3 hover:bg-hover hover:text-ink" onClick={() => skip(d)}>Skip</button></span>)}
    </div>
  );
}
export function Reminder({ r }: { r: { on: boolean; time: string; sends: boolean } }) {
  const [at, setAt] = useState(r.time), save = (p: object) => send("reminder", "PUT", { on: r.on, time: r.time, ...p });
  useEffect(() => { if (!at || at === r.time) return; const t = setTimeout(act(async () => { await save({ time: at }); toast.success(`The reminder comes at ${at}`); }), 700); return () => clearTimeout(t); }, [at]); // eslint-disable-line
  return (
    <Section title="Daily reminder" sub="Asks for the sales of the day before, until you have pasted them." action={<Switch checked={r.on} label="Remind me every day" onChange={(on) => save({ on })} />}>
      {r.on ? <>
        <label className="flex flex-wrap items-center gap-3 text-ink-2">Every day at<Input type="time" aria-label="Time of the reminder" className="num w-32" value={at} onChange={(e) => setAt(e.target.value)} />by this PC's clock</label>
        <p className="mt-3 text-ink-3">{r.sends ? "It shows in the menu and on Today, and comes once by Telegram or email." : <>It shows in the menu and on Today. To get it while the window is closed, set up Telegram or email in <Link href="/settings" className="underline underline-offset-2 hover:text-ink">Settings</Link>.</>}</p></>
        : <p className="text-ink-3">Switched off. The days still to paste are listed on this page only.</p>}
    </Section>
  );
}
