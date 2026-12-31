import { Download, FilterX, Settings2 } from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { ago, cn, dt, num, utcMs } from "@/lib/util";
import { Button, confirm, Field, Input, Panel, Select, Sheet, SwitchRow, Working, type Opt } from "./controls";
import { api, refresh, useData } from "@/lib/api";
import { type Estimate, Strength } from "./price";
import { SelectionBar, type useSelection } from "./table";

export function NumFilter({ label, value, onChange, max = 100, placeholder = "0", tip }: { label: string; value: number; onChange: (n: number) => void; max?: number; placeholder?: string; tip?: string }) {
  return (
    <label title={tip} className={cn("flex h-9 items-center gap-1.5 rounded-full border bg-field pl-3.5 transition-colors focus-within:border-accent-text hover:border-ink-3/50", value ? "border-accent/45 bg-accent/8" : "border-line-strong")}>
      <span className="whitespace-nowrap text-ink-3">{label}</span>
      <input type="number" min={0} max={max} value={value || ""} placeholder={placeholder} onChange={(e) => onChange(Math.max(0, +e.target.value || 0))} className="w-12 bg-transparent outline-none placeholder:text-ink-3" />
    </label>
  );
}
const bars = (n: number, text: string) => <span className="inline-flex items-center gap-2"><span aria-hidden className="inline-flex"><Strength n={n} /></span>{text}</span>;
export const STRENGTHS: Opt[] = [["", "Any"], ["3", bars(3, "Strong only"), "30 or more sales of each word"], ["2", bars(2, "Fair or strong"), "10 or more"]];
/** The filters on the estimated price: how high it is, and how many sales it rests on. */
export const PriceFilters = ({ f, set }: { f: Estimate; set: (p: Partial<Estimate>) => void }) => <>
  <NumFilter label="Est. price from $" value={f.minest} onChange={(minest) => set({ minest })} max={1e6} placeholder="any" />
  <Select size="sm" prefix="Estimate" value={f.sure} onChange={(sure) => set({ sure })} options={STRENGTHS} /></>;
/** How old a name is, in years. The lists give it for closeouts and auctions; a name without one doesn't fit. */
export type Age = { minage: number; maxage: number };
export const ANY_AGE: Age = { minage: 0, maxage: 0 };
export const fitsAge = (r: any, { minage, maxage }: Age) => { if (!minage && !maxage) return true; const n = num(r.age); return n !== null && n >= minage && (!maxage || n <= maxage); };
export const AgeFilters = ({ f, set }: { f: Age; set: (p: Partial<Age>) => void }) => <>
  <NumFilter label="Age from" value={f.minage} onChange={(minage) => set({ minage })} placeholder="any" tip="Years since the name was registered. Only closeouts and auctions say it" />
  <NumFilter label="Age up to" value={f.maxage} onChange={(maxage) => set({ maxage })} placeholder="any" tip="Years since the name was registered. Only closeouts and auctions say it" /></>;
/** Shown while any filter is on. `always`: greyed out while none is, so that you know where to find it. */
export const ClearFilters = ({ of: { clear }, then, always }: { of: { clear: (() => void) | null }; then?: () => void; always?: boolean }) => (clear || always) && <Button size="sm" variant="ghost" className="h-9" disabled={!clear} onClick={() => { clear?.(); then?.(); }}><FilterX className="size-3.5" />Clear filters</Button>;
export const CsvButton = ({ onClick }: { onClick: () => void }) => <Button size="sm" variant="ghost" className="h-9" onClick={onClick}><Download className="size-3.5" />Export CSV</Button>;
export const ConfigButton = ({ onClick, on }: { onClick: () => void; on: boolean }) => <Button onClick={onClick}><Settings2 className="size-4" />List settings<span className={cn("size-1.5 rounded-full", on ? "bg-ok" : "bg-ink-3")} title={on ? "Runs every day" : "Daily run is off"} /></Button>;

