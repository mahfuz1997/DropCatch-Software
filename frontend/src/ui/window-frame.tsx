import { Copy, Minus, Square, X } from "lucide-react";
import { useEffect } from "react";
import { useFrame } from "@/lib/store";
import { cn } from "@/lib/util";

const ask = async (what: string) => !!(await (window as any).pywebview?.api?.frame_command?.(what));
const HEAD = 80, SOLID = "a,button,input,textarea,select,label,[role=button],[role=menuitem],[role=switch],[role=slider],[contenteditable],nav>div,.domain-name";
/** The desktop window's own buttons, and moving it by the header: Windows' title bar isn't there any more. */
export function WindowFrame() {
  const { own, max } = useFrame();
  useEffect(() => {
    if (!own) return;
    let from: { x: number; y: number } | null = null, late = 0;
    const free = (e: MouseEvent) => e.button === 0 && e.clientY < (document.querySelector("[role=dialog]") ? 64 : HEAD) && e.clientX < document.documentElement.clientWidth && !(e.target as Element).closest?.(SOLID);
    const state = () => { clearTimeout(late); late = window.setTimeout(async () => useFrame.setState({ max: await ask("state") }), 120); };
    const down = (e: MouseEvent) => { from = free(e) ? { x: e.screenX, y: e.screenY } : null; };
    const move = (e: MouseEvent) => { // a small pull starts the move, so a double click stays a double click
      if (!from) return;
      if (!(e.buttons & 1)) { from = null; return; }
      if (Math.hypot(e.screenX - from.x, e.screenY - from.y) > 3) { from = null; void ask("move"); }
    };
    const twice = (e: MouseEvent) => { if (free(e)) void ask("toggle"); };
    addEventListener("mousedown", down, true); addEventListener("mousemove", move, true); addEventListener("dblclick", twice, true); addEventListener("resize", state);
    state();
    return () => { clearTimeout(late); removeEventListener("mousedown", down, true); removeEventListener("mousemove", move, true); removeEventListener("dblclick", twice, true); removeEventListener("resize", state); };
  }, [own]);
  if (!own) return null;
  const btn = "grid h-full w-10 place-items-center rounded-full text-ink-2 transition-colors hover:bg-hover hover:text-ink";
  return (
    <>
      {!max && <div aria-hidden className="pointer-events-auto fixed inset-x-0 top-0 z-[101] h-1 cursor-ns-resize" onMouseDown={(e) => { if (e.button === 0) { e.preventDefault(); void ask("top"); } }} />}
      <div role="group" aria-label="Window" className="pointer-events-auto fixed top-5 right-4 z-[100] sm:right-6 xl:right-10 flex h-10 rounded-full border border-line bg-panel p-0.75 shadow-panel" onPointerDown={(e) => e.stopPropagation()}>
        <button type="button" tabIndex={-1} aria-label="Minimise" className={btn} onClick={() => ask("minimize")}><Minus className="size-4" /></button>
        <button type="button" tabIndex={-1} aria-label={max ? "Restore" : "Maximise"} className={btn} onClick={() => ask("toggle")}>{max ? <Copy className="size-3.5 -scale-x-100" /> : <Square className="size-3" />}</button>
        <button type="button" tabIndex={-1} aria-label="Close window" className={cn(btn, "hover:bg-bad hover:text-(--bad-ink)")} onClick={() => ask("close")}><X className="size-4" /></button>
      </div>
    </>
  );
}
