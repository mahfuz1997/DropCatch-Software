import { type ReactNode, useEffect, useMemo } from "react";
import { toast } from "sonner";
import { create } from "zustand";
import { api, refresh, useData } from "@/lib/api";
import { cn, copyText, usd } from "@/lib/util";
import { Button, Sheet, Skeleton } from "@/ui/controls";
import type { Col } from "@/ui/table";
import { BuyersPanel, WorthPanel } from "./buyers";
import { ChecksPanels } from "./checks";
import { Trademark } from "./trademark";

type Short = [price: number, low: number, high: number, chance: number | null, strength: 1 | 2 | 3, income: number | null, cost: number | null] | null;
/** The first screen starts with the prices it showed last: after the app opens, the first new ones take most of a second. They are asked for all the same. */
const LAST = "dropcatch-prices";
function last(): Record<string, Short> {
  try { return Object.fromEntries(Object.entries(JSON.parse(localStorage.getItem(LAST) ?? "{}")).filter(([, p]) => Array.isArray(p) && p.length === 7)) as Record<string, Short>; } catch { return {}; }
}
function keep(got: Record<string, Short>) {
  if (location.pathname !== "/") return;
  try { localStorage.setItem(LAST, JSON.stringify(Object.fromEntries([...Object.entries(last()).filter(([n]) => !(n in got)), ...Object.entries(got).filter(([, p]) => p)].slice(-80)))); } catch { /* then without */ }
}
/** Prices fetched so far. Lists ask for the names on screen, all in one request; sorting by price asks for the whole list. */
export const usePrices = create<{ by: Record<string, Short>; at: number }>(() => ({ by: last(), at: Date.now() }));
const FRESH = 10 * 60e3; // new sales figures and offers show within this time
const waiting = new Set<string>(), asked = new Map<string, number>();
window.setInterval(() => usePrices.setState({ at: Date.now() }), FRESH);
let asking = false;
/** One request at a time: the names that come into view meanwhile go together into the next one. */
async function askPrices() {
  while (waiting.size) {
    const part = [...waiting].slice(0, 1000);
    part.forEach((n) => waiting.delete(n));
    try {
      const got = await api<Record<string, Short>>("/api/estimates", { method: "POST", body: { domains: part } });
      for (const n of part) got[n] ??= null; // not a name it can price
      usePrices.setState((s) => ({ by: { ...s.by, ...got } }));
      keep(got);
    }
    catch { part.forEach((n) => asked.delete(n)); } // asked again at the next refresh
  }
  asking = false;
}
export function wantPrices(names: string[]) {
  const now = Date.now();
  for (const n of names) if (n && now - (asked.get(n) ?? 0) > FRESH * 0.9) { asked.set(n, now); waiting.add(n); }
  if (!waiting.size || asking) return;
  asking = true;
  setTimeout(askPrices); // once every row of this moment has said what it wants
}
/** After something changed how prices are worked out: ask again for those on screen. */
export const forgetPrices = () => { asked.clear(); localStorage.removeItem(LAST); usePrices.setState({ by: {}, at: Date.now() }); };
const useOpen = create<{ domain: string; open: boolean }>(() => ({ domain: "", open: false }));
/** Opens the side screen with the suggested price of a name and the sales behind it. */
export const openPrice = (domain: string) => useOpen.setState({ domain, open: true });

