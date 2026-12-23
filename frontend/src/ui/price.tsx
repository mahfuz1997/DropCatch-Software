import { useEffect } from "react";
import { create } from "zustand";
import { api, useData } from "@/lib/api";
import { cn, usd } from "@/lib/util";
import { Tip } from "@/ui/controls";
import type { Col } from "@/ui/table";

type Short = [price: number, low: number, high: number, chance: number | null] | null;
/** Prices fetched so far. Lists ask for the names on screen, all in one request; sorting by price asks for the whole list. */
export const usePrices = create<{ by: Record<string, Short>; at: number }>(() => ({ by: {}, at: Date.now() }));
const FRESH = 10 * 60e3; // new sales figures and offers show within this time
const waiting = new Set<string>(), asked = new Map<string, number>();
window.setInterval(() => usePrices.setState({ at: Date.now() }), FRESH);
let timer = 0;
export function wantPrices(names: string[]) {
  const now = Date.now();
  for (const n of names) if (n && now - (asked.get(n) ?? 0) > FRESH * 0.9) { asked.set(n, now); waiting.add(n); }
  if (!waiting.size || timer) return;
  timer = window.setTimeout(async () => {
    const all = [...waiting]; waiting.clear(); timer = 0;
    for (let i = 0; i < all.length; i += 1000) {
      const part = all.slice(i, i + 1000);
      try { const got = await api<Record<string, Short>>("/api/estimates", { method: "POST", body: { domains: part } }); usePrices.setState((s) => ({ by: { ...s.by, ...got } })); }
      catch { part.forEach((n) => asked.delete(n)); } // asked again at the next refresh
    }
  }, 30);
}
const chance = (c: number | null) => (c ? `About ${(c * 100).toFixed(1)}% of such names sell in a year. ` : "");
export function Price({ domain, className }: { domain: string; className?: string }) {
  const p = usePrices((s) => s.by[domain]), at = usePrices((s) => s.at);
  useEffect(() => wantPrices([domain]), [domain, at]);
  if (!p) return <span className="text-ink-3" title={p === null ? "Too few sales with these words to suggest a price" : "Loading"}>{p === null ? "–" : "…"}</span>;
  return <Tip text={<><b className="block font-semibold">Usually {usd(p[1])} to {usd(p[2])}, if it sells</b><span className="block">{chance(p[3])}An average for its words, not a valuation of this name.</span><span className="block opacity-70">Sales data from NameBio.com</span></>}><span className={cn("num cursor-help text-ink-2", className)}>~{usd(p[0])}</span></Tip>;
}
export const priceCol: Col = { id: "suggest", head: "Est. price", tip: "What names with these words usually sold for, if they sold. It is not part of the score.", w: "96px", first: -1, sort: (r) => usePrices.getState().by[r.domain]?.[0] ?? null, cell: (r) => <Price domain={r.domain} /> };

/** The whole reasoning behind a suggested price. */
export function PriceWhy({ s }: { s: any }) {
  return <>
    <p className="mt-1 text-ink-3">Names with these words usually sell for {usd(s.low)} to {usd(s.high)}. {chance(s.chance)}This is an average for the words, not a valuation of this name, so treat it as a starting point.</p>
    <ul className="mt-2.5 space-y-1 text-ink-2">{s.why.map((w: string) => <li key={w}>{w}</li>)}</ul>
    <p className="mt-2 text-ink-3">Sales figures from <a className="underline" href="https://namebio.com" target="_blank" rel="noopener noreferrer">NameBio.com</a>, averaged over all sales with each word</p></>;
}
export function PricePanel({ domain }: { domain: string }) {
  const { data } = useData(`/api/estimates/${encodeURIComponent(domain)}`);
  if (!data) return null;
  return <div className="mt-6 rounded-xl border border-line bg-hover p-4">{data.suggest
    ? <><span className="text-ink-2">Suggested asking price <b className="num ml-1 text-lg font-semibold text-ink">{usd(data.suggest.price)}</b></span><PriceWhy s={data.suggest} /></>
    : <span className="text-ink-3">{data.sales ? "Too few sales with these words to suggest a price." : "No sales figures yet, so there is no price to suggest. DropCatch downloads them daily from NameBio.com."}</span>}</div>;
}
