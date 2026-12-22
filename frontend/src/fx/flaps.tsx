import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { cn } from "@/lib/util";
import { FlapBoard, type Tile, word } from "./flap-engine";

export function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null), [w, set] = useState(0);
  useLayoutEffect(() => { const el = ref.current!, o = new ResizeObserver(() => set(el.clientWidth)); set(el.clientWidth); o.observe(el); return () => o.disconnect(); }, []);
  return [ref, w] as const;
}
/** A board of tiles that turn whenever what they show changes. Decoration for the eye: say the same in text beside it. */
export function Flaps({ tiles, cols, w, h = Math.round(w * 1.5), gap = 2, rowGap = 6, at, spin = 0, wave, className }: {
  tiles: Tile[]; cols: number; w: number; h?: number; gap?: number; rowGap?: number; at?: number[]; spin?: number; wave?: (col: number, row: number) => number; className?: string;
}) {
  const ref = useRef<HTMLCanvasElement>(null), board = useRef<FlapBoard | null>(null), rows = Math.ceil(tiles.length / cols);
  useEffect(() => { const b = new FlapBoard(ref.current!); board.current = b; return () => { b.dispose(); board.current = null; }; }, []);
  useEffect(() => { board.current?.size({ cols, rows, w, h, gap, rowGap, at }); }, [cols, rows, w, h, gap, rowGap, at?.join()]); // eslint-disable-line
  useEffect(() => { board.current?.show(tiles, wave, spin); }); // only tiles that differ turn
  return <canvas ref={ref} aria-hidden className={cn("block", className)} />;
}
/** The time left, one tile a digit. */
export function FlapClock({ text, w }: { text: string; w: number }) {
  return <div role="timer" aria-label={text} className="flex items-center" style={{ gap: w * 0.14 }}>{text.split(":").map((p, i) => (
    <div key={i} className="flex items-center" style={{ gap: w * 0.14 }}>{i > 0 && <span aria-hidden className="flex flex-col" style={{ gap: w * 0.26 }}><i className="rounded-full bg-ink-3" style={{ width: w * 0.1, height: w * 0.1 }} /><i className="rounded-full bg-ink-3" style={{ width: w * 0.1, height: w * 0.1 }} /></span>}<Flaps tiles={word(p)} cols={p.length} w={w} gap={3} /></div>))}</div>;
}
