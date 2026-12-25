import { toast } from "sonner";
import { api, refresh, useData } from "@/lib/api";
import { cn } from "@/lib/util";
import { confirm, Field, Input, Tick } from "./controls";

const usd = (n: number) => "$" + n.toLocaleString("en-US", { maximumFractionDigits: 0 });
/** The big switch: nothing is bought while it is on, by the app or by hand. */
export async function stopBuying(stop: boolean) {
  if (!stop && !(await confirm({ title: "Resume buying?", body: "Auto-register, scheduled windows and races can buy names again, within your limits.", action: "Resume buying" }))) return;
  const r = await api("/api/spending/stop", { method: "POST", body: { stopped: stop } });
  await refresh("/api/summary", "/api/settings", "/api/server");
  if (stop) toast.success("All buying is stopped", { description: "Nothing is registered until you resume." }); else toast.success("Buying resumed");
  if (r.server) toast.error("Your server didn't get this", { description: `${r.server}. ${stop ? "It may still buy names." : "It is still stopped."}` });
}
/** Which limit is reached, in words, or "". */
export function atLimit(s: any): string {
  if (!s.limits) return "";
  const n = s.day_names + (s.ordered_day || 0), day = s.day + (s.ordered_day_cost || 0), month = s.month + (s.ordered_month_cost || 0);
  if (s.names_day && n >= s.names_day) return `Today's limit of ${s.names_day} names is reached`;
  const next = s.usual_price || 0;
  if (s.max_day && day + next > s.max_day) return `Today's limit of ${usd(s.max_day)} is reached`;
  if (s.max_month && month + next > s.max_month) return `This month's limit of ${usd(s.max_month)} is reached`;
  return "";
}
/** `open` is what backorders still waiting for their drop may add. */
function Meter({ label, used, open = 0, of, money }: { label: string; used: number; open?: number; of: number; money?: boolean }) {
  const f = (n: number) => (money ? usd(n) : n.toLocaleString("en-US")), part = of ? Math.min(1, used / of) : 0, more = of ? Math.min(1 - part, open / of) : 0, all = part + more;
  return (
    <div><div className="flex justify-between gap-3 text-ink-2"><span>{label}</span><span className="num"><b className="font-semibold text-ink">{f(used)}</b>{open ? ` + ${f(open)} ordered` : ""}{of ? ` of ${f(of)}` : ", no limit"}</span></div>
      <div className="mt-1.5 flex h-1.5 overflow-hidden rounded-full bg-line" role="meter" aria-label={label} aria-valuenow={used} aria-valuemin={0} aria-valuemax={of || used || 1}><div className={cn("h-full transition-[width] duration-500", all >= 1 ? "bg-bad" : all >= 0.8 ? "bg-warn" : "bg-ok")} style={{ width: `${part * 100}%` }} />{more > 0 && <div className="h-full bg-info/60 transition-[width] duration-500" style={{ width: `${more * 100}%` }} />}</div></div>
  );
}
export function Meters() {
  const { data } = useData("/api/summary", 2000), s = data?.spending;
  if (!s) return null;
  const lim = (n: number) => (s.limits ? n : 0);
  return <div className="grid gap-x-10 gap-y-4 md:grid-cols-3"><Meter label="Names bought today" used={s.day_names} open={s.ordered_day} of={lim(s.names_day)} /><Meter money label="Spent today" used={s.day} open={s.ordered_day_cost} of={lim(s.max_day)} /><Meter money label="Spent this month" used={s.month} open={s.ordered_month_cost} of={lim(s.max_month)} /></div>;
}
const NUMS = [["names_day", "Names a day"], ["max_day", "Dollars a day"], ["max_month", "Dollars a month"], ["max_renewal", "Renewal up to ($)"], ["usual_price", "Usual price of a name ($)"], ["backorder_price", "Usual price of a backorder ($)"]];
const HINT: Record<string, string> = { max_renewal: "Skips names that cost more a year later on, also in drop windows. 0 is no limit", usual_price: "Used when a registrar doesn't report what it charged", backorder_price: "Used until you enter what it cost" };
export function SpendingFields({ d, set }: { d: any; set: (p: any) => void }) {
  return (
    <div className="space-y-5"><Meters />
      <div className="flex flex-wrap gap-x-8 gap-y-3"><Tick checked={!!d.limits} onChange={(limits) => set({ limits })}>Apply these limits</Tick>
      <Tick checked={!!d.backorders} onChange={(backorders) => set({ backorders })} tip="Each takes a place on the day its name drops, until it is won, lost or cancelled. An auction can end higher than the price you set below.">Count open backorders in them</Tick>
      <Tick checked={!!d.need_price} onChange={(need_price) => set({ need_price })}>With a max price on a name, don't buy it when the price is unknown</Tick></div>
      {d.need_price && <p className="-mt-2 max-w-[80ch] text-ink-3">Off, a registrar that doesn't tell its price is still used. On, the name waits until the price is known: some names outside .com and .net can then only be bought once they are free, which is slower.</p>}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">{NUMS.map(([k, l]) => <Field key={k} label={l} hint={HINT[k] ?? "0 is no limit"}><Input type="number" min={0} disabled={!d.limits && !HINT[k]} value={d[k] ?? ""} onChange={(e) => set({ [k]: e.target.value === "" ? "" : +e.target.value })} /></Field>)}</div></div>
  );
}
