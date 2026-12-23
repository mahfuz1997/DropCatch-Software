import { CircleCheck, CircleX, TriangleAlert } from "lucide-react";
import { useState } from "react";
import { api, refresh, useData } from "@/lib/api";
import { ago } from "@/lib/util";
import { Button, Sheet, Tick } from "@/ui/controls";

const ICON: Record<string, [typeof CircleCheck, string]> = { ok: [CircleCheck, "text-ok"], warn: [TriangleAlert, "text-warn"], fail: [CircleX, "text-bad"] };
/** Will tonight's purchases go through? Accounts, balance, limits and planned names. */
export function PreCheck() {
  const [open, setOpen] = useState(false), { data: st } = useData("/api/precheck", 60_000), rows: any[] = st?.rows ?? [], bad = rows.filter((r) => r.level === "fail").length;
  const run = async () => { await api("/api/precheck", { method: "POST" }); await refresh("/api/precheck", "/api/guide"); };
  return (
    <>
      <Button variant={bad ? "danger" : "plain"} onClick={() => setOpen(true)}>{bad ? `${bad} to fix` : "Check before the drop"}</Button>
      <Sheet open={open} onClose={() => setOpen(false)} title="Check before the drop" sub="Tries every account the way a purchase would, up to the point of buying. Nothing is bought.">
        <div className="space-y-5">
          <div className="flex flex-wrap items-center gap-3"><Button variant="primary" busy={st?.running} onClick={run}>{st?.at ? "Check again" : "Check now"}</Button>{st?.at && <span className="text-ink-3">Checked {ago(st.at)}. {st.names ? `${st.names} ${st.names === 1 ? "name" : "names"} planned for the next 24 hours.` : "No names planned."}</span>}</div>
          {rows.length > 0 && <ul className="divide-y divide-line rounded-xl border border-line px-4">{rows.map((r) => { const [I, tone] = ICON[r.level]; return <li key={r.key} className="flex items-start gap-3 py-3"><I className={`mt-0.5 size-4.5 shrink-0 ${tone}`} /><div className="min-w-0"><div className="font-medium">{r.title}</div>
            {r.notes?.length ? r.notes.map((n: any, i: number) => <div key={i} className={n.level === "fail" ? "text-bad" : n.level === "warn" ? "text-warn" : "text-ink-2"}>{n.text}</div>) : <div className="text-ink-2">{r.text}</div>}</div></li>; })}</ul>}
          {st && <Tick checked={st.on} onChange={async (enabled) => { await api("/api/settings", { method: "PUT", body: { precheck: { enabled } } }); await refresh("/api/precheck", "/api/settings"); }}>Do this every day at 11:30 UTC when names are planned, and alert me if something would stop a purchase</Tick>}
        </div>
      </Sheet>
    </>);
}