/** The names inside whatever is in a paste box, found by the same code that will use them. */
export function useNames(text: string, kind?: "list") {
  const [r, set] = useState<{ total: number; names: string[] }>({ total: 0, names: [] }), [busy, setBusy] = useState(false), has = !!text.trim();
  useEffect(() => {
    if (!has) { set({ total: 0, names: [] }); setBusy(false); return; }
    let on = true; setBusy(true);
    const t = setTimeout(() => api("/api/names/find", { method: "POST", body: { text, kind } }).then((x) => on && set(x), () => {}).finally(() => on && setBusy(false)), text.length > 1e6 ? 900 : 220);
    return () => { on = false; clearTimeout(t); };
  }, [text, kind]); // eslint-disable-line
  return { ...r, busy, has, none: has && !busy && !r.total };
}
/** Shows what was picked out of a pasted text, so you can see it is right before you act on it. */
export function Found({ of: { total, names, none } }: { of: ReturnType<typeof useNames> }) {
  return (
    <div aria-live="polite" className="mt-3 flex min-h-8 flex-wrap items-center gap-1.5">
      {none ? <span className="text-warn">No domain names in this text yet</span> : total > 0 ? <>
        <b className="num mr-1.5 font-semibold">{total.toLocaleString("en-US")} {total === 1 ? "name" : "names"} found</b>
        {names.slice(0, 10).map((n) => <span key={n} title="Double-click to copy" className="domain-name inline-block max-w-full animate-[pop-in_0.25s_ease-out] truncate rounded-full border border-line-strong bg-field px-3 py-1 text-[0.8125rem] font-medium select-text">{n}</span>)}
        {total > 10 && <span className="num ml-1 text-ink-3">and {(total - 10).toLocaleString("en-US")} more</span>}
      </> : <span className="text-ink-3">Paste anything: tables, e-mails, web pages. Only the domain names are used.</span>}
    </div>
  );
}

/** The one switch for every daily list. Says what it switches on first. */
export async function setDaily(on: boolean, lists: any[]) {
  if (!(await confirm({ title: on ? "Refresh every list daily?" : "Stop every daily refresh?", action: on ? "Refresh daily" : "Stop refreshing",
    body: on ? `These run by themselves each day (UTC): ${lists.map((l) => `${l.label} from ${String(l.hour).padStart(2, "0")}:00`).join(", ")}. A list whose hour has passed starts now. Together they download about 300 MB a day, and each keeps its own alert settings.`
      : "The lists then only change when you run them yourself." }))) return;
  await api("/api/daily", { method: "PUT", body: { on } });
  await refresh("/api/daily", "/api/drops", "/api/closeouts", "/api/feed", "/api/geo", "/api/words", "/api/short", "/api/brands");
  toast.success(on ? "Every list refreshes daily" : "Daily refresh is off");
}
/** Warns when a list is more than a day old, and offers the switch that prevents it. */
function Stale({ at }: { at: string }) {
  const { data } = useData("/api/daily"), days = (Date.now() - utcMs(at)) / 864e5;
  if (!(days > 1.1)) return null;
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 text-warn"><span>This list is {days < 2 ? "more than a day" : `${Math.floor(days)} days`} old. Offers may have ended and free names may be gone.</span>
      {data && !data.all && <Button size="sm" onClick={() => setDaily(true, data.lists)}>Refresh every list daily</Button>}</div>);
}
/** Where a background job stands: working, last result, or what went wrong. */
export function RunLine({ st, working, done, idle, daily, errors = [] }: { daily?: boolean; st: any; working: ReactNode; done: ReactNode; idle: ReactNode; errors?: any[] }) {
  return (
    <div className="space-y-1.5">
      <div className="text-ink-2">{st?.running ? working : st?.finished ? (st.ok ? <><span title={`${dt(st.finished)} UTC`}>Last run {ago(st.finished)}</span>. {done}</> : <span className="text-bad">Last run {ago(st.finished)} failed: {st.message}</span>) : idle}</div>
      {errors.map((x) => <div key={x.name} className="text-xs text-bad">{x.name}: {x.message}</div>)}
      {st?.running ? <Working /> : daily && st?.finished && <Stale at={st.finished} />}
    </div>
  );
}

/** The panel a name list lives in: filters on top, then a table that fills the window. */
export function ListPanel({ toolbar, status, children, selection, actions }: { toolbar: ReactNode; status?: ReactNode; children: ReactNode; selection?: ReturnType<typeof useSelection>; actions?: ReactNode }) {
  return (
    <>
      <Panel className="flex h-0 min-h-[29rem] grow basis-0 flex-col overflow-hidden max-sm:h-auto max-sm:shrink-0 max-sm:grow-0 max-sm:basis-auto">
        {status && <div className="px-6 pt-5">{status}</div>}
        <div className="flex flex-wrap items-center gap-2 border-b border-line px-6 py-4">{toolbar}</div>
        {children}
      </Panel>
      {selection && <SelectionBar selection={selection}>{actions}</SelectionBar>}
    </>
  );
}

