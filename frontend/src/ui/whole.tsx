import { useInfiniteQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { api, useData } from "@/lib/api";
import { usePrefs } from "@/lib/store";
import type { Estimate } from "./price";
import { span } from "./dates";
import type { Remote } from "./table";

/** The filters of a whole list, as whole.py knows them. */
export type Ask = Partial<Estimate> & { q?: string; min?: number; max?: number; tld?: string; type?: string; mintld?: number; minage?: number; maxage?: number; maxp?: number; sale?: string; kind?: string; day?: string; ended?: boolean };
const SORTS = ["domain", "score", "price", "bids", "value", "ends", "drop", "tlds", "age", "type", "kind", "sale"];
function words({ day, ...f }: Ask) {
  const out: Record<string, unknown> = Object.fromEntries(Object.entries(f).filter(([, v]) => v));
  if (day === "none") out.from = "none";
  else if (day) [out.from, out.to] = span(day);
  return out;
}
/** Every name of a long list (whole.py): numbers for the tiles, and the names a filter shows, a page at a time.
 *  `list`: null for none. `version`: which one of that name, so that a new one shows at once. `id`: the table, for its sorting. `tiles`: the filter of each tile. */
export function useWhole(list: string | null, version: string | undefined, id: string, f: Ask, tiles: Ask[] = []) {
  const s = usePrefs((p) => p.sorts[id]), asked = JSON.stringify(words(f)), all = JSON.stringify([words(f), { ...words({ ...f, ended: false }) }, { ...words({ ...f, ended: true }) }, ...tiles.map(words)]);
  const { data: c } = useData(list && `/api/whole/${list}/counts?f=${encodeURIComponent(all)}&v=${version ?? ""}`, 60_000);
  const here = !!list && !!c?.here, sorts = c?.priced ? [...SORTS, "suggest", "worth"] : SORTS;
  // until the prices are worked out, and where a list can't say something, the best names answer instead
  const ready = here && (c.priced || !(f.minest || f.sure));
  const sort = s && sorts.includes(s.col) ? `&sort=${s.col}&down=${s.dir < 0}` : "", query = `f=${encodeURIComponent(asked)}${sort}`;
  const path = `/api/whole/${list}?${query}&v=${c?.made ?? 0}-${!!c?.priced}`;
  const q = useInfiniteQuery({
    queryKey: [path], enabled: ready && c.key === list, initialPageParam: 0, // not with the numbers of the list before, which stay until the new ones are here
    refetchOnWindowFocus: false, staleTime: 5 * 60_000,
    queryFn: ({ pageParam }) => api<{ rows: any[]; more: boolean }>(`${path}&start=${pageParam}`),
    getNextPageParam: (last, pages) => (last.more ? pages.length * 500 : undefined),
  });
  const rows = useMemo(() => q.data?.pages.flatMap((p) => p.rows) ?? [], [q.data]), n: number[] = c?.counts ?? [];
  const more = q.hasNextPage && !q.isFetchingNextPage ? q.fetchNextPage : undefined;
  const remote: Remote | undefined = useMemo(() => (ready ? { more: more && (() => { more(); }), sorts, total: n[0] ?? 0, query } : undefined), [ready, more, n[0], query, sorts.length]); // eslint-disable-line
  return {
    here, ready, rows, remote, loading: !!list && (!c || (ready && q.isPending)), shown: n[0] ?? 0, over: (n[2] ?? 0) - (n[1] ?? 0), tiles: n.slice(3),
    total: c?.total ?? 0, priced: !!c?.priced, tlds: (c?.tlds ?? []) as string[], types: (c?.types ?? []) as string[], days: (c?.days ?? NO_DAYS) as [string, number][],
    csv: () => { const a = document.createElement("a"); a.href = `/api/whole/${list}/names.csv?${query}`; a.download = ""; a.click(); },
  };
}
const NO_DAYS: [string, number][] = [];
