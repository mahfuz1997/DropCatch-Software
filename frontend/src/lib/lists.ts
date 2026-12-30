import { toast } from "sonner";
import { queryClient } from "./api";
import { int, statusOf } from "./util";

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
  editRows(["/api/filters", "/api/livetwins"], (r) => { // these show only what can be had
    const s = by.get(r.domain);
    return !s || r.status === s || (FOR_SALE.includes(r.status) && s !== "secured") ? r : s === "taken" || s === "secured" ? null : { ...r, status: s, kind: s === "available" ? "dropped" : "expiring" };
  });
}

const SAID: Record<string, string> = { available: "free", secured: "yours", active: "taken" }, said = (s?: string | null) => (!s || ["unknown", "not checked"].includes(s) ? "" : SAID[s] ?? statusOf(s)[0].toLowerCase());
/** What a recheck found: free, taken, still to drop, or no answer, name by name as far as there is room. */
export function tellStates(names: string[], now: Record<string, string | null | undefined>) {
  const by = new Map<string, string[]>();
  for (const d of names) by.set(said(now[d]), [...(by.get(said(now[d])) ?? []), d]);
  const kinds = [...by].sort(([a], [b]) => +(b === "free") - +(a === "free") || +(a === "") - +(b === "")), free = by.has("free"), silent = by.get("")?.length ?? 0;
  const tell = free ? toast.success : silent === names.length ? toast.error : toast.message, few = (l: string[]) => l.slice(0, 5).join(", ") + (l.length > 5 ? ` and ${int(l.length - 5)} more` : "");
  if (names.length === 1) {
    const s = kinds[0][0], [d] = names;
    return tell(!s ? `The registry didn't answer for ${d}` : ["free", "taken", "yours"].includes(s) ? `${d} is ${s}` : `${d} isn't free yet: ${s}`, { description: s ? undefined : "Try again in a minute." });
  }
  tell(kinds.map(([s, l]) => (s ? `${int(l.length)} ${s}` : `${int(l.length)} without an answer`)).join(", "),
    { duration: 10_000, description: kinds.map(([s, l]) => `${s ? s[0].toUpperCase() + s.slice(1) : "No answer"}: ${few(l)}`).join(". ") });
}
