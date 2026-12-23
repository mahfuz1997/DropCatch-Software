import { api, refresh, useData } from "@/lib/api";
import { ago, int } from "@/lib/util";
import { Button, Section, Tick } from "@/ui/controls";
import { useLabels } from "@/ui/list";

const per = (g: number) => (g ? `${+(1 / g).toFixed(1)} a second` : "No limit set");
/** How fast each account may be asked, learned from its answers in real drops. */
export function PacePanel() {
  const { data } = useData("/api/pace", 60_000), label = useLabels(), rows: any[] = data?.rows ?? [];
  if (!rows.length) return null;
  return (
    <Section title="Request pace" sub="DropCatch asks a little faster while an account keeps up, and slows down as soon as it starts refusing. It never passes a limit the registrar has published." action={rows.some((r) => r.at) && <Button onClick={async () => { await api("/api/pace/reset", { method: "POST" }); await refresh("/api/pace"); }}>Start over</Button>}>
      <div className="divide-y divide-line">{rows.map((r) => <div key={r.registrar} className="flex flex-wrap items-baseline justify-between gap-x-6 py-2.5"><b className="font-medium">{label(r.registrar)}</b><span className="num text-ink-2">{per(r.gap)}{r.gap !== r.base && <span className="text-ink-3">, was {per(r.base)}</span>}<span className="text-ink-3">{r.at ? `. Learned ${ago(r.at)} from ${int(r.sent)} requests, ${int(r.refused)} refused` : r.published ? ". The registrar's own limit" : ". No limit published"}</span></span></div>)}</div>
      <div className="mt-4"><Tick checked={!!data.on} onChange={async (learn) => { await api("/api/settings", { method: "PUT", body: { pace: { learn } } }); await refresh("/api/pace", "/api/settings"); }}>Tune the pace by itself</Tick></div>
    </Section>);
}
