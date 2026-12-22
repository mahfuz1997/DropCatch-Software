import { Radio } from "lucide-react";
import { motion } from "motion/react";
import { useData } from "@/lib/api";
import { usePrefs } from "@/lib/store";
import { cn } from "@/lib/util";
import { Empty, Tabs } from "./controls";
import { DomainName, Status } from "./domain";
import { useLabels } from "./list";
import { type Col, DataTable } from "./table";

const KINDS = [["catches", "Caught", "bg-ok", "text-ok"], ["taken", "Taken", "bg-ink-3", "text-ink"], ["rate_limited", "Rate limited", "bg-warn", "text-warn"], ["errors", "Errors", "bg-bad", "text-bad"], ["timeouts", "Timeouts", "bg-bad/55", "text-bad"]] as const;
/** What the registrars answered, as one bar that shifts while requests come in. */
export function Mix({ s }: { s: any }) {
  const total = Math.max(1, KINDS.reduce((n, [k]) => n + (s[k] ?? 0), 0));
  return (
    <div>
      <div className="flex h-2.5 gap-0.5 overflow-hidden rounded-full bg-line">{KINDS.map(([k, , bg]) => <motion.span key={k} className={cn("h-full first:rounded-l-full last:rounded-r-full", bg)} animate={{ width: `${((s[k] ?? 0) / total) * 100}%` }} initial={false} transition={{ duration: 0.5, ease: "easeOut" }} />)}</div>
      <div className="mt-2.5 flex flex-wrap gap-x-5 gap-y-1">{KINDS.map(([k, l, bg, t]) => <span key={k} className="flex items-center gap-1.5 text-ink-3"><i className={cn("size-2 rounded-full", bg)} />{l}<b className={cn("num font-semibold", s[k] ? t : "text-ink-3")}>{(s[k] ?? 0).toLocaleString("en-US")}</b></span>)}</div>
    </div>
  );
}

export function AttemptLog({ path, filter, onFilter, live, className }: { path: (q: string) => string; filter: string; onFilter: (f: string) => void; live: boolean; className?: string }) {
  const prefs = usePrefs(), order = prefs.filters.log?.order ?? "newest", label = useLabels();
  const { data } = useData(path(`limit=300&order=${order}${filter ? `&status=${filter}` : ""}`), live ? 1000 : 5000);
  const cols: Col[] = [
    { id: "n", head: "#", w: "76px", cell: (x) => <span className="num text-ink-3">{x.n}</span> },
    { id: "at", head: "Time (UTC)", w: "124px", cell: (x) => <span className="font-mono text-xs">{x.at?.slice(11, 23)}</span> },
    { id: "domain", head: "Domain", w: "minmax(200px,1.2fr)", cell: (x) => <DomainName name={x.domain} /> },
    { id: "registrar", head: "Registrar", w: "150px", cell: (x) => label(x.registrar) },
    { id: "status", head: "Answer", w: "136px", cell: (x) => <Status s={x.status} /> },
    { id: "code", head: "Code", w: "150px", cell: (x) => <span className="font-mono text-xs text-ink-2">{[x.http_status, x.error_code].filter(Boolean).join(" ")}</span> },
    { id: "message", head: "Message", w: "minmax(200px,2fr)", dim: true, cell: (x) => <span title={x.message}>{x.message}</span> },
  ];
  return (
    <div className={cn("flex min-h-0 flex-col", className)}>
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3">
        <Tabs value={filter} onChange={onFilter} options={[["", "All"], ["caught", "Caught"], ["taken", "Taken"], ["rate_limited", "Rate limited"], ["error", "Errors"], ["timeout", "Timeouts"]]} />
        <Tabs value={order} onChange={(o) => prefs.set({ filters: { ...prefs.filters, log: { order: o } } })} options={[["newest", "Newest first"], ["oldest", "Oldest first"]]} />
      </div>
      <DataTable loading={!data} id="log" className="min-h-0 flex-1" rowH={38} cols={cols} rows={data?.results ?? []} rowKey={(x) => String(x.n)} empty={<Empty icon={Radio} title={filter ? "No answers of this kind" : "No requests sent yet"}>{filter ? "" : "Every answer shows up here the moment it arrives."}</Empty>} />
    </div>
  );
}
