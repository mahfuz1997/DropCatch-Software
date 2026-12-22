import { ArrowUpRight } from "lucide-react";
import { toast } from "sonner";
import { api, setData, useData } from "@/lib/api";
import { cn, copyText } from "@/lib/util";
import { Button } from "./controls";

const LEVEL: Record<string, [string, string]> = { clear: ["No EU trademark for exactly this name", "text-ok"], common: ["Ordinary words, registered by someone in the EU", "text-warn"], conflict: ["Someone's EU trademark: auto-register leaves it alone", "text-bad"] };
const SITES = [["US register", "https://tmsearch.uspto.gov/"], ["Worldwide (TMview)", "https://www.tmdn.org/tmview/"]];
/** What the trademark register says about a name, and where to look further. */
export function Trademark({ domain }: { domain: string }) {
  const path = `/api/trademarks/${encodeURIComponent(domain)}`, { data } = useData(path), r = data?.result, word = domain.split(".")[0];
  if (!data) return null;
  return (
    <div className="mt-6 border-t border-line pt-5"><div className="flex flex-wrap items-center justify-between gap-3"><h4 className="font-semibold">Trademarks</h4>
      <div className="flex flex-wrap items-center gap-2">{data.ready && <Button size="sm" onClick={async () => { const x = await api(path, { method: "POST" }); setData(path, () => x); }}>{r ? "Check again" : "Check the EU register"}</Button>}
        {SITES.map(([l, u]) => <a key={u} href={u} target="_blank" rel="noopener noreferrer" title={`Copies "${word}" to paste there`} onClick={() => { copyText(word).then(() => toast.success(`"${word}" copied: paste it in the search`), () => {}); }} className="inline-flex h-8.5 items-center gap-1 rounded-full border border-line-strong px-3 text-[0.8125rem] font-medium hover:bg-hover">{l}<ArrowUpRight className="size-3.5" /></a>)}</div></div>
      {r && <><p className={cn("mt-3 font-medium", LEVEL[r.level]?.[1])}>{LEVEL[r.level]?.[0]}</p>
        {r.marks.map((m: any) => <p key={m.number} className="mt-1 text-ink-2">{m.mark}{m.owner ? `, ${m.owner}` : ""} <span className="num text-ink-3">{m.number}{m.classes.length ? `, class ${m.classes.join(", ")}` : ""}</span></p>)}</>}
      {!data.ready && <p className="mt-2 text-ink-3">Add a free EUIPO key under Settings to check names here and before auto-register.</p>}
    </div>
  );
}
