import { ExternalLink, FileSpreadsheet, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { PageHead } from "@/shell";
import { api, refresh, setData, useData } from "@/lib/api";
import { cn, HOW_SURE, hotPage, int, usd } from "@/lib/util";
import { act, Button, confirm, Empty, Field, FileButton, Fold, Input, Panel, Section, Sheet, Stats, SwitchRow, Tabs, Textarea, Working } from "@/ui/controls";
import { DomainName, Tag } from "@/ui/domain";
import { NameHot } from "@/ui/namehot";
import { forgetPrices } from "@/ui/price";
import { dayName, Missing, Reminder } from "@/ui/reports";
import { type Col, DataTable } from "@/ui/table";

const REPORTS = "https://namebio.com/blog/category/daily-market-report/", PATH = "/api/reports";
const date = (d: string, year = true) => dayName(d, year);
const off = (v?: number) => (v ? `${v.toFixed(v < 9.95 ? 1 : 0)}×` : "–");
const pct = (v?: number) => (v === undefined ? "–" : `${Math.round(v * 100)}%`);
const share = (v: number) => `${v < 0 ? "−" : "+"}${Math.round(Math.abs(v) * 100)}%`;
const brief = (v: number) => (v >= 999_500 ? `$${(v / 1e6).toFixed(v < 9.95e6 ? 1 : 0)}M` : v >= 10_000 ? `$${Math.round(v / 1000)}k` : usd(v));
const sales = (n: number) => `${int(n)} ${n === 1 ? "sale" : "sales"}`;

/** Paste a day's report, or sales you found yourself: what was found shows at once, and nothing is kept before you press the button. */
function Add({ state }: { state: any }) {
  const [tab, setTab] = useState("report"), own = tab === "own";
  const [text, setText] = useState(""), [got, setGot] = useState<any>(null), [day, setDay] = useState(""), pick = useRef(""), [typed, setTyped] = useState<string | null>(null), [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!text.trim()) { setGot(null); setBusy(false); return; }
    let on = true; setBusy(true);
    const id = setTimeout(act(async () => { try { const r = await api(`${PATH}/read`, { method: "POST", body: { text, own } }); if (on) { setGot(r); setDay(r.dated ? r.day : pick.current || r.day); } } finally { if (on) setBusy(false); } }), 200);
    return () => { on = false; clearTimeout(id); };
  }, [text, own]);
  const source = own ? state?.own ?? "" : typed ?? got?.source ?? state?.usual ?? "", key = source.trim().toLowerCase(), note = state?.ask[key], learns = !!state && (state.allowed[key] ?? !note), many = got?.days.length > 1;
  const choose = (d: string) => { pick.current = d; setDay(d); }; // stays when you go on editing the text
  const add = async () => {
    const r = await api(PATH, { method: "POST", body: { text, day, source, own } });
    setText(""); choose(""); setTyped(null); forgetPrices(); await refresh(PATH, "/api/estimates", "/api/summary");
    const same = !r.double ? undefined : own ? `${sales(r.double)} you had already ${r.double === 1 ? "was" : "were"} left out.` : `${r.double === 1 ? "One of them was" : `${r.double} of them were`} among your own finds too, and ${r.double === 1 ? "is" : "are"} now kept once, in this report.`;
    toast.success(r.added ? `${sales(r.added)} added for ${r.days.length > 1 ? `${r.days.length} days` : date(r.days[0])}` : "These sales were already here", { description: same });
  };
  return (
    <Section title="Add sales" sub={own ? "Sales you came across yourself, on any site and from any day. One that is in a daily report too is kept only once." : "Copy the table from the report and paste it here. Names and prices are enough. If the venues are in it too, auctions between investors are left out of the comparison."}
      action={!own && <a href={REPORTS} target="_blank" rel="noopener noreferrer" className="inline-flex h-8 items-center gap-1.5 rounded-full border border-line-strong bg-hover px-3.5 text-[0.8125rem] font-semibold whitespace-nowrap hover:bg-line-strong"><ExternalLink className="size-3.5" />NameBio's reports</a>}>
      <Tabs className="mb-4 inline-flex" value={tab} onChange={(t) => { setTab(t); setGot(null); choose(""); setTyped(null); }} options={[["report", "Daily report"], ["own", "Sales I found"]]} />
      {state && !own && <Missing days={state.missing} day={day} onPick={choose} />}
      <Textarea aria-label={own ? "Sales you found" : "Sales report"} className="min-h-44" placeholder={own ? "blueharbor.com 21500\nsolarkite.io $9,000 on 14 December 2026" : "Domain            Price\nblueharbor.com    $21,500\nsolarkite.io      $9,000"} value={text} onChange={(e) => setText(e.target.value)} />
      <div aria-live="polite" className="mt-2 min-h-5">
        {busy && !got ? <Working /> : got && !got.found ? <p className="text-warn">No name with a price beside it was found in this text.</p>
          : got ? <div className={cn("space-y-1 text-ink-2", busy && "opacity-60")}>
            <p><b className="num font-semibold text-ink">{sales(got.found)}</b> found{got.found > 1 && <>, {usd(Math.min(...got.days.map((d: any) => d.low)))} to {usd(Math.max(...got.days.map((d: any) => d.high)))}. Highest</>}: {got.first.slice(0, 4).map((s: any) => `${s.domain} ${usd(s.price)}`).join(", ")}.</p>
            {many && <p>{got.days.length} days: {got.days.map((d: any) => `${d.day ? date(d.day, false) : own ? "without a date" : "no date"} (${d.sales})`).join(", ")}.</p>}
            {got.days.some((d: any) => d.sales > got.most) && <p>The {got.most} highest of each day are kept.</p>}
            {got.known && <p>{got.known.sales === got.found ? (got.found === 1 ? "It is" : "All of them are") : `${got.known.sales} of them are`} already here, under {date(got.known.day, false)}.</p>}
            {got.double.length > 0 && <p>{got.double.length === got.found ? (got.found === 1 ? "It is" : "All of them are") : `${got.double.length} of them ${got.double.length === 1 ? "is" : "are"}`} already here and won't be added again: {got.double.slice(0, 3).map((x: any) => `${x.domain} (${x.source === state?.own ? "found by you" : x.source || "a report"}, ${date(x.day, false)})`).join(", ")}{got.double.length > 3 && ` and ${got.double.length - 3} more`}.</p>}
            {got.auctions > 0 && <p>{got.auctions} of them {got.auctions === 1 ? "is an auction" : "are auctions"} between investors: kept, but left out of the comparison.</p>}
          </div> : <p className="text-ink-3">{own ? "One name and its price on each line. Add the date behind the price if you know it." : "Several days in one paste are fine."}</p>}
      </div>
      <div className="mt-4 grid gap-4 sm:grid-cols-2">
        <Field label={many || own ? "Day, for sales without one" : "Day of the sales"} hint={got?.found && !got.dated ? (own ? "Today, unless you change it." : "The text names no day, so please check this one.") : undefined}><Input type="date" value={day} onChange={(e) => choose(e.target.value)} /></Field>
        {!own && <Field label="From"><Input value={source} maxLength={40} onChange={(e) => setTyped(e.target.value)} placeholder="Where the report comes from" /></Field>}
      </div>
      <div className="mt-4"><SwitchRow title={own ? "Learn from the sales I found" : `Learn from ${source.trim() || "these"} sales`} checked={learns} onChange={async (on) => { const s = await api(`${PATH}/source`, { method: "PUT", body: { source, learns: on } }); setData(PATH, () => s); forgetPrices(); }}>
        {note && !learns ? `${note} Until you have it, leave this off: the sales still check the estimates and show beside names like them.` : "The price estimates and the score correct themselves a little from these sales, also from those you added before."}</SwitchRow></div>
      <div className="mt-5 flex flex-wrap gap-2"><Button variant="primary" disabled={!got?.found || busy || !day || got.double.length === got.found} onClick={add}>{got?.found ? `Add ${sales(got.days.reduce((n: number, d: any) => n + d.kept, 0) - got.double.length)}${many || !day ? "" : ` for ${date(day, false)}`}` : "Add sales"}</Button>
        <FileButton accept=".csv,.txt,.tsv,.html,.htm" onFiles={async (files) => setText((await Promise.all(files.map((f) => f.text()))).join("\n"))} multiple>Open a file</FileButton></div>
    </Section>
  );
}
const WHAT: Record<string, string> = { changed: "Corrections changed", same: "Nothing changed", dropped: "Corrections dropped", reset: "Started over", wait: "Not enough sales left" };
function Learned({ s }: { s: any }) {
  const [all, setAll] = useState(false), few = 8;
  const wait = s.learn_days < s.need.days;
  return (
    <Section title="What the estimates learned" sub="A few small corrections to all prices of a kind. Each is kept only if it prices the newest days better, which it has not seen.">
      {s.doing ? <><Working /><p className="mt-2 text-ink-2">Learning from {s.learn_days} days of sales.</p></>
        : s.lessons.length ? <><ul className="divide-y divide-line">{(all ? s.lessons : s.lessons.slice(0, few)).map((x: any) => <li key={x.text} className="flex items-baseline justify-between gap-4 py-1.5"><span className="text-ink-2">{x.text}</span><span className={cn("num font-medium", x.share > 0 ? "text-ok" : "text-warn")}>{share(x.share)}</span></li>)}</ul>
          {s.lessons.length > few && <Button size="sm" variant="ghost" className="mt-2" onClick={() => setAll(!all)}>{all ? "Show the largest only" : `Show all ${s.lessons.length}`}</Button>}</>
        : <p className="text-ink-2">{!s.stats ? "The estimates need NameBio's word figures first. DropCatch downloads them daily." : !s.learn_days ? "Nothing yet. It learns from reports whose source you allow it to." : wait ? <>It starts after {s.need.days} days of sales. <b className="num font-semibold text-ink">{s.learn_days} of {s.need.days}</b> so far.</> : s.log.length ? "It has looked and found nothing worth changing." : `It needs ${s.need.sales} sales above $2,000 it can price.`}</p>}
      {s.log.length > 0 && <div className="mt-4"><Fold title="History"><ul className="space-y-3">{s.log.map((x: any) => <li key={x.at}><div className="flex items-baseline justify-between gap-4"><span className="font-medium">{WHAT[x.what] ?? x.what}</span><span className="num text-ink-3">{date(x.at.slice(0, 10), false)}</span></div>
        <p className="text-ink-3">{x.tested_on ? `Typical miss on ${int(x.tested_on)} unseen sales: ${x.before.toFixed(2)}× before, ${x.after.toFixed(2)}× with the ${x.what === "same" ? "best change it found" : "change"}. Learned from ${int(x.learned_from)}.` : x.why ? `Because ${x.why}.` : ""}</p></li>)}</ul></Fold></div>}
      {s.lessons.length > 0 && <Button size="sm" variant="danger" className="mt-4" onClick={async () => { if (!(await confirm({ title: "Forget what the estimates learned?", body: "Prices go back to the original estimates. Your reports stay, and it learns again with the next one you add.", action: "Start over", danger: true }))) return; const r = await api(`${PATH}/forget`, { method: "POST" }); setData(PATH, () => r); forgetPrices(); await refresh("/api/estimates"); }}>Start over</Button>}
    </Section>
  );
}
function Words({ words }: { words: any[] }) {
  const [all, setAll] = useState(false), few = 10;
  return (
    <Section title="Words your sales added to the score" sub="They stand more often in names that sell than in names that expire. Names that begin or end with them now score a little higher. The newest 3,000 .com sales here count.">
      <ul className="grid gap-x-10 sm:grid-cols-2">{(all ? words : words.slice(0, few)).map((x) => <li key={x.place + x.word} className="flex items-baseline justify-between gap-4 border-b border-line py-1.5"><span className="min-w-0 truncate"><span className="font-medium">{x.word}</span> <span className="text-ink-3">{x.place === "first" ? "in front" : "at the end"}</span></span><span className="num shrink-0 text-ink-2">{sales(x.sales)}</span></li>)}</ul>
      {words.length > few && <Button size="sm" variant="ghost" className="mt-2" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${words.length}`}</Button>}
    </Section>
  );
}
const verdict = (r: any): [string, "ok" | "warn" | "info" | "neutral"] => r.auction ? ["Auction", "neutral"] : r.posted ? ["Posted", "neutral"] : !r.est ? ["No estimate", "neutral"] : r.price < 2000 ? ["Under $2,000", "neutral"] : r.price < r.low ? ["Sold for less", "warn"] : r.price > r.high ? ["Sold for more", "info"] : ["In the range", "ok"];
/** What NameHot says of a sale: where it was, and how sure the price is. */
const told = (x: any) => [x.venue, x.level === "reported" && x.reporter ? `reported by ${x.reporter}` : HOW_SURE[x.level]].filter(Boolean).join(", ") || "See it on NameHot";
function Report({ id, onClose }: { id: number | null; onClose: () => void }) {
  const { data } = useData(id ? `${PATH}/${id}` : null), r = data?.id === id ? data : null, hot = r?.source === "NameHot";
  const cols: Col[] = [
    { id: "domain", head: "Domain", w: "minmax(180px,1.6fr)", sort: (x) => x.domain, cell: (x) => !hot ? <DomainName name={x.domain} /> : <span className="block min-w-0 leading-snug"><DomainName name={x.domain} />
      <a href={hotPage(x.domain)} target="_blank" rel="noopener noreferrer" aria-label={`${x.domain} on NameHot`} className="block truncate text-xs text-ink-3 underline decoration-line-strong underline-offset-2 hover:text-ink">{told(x)}</a></span> },
    { id: "price", head: "Sold for", w: "92px", first: -1, sort: (x) => x.price, cell: (x) => <b className="num font-semibold">{usd(x.price)}</b> },
    { id: "est", head: "Estimate", w: "160px", first: -1, sort: (x) => x.est || null, cell: (x) => x.est ? <span className="num text-ink-2">{brief(x.est)} <span className="ml-1 text-xs text-ink-3">{brief(x.low)} to {brief(x.high)}</span></span> : <span className="text-ink-3">–</span> },
    { id: "verdict", head: "Result", w: "108px", sort: (x) => verdict(x)[0], cell: (x) => <Tag tone={verdict(x)[1]}>{verdict(x)[0]}</Tag> },
  ];
  return (
    <Sheet wide open={!!id} onClose={onClose} title={r ? date(r.day) : ""} sub={r && `${r.source || "No source"}, ${sales(r.sales.length)}`}>
      {r && <div className="flex h-full min-h-0 flex-col gap-4">
        <p className="text-ink-2">{r.checked ? `Half of the ${r.checked} estimates compared were less than ${off(r.miss)} off, and ${pct(r.inside)} of the prices were in the range shown. ` : "No sale here could be compared with an estimate. "}Every estimate was made as if this sale were unknown.{r.sales.some((x: any) => x.auction) && " Auctions between investors don't count."}{r.sales.some((x: any) => x.level === "seen") && " Their price is the last bid NameHot saw, not a confirmed one."}{r.sales.some((x: any) => x.posted) && " Neither do sales people post themselves: those are mostly their best ones."}</p>
        <DataTable id="report-sales" className="min-h-0 flex-1 rounded-[1.25rem] border border-line" cols={cols} rows={r.sales} rowKey={(x) => x.domain} empty={null} /></div>}
    </Sheet>
  );
}
const toReports = () => document.getElementById("all-reports")?.scrollIntoView({ behavior: "smooth", block: "center" });
export default function Sales() {
  const { data: s } = useData(PATH, (d) => (d?.doing || d?.namehot?.running ? 2000 : 15_000)), [open, setOpen] = useState<number | null>(null), t = s?.total, taught = s?.log[0]?.at;
  useEffect(() => { if (taught) forgetPrices(); }, [taught]);
  const cols: Col[] = [
    { id: "day", head: "Day", w: "130px", first: -1, sort: (r) => r.day, cell: (r) => <button type="button" className="num -mx-2 rounded-full px-2 leading-7 font-medium underline decoration-line-strong underline-offset-4 hover:bg-hover hover:decoration-current" onClick={() => setOpen(r.id)}>{date(r.day)}</button> },
    { id: "source", head: "From", w: "minmax(120px,.8fr)", sort: (r) => r.source, cell: (r) => <span className="text-ink-2">{r.source || "–"}</span> },
    { id: "sales", head: "Sales", w: "72px", first: -1, sort: (r) => r.sales, cell: (r) => <span className="num">{r.sales}</span> },
    { id: "high", head: "Highest", w: "minmax(230px,1.6fr)", first: -1, sort: (r) => r.high, cell: (r) => r.top ? <span className="flex items-center gap-2"><DomainName name={r.top} /><span className="num text-ink-2">{usd(r.high)}</span></span> : "–" },
    { id: "miss", head: "Typical miss", w: "110px", sort: (r) => r.miss ?? null, cell: (r) => <span className="num font-medium">{off(r.miss)}</span> },
    { id: "inside", head: "In the range", w: "108px", first: -1, sort: (r) => r.inside ?? null, cell: (r) => <span className="num">{pct(r.inside)}</span> },
    { id: "learns", head: "Teaches", w: "88px", sort: (r) => Number(r.learns), cell: (r) => <span className={r.learns ? "text-ok" : "text-ink-3"}>{r.learns ? "Yes" : "No"}</span> },
    { id: "act", head: "", w: "120px", right: true, cell: (r) => <span className="flex items-center justify-end gap-1"><Button size="sm" onClick={() => setOpen(r.id)}>Open</Button>
      {r.source !== s?.hot && <Button size="icon" variant="ghost" aria-label={`Remove ${date(r.day)}`} onClick={async () => { if (!(await confirm({ title: `Remove ${date(r.day)}?`, body: r.learns ? "Its sales go, and the estimates learn again without them." : "Its sales go.", action: "Remove", danger: true }))) return; await api(`${PATH}/${r.id}`, { method: "DELETE" }); forgetPrices(); await refresh(PATH, "/api/estimates", "/api/summary"); }}><Trash2 className="size-3.5" /></Button>}</span> },
  ];
  return (
    <>
      <PageHead title="Sales reports" sub="What names really sold for: from NameHot every day, and from reports and finds you paste. DropCatch compares its price estimates with these prices, and can learn from the difference." />
      <Stats loading={!s} loud="Typical miss" items={[{ label: "Sales", value: t?.sales ?? 0, onClick: toReports }, { label: "Days", value: t?.days ?? 0, onClick: toReports }, { label: "Compared", value: t?.checked ?? 0, onClick: toReports }, { label: "Typical miss", value: off(t?.miss) }, { label: "Within 3 times", value: pct(t?.close) }, { label: "In the range", value: pct(t?.inside) }]} />
      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <div className="contents xl:grid xl:gap-4"><Add state={s} />{s?.words.length > 0 && <div className="order-last xl:order-none"><Words words={s.words} /></div>}</div>
        {s && <div className="contents xl:grid xl:gap-4"><NameHot n={s.namehot} bio={s.allowed.namebio ?? !s.ask.namebio} /><Reminder r={s.reminder} /><Learned s={s} /></div>}</div>
      <Panel className="flex h-0 min-h-[24rem] grow basis-0 flex-col overflow-hidden">
        <p className="border-b border-line px-6 py-4 text-ink-2">{t?.checked ? `A typical miss of ${off(t.miss)} means that half of the estimates were less than ${off(t.miss)} above or below the real price. The range beside an estimate is meant to hold about half of the prices.` : "Each sale is compared with what the estimate would have said before it was known."} Sales under $2,000, auctions between investors and sales people post themselves are left out of the comparison.</p>
        <div id="all-reports" className="contents" /><DataTable loading={!s} id="reports" className="flex-1" cols={cols} rows={s?.reports ?? []} rowKey={(r) => String(r.id)} empty={<Empty icon={FileSpreadsheet} title="No sales reports yet">Paste the first one above.</Empty>} />
      </Panel>
      <Report id={open} onClose={() => setOpen(null)} />
    </>
  );
}