/** What the two filters on the estimated price are set to: at least this much, and at least this strong ("" for any). */
export type Estimate = { minest: number; sure: string };
export const ANY_ESTIMATE: Estimate = { minest: 0, sure: "" };
/** Those filters: asks for every price in the list, and holds a name back until its price is known. Says whether some are still to come. */
export function usePriced({ minest, sure }: Estimate, rows: any[]): [fits: (r: any) => boolean, waiting: boolean] {
  const on = !!minest || !!sure, by = usePrices((s) => (on ? s.by : null)), at = usePrices((s) => s.at);
  useEffect(() => { if (on) wantPrices(rows.map((r) => r.domain)); }, [on, rows, at]); // eslint-disable-line
  const fits = useMemo(() => (r: any) => { if (!on) return true; const p = by?.[r.domain]; return !!p && p[0] >= minest && p[4] >= +sure; }, [minest, sure, by]); // eslint-disable-line
  return [fits, on && rows.some((r) => by?.[r.domain] === undefined)];
}
const STRENGTH = ["", "Weak", "Fair", "Strong"];
/** Three bars: how many sales an estimate rests on. */
export const Strength = ({ n }: { n: number }) => (
  <span role="img" aria-label={`${STRENGTH[n]} estimate`} className="inline-flex h-3 items-end gap-0.5">{[1, 2, 3].map((i) => <i key={i} style={{ height: `${i * 33}%` }} className={cn("w-[3px] rounded-full", i <= n ? (n === 1 ? "bg-warn" : "bg-ok") : "bg-ink-3/30")} />)}</span>);

/** An estimate, wherever a name is shown. Clicking it opens the whole reasoning. */
export function Price({ domain, className, children }: { domain: string; className?: string; children?: (price: string) => ReactNode }) {
  const p = usePrices((s) => s.by[domain]), at = usePrices((s) => s.at);
  useEffect(() => wantPrices([domain]), [domain, at]);
  if (children && !p) return null;
  return <button type="button" aria-label={p ? `Suggested price for ${domain}: ${usd(p[0])}` : `Suggested price for ${domain}`} onClick={(e) => { e.stopPropagation(); openPrice(domain); }}
    className={cn(children ? "underline decoration-current/40 underline-offset-4 hover:decoration-current" : "num -mx-2 rounded-full px-2 leading-7 transition-colors hover:bg-hover hover:text-ink", !children && (p ? "font-medium text-ink-2" : "text-ink-3"), className)}>
    {children ? children(`~${usd(p![0])}`) : p ? <span className="inline-flex items-center gap-2">~{usd(p[0])}<Strength n={p[4]} /></span> : p === null ? "–" : "…"}</button>;
}
export const priceCol: Col = { id: "suggest", head: "Est. price", w: "118px", first: -1, sort: (r) => usePrices.getState().by[r.domain]?.[0] ?? null, cell: (r) => <Price domain={r.domain} /> };

/** What a name is likely to earn after its cost. `paid`: a closeout's price, which comes on top of the registration. */
export const profitOf = (domain: string, paid = 0) => { const p = usePrices.getState().by[domain]; return p && p[5] !== null && p[6] !== null ? p[5] - p[6] - paid : null; };
function Worth({ domain, paid }: { domain: string; paid?: number }) {
  usePrices((s) => s.by[domain]); // drawn again once the price arrives
  const v = profitOf(domain, paid);
  return v === null ? <span className="text-ink-3">–</span> : <button type="button" onClick={(e) => { e.stopPropagation(); openPrice(domain); }} className={cn("num -mx-2 rounded-full px-2 leading-7 font-medium hover:bg-hover", v > 0 ? "text-ok" : "text-ink-3")}>{v < 0 ? "−" : "+"}{usd(Math.abs(Math.round(v)))}</button>;
}
export const worthCol = (paid?: (r: any) => number): Col => ({ id: "worth", head: "Likely profit", tip: "Average result of a name like this: the price times the chance that it sells, minus what it costs to buy and keep", w: "104px", first: -1,
  sort: (r) => profitOf(r.domain, paid?.(r)), cell: (r) => <Worth domain={r.domain} paid={paid?.(r)} /> });

