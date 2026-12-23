import { Star } from "lucide-react";
import { memo } from "react";
import { toast } from "sonner";
import { create } from "zustand";
import { api, refresh } from "@/lib/api";
import { cn } from "@/lib/util";

/** The shortlist's names, kept here so that every list can show its stars without asking. */
export const useStars = create<{ on: Record<string, true> }>(() => ({ on: {} }));
export const loadStars = async () => useStars.setState({ on: Object.fromEntries((await api<string[]>("/api/shortlist/names")).map((n) => [n, true])) });
export async function star(names: string[], on = true) {
  const was = useStars.getState().on, next = { ...was };
  names.forEach((n) => { if (on) next[n] = true; else delete next[n]; });
  useStars.setState({ on: next }); // shown at once, taken back if it wasn't saved
  try { await api(on ? "/api/shortlist" : "/api/shortlist/remove", { method: "POST", body: { domains: names } }); }
  catch (e) { useStars.setState({ on: was }); toast.error((e as Error).message); return; }
  refresh("/api/shortlist");
}
export const StarButton = memo(function StarButton({ name }: { name: string }) {
  const on = useStars((s) => !!s.on[name]);
  return <button type="button" aria-pressed={on} aria-label={on ? `Remove ${name} from the shortlist` : `Add ${name} to the shortlist`} title={on ? "On your shortlist" : "Add to shortlist"} onClick={(e) => { e.stopPropagation(); star([name], !on); }}
    className={cn("grid size-6 shrink-0 place-items-center rounded-md transition-opacity hover:bg-hover focus-visible:opacity-100", on ? "text-warn" : "text-ink-3 opacity-0 group-hover/name:opacity-100 hover:text-ink")}><Star className={cn("size-3.5", on && "fill-current")} /></button>;
});
