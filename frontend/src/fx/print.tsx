import { motion } from "motion/react";
import { useState } from "react";
import { cn, gradeOf, gradeTone } from "@/lib/util";
import { toneText } from "@/ui/controls";

const R = 74, spot = (turn: number, r: number) => `${(Math.sin(turn * 2 * Math.PI) * r).toFixed(2)} ${(-Math.cos(turn * 2 * Math.PI) * r).toFixed(2)}`;
const wedge = (a: number, b: number) => `M${spot(a, 50)}L${spot(a, 138)}L${spot(b, 138)}L${spot(b, 50)}Z`;
/** One parameter's share of the circle: a small swell of rays, outward for points gained, inward for points lost. */
const rays = (i: number, n: number, l: number) => {
  const m = Math.max(1, Math.round(132 / n));
  return Array.from({ length: m }, (_, k) => { const t = (i + (k + 0.5) / m) / n, h = l * (0.22 + 0.78 * Math.sin(((k + 0.5) / m) * Math.PI) ** 1.5); return l < 0 ? `M${spot(t, R - 6)}L${spot(t, R - 6 + h * 0.3)}` : `M${spot(t, R)}L${spot(t, R + h + 0.01)}`; }).join("");
};
/** A name's fingerprint: every parameter that was scored, in a fixed order, around its score. */
export function Fingerprint({ score, factors, size = 260 }: { score: number; factors: any[]; size?: number }) {
  const [at, setAt] = useState<number | null>(null), g = gradeOf(score), n = Math.max(1, factors.length), f = at === null ? null : factors[at];
  const top = Math.max(1, ...factors.map((x) => Math.abs(x.points))), len = (p: number) => 9 + 52 * Math.sqrt(Math.abs(p) / top);
  const turn = (score / 100) * 2 * Math.PI * 64;
  return (
    <div className={cn("relative shrink-0", toneText(gradeTone(g)))} style={{ width: size, height: size }} onPointerLeave={() => setAt(null)}>
      <svg viewBox="-140 -140 280 280" className="size-full overflow-visible" role="img" aria-label={`Score ${score}, ${n} parameters`}>
        <circle r="64" fill="none" stroke="var(--line)" strokeWidth="3" />
        <motion.circle r="64" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" transform="rotate(-90)" strokeDasharray={`${turn} 999`} initial={{ strokeDasharray: "0 999" }} animate={{ strokeDasharray: `${turn} 999` }} transition={{ duration: 1.1, ease: [0.22, 1, 0.36, 1] }} />
        {factors.map((x, i) => (
          <g key={i} onPointerEnter={() => setAt(i)}>
            <path d={wedge(i / n, (i + 1) / n)} fill="transparent" />
            <motion.path fill="none" strokeWidth="1.7" strokeLinecap="round" stroke={x.points > 0 ? "var(--ok)" : x.points < 0 ? "var(--bad)" : "var(--ink-3)"}
              initial={{ d: rays(i, n, 0), opacity: 0 }} animate={{ d: rays(i, n, x.points ? Math.sign(x.points) * len(x.points) : 2), opacity: at === null || at === i ? 1 : 0.25 }}
              transition={{ type: "spring", stiffness: 150, damping: 13, delay: at === null ? 0.12 + (i / n) * 0.7 : 0, opacity: { duration: 0.15 } }} />
          </g>))}
      </svg>
      <div className="pointer-events-none absolute inset-0 grid place-content-center text-center">
        {f ? <div className="w-24"><div className={cn("num text-xl font-semibold", f.points > 0 ? "text-ok" : f.points < 0 ? "text-bad" : "text-ink-3")}>{f.points > 0 ? "+" : ""}{f.points}</div><div className="line-clamp-3 text-2xs leading-3.5 text-ink-2">{f.name}</div></div>
          : <><div className="num text-5xl leading-12 font-semibold tracking-[-0.04em] text-ink">{score}</div><div className="font-semibold">{g}</div></>}
      </div>
    </div>
  );
}