const share = (v: number) => (v >= 1 ? `×${(v + 1).toFixed(1)}` : `${v < 0 ? "−" : "+"}${Math.round(Math.abs(v) * 100)}%`); // a part of a price: +12%, or ×2.5
/** The suggested price, what it is made of and the sales behind it. */
export function PriceBox({ s, action, className }: { s: any; action?: ReactNode; className?: string }) {
  return (
    <div className={cn("rounded-xl border border-line bg-hover p-4", className)}>
      <div className="flex flex-wrap items-center justify-between gap-3"><span className="text-ink-2">Suggested asking price <b className="num ml-1 text-lg font-semibold text-ink">{usd(s.price)}</b></span>{action}</div>
      <p className="mt-1 text-ink-3">{s.usual ? `When such a name sells, it brings ${usd(s.low)} to ${usd(s.high)} in about half of the cases. The rest depends on who wants it.` : `Between ${usd(s.low)} and ${usd(s.high)}.`}</p>
      {s.strength && <p className="mt-2.5 flex items-start gap-2"><span className="mt-1.5"><Strength n={s.strength} /></span><span className="text-ink-2"><b className="font-semibold text-ink">{STRENGTH[s.strength]} estimate.</b> {s.basis}.</span></p>}
      {s.usual && <dl className="mt-3 space-y-1 border-t border-line pt-3">
        <div className="flex items-baseline justify-between gap-4"><dt className="text-ink-2">{s.usual.text}</dt><dd className="num font-medium">{usd(s.usual.price)}</dd></div>
        {s.parts.map((p: any) => <div key={p.text} className="flex items-baseline justify-between gap-4"><dt className="text-ink-2">{p.text}</dt><dd className={cn("num font-medium", p.share > 0 ? "text-ok" : "text-bad")}>{share(p.share)}</dd></div>)}
      </dl>}
      {(s.why.length > 0 || s.chance) && <ul className="mt-3 space-y-1 border-t border-line pt-3 text-ink-2">{s.why.map((w: string) => <li key={w}>{w}</li>)}{s.chance ? <li>About {(s.chance * 100).toFixed(s.chance < 0.001 ? 2 : 1)}% of such names sell in a year</li> : null}</ul>}
      <p className="mt-2.5 text-ink-3">Learned from 10,000 public sales to end users. Figures of each word from <a className="underline" href="https://namebio.com" target="_blank" rel="noopener noreferrer">NameBio.com</a>.</p>
    </div>
  );
}
export function PricePanel({ domain, className, onUsed }: { domain: string; className?: string; onUsed?: () => void }) {
  const path = `/api/estimates/${encodeURIComponent(domain)}`, { data, error } = useData(path);
  if (error && !data) return <p className={cn("text-warn", className)}>{(error as Error).message}</p>;
  if (!data || data.domain !== domain) return <Skeleton className={cn("h-44", className)} />; // never another name's price
  const s = data.suggest, own = data.own;
  if (!s) return <div className={cn("rounded-xl border border-line bg-hover p-4 text-ink-3", className)}>{data.sales ? "Names like this one are hardly ever sold, so there is no price to suggest." : "No sales figures yet, so there is no price to suggest. DropCatch downloads them daily from NameBio.com."}</div>;
  const use = async () => {
    await api(`/api/portfolio/${own.id}`, { method: "PATCH", body: { asking: s.price } });
    await refresh("/api/portfolio", "/api/summary", path); toast.success(`Asking price for ${domain} set to ${usd(s.price)}`); onUsed?.();
  };
  return <PriceBox s={s} className={className} action={own
    ? <Button size="sm" disabled={own.asking === s.price} onClick={use}>{own.asking === s.price ? "In use" : "Use it"}</Button>
    : <Button size="sm" onClick={async () => { await copyText(String(s.price)); toast.success(`Copied ${usd(s.price)}`); }}>Copy price</Button>} />;
}
function Worthy({ domain }: { domain: string }) {
  const { data } = useData(`/api/estimates/${encodeURIComponent(domain)}`);
  return data?.worth && data.domain === domain && !data.own ? <WorthPanel w={data.worth} /> : null;
}
export function PriceSheet() {
  const { domain, open } = useOpen(), close = () => useOpen.setState({ open: false });
  return <Sheet open={open} onClose={close} title={<span title="Double-click to copy" className="domain-name select-text">{domain}</span>}>{domain && <div className="space-y-4"><PricePanel domain={domain} onUsed={close} /><Worthy domain={domain} /><ChecksPanels domain={domain} /><BuyersPanel key={domain} domain={domain} /><Trademark domain={domain} /></div>}</Sheet>;
}
