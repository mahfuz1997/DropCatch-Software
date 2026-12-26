import { Trophy } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { create } from "zustand";
import { api } from "@/lib/api";
import { openScore } from "@/lib/store";
import { cn, gradeOf, gradeTone, usd } from "@/lib/util";
import { Button, Sheet, Skeleton, toneText } from "@/ui/controls";
import { DomainName, Rivals, Status } from "@/ui/domain";
import { openPrice } from "@/ui/price";
import { RegisterButton } from "@/ui/register";

const useCompare = create<{ names: string[]; open: boolean }>(() => ({ names: [], open: false }));
export const compare = (names: string[]) => useCompare.setState({ names, open: true });
const net = (r: any) => (r.worth ? r.worth.income - r.worth.cost : null);
const TM: Record<string, [string, string]> = { clear: ["None in the EU", "text-ok"], common: ["Common words", "text-warn"], conflict: ["Someone's brand", "text-bad"] };
type Line = [label: string, cell: (r: any) => ReactNode, best?: (r: any) => number | null];
const LINES: Line[] = [
  ["Status", (r) => <span className="flex flex-wrap items-center gap-x-3 gap-y-1.5">{r.state ? <Status s={r.state} /> : <span className="text-ink-3">Not checked</span>}<RegisterButton r={r} account="auto" /></span>],
  ["Score", (r) => <button type="button" className={cn("num text-lg font-semibold hover:underline", toneText(gradeTone(gradeOf(r.score))))} onClick={(e) => openScore(r.domain, e.currentTarget)}>{r.score}</button>, (r) => r.score],
  ["Other extensions", (r) => r.bonus ? <span className="text-ok">+{r.bonus} beside the score</span> : "–", (r) => r.bonus || null],
  ["Est. price", (r) => r.suggest ? <button type="button" className="num font-medium hover:underline" onClick={() => openPrice(r.domain)}>~{usd(r.suggest.price)}</button> : "–", (r) => r.suggest?.price ?? null],
  ["Likely profit", (r) => { const v = net(r); return v === null ? "–" : <span className={cn("num font-medium", v > 0 ? "text-ok" : "text-ink-3")}>{v < 0 ? "−" : "+"}{usd(Math.abs(Math.round(v)))}</span>; }, net],
  ["Closest sale", (r) => r.near ? <span>{r.near.domain}, <span className="num">{usd(r.near.price)}</span></span> : "–"],
  ["Kind", (r) => r.type || "–"], ["Letters", (r) => <span className="num">{r.letters}</span>, (r) => -r.letters],
  ["Taken in", (r) => r.tlds == null ? "Not counted" : r.tlds.length ? `.${r.tlds.join(", .")}` : "No other extension"],
  ["Rivals", (r) => <Rivals p={r.rivals} />, (r) => (r.rivals == null ? null : -Math.round(r.rivals * 100))],
  ["Your kind of name", (r) => (r.taste >= 1 ? `+${r.taste}` : "–")],
  ["Past use", (r) => !r.past ? "Not looked up" : r.past.labels.length ? <span className="text-bad">{r.past.labels.join(", ")}</span> : r.past.years ? `Clean, ${r.past.first} to ${r.past.last}` : "Never used"],
  ["Phishing list", (r) => r.listed ? <span className="text-bad">Listed</span> : r.listed === false ? "Not listed" : "–"],
  ["Trademark", (r) => r.trademark ? <span className={TM[r.trademark]?.[1]}>{TM[r.trademark]?.[0]}</span> : "Not looked up"],
  ["Won't be bought by itself", (r) => r.avoid ? <span className="text-warn">{r.avoid}</span> : "–"],
  ["In short", (r) => <span className="text-ink-2">{r.verdict}</span>],
];
export function CompareHost() {
  const { names, open } = useCompare();
  return <Sheet wide open={open} onClose={() => useCompare.setState({ open: false })} title="Compare names" sub="The best figure in each row is marked.">{open && <Table key={names.join()} names={names} />}</Sheet>;
}
function Table({ names }: { names: string[] }) {
  const { data: rows, error } = useQuery<any[]>({ queryKey: [`/api/compare?${names.join()}`], queryFn: () => api("/api/compare", { method: "POST", body: { domains: names } }) });
  if (error) return <p className="text-bad">{error.message}</p>;
  if (!rows) return <Skeleton className="h-96" />;
  return (
    <div className="overflow-x-auto"><table className="w-full border-collapse text-left align-top" style={{ minWidth: 140 + rows.length * 170 }}>
      <thead><tr><th className="w-36" />{rows.map((r) => <th key={r.domain} className="px-3 pb-3 text-base"><DomainName name={r.domain} /></th>)}</tr></thead>
      <tbody>{LINES.map(([label, cell, best]) => {
        const vals = best && rows.map(best), top = vals && Math.max(...vals.filter((v): v is number => v !== null)), one = vals && vals.filter((v) => v === top).length === 1;
        return <tr key={label} className="border-t border-line"><th scope="row" className="py-2.5 pr-3 align-top font-normal text-ink-3">{label}</th>{rows.map((r, i) => <td key={r.domain} className={cn("px-3 py-2.5 align-top", one && vals![i] === top && "bg-accent/10")}><span className="inline-flex items-baseline gap-1.5">{cell(r)}{one && vals![i] === top && <Trophy aria-label="Best" className="size-3 self-center text-ok" />}</span></td>)}</tr>;
      })}</tbody></table></div>);
}
export const CompareButton = ({ names }: { names: string[] }) => <Button size="sm" disabled={names.length < 2 || names.length > 5} title={names.length > 5 ? "Choose up to 5 names" : names.length < 2 ? "Choose at least 2 names" : undefined} onClick={() => compare(names)}>Compare</Button>;
