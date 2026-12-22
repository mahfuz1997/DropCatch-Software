import { ChevronLeft, ChevronRight } from "lucide-react";
import { type ReactNode, useState } from "react";
import { openScore } from "@/lib/store";
import { cn } from "@/lib/util";
import { Button } from "@/ui/controls";
import { nameTiles, word } from "./flap-engine";
import { Flaps, useWidth } from "./flaps";

export type Row = { domain: string; score: number | null; when: string; tone?: string; say: string; action: ReactNode };
const WHEN = 9, SIDE = 92;
/** The departures board: names, how good they are and when they go. A row opens its score. */
export function Departures({ id, rows, head, per = 10, empty }: { id: string; rows: Row[]; head: string; per?: number; empty: ReactNode }) {
  const [ref, width] = useWidth<HTMLDivElement>(), [turned, setPage] = useState({ id, page: 0 }), page = turned.id === id ? turned.page : 0, pages = Math.max(1, Math.ceil(rows.length / per)), p = Math.min(page, pages - 1), list = rows.slice(p * per, p * per + per);
  const small = width < 620, wide = width - (small ? 0 : SIDE + 16), when = small ? 0 : WHEN, units = (n: number) => 2 + 0.7 + n + (when ? 0.7 + when : 0);
  const n = Math.min(28, Math.max(12, Math.floor(wide / (small ? 15 : 20) - units(0)))), w = Math.min(28, Math.floor(wide / units(n)) - 2), h = Math.round(w * 1.42), cols = 2 + n + when;
  const at = Array.from({ length: cols }, (_, i) => i + (i >= 2 ? 0.7 : 0) + (i >= 2 + n ? 0.7 : 0)), x = (i: number) => at[i] * (w + 2);
  const tiles = Array.from({ length: per }, (_, i) => list[i]).flatMap((r) => [...word(r && r.score !== null ? String(r.score) : "", 2, "--accent-text", true), ...nameTiles(r?.domain ?? "", n), ...(when ? word(r?.when ?? "", when, r?.tone ?? "--warn") : [])]);
  const flip = (d: number) => setPage({ id, page: (p + d + pages) % pages });
  return (
    <div ref={ref}>
      {width > 0 && <>
        <div aria-hidden className="relative mb-2 h-4 text-xs text-ink-3"><span className="absolute left-0">Score</span><span className="absolute" style={{ left: x(2) + (small ? 6 : 0) }}>Name</span>{!!when && <span className="absolute" style={{ left: x(2 + n) }}>{head}</span>}</div>
        <div className="relative">
          <Flaps tiles={tiles} cols={cols} w={w} h={h} at={at} spin={2} wave={(c, r) => r * 45 + c * 9} />
          <ul className="absolute inset-0">
            {list.map((r, i) => (
              <li key={r.domain} className="group/row absolute inset-x-0" style={{ top: i * (h + 6) - 3, height: h + 6 }}>
                <button type="button" aria-label={`${r.domain}, ${r.score === null ? "not scored" : `score ${r.score}`}, ${r.say}`} title={r.domain.length > n ? r.domain : undefined} onClick={() => openScore(r.domain)} className="absolute inset-y-0 left-0 rounded-md border border-transparent transition-colors duration-150 hover:border-accent hover:bg-accent/10" style={{ width: x(cols - 1) + w + 4, marginLeft: -2 }} />
                {!small && <div className="absolute inset-y-0 right-0 flex items-center justify-end">{r.action}</div>}
              </li>))}
          </ul>
          {!rows.length && <div className="absolute inset-0 grid place-items-center"><div className="rounded-xl border border-line-strong bg-raised px-5 py-3 text-center shadow-pop">{empty}</div></div>}
        </div>
        <div className={cn("mt-3 flex items-center justify-end gap-1 text-xs text-ink-3", pages < 2 && "invisible")}><span className="num mr-2">{p * per + 1} to {Math.min(rows.length, p * per + per)} of {rows.length}</span><Button size="icon" variant="ghost" aria-label="Previous names" onClick={() => flip(-1)}><ChevronLeft className="size-4" /></Button><Button size="icon" variant="ghost" aria-label="Next names" onClick={() => flip(1)}><ChevronRight className="size-4" /></Button></div>
      </>}
    </div>
  );
}
