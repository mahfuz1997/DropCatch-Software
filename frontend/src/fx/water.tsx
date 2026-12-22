import { type ReactNode, useEffect, useRef, useState } from "react";
import { usePrefs } from "@/lib/store";
import { cn } from "@/lib/util";
import type { DropScene, Orb } from "./drop-scene";

let tooSlow = false; // this machine draws it too slowly: plain pages until the next start
export const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const Label = () => <><span className="font-medium text-ink" /><span className="num font-semibold" /></>;
/**
 * The 3D water, with anything on top of it. The scene loads on its own, after the page: until then, on a machine
 * without WebGL, or when switched off under the account menu, the page simply has its plain background.
 */
export function Water({ names, onPick, onReady, shift = 0, rain, labels = 0, className, children }: {
  names?: Orb[]; onPick?: (name: string) => void; onReady?: (s: DropScene) => void; shift?: number; rain?: number; labels?: number; className?: string; children?: ReactNode;
}) {
  const box = useRef<HTMLDivElement>(null), scene = useRef<DropScene | null>(null), pick = useRef(onPick), [on, setOn] = useState<"wait" | "on" | "off">("wait"), live = usePrefs((p) => p.scene);
  const latest = useRef(names); latest.current = names; pick.current = onPick;
  useEffect(() => {
    if (!live || tooSlow) return setOn("off");
    let gone = false; const el = box.current!, canvas = document.createElement("canvas");
    canvas.className = "absolute inset-0 size-full touch-pan-y"; canvas.setAttribute("aria-hidden", "true");
    import("./drop-scene").then(({ DropScene }) => {
      if (gone) return;
      el.prepend(canvas);
      try {
        const s = new DropScene(canvas, { labels: [...el.querySelectorAll<HTMLElement>("[data-label]")], tip: el.querySelector<HTMLElement>("[data-tip]")!, onPick: pick.current && ((n) => pick.current?.(n)), shift, rain, still: calm(), onSlow: () => { tooSlow = true; s.dispose(); scene.current = null; canvas.remove(); setOn("off"); } });
        scene.current = s; if (latest.current) s.setNames(latest.current); setOn("on"); onReady?.(s);
      } catch { canvas.remove(); setOn("off"); } // no WebGL here
    }, () => setOn("off"));
    return () => { gone = true; setOn("wait"); scene.current?.dispose(); scene.current = null; canvas.remove(); };
  }, [live]); // eslint-disable-line
  useEffect(() => { if (names) scene.current?.setNames(names); }, [names]);
  const tag = "pointer-events-none absolute top-0 left-0 flex gap-2 rounded-lg px-2 py-0.5 text-xs whitespace-nowrap opacity-0 transition-opacity duration-300 will-change-transform";
  return (
    <div ref={box} data-live={on} className={cn("group/water relative overflow-hidden [&>canvas]:animate-[fade-in_1.2s_ease-out]", className)}>
      {Array.from({ length: labels }, (_, i) => <div key={i} data-label aria-hidden className={cn(tag, "bg-bg/45")}><Label /></div>)}
      <div data-tip aria-hidden className={cn(tag, "z-10 border border-line-strong bg-raised py-1 text-[0.8125rem] shadow-pop duration-100")}><Label /></div>
      {children}
    </div>
  );
}
