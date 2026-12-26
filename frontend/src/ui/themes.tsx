import { Check } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { setLook, themeFile, usePrefs, useUi } from "@/lib/store";
import { THEMES } from "@/lib/themes";
import { cn } from "@/lib/util";
import { Sheet, Tabs } from "./controls";

const ALL: typeof THEMES = [["original", "Original", true], ...THEMES];
/** Every theme as a small picture. A click puts it on; the list stays open, so you can go on trying. */
export function ThemesHost() {
  const open = useUi((s) => s.themes), look = usePrefs((s) => s.look), [kind, setKind] = useState("all"), here = useRef<HTMLButtonElement>(null);
  const count = (d: boolean) => THEMES.filter(([, , x]) => x === d).length;
  useEffect(() => { if (open) { setKind("all"); const t = setTimeout(() => here.current?.scrollIntoView({ block: "center" }), 60); return () => clearTimeout(t); } }, [open]);
  return (
    <Sheet open={open} onClose={() => useUi.getState().set({ themes: false })} title="Themes" sub="Click one to put it on. Only the theme you use is loaded.">
      <Tabs className="mb-4 w-fit" value={kind} onChange={setKind} options={[["all", "All", ALL.length], ["dark", "Dark", count(true)], ["light", "Light", count(false)]]} />
      <div className="grid grid-cols-2 gap-x-3 gap-y-4">
        {ALL.filter(([id, , dark]) => kind === "all" || id === "original" || dark === (kind === "dark")).map(([id, name, dark]) => (
          <button key={id} ref={id === look ? here : undefined} type="button" aria-pressed={id === look} className="group text-left font-medium" onClick={(e) => setLook(id, dark, { x: e.clientX || innerWidth / 2, y: e.clientY })}>
            <span className={cn("relative block overflow-hidden rounded-lg border-2 transition-transform group-hover:scale-[1.02]", id === look ? "border-accent-text" : "border-line-strong")}>
              <img src={themeFile(`${id}.webp`)} alt="" width={400} height={250} loading="lazy" decoding="async" className="block h-auto w-full" />
              {id === look && <span className="absolute top-2 right-2 grid size-6 place-items-center rounded-full bg-ink text-bg"><Check className="size-3.5" strokeWidth={3} /></span>}
            </span>
            <span className="mt-1.5 block truncate">{name}</span>
          </button>))}
      </div>
    </Sheet>
  );
}
