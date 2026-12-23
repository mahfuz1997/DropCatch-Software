import { Check } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { api, refresh, useData } from "@/lib/api";
import { ago, cn, dtm, usd } from "@/lib/util";
import { Button, confirm, Input, Sheet, Skeleton } from "@/ui/controls";

const STEPS: [string, string][] = [["open", "Asked"], ["answered", "Talking"], ["accepted", "Agreed"], ["paid", "Paid"], ["transferred", "Handed over"]];
const NEXT: Record<string, [string, string]> = { open: ["accepted", "We agreed on a price"], answered: ["accepted", "We agreed on a price"], accepted: ["paid", "The money arrived"], paid: ["transferred", "The buyer has the name"] };
const again = () => refresh("/api/offers", "/api/portfolio", "/api/summary", "/api/calendar");
/** How far a sale is, in five steps. */
export function Steps({ status, small }: { status: string; small?: boolean }) {
  const at = STEPS.findIndex(([k]) => k === status);
  if (at < 0) return null;
  if (small) return <span className="mt-1.5 flex gap-1" aria-label={`Step ${at + 1} of ${STEPS.length}`}>{STEPS.map(([k], i) => <i key={k} className={cn("h-1 w-5 rounded-full", i <= at ? "bg-ok" : "bg-line-strong")} />)}</span>;
  return <ol className="grid grid-cols-5">{STEPS.map(([k, l], i) => <li key={k} aria-current={i === at ? "step" : undefined} className="relative text-center">{i > 0 && <i className={cn("absolute top-3.5 right-1/2 left-[-50%] h-0.5", i <= at ? "bg-ok" : "bg-line-strong")} />}<span className={cn("num relative mx-auto grid size-7 place-items-center rounded-full border-2 text-xs font-semibold", i < at || status === "transferred" ? "border-ok bg-ok text-bg" : i === at ? "border-ok bg-raised text-ink" : "border-line-strong bg-raised text-ink-3")}>{i < at || status === "transferred" ? <Check className="size-3.5" strokeWidth={3} /> : i + 1}</span><span className={cn("mt-1.5 block text-xs", i === at ? "font-medium text-ink" : "text-ink-3")}>{l}</span></li>)}</ol>;
}
export const BuyerSheet = ({ offer, onClose, onReply, onEdit }: { offer: any; onClose: () => void; onReply: (o: any) => void; onEdit: (o: any) => void }) => <Sheet open={!!offer} onClose={onClose} title={offer?.domain} sub={offer && [offer.who, offer.contact].filter(Boolean).join(", ")}>{offer && <Body key={offer.id} o={offer} onReply={onReply} onEdit={onEdit} />}</Sheet>;
function Body({ o, onReply, onEdit }: { o: any; onReply: (o: any) => void; onEdit: (o: any) => void }) {
  const { data: log } = useData<any[]>(`/api/offers/${o.id}/events`), [note, setNote] = useState(""), [price, setPrice] = useState(String(o.agreed ?? o.reply ?? o.amount ?? "")), next = NEXT[o.status];
  const move = async () => {
    if (next[0] === "transferred" && !(await confirm({ title: `Is ${o.domain} with the buyer?`, body: `It is marked Sold in your Portfolio${o.agreed ? ` for ${usd(o.agreed)}` : ""}.`, action: "Yes, it is" }))) return;
    await api(`/api/offers/${o.id}`, { method: "PATCH", body: { status: next[0], ...(next[0] === "accepted" && price && { agreed: price }) } }); await again();
    toast.success({ accepted: "Agreed. You are reminded if the money doesn't come in 3 days.", paid: "Paid. Hand the name over next.", transferred: "Sold" }[next[0]]);
  };
  return (
    <div className="space-y-6"><Steps status={o.status} />
      {o.due && <p className="text-warn">{o.due}.</p>}
      <dl className="grid grid-cols-3 gap-3">{[["They offered", o.amount], ["You asked", o.reply], [o.agreed ? "Agreed on" : "Asking price", o.agreed ?? o.asking]].map(([l, v]) => <div key={l as string} className="rounded-2xl border border-line px-4 py-3"><dt className="text-xs text-ink-3">{l}</dt><dd className="num mt-0.5 text-lg font-semibold">{usd(v as number)}</dd></div>)}</dl>
      {next && <div className="flex flex-wrap items-center gap-2">{next[0] === "accepted" && <span className="flex items-center gap-2"><span className="text-ink-2">Price ($)</span><Input type="number" min={0} className="w-28" aria-label="Agreed price" value={price} onChange={(e) => setPrice(e.target.value)} /></span>}<Button variant={next[0] === "accepted" ? "plain" : "primary"} onClick={move}>{next[1]}</Button><Button variant={next[0] === "accepted" ? "primary" : "plain"} onClick={() => onReply(o)}>Write to them</Button></div>}
      {["accepted", "paid"].includes(o.status) && <p className="text-ink-3">{o.status === "accepted" ? "Use an escrow service: the buyer pays it, you hand the name over, and it pays you." : "Unlock the name at your registrar and send the transfer code, or move it to the buyer's account there."}</p>}
      <section><h3 className="font-medium">What happened</h3>{!log ? <Skeleton className="mt-3 h-24" /> : <ol className="mt-3 border-l border-line-strong pl-5">{log.map((e) => <li key={e.id} className="relative pb-4"><i className="absolute top-2 -left-[1.4rem] size-1.5 rounded-full bg-ink-3" /><span className="flex justify-between gap-4"><span className="break-words">{e.text}{e.amount ? <b className="num font-semibold"> {usd(e.amount)}</b> : ""}</span><span className="num shrink-0 text-ink-3" title={`${dtm(e.at)} UTC`}>{ago(e.at)}</span></span></li>)}</ol>}
        <form className="mt-1 flex gap-2" onSubmit={(e) => e.preventDefault()}><Input placeholder="Add a note" value={note} onChange={(e) => setNote(e.target.value)} /><Button type="submit" disabled={!note.trim()} onClick={async () => { await api(`/api/offers/${o.id}/events`, { method: "POST", body: { text: note } }); setNote(""); await refresh(`/api/offers/${o.id}/events`); }}>Add</Button></form></section>
      <div className="flex justify-end border-t border-line pt-4"><Button onClick={() => onEdit(o)}>Edit details</Button></div>
    </div>);
}
/** What to answer to an offer, and the steps down from there. */
export function Counter({ c }: { c: any }) {
  if (!c) return null;
  return <div className="rounded-2xl border border-line px-5 py-4"><div className="flex flex-wrap items-baseline gap-x-3"><span className="text-ink-3">{c.accept && !c.price ? "Suggestion" : "Suggested answer"}</span><b className="num text-xl font-semibold">{c.price ? usd(c.price) : "Accept"}</b>{c.accept && c.price && <span className="text-ok">or accept</span>}</div><p className="mt-1 text-ink-2">{c.why}.</p>{c.steps.length > 1 && <p className="num mt-1 text-ink-3">If they come back: {c.steps.slice(1).map(usd).join(", then ")}. Don't go lower than that.</p>}</div>;
}
