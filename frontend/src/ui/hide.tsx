import { EyeOff } from "lucide-react";
import { toast } from "sonner";
import { api, refresh } from "@/lib/api";
import { editRows } from "@/lib/lists";
import { int } from "@/lib/util";

const LISTS = ["/api/drops", "/api/closeouts", "/api/geo", "/api/words", "/api/short", "/api/brands", "/api/feed", "/api/filters", "/api/whole", "/api/livetwins", "/api/shortlist", "/api/rejected"];
const PAGES = ["/drops", "/closeouts", "/geo", "/words", "/short", "/brands", "/filters", "/livetwins", "/shortlist"];
/** Pages of names you can wave away. */
export const canHide = () => PAGES.includes(location.pathname);

/** Leaves names out of every list, and out of what DropCatch buys by itself. Gone from the screen at once. */
export async function hideNames(names: string[]) {
  const gone = new Set(names);
  editRows(LISTS, (r) => (gone.has(r.domain) ? null : r));
  try { await api("/api/rejected", { method: "POST", body: { domains: names } }); }
  catch (e) { toast.error((e as Error).message); await refresh(...LISTS); return; }
  refresh("/api/rejected", "/api/shortlist");
  toast(names.length === 1 ? `${names[0]} is hidden everywhere` : `${int(names.length)} names are hidden everywhere`, { action: { label: "Undo", onClick: () => showNames(names) } });
}
export async function showNames(names: string[]) { await api("/api/rejected/remove", { method: "POST", body: { domains: names } }); await refresh(...LISTS); }
export const HideButton = ({ name }: { name: string }) => <button type="button" aria-label={`Hide ${name}`} title="Hide on every list" onClick={(e) => { e.stopPropagation(); hideNames([name]); }} className="grid size-6 shrink-0 place-items-center rounded-md text-ink-3 opacity-0 transition-opacity group-hover/name:opacity-100 hover:bg-hover hover:text-ink focus-visible:opacity-100"><EyeOff className="size-3.5" /></button>;
