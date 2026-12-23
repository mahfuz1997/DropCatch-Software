import { clock, day, int } from "@/lib/util";
import { useData } from "@/lib/api";
import { Sheet, Skeleton } from "@/ui/controls";
import { Status, Tag } from "@/ui/domain";
import { useLabels } from "@/ui/list";

const KIND: Record<string, string> = { service: "Drop catching service", own: "Catches for itself", shop: "Ordinary registrar" };
/** Why one name was lost, and what would help next time. */
export function LossSheet({ domain, onClose }: { domain: string | null; onClose: () => void }) {
  const { data: d } = useData(domain ? `/api/results/${encodeURIComponent(domain)}` : null), label = useLabels(), ok = d && d.domain === domain;
  const fact = (k: string, v: React.ReactNode) => <div className="flex justify-between gap-4 py-2"><dt className="text-ink-3">{k}</dt><dd className="num text-right">{v}</dd></div>;
  return (
    <Sheet open={!!domain} onClose={onClose} title={<span className="domain-name select-text">{domain}</span>}>{!ok ? <Skeleton className="h-64" /> : <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-2"><Status s={d.result ?? "checking"} />{d.who && <Tag tone={d.who.kind === "service" ? "warn" : "neutral"}>{d.who.name}{KIND[d.who.kind] ? `: ${KIND[d.who.kind].toLowerCase()}` : ""}</Tag>}</div>
      <p className="text-lg">{d.text}</p>
      {d.steps.length > 0 && <div><h3 className="mb-2 font-semibold">What to do differently</h3><ul className="list-disc space-y-1.5 pl-5 text-ink-2">{d.steps.map((s: string) => <li key={s}>{s}</li>)}</ul></div>}
      <dl className="divide-y divide-line rounded-xl border border-line px-4">
        {d.registered_at && fact("Registered", `${day(d.registered_at)} ${clock(d.registered_at)} UTC`)}{d.first && fact("Your first request", `${day(d.first)} ${clock(d.first)} UTC`)}{d.last && fact("Your last request", `${day(d.last)} ${clock(d.last)} UTC`)}
        {d.registrar && fact("Went to", d.registrar)}{fact("Requests", int(d.tries))}</dl>
      {d.accounts.length > 0 && <div><h3 className="mb-2 font-semibold">Your accounts</h3><ul className="divide-y divide-line rounded-xl border border-line px-4">{d.accounts.map((a: any) => <li key={a.registrar} className="py-2.5"><div className="flex justify-between gap-4"><b className="font-medium">{label(a.registrar)}</b><span className="num text-ink-2">{int(a.sent)} sent{a.ms !== null && `, ${int(a.ms)} ms`}</span></div>{a.refused > 0 && <div className="text-warn">{int(a.refused)} refused{a.message && `: ${a.message}`}</div>}</li>)}</ul></div>}
    </div>}</Sheet>);
}
