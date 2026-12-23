import { useData } from "@/lib/api";
import { cn, dropDay, usd } from "@/lib/util";
import { DomainName, ScoreBadge } from "./domain";

const STEPS = [95, 90, 85, 80, 75];
const some = (n: number) => (n === 0 ? "None" : n < 0.1 ? "Under 0.1" : n < 10 ? String(Math.round(n * 10) / 10) : String(Math.round(n)));
/** What a minimum would have let through on the lists so far, beside the box where you set it. */
export function MinimumGuide({ value, onPick, className }: { value: number | ""; onPick: (n: number) => void; className?: string }) {
  const { data } = useData("/api/score/minimum");
  if (!data) return null;
  const drop = data.days.filter((d: any) => d.kind === "dropping"), free = data.days.filter((d: any) => d.kind === "free");
  if (!drop.length && !free.length) return <p className={cn("text-ink-3", className)}>Run Daily drops once to see how many names each minimum would let through.</p>;
  const at = (days: any[], m: number) => days.reduce((n, d) => n + Object.entries<number>(d.scores).reduce((k, [s, c]) => k + (+s >= m ? c : 0), 0) - d.top.filter(([name, s]: any) => s >= m && data.held[name]).length, 0) / (days.length || 1);
  const now = value === "" ? 0 : value, all: [string, number, string, string][] = data.days.flatMap((d: any) => d.top.map(([n, s]: any) => [n, s, d.day, d.kind]));
  const names = all.filter(([, s]) => s >= now).sort((a, b) => b[1] - a[1]), ok = names.filter(([n]) => !data.held[n]), best = all.reduce((m, x) => (x[1] > m[1] ? x : m), all[0]);
  const steps = [...new Set([...STEPS, ...(now >= 50 ? [now] : [])])].sort((a, b) => b - a), perDay = at(drop, now) + at(free, now);
  return (
    <div className={cn("rounded-xl border border-line p-4", className)}>
      <div className="font-medium">What each minimum would let through</div>
      <p className="mt-1 text-ink-3">Counted on {drop.length} drop {drop.length === 1 ? "day" : "days"}. The best name so far scored <b className="num font-semibold text-ink">{best?.[1]}</b>. The count grows every day.</p>
      <div role="table" aria-label="Names a day at each minimum score" className="mt-3 text-[0.9375rem]">
        <div role="row" className="grid grid-cols-[1fr_1fr_1fr] px-3 pb-1.5 text-[0.8125rem] text-ink-3"><span role="columnheader">Minimum</span><span role="columnheader">Dropping, a day</span><span role="columnheader">Free, a day</span></div>
        {steps.map((m) => <button type="button" role="row" key={m} aria-pressed={m === now} onClick={() => onPick(m)} className={cn("grid h-9 w-full grid-cols-[1fr_1fr_1fr] items-center rounded-[0.625rem] px-3 text-left transition-colors hover:bg-hover", m === now && "bg-accent/14 font-medium")}>
          <span role="cell" className="num">{m}</span><span role="cell" className="num">{some(at(drop, m))}</span><span role="cell" className="num">{some(at(free, m))}</span></button>)}
      </div>
      <p className={cn("mt-3", ok.length ? "text-ink-2" : "text-warn")}>{!ok.length ? `No name on these lists reached ${now}, so nothing would have been bought.`
        : `At ${now}, up to ${some(perDay)} a day, about ${usd(Math.ceil(perDay * data.price))} at your usual price.${data.names_day || data.max_day ? ` Your limits stop at ${[data.names_day && `${data.names_day} names`, data.max_day && usd(data.max_day)].filter(Boolean).join(" and ")} a day.` : ""}`}</p>
      {names.length > 0 && <div className="mt-2 max-h-64 divide-y divide-line overflow-y-auto">{names.slice(0, 40).map(([n, s, day, kind]) => (
        <div key={n + day} className="flex min-h-10 items-center gap-3 py-1"><ScoreBadge score={s} domain={n} /><span className={cn("min-w-0 flex-1", data.held[n] && "opacity-60")}><DomainName name={n} /></span><span className="text-right text-[0.8125rem] text-ink-3">{data.held[n] ? "Never bought" : kind === "free" ? "Free" : dropDay(day)}</span></div>))}</div>}
      <p className="mt-3 text-[0.8125rem] text-ink-3">{data.buys_free ? "Free names at your minimum are bought by the daily run." : "Free names are only bought if you tick that in Daily drops, List settings."} {data.buys_dropping ? "The best dropping names at your minimum go to Auto-register each day." : "Dropping names are only bought if you add them to Auto-register, or switch on catching them in Daily drops, List settings."}</p>
    </div>
  );
}