/** A form over server settings: starts from the saved values, and follows them until you edit. */
export function useDraft<T extends object>(server: T | undefined): [T | undefined, (p: Partial<T>) => void, boolean] {
  const [d, setD] = useState<T | undefined>(server), dirty = useRef(false), [isDirty, mark] = useState(false);
  const sig = JSON.stringify(server);
  useEffect(() => { if (server && !dirty.current) setD(server); }, [sig]); // eslint-disable-line
  const set = (p: Partial<T>) => { dirty.current = true; mark(true); setD((o) => ({ ...(o ?? server!), ...p })); };
  return [d ?? server, set, isDirty];
}
type NumRow = { k: string; label: string; max?: number; min?: number; hint?: string };
export const NumFields = ({ rows, d, set }: { rows: NumRow[]; d: any; set: (p: any) => void }) => (
  <div className="grid gap-4 sm:grid-cols-2">{rows.map((r) => <Field key={r.k} label={r.label} hint={r.hint}><Input type="number" min={r.min ?? 0} max={r.max ?? 100} value={d[r.k] ?? ""} onChange={(e) => set({ [r.k]: e.target.value === "" ? "" : +e.target.value })} /></Field>)}</div>
);
export function ConfigSheet({ open, onClose, title, sub, cfg, onSave, daily, children }: {
  open: boolean; onClose: () => void; title: string; sub?: ReactNode; cfg: any; onSave: (d: any) => Promise<unknown>; daily: string; children: (d: any, set: (p: any) => void) => ReactNode;
}) {
  return <Sheet open={open} onClose={onClose} title={title} sub={sub}>{cfg && <ConfigBody key={String(open)} cfg={cfg} onSave={onSave} daily={daily} onClose={onClose}>{children}</ConfigBody>}</Sheet>;
}
function ConfigBody({ cfg, onSave, daily, onClose, children }: { cfg: any; onSave: (d: any) => Promise<unknown>; daily: string; onClose: () => void; children: (d: any, set: (p: any) => void) => ReactNode }) {
  const [d, set] = useDraft<any>(cfg);
  return (
    <div className="space-y-6">
      <SwitchRow title={daily} checked={d.enabled} onChange={async (enabled) => { await onSave({ ...d, enabled }); set({ enabled }); }}>{d.enabled ? `Runs at ${String(d.hour_utc).padStart(2, "0")}:00 UTC` : "Off: it only runs when you start it"}</SwitchRow>
      {children(d, set)}
      <div className="flex justify-end gap-2 border-t border-line pt-4"><Button onClick={onClose}>Cancel</Button><Button variant="primary" onClick={async () => { await onSave(d); onClose(); }}>Save settings</Button></div>
    </div>
  );
}

// ------------------------------------------------------------------ registrar accounts
export const useAccounts = () => {
  const { data } = useData<any[]>("/api/accounts");
  const on = (data ?? []).filter((a) => a.enabled);
  return { all: data ?? [], loaded: !!data, on: on.length ? on : [{ registrar: "dryrun", label: "Dry run (simulated)", protocol: "simulation", rate_note: "" }], real: on.length > 0 };
};
/** The account an action will really use: the chosen one while it is switched on, else the first in your order. */
export const useAccount = () => { const { on } = useAccounts(); return (v?: string) => ((v === "auto" && on.length > 1) || on.some((a) => a.registrar === v) ? v! : on[0].registrar); };
export function AccountSelect({ value, onChange, size, prefix }: { value: string; onChange: (v: string) => void; size?: "sm"; prefix?: string }) {
  const { on } = useAccounts(), use = useAccount();
  return <Select plain size={size} prefix={prefix} label="Registrar account" value={use(value)} onChange={onChange} options={[...(on.length > 1 ? [["auto", "Best for the name"] as Opt] : []), ...on.map((a) => [a.registrar, a.label] as Opt)]} />;
}
export const useLabels = () => { const { data } = useData<any[]>("/api/registrars"); return (k: string) => k === "auto" ? "Best for the name" : data?.find((r) => r.key === k)?.label ?? k; };
export function useCouponHint() {
  const { data } = useData<any[]>("/api/registrars");
  const n = (data ?? []).filter((r) => r.supports_coupon).map((r) => r.label);
  return `Replaces the account's default coupon. Used by ${n.join(", ") || "some registrars"}.`;
}
