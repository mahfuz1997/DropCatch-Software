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
  if (s.names_day && s.day_names >= s.names_day) return `Today's limit of ${s.names_day} names is reached`;
  const next = s.usual_price || 0;
  if (s.max_day && s.day + next > s.max_day) return `Today's limit of ${usd(s.max_day)} is reached`;
  if (s.max_month && s.month + next > s.max_month) return `This month's limit of ${usd(s.max_month)} is reached`;
  return "";
}
function Meter({ label, used, of, money }: { label: string; used: number; of: number; money?: boolean }) {
  const f = (n: number) => (money ? usd(n) : n.toLocaleString("en-US")), part = of ? Math.min(1, used / of) : 0;
  return (
    <div><div className="flex justify-between gap-3 text-ink-2"><span>{label}</span><span className="num"><b className="font-semibold text-ink">{f(used)}</b>{of ? ` of ${f(of)}` : ", no limit"}</span></div>
      <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-line" role="meter" aria-label={label} aria-valuenow={used} aria-valuemin={0} aria-valuemax={of || used || 1}><div className={cn("h-full rounded-full transition-[width] duration-500", part >= 1 ? "bg-bad" : part >= 0.8 ? "bg-warn" : "bg-ok")} style={{ width: `${part * 100}%` }} /></div></div>
  );
}
export function Meters() {
  const { data } = useData("/api/summary", 2000), s = data?.spending;
  if (!s) return null;
  const lim = (n: number) => (s.limits ? n : 0);
  return <div className="grid gap-x-10 gap-y-4 md:grid-cols-3"><Meter label="Names bought today" used={s.day_names} of={lim(s.names_day)} /><Meter money label="Spent today" used={s.day} of={lim(s.max_day)} /><Meter money label="Spent this month" used={s.month} of={lim(s.max_month)} /></div>;
}
const NUMS = [["names_day", "Names a day"], ["max_day", "Dollars a day"], ["max_month", "Dollars a month"], ["usual_price", "Usual price of a name ($)"]];
export function SpendingFields({ d, set }: { d: any; set: (p: any) => void }) {
  return (
    <div className="space-y-5"><Meters />
      <Tick checked={!!d.limits} onChange={(limits) => set({ limits })}>Apply these limits</Tick>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">{NUMS.map(([k, l]) => <Field key={k} label={l} hint={k === "usual_price" ? "Used when a registrar doesn't report what it charged" : "0 is no limit"}><Input type="number" min={0} disabled={!d.limits && k !== "usual_price"} value={d[k] ?? ""} onChange={(e) => set({ [k]: e.target.value === "" ? "" : +e.target.value })} /></Field>)}</div></div>
  );
}
