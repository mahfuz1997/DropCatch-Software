import { Bell, BellRing, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { api, refresh, useData } from "@/lib/api";
import { cn, dtm } from "@/lib/util";
import { Button, Sheet } from "./controls";
import { type Shop, timetable } from "./dates";
import { DomainName, ScoreBadge, Tag } from "./domain";

const PATH = "/api/closeouts/alerts", SHOP: Record<string, string> = { godaddy: "GoDaddy", dynadot: "Dynadot" };
const DONE: Record<string, [string, "ok" | "neutral"]> = { sent: ["Alert sent", "ok"], gone: ["Sold or withdrawn", "neutral"], ended: ["Ended", "neutral"] };
export const useCloseoutAlerts = () => useData<any[]>(PATH, 60_000).data ?? [];
const drop = async (a: any) => { await api(`${PATH}/${a.source}/${a.domain}`, { method: "DELETE" }); await refresh(PATH); toast.success(`Alert for ${a.domain} removed`); };

export function AlertButton({ alert, name, onClick }: { alert?: any; name: string; onClick: () => void }) {
  const on = alert?.status === "waiting";
  return <button type="button" aria-label={on ? `Price alert for ${name} at $${alert.target}` : `Set a price alert for ${name}`} onClick={(e) => { e.stopPropagation(); onClick(); }}
    className={cn("inline-flex h-7 items-center gap-1.5 rounded-full px-2 transition-colors hover:bg-hover", on ? "font-medium text-accent-text" : "text-ink-3 hover:text-ink")}>
    {on ? <><BellRing className="size-3.5" /><span className="num">${alert.target}</span></> : <Bell className="size-3.5" />}</button>;
}
/** Every later price of one closeout, with the moment it starts. A click sets the alert. */
export function AlertSheet({ row, shop, alert, onClose }: { row: any; shop: Shop; alert?: any; onClose: () => void }) {
  const steps = row ? timetable(shop, row).filter((s) => s.from > Date.now()) : [], on = alert?.status === "waiting";
  return (
    <Sheet open={!!row} onClose={onClose} title={row && <span className="domain-name select-text">{row.domain}</span>} sub="Pick the price you want to be alerted at">
      {row && <div className="space-y-5">
        {steps.length ? <div className="space-y-2">{steps.map((s) => <button key={s.price} type="button" aria-pressed={on && alert.target === s.price}
          onClick={async () => { await api(PATH, { method: "POST", body: { source: shop, domain: row.domain, target: s.price } }); await refresh(PATH); toast.success(`You'll be alerted before ${row.domain} drops to $${s.price}`); onClose(); }}
          className={cn("flex h-14 w-full items-center justify-between rounded-xl border border-line px-4 text-left transition-colors hover:bg-hover", on && alert.target === s.price && "border-accent/50 bg-accent/10")}>
          <span className="num text-lg font-semibold">${s.price}</span><span className="num text-ink-2">from {dtm(new Date(s.from).toISOString())} UTC</span></button>)}</div>
          : <p className="text-ink-2">This name is already at its lowest price. Buy it at {SHOP[shop]} if you want it.</p>}
        <p className="text-ink-3">The alert comes about 10 minutes before the price drops, by email and Telegram. Someone else can buy the name at a higher price first.</p>
        {on && <Button onClick={async () => { await drop(alert); onClose(); }}><Trash2 className="size-4" />Remove the alert</Button>}
      </div>}
    </Sheet>
  );
}
export function AlertList({ open, onClose, alerts }: { open: boolean; onClose: () => void; alerts: any[] }) {
  return (
    <Sheet open={open} onClose={onClose} title="Closeout alerts" sub="Names you want at a lower price">
      {alerts.length ? <div className="divide-y divide-line">{alerts.map((a) => <div key={a.source + a.domain} className="flex items-center gap-3 py-3">
        <ScoreBadge score={a.score} domain={a.domain} />
        <div className="min-w-0 flex-1"><DomainName name={a.domain} link={a.link} /><div className="num text-[0.8125rem] text-ink-3">{SHOP[a.source]}, ${a.target} from {dtm(a.due_at)} UTC</div></div>
        {DONE[a.status] && <Tag tone={DONE[a.status][1]}>{DONE[a.status][0]}</Tag>}
        <Button size="icon" variant="ghost" aria-label={`Remove the alert for ${a.domain}`} onClick={() => drop(a)}><Trash2 className="size-3.5" /></Button></div>)}</div>
        : <p className="text-ink-2">No alerts yet. Press the bell beside a price in the list.</p>}
    </Sheet>
  );
}
