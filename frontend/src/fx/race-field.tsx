import { useEffect, useRef } from "react";
import { useData } from "@/lib/api";
import { calm, copyText } from "@/lib/util";
import { toast } from "sonner";

const TONE: Record<string, string> = { caught: "--ok", taken: "--ink-2", rate_limited: "--warn", error: "--bad", timeout: "--bad" };
const LANE = ["--g2", "--info", "--g3", "--ok"], lane = (i: number) => LANE[i % 4];
type Shot = { t: number; from: number; to: number; tone: string; caught: boolean };
/** Every request of a race in flight: out from the registrar to the name, and its answer back in the answer's colour. */
export function RaceField({ id, domains, registrars, label, live }: { id: number; domains: string[]; registrars: string[]; label: (k: string) => string; live: boolean }) {
  const ref = useRef<HTMLCanvasElement>(null), shots = useRef<Shot[]>([]), last = useRef<number | null>(null), left = domains.slice(0, 9);
  const { data } = useData(`/api/races/${id}?limit=60&order=newest`, live ? 1000 : undefined);
  useEffect(() => {
    const rows: any[] = data?.results ?? []; if (!rows.length) return;
    const from = last.current ?? rows[0].n - 6, fresh = rows.filter((r) => r.n > from).reverse(), now = performance.now(); last.current = rows[0].n;
    fresh.forEach((r, i) => { const to = left.indexOf(r.domain), a = registrars.indexOf(r.registrar); if (to >= 0 && a >= 0) shots.current.push({ t: now + (i / fresh.length) * 1000, from: a, to, tone: TONE[r.status] ?? "--ink-3", caught: r.status === "caught" }); });
    shots.current = shots.current.slice(-160);
  }, [data]); // eslint-disable-line
  useEffect(() => {
    const c = ref.current!, x = c.getContext("2d")!, css = getComputedStyle(document.documentElement), col = (v: string) => css.getPropertyValue(v).trim(); let raf = 0;
    const hits = left.map(() => ({ at: -9999, tone: "--ink-3" })), won = new Set<number>();
    const draw = (now: number) => {
      const w = c.clientWidth, h = c.clientHeight, d = Math.min(2, devicePixelRatio); if (c.width !== w * d || c.height !== h * d) { c.width = w * d; c.height = h * d; }
      x.setTransform(d, 0, 0, d, 0, 0); x.clearRect(0, 0, w, h);
      const lx = Math.min(180, w * 0.28), rx = w - Math.min(220, w * 0.36), ay = (i: number) => (h * (i + 1)) / (registrars.length + 1), by = (i: number) => (h * (i + 1)) / (left.length + 1);
      const P = (a: number, b: number, t: number) => { const m = (rx - lx) * 0.5, u = 1 - t, y0 = ay(a), y1 = by(b); return [u ** 3 * lx + 3 * u * u * t * (lx + m) + 3 * u * t * t * (rx - m) + t ** 3 * rx, u ** 3 * y0 + 3 * u * u * t * y0 + 3 * u * t * t * y1 + t ** 3 * y1]; };
      x.lineWidth = 1; x.strokeStyle = col("--line-strong");
      registrars.forEach((_, a) => left.forEach((_, b) => { const m = (rx - lx) * 0.5; x.beginPath(); x.moveTo(lx, ay(a)); x.bezierCurveTo(lx + m, ay(a), rx - m, by(b), rx, by(b)); x.stroke(); }));
      x.lineCap = "round";
      for (const s of shots.current) {
        const age = (now - s.t) / 620; if (age < 0 || age > 2) continue;
        const back = age > 1, t = back ? 2 - age : age, ink = col(back ? s.tone : lane(s.from));
        if (back && hits[s.to].at < s.t + 620) { hits[s.to] = { at: s.t + 620, tone: s.tone }; if (s.caught) won.add(s.to); }
        for (let k = 0; k < 9; k++) { const q = back ? t + k * 0.014 : t - k * 0.014; if (q < 0 || q > 1) continue; const [px, py] = P(s.from, s.to, q); x.globalAlpha = (1 - k / 9) * 0.95; x.fillStyle = ink; x.beginPath(); x.arc(px, py, 5 * (1 - k / 11), 0, 7); x.fill(); }
      }
      x.globalAlpha = 1; x.font = `600 15px ${css.getPropertyValue("--font-sans") || "Geist Variable"}, sans-serif`; x.textBaseline = "middle";
      registrars.forEach((r, i) => { x.fillStyle = col(lane(i)); x.beginPath(); x.arc(lx, ay(i), 8, 0, 7); x.fill(); x.fillStyle = col("--ink"); x.textAlign = "right"; x.fillText(label(r), lx - 20, ay(i), lx - 24); });
      left.forEach((n, i) => {
        const p = (now - hits[i].at) / 700, y = by(i), yes = won.has(i), ink = yes ? col("--ok") : col(hits[i].tone);
        if (p < 1) { x.globalAlpha = 1 - p; x.strokeStyle = ink; x.lineWidth = 2; x.beginPath(); x.arc(rx, y, 9 + p * 26, 0, 7); x.stroke(); x.globalAlpha = 1; }
        x.fillStyle = yes ? ink : p < 1 ? ink : col("--ink-3"); x.beginPath(); x.arc(rx, y, yes ? 12 : 8, 0, 7); x.fill(); x.fillStyle = yes ? ink : col("--ink"); x.textAlign = "left"; x.fillText(n, rx + 24, y, w - rx - 28);
      });
      if (!calm()) raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw); return () => cancelAnimationFrame(raf);
  }, [left.join(), registrars.join()]); // eslint-disable-line
  const copy = (e: React.MouseEvent<HTMLCanvasElement>) => { const c = e.currentTarget, w = c.clientWidth, n = left[Math.round((e.nativeEvent.offsetY / c.clientHeight) * (left.length + 1)) - 1]; if (n && e.nativeEvent.offsetX > w - Math.min(220, w * 0.36)) copyText(n).then(() => toast.success(`Copied ${n}`, { id: "copied", duration: 1600 }), () => {}); };
  return <canvas ref={ref} onDoubleClick={copy} role="img" aria-label="Requests in flight between your registrars and the names" className="w-full" style={{ height: Math.max(240, Math.min(440, Math.max(left.length, registrars.length) * 56 + 40)) }} />;
}
