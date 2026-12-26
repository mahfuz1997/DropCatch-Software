import { ExternalLink, History, ShieldAlert } from "lucide-react";
import { Fragment, type ReactNode, useState } from "react";
import { toast } from "sonner";
import { api, refresh, setData, useData } from "@/lib/api";
import { ago, cn, fileB64, HOW_SURE, hotPage, int, usd } from "@/lib/util";
import { Button, FileButton, Working } from "@/ui/controls";
import { DomainName, Tag } from "@/ui/domain";

const Box = ({ title, action, children }: { title: string; action?: ReactNode; children: ReactNode }) => (
  <div className="rounded-xl border border-line p-4"><div className="flex items-center justify-between gap-3"><span className="font-medium">{title}</span>{action}</div>{children}</div>);
const useOne = (domain: string) => { const path = `/api/estimates/${encodeURIComponent(domain)}`, { data } = useData(path); return [path, data?.domain === domain ? data : null] as const; };

const KIND: Record<string, [string, "ok" | "neutral" | "bad"]> = { site: ["Website", "ok"], moved: ["Moved", "neutral"], sale: ["For sale", "neutral"], empty: ["Empty page", "neutral"], none: ["Nothing", "neutral"], adult: ["Adult", "bad"], gambling: ["Gambling", "bad"], pharmacy: ["Pill shop", "bad"], spam: ["Fakes or spam", "bad"] };
/** What the name was used for before, from the Internet Archive. Asked only on the button. */
function Past({ domain }: { domain: string }) {
  const [path, data] = useOne(domain), [busy, setBusy] = useState(false), p = data?.past;
  const look = async () => { setBusy(true); try { const got = await api(`${path}/past`, { method: "POST" }); setData(path, (o) => o && { ...o, past: got }); } finally { setBusy(false); } };
  return (
    <Box title="Past use" action={!busy && !p && <Button size="sm" onClick={look}><History className="size-3.5" />Look it up</Button>}>
      {busy ? <div className="mt-3 space-y-2"><Working /><p className="text-ink-3">Reading old pages in the Internet Archive, slowly, as it asks. This takes up to a minute.</p></div>
        : !p ? <p className="mt-1.5 text-ink-3">Looks at old copies of the site for adult, gambling, pill shop or spam use, which can keep a name out of search results and off marketplaces.</p>
        : <>
          <p className={cn("mt-1.5", p.flags.length ? "font-medium text-bad" : "text-ink-2")}>{p.flags.length ? `${p.labels.join(" and ")} seen in its past.` : p.months ? `Nothing bad on the ${p.pages.length} old ${p.pages.length === 1 ? "page" : "pages"} read.` : "The archive has never seen a page here. Either it is a fresh name, or its owner kept the archive out."}</p>
          {p.months > 0 && <p className="mt-1 text-ink-3">Seen in {int(p.months)} {p.months === 1 ? "month" : "months"} between {p.first} and {p.last}. A few pages are read, so something in between can be missed.</p>}
          {p.pages.length > 0 && <ul className="mt-3 divide-y divide-line">{p.pages.map((x: any) => <li key={x.link} className="flex items-start gap-3 py-2.5"><div className="min-w-0 flex-1"><a href={x.link} target="_blank" rel="noopener noreferrer" className="num inline-flex items-center gap-1.5 font-medium hover:underline">{x.at}<ExternalLink className="size-3.5 text-ink-3" /></a>
            <div className="truncate text-[0.8125rem] text-ink-3">{x.title || "No title"}{x.words.length > 0 && <span className="text-bad">, with: {x.words.join(", ")}</span>}</div></div><Tag tone={KIND[x.kind]?.[1] ?? "neutral"}>{KIND[x.kind]?.[0] ?? x.kind}</Tag></li>)}</ul>}
        </>}
    </Box>);
}
function Block({ domain }: { domain: string }) {
  const [path, data] = useOne(domain), b = data?.blocklist, s = b?.surbl;
  if (!b) return null;
  const bad = b.listed || s?.listed;
  return (
    <Box title="Spam and malware lists" action={!s && <Button size="sm" onClick={async () => { const got = await api(`${path}/blocklist`, { method: "POST" }); setData(path, (o) => o && { ...o, blocklist: got }); }}><ShieldAlert className="size-3.5" />Check SURBL too</Button>}>
      <p className={cn("mt-1.5", bad ? "font-medium text-bad" : "text-ink-2")}>{b.listed ? "On the list of active phishing sites. Browsers and mail servers may go on blocking it after you buy it." : b.listed === false ? "Not on the list of active phishing sites." : b.on ? "The list of phishing sites hasn't been downloaded yet." : "The daily phishing list is switched off in Settings."}{b.listed != null && b.state.at && <span className="font-normal text-ink-3"> {int(b.state.names)} names, updated {ago(b.state.at)}.</span>}</p>
      {s && <p className={cn("mt-1", s.listed ? "font-medium text-bad" : "text-ink-2")}>{s.listed ? `SURBL lists it for ${s.kinds.join(" and ")}.` : s.listed === false ? "SURBL doesn't list it." : "SURBL didn't answer through your DNS service. Public ones such as Google's are often refused."}</p>}
      <p className="mt-2 text-[0.8125rem] text-ink-3">Lists: <a className="underline" href="https://github.com/Phishing-Database/Phishing.Database" target="_blank" rel="noopener noreferrer">Phishing.Database</a>, <a className="underline" href="https://surbl.org/surbl-analysis" target="_blank" rel="noopener noreferrer">SURBL</a>. Also worth a look by hand: <a className="underline" href={`https://check.spamhaus.org/results/?query=${encodeURIComponent(domain)}`} target="_blank" rel="noopener noreferrer">Spamhaus</a>.</p>
    </Box>);
}
/** Where a sale is known from. NameHot's name leads to its page about this sale. */
const Known = ({ r }: { r: any }) => <>{r.venue.split(" + ").filter(Boolean).map((v: string, i: number) => <Fragment key={v}>{i > 0 && " + "}{v === "NameHot" ? <a className="underline underline-offset-2 hover:text-ink" href={hotPage(r.domain)} target="_blank" rel="noopener noreferrer">NameHot</a> : v}</Fragment>)}</>;
/** The closest real sales in one list: from daily reports, NameHot, your own finds, files you imported and what you sold. */
function Sales({ domain }: { domain: string }) {
  const [path, data] = useOne(domain), rows: any[] = data?.sales_near ?? [], have = data?.comps;
  if (!data) return null;
  const from = [[have.import, "imported"], [have.report, have.reports === "Daily reports" ? "from daily reports" : `${have.reports} sales`], [have.hot, "from NameHot"], [have.own, "you found yourself"], [have.sold, "you sold"]].filter(([n]) => n > 0).map(([n, t]) => `${int(n)} ${t}`);
  return (
    <Box title="Closest real sales" action={<FileButton accept=".csv,.txt,.tsv" onFiles={async ([f]) => { const r = await api("/api/comps", { method: "POST", body: { b64: await fileB64(f) } }); await refresh(path); toast.success(`${int(r.added)} sales added`); }}>Import sales</FileButton>}>
      {rows.length ? <ul className="mt-2 divide-y divide-line">{rows.map((r) => <li key={`${r.domain}${r.price}${r.sold_at}`} className="flex items-center gap-3 py-2"><span className="min-w-0 flex-1"><DomainName name={r.domain} /><span className="num block text-[0.8125rem] text-ink-3"><Known r={r} />{r.venue && ", "}{[HOW_SURE[r.level], r.place, r.sold_at].filter(Boolean).join(", ")}</span></span><b className="num w-20 text-right font-semibold">{usd(r.price)}</b></li>)}</ul>
        : <p className="mt-1.5 text-ink-3">{from.length ? "None of your sales shares a word with this name." : "No sales here yet. Under Research, Sales reports, DropCatch reads NameHot's every day, and you can paste others there. Or import a file with a domain and a price column. Names you sold count too."}</p>}
      {from.length > 0 && <p className="mt-2 text-[0.8125rem] text-ink-3">Sales it looks at: {from.join(", ")}.{have.import > 0 && <> <button type="button" className="underline" onClick={async () => { await api("/api/comps", { method: "DELETE" }); await refresh("/api/estimates"); toast.success("Imported sales removed"); }}>Remove the imported ones</button></>}</p>}
    </Box>);
}
function Liking({ domain }: { domain: string }) {
  const [, data] = useOne(domain), t = data?.taste;
  return t ? <p className="rounded-xl border border-line p-4 text-ink-2"><b className="font-medium text-ink">Your kind of name, +{t.points}.</b> Like others you starred or bought: {t.from.join(", ")}. Automatic buying doesn't count this.</p> : null;
}
export const ChecksPanels = ({ domain }: { domain: string }) => <><Liking domain={domain} /><Block domain={domain} /><Past key={domain} domain={domain} /><Sales domain={domain} /></>;
