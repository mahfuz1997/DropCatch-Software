import { queryClient } from "./api";

/** The same data with `fn` done to every row that has a domain, wherever the rows sit; null takes a row out. What it leaves
 *  alone stays the very same object, so only what changed is drawn again. */
function edited(o: any, fn: (r: any) => any, deep = 0): any {
  if (!o || typeof o !== "object" || deep > 4) return o;
  if (Array.isArray(o)) {
    const go = o[0]?.domain ? fn : o[0]?.rows ? (x: any) => edited(x, fn, deep + 1) : null;
    if (!go) return o;
    const out = o.map(go).filter(Boolean);
    return out.length === o.length && out.every((x, i) => x === o[i]) ? o : out;
  }
  let out = o;
  for (const k in o) if (o[k] && typeof o[k] === "object") { const v = edited(o[k], fn, deep + 1); if (v !== o[k]) out = { ...out, [k]: v }; }
  return out;
}
/** Changes the rows of every list that is loaded, on the screen at once and before the server is asked again. */
export function editRows(paths: string[], fn: (r: any) => any) {
  for (const q of queryClient.getQueryCache().getAll()) if (paths.some((p) => String(q.queryKey[0]).startsWith(p))) queryClient.setQueryData(q.queryKey, (o: any) => edited(o, fn));
}

const FREE_LISTS = ["/api/drops", "/api/geo", "/api/words", "/api/short", "/api/brands", "/api/shortlist", "/api/lookups", "/api/compare"], FOR_SALE = ["for sale", "auction"];
/** What was just learned about names (free, taken, yours), on every list that shows it. The server says the same from now on. */
export function restate(now: Record<string, string | null | undefined>) {
  const names = Object.keys(now).filter((d) => now[d] && now[d] !== "unknown");
  if (!names.length) return;
  const by = new Map(names.map((d) => [d, now[d]!]));
  names.forEach((d) => queryClient.setQueryData([`/api/score/domain/${encodeURIComponent(d)}`], (o: any) => o && { ...o, state: now[d] }));
  editRows(FREE_LISTS, (r) => {
    const s = by.get(r.domain), k = "state" in r ? "state" : "status";
    return !s || r[k] === s || (FOR_SALE.includes(r[k]) && s !== "secured") ? r : { ...r, [k]: s };
  });
  editRows(["/api/filters"], (r) => { // these show only what can be had
    const s = by.get(r.domain);
    return !s || r.status === s || (FOR_SALE.includes(r.status) && s !== "secured") ? r : s === "taken" || s === "secured" ? null : { ...r, status: s, kind: s === "available" ? "dropped" : "expiring" };
  });
}
