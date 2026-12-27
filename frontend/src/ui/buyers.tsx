import { ExternalLink, Users } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, setData, useData } from "@/lib/api";
import { ago, cn, usd } from "@/lib/util";
import { Button, Working } from "@/ui/controls";
import { Tag } from "@/ui/domain";

const KIND: Record<string, [string, "ok" | "accent" | "neutral"]> = { site: ["Website", "ok"], moved: ["Moved", "accent"], sale: ["For sale", "neutral"], empty: ["Empty page", "neutral"], none: ["No website", "neutral"] };
/** Who runs a website on the same name with another extension. The names that matter most are looked up ahead; any other as soon as you open it. */
export function BuyersPanel({ domain }: { domain: string }) {
  const path = `/api/estimates/${encodeURIComponent(domain)}`, { data } = useData(path), [busy, setBusy] = useState(false), b = data?.domain === domain ? data.buyers : null;
  const look = async () => { setBusy(true); try { const got = await api(`${path}/buyers`, { method: "POST" }); setData(path, (o) => o && { ...o, buyers: got }); } finally { setBusy(false); } };
  const begun = useRef(false), start = data?.domain === domain && data.buyers_auto && !b;
  useEffect(() => { if (start && !begun.current) { begun.current = true; look().catch(() => {}); } }, [start]); // eslint-disable-line
  const rows: any[] = b?.rows ?? [], good = rows.filter((r) => ["site", "moved"].includes(r.kind)), rest = rows.filter((r) => !["site", "moved"].includes(r.kind));
  return (
    <div className="rounded-xl border border-line p-4">
      <div className="flex items-center justify-between gap-3"><span className="font-medium">Who might buy it</span>{!busy && <Button size="sm" onClick={look}><Users className="size-3.5" />{b ? "Look again" : "Look for buyers"}</Button>}</div>
      {busy ? <div className="mt-3 space-y-2"><Working /><p className="text-ink-3">Opening the front page of each site with the same name. This takes up to a minute.</p></div>
        : !b ? <p className="mt-1.5 text-ink-3">Finds who already runs a website on this name with another extension. DropCatch opens each front page once and writes to nobody.</p>
        : <>
          <p className="mt-1.5 text-ink-2">{good.length ? `${good.length} ${good.length === 1 ? "website uses" : "websites use"} this name. ${good.length === 1 ? "Its owner" : "Their owners"} may want it too.` : rows.length ? "The name is taken in other extensions, but none of them has a real website." : "Nobody uses this name in another extension."} <span className="text-ink-3">Looked {ago(b.at)}.</span></p>
          {good.length > 0 && <ul className="mt-3 divide-y divide-line">{good.map((r) => <li key={r.domain} className="flex items-start gap-3 py-2.5"><div className="min-w-0 flex-1">
            <a href={`https://${r.domain}/`} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1.5 font-medium hover:underline">{r.domain}<ExternalLink className="size-3.5 text-ink-3" /></a>
            <div className="truncate text-[0.8125rem] text-ink-3" title={r.title}>{r.kind === "moved" && `Leads to ${r.to}. `}{r.title || "No title"}</div></div><Tag tone={KIND[r.kind][1]}>{KIND[r.kind][0]}</Tag></li>)}</ul>}
          {rest.length > 0 && <p className="mt-2 text-[0.8125rem] text-ink-3">{rest.map((r) => `${r.domain}: ${KIND[r.kind][0].toLowerCase()}`).join(", ")}</p>}
          {good.length > 0 && <p className="mt-3 text-warn">Is one of them a brand with this name? Then don't offer it to them, and think twice about buying it: offering a name to the owner of its trademark is how names are lost in a dispute.</p>}
        </>}
    </div>
  );
}
/** What the name is likely to bring in, and how that is worked out. */
export function WorthPanel({ w }: { w: any }) {
  const profit = w.income - w.cost;
  return (
    <div className="rounded-xl border border-line p-4">
      <div className="flex items-baseline justify-between gap-3"><span className="font-medium">Likely profit</span><b className={cn("num text-lg font-semibold", profit > 0 ? "text-ok" : "text-bad")}>{profit < 0 ? "−" : ""}{usd(Math.abs(Math.round(profit)))}</b></div>
      <p className="mt-1.5 text-ink-2">On average for a name like this, bought at {usd(w.cost)}. Most of them never sell, and a few pay for the rest, so one name can't be judged by it.</p>
      <ul className="mt-2.5 space-y-1 text-ink-2">
        <li>About {(w.wanted * 100).toFixed(0)}% of such names are wanted by anyone when they drop{w.counted ? "" : " (its other extensions aren't counted yet)"}</li>
        <li>So the chance of a sale is about {(w.sells * 100).toFixed(1)}% a year</li>
        <li>{w.years > 1 ? `Kept for up to ${w.years} years, with the renewals and a 15% sales fee taken off` : "Another year wouldn't pay for its renewal, so it counts one year, with a 15% sales fee taken off"}</li>
      </ul>
      <p className="mt-2 text-ink-3">An estimate from sales averages. Your own sales correct it, and Sales reports shows how close the prices are.</p>
    </div>
  );
}
