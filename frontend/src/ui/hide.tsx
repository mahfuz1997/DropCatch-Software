import { EyeOff } from "lucide-react";
import { toast } from "sonner";
import { api, queryClient, refresh } from "@/lib/api";
import { int } from "@/lib/util";

const LISTS = ["/api/drops", "/api/closeouts", "/api/geo", "/api/words", "/api/short", "/api/brands", "/api/feed", "/api/filters", "/api/whole", "/api/shortlist", "/api/rejected"];
const PAGES = ["/drops", "/closeouts", "/geo", "/words", "/short", "/brands", "/filters", "/shortlist"];
/** Pages of names you can wave away. */
export const canHide = () => PAGES.includes(location.pathname);

/** The same data without these names, wherever its rows sit. */
function without(o: any, gone: Set<string>, deep = 0): any {
  if (Array.isArray(o)) return o.some((r) => gone.has(r?.domain)) ? o.filter((r) => !gone.has(r?.domain)) : o[0]?.rows ? o.map((x) => without(x, gone, deep + 1)) : o;
  if (!o || typeof o !== "object" || deep > 3) return o;
  let out = o;
  for (const k in o) if (o[k] && typeof o[k] === "object") { const v = without(o[k], gone, deep + 1); if (v !== o[k]) out = { ...(out === o ? o : out), [k]: v }; }
  return out;
}
/** Leaves names out of every list, and out of what DropCatch buys by itself. Gone from the screen at once. */
export async function hideNames(names: string[]) {
  const gone = new Set(names);
  for (const q of queryClient.getQueryCache().getAll()) if (LISTS.some((p) => String(q.queryKey[0]).startsWith(p))) queryClient.setQueryData(q.queryKey, (o: any) => without(o, gone));
  try { await api("/api/rejected", { method: "POST", body: { domains: names } }); }
  catch (e) { toast.error((e as Error).message); await refresh(...LISTS); return; }
  refresh("/api/rejected", "/api/shortlist");
  toast(names.length === 1 ? `${names[0]} is hidden everywhere` : `${int(names.length)} names are hidden everywhere`, { action: { label: "Undo", onClick: () => showNames(names) } });
}
export async function showNames(names: string[]) { await api("/api/rejected/remove", { method: "POST", body: { domains: names } }); await refresh(...LISTS); }
export const HideButton = ({ name }: { name: string }) => <button type="button" aria-label={`Hide ${name}`} title="Hide on every list" onClick={(e) => { e.stopPropagation(); hideNames([name]); }} className="grid size-6 shrink-0 place-items-center rounded-md text-ink-3 opacity-0 transition-opacity group-hover/name:opacity-100 hover:bg-hover hover:text-ink focus-visible:opacity-100"><EyeOff className="size-3.5" /></button>;
