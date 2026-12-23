import { useEffect, useState } from "react";
import { toast } from "sonner";
import { api, refresh, useData } from "@/lib/api";
import { copyText } from "@/lib/util";
import { Counter } from "@/ui/buyer";
import { Button, Sheet, Skeleton, Tabs, Textarea } from "@/ui/controls";

const STATUS: Record<string, string> = { accept: "accepted", decline: "declined" };
/** Ready-made answers to an offer. You read, change and send them yourself. */
export function DraftSheet({ offer, onClose }: { offer: any; onClose: () => void }) {
  return <Sheet open={!!offer} onClose={onClose} title={offer ? `Reply about ${offer.domain}` : ""} sub="Change what you like, then send it from your own mail. DropCatch writes to nobody.">{offer && <Body key={offer.id} o={offer} close={onClose} />}</Sheet>;
}
function Body({ o, close }: { o: any; close: () => void }) {
  const { data } = useData<any[]>(`/api/offers/${o.id}/drafts`), [kind, setKind] = useState(""), d = data?.find((x) => x.kind === kind) ?? data?.[0], [text, setText] = useState(""), { data: plan } = useData(`/api/offers/${o.id}/counter`);
  useEffect(() => { if (d) setText(d.text); }, [d?.kind, !!data]); // eslint-disable-line
  if (!d) return <Skeleton className="h-72" />;
  const mail = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(String(o.contact ?? "").trim()) ? o.contact.trim() : "";
  const sent = async () => { const status = STATUS[d.kind] ?? (["accepted", "paid"].includes(o.status) ? o.status : "answered"); await api(`/api/offers/${o.id}`, { method: "PATCH", body: { status, ...(d.price && { reply: d.price }) } }); await refresh("/api/offers", "/api/portfolio", "/api/summary"); toast.success("Noted", { description: status === "answered" ? "You are reminded if no reply comes in 5 days." : undefined }); close(); };
  return (
    <div className="space-y-4"><Counter c={plan?.counter} /><Tabs className="inline-flex max-w-full overflow-x-auto" value={d.kind} onChange={setKind} options={data!.map((x) => [x.kind, x.title] as [string, string])} />
      <Textarea aria-label="Your reply" className="min-h-80 font-sans text-[0.9375rem]" value={text} onChange={(e) => setText(e.target.value)} />
      <div className="flex flex-wrap justify-end gap-2"><Button onClick={async () => { await copyText(text); toast.success("Reply copied"); }}>Copy</Button>{mail && <a className="inline-flex h-10 items-center rounded-full border border-line-strong bg-hover px-4 font-medium hover:bg-line-strong" href={`mailto:${encodeURIComponent(mail)}?subject=${encodeURIComponent(d.subject)}&body=${encodeURIComponent(text)}`}>Open in my mail</a>}<Button variant="primary" onClick={sent}>I sent it</Button></div></div>);
}
