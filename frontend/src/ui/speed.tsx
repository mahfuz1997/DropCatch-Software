import { Gauge } from "lucide-react";
import { toast } from "sonner";
import { api, refresh, useData } from "@/lib/api";
import { ago, cn } from "@/lib/util";
import { Button, Section } from "@/ui/controls";
import { useLabels } from "@/ui/list";

/** How far each registrar is from this PC, and from the server when one is linked. */
export function SpeedPanel() {
  const { data } = useData("/api/speed", 30_000), label = useLabels(), rows: any[] = data?.rows ?? [], top = Math.max(100, ...rows.flatMap((r) => [r.here ?? 0, r.server ?? 0]));
  const bar = (v: number | null, best: boolean, err?: string) => <span className="flex items-center gap-3"><span className="h-2 min-w-0 flex-1 overflow-hidden rounded-full bg-line"><i className={cn("block h-full rounded-full transition-[width] duration-500", best ? "bg-ok" : "bg-accent")} style={{ width: `${v === null ? 0 : (100 * v) / top}%` }} /></span><span className={cn("num w-20 shrink-0 text-right", best ? "font-semibold text-ok" : "text-ink-2")} title={err}>{v === null ? (err ? "no answer" : "–") : `${v} ms`}</span></span>;
  return (
    <Section title="Distance to your registrars" sub={<>The network round trip, without logging in or buying anything. Measured once a day{data?.at ? `, last ${ago(data.at)}` : ""}. Shorter is better.</>}
      action={<Button onClick={async () => { const r = await api("/api/speed", { method: "POST" }); await refresh("/api/speed"); if (r.problem) toast.error("Your server wasn't measured", { description: r.problem }); else if (!r.rows.length) toast("Add a registrar account first"); }}><Gauge className="size-4" />Measure now</Button>}>
      {rows.length ? <div className="space-y-2.5">
        <div className={cn("grid gap-x-8 text-[0.8125rem] text-ink-3", data.linked ? "grid-cols-[7rem_1fr_1fr]" : "grid-cols-[7rem_1fr]")}><span>Registrar</span><span>This PC</span>{data.linked && <span>Your server</span>}</div>
        {rows.map((r) => <div key={r.registrar} className={cn("grid items-center gap-x-8", data.linked ? "grid-cols-[7rem_1fr_1fr]" : "grid-cols-[7rem_1fr]")}><b className="truncate font-medium">{label(r.registrar)}</b>{bar(r.here, r.best === "here", r.error)}{data.linked && bar(r.server, r.best === "server", r.server_error)}</div>)}
        {data.text && <p className="pt-2 font-medium">{data.text}</p>}</div> : <p className="text-ink-3">Not measured yet.</p>}
    </Section>
  );
}
