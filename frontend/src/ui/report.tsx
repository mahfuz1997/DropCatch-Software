import { Download } from "lucide-react";
import { useState } from "react";
import { useData } from "@/lib/api";
import { cn, int } from "@/lib/util";
import { Button, Select, Sheet, Skeleton } from "@/ui/controls";
import { DomainName } from "@/ui/domain";

const usd = (v: number) => `${v < 0 ? "−" : ""}$${Math.abs(v).toLocaleString("en-US", { maximumFractionDigits: 2 })}`;
const save = (what: string, year: string) => { const a = document.createElement("a"); a.href = `/api/portfolio/report.csv?what=${what}${year ? `&year=${year}` : ""}`; a.download = ""; a.click(); };
const GRID = "grid grid-cols-[6rem_repeat(5,minmax(5.5rem,1fr))] gap-x-3";
export function ReportSheet({ open, onClose }: { open: boolean; onClose: () => void }) {
  return <Sheet wide open={open} onClose={onClose} title="Profit report" sub="What your names cost and brought in. Figures are the ones you or your registrars entered; this isn't tax advice.">{open && <Body />}</Sheet>;
}
function Body() {
  const [year, setYear] = useState(""), { data: all } = useData("/api/portfolio/report"), { data } = useData(`/api/portfolio/report${year ? `?year=${year}` : ""}`);
  if (!all || !data) return <Skeleton className="h-72" />;
  const line = (r: any, name: string, strong = false) => <div role="row" key={name} className={cn(GRID, "num border-t border-line py-2", strong && "font-semibold")}><span>{name}</span><span>{r.names ? `${usd(r.bought)} (${int(r.names)})` : "–"}</span><span>{r.renewals ? usd(r.renewals) : "–"}</span><span>{r.sold ? int(r.sold) : "–"}</span><span>{r.revenue ? usd(r.revenue) : "–"}</span><span className={r.net > 0 ? "text-ok" : r.net < 0 ? "text-bad" : ""}>{usd(r.net)}</span></div>;
  const years = all.years.filter((y: any) => !year || y.year === year);
  return (
    <div className="space-y-7">
      <div className="flex flex-wrap items-center gap-2"><Select plain prefix="Year" value={year} onChange={setYear} options={[["", "All"], ...all.years.filter((y: any) => y.year !== "unknown").map((y: any) => [y.year, y.year] as [string, string])]} /><Button className="ml-auto" onClick={() => save("months", year)}><Download className="size-4" />Months</Button><Button onClick={() => save("sales", year)}><Download className="size-4" />Sales</Button></div>
      {!all.months.length ? <p className="text-ink-3">Nothing bought or sold yet.</p> : <div role="table" aria-label="By month" className="overflow-x-auto"><div className="min-w-[38rem]">
        <div role="row" className={cn(GRID, "pb-2 text-[0.8125rem] text-ink-3")}>{["", "Bought", "Renewals", "Sold", "Sales", "Result"].map((h, i) => <span role="columnheader" key={i}>{h}</span>)}</div>
        {years.map((y: any) => line(y, y.year === "unknown" ? "No date" : y.year, true))}{data.months.filter((m: any) => m.month !== "unknown").map((m: any) => line(m, m.month))}</div></div>}
      {data.sales.length > 0 && <div><h3 className="mb-2 font-semibold">Sales</h3><ul className="divide-y divide-line">{data.sales.map((s: any) => <li key={s.domain} className="flex items-center gap-3 py-2"><span className="min-w-0 flex-1"><DomainName name={s.domain} /></span><span className="num text-ink-3">{s.sold_at}</span><span className="num">{usd(s.price)}</span><b className={cn("num w-24 text-right font-semibold", s.profit >= 0 ? "text-ok" : "text-bad")}>{usd(s.profit)}</b></li>)}</ul></div>}
      <p className="text-ink-3">{all.estimated > 0 && `${int(all.estimated)} purchase ${all.estimated === 1 ? "price is" : "prices are"} your usual price, because the registrar didn't report one. `}Renewals paid before version 0.13 have no date and stand under No date.</p>
    </div>);
}
