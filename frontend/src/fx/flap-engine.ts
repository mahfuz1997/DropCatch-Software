/** One tile to show: a character and its colour. */
export type Tile = { c: string; tone: string };
type Cell = { now: Tile; next: Tile; to: Tile; left: number; t0: number };
type Look = { cols: number; rows: number; w: number; h: number; gap: number; rowGap: number; /** x of each column in tiles, for spaces between groups */ at?: number[] };

const LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", STEP = 62;
const same = (a: Tile, b: Tile) => a.c === b.c && a.tone === b.tone;
const BLANK: Tile = { c: " ", tone: "" };
export const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

/**
 * A split-flap board on one plain 2D canvas. Every tile is drawn once and kept as a picture; a frame only redraws
 * the tiles that are turning, and when none are, nothing runs at all.
 */
export class FlapBoard {
  private x: CanvasRenderingContext2D; private cells: Cell[] = []; private busy = new Set<number>(); private art = new Map<string, HTMLCanvasElement>();
  private raf = 0; private d = 1; private look: Look = { cols: 0, rows: 0, w: 0, h: 0, gap: 0, rowGap: 0 }; private css = getComputedStyle(document.documentElement);
  private theme = new MutationObserver(() => { this.art.clear(); this.paint(); }); private gone = false;
  constructor(private el: HTMLCanvasElement) {
    this.x = el.getContext("2d")!;
    this.theme.observe(document.documentElement, { attributes: true, attributeFilter: ["class", "style"] });
    document.fonts.load('600 20px "Geist Mono Variable"').then(() => { if (!this.gone) { this.art.clear(); this.paint(); } }, () => {});
  }
  size(l: Look) {
    const width = ((l.at?.[l.cols - 1] ?? l.cols - 1) + 1) * (l.w + l.gap) - l.gap, height = l.rows * (l.h + l.rowGap) - l.rowGap, d = Math.min(2, devicePixelRatio || 1);
    if (l.cols !== this.look.cols || l.rows !== this.look.rows) { this.cells = Array.from({ length: l.cols * l.rows }, () => ({ now: BLANK, next: BLANK, to: BLANK, left: 0, t0: 0 })); this.busy.clear(); }
    this.look = l; this.d = d; this.el.width = Math.round(width * d); this.el.height = Math.round(height * d); this.el.style.width = `${width}px`; this.el.style.height = `${height}px`;
    this.art.clear(); this.paint();
  }
  /** Turn to these tiles. `delay` staggers them, `spin` is how many letters each passes on the way. */
  show(tiles: Tile[], delay: (col: number, row: number) => number = () => 0, spin = 0) {
    const now = performance.now(), still = calm() || document.hidden;
    tiles.forEach((to, i) => {
      const c = this.cells[i]; if (!c || same(c.to, to)) return;
      c.to = to;
      if (still) { c.now = c.next = to; c.left = 0; this.busy.delete(i); return this.draw(i, 0); }
      const col = i % this.look.cols, row = Math.floor(i / this.look.cols);
      c.left = 1 + (spin && to.c !== " " ? spin + ((col * 7 + row * 3) % 3) : 0);
      if (!this.busy.has(i)) c.t0 = now + delay(col, row);
      c.next = this.pick(c); this.busy.add(i);
    });
    this.go();
  }
  /** Turn one tile to a colour and back: the board answers the pointer. */
  touch(px: number, py: number, tone: string) {
    const { w, h, gap, rowGap, cols, rows } = this.look, col = Math.floor(px / (w + gap)), row = Math.floor(py / (h + rowGap)), i = row * cols + col, c = this.cells[i];
    if (!c || col >= cols || row >= rows || this.busy.has(i) || c.to.c !== " " || calm()) return;
    c.next = { c: " ", tone }; c.left = 2; c.t0 = performance.now(); this.busy.add(i); this.go();
  }
  private pick = (c: Cell): Tile => (c.left <= 1 ? c.to : { c: LETTERS[(Math.random() * LETTERS.length) | 0], tone: c.to.tone });
  private go() { if (!this.raf && !this.gone && this.busy.size) this.raf = requestAnimationFrame(this.frame); }
  private frame = (t: number) => {
    this.raf = 0;
    for (const i of this.busy) {
      const c = this.cells[i]; let p = (t - c.t0) / STEP / (c.left === 1 ? 2.4 : 1); // the last turn is slower: it settles
      if (p < 0) continue;
      while (p >= 1 && c.left > 0) { c.now = c.next; c.left--; c.t0 = Math.max(c.t0 + STEP, t - STEP * 0.6); p = 0; if (c.left > 0) c.next = this.pick(c); }
      if (c.left <= 0) { this.busy.delete(i); this.draw(i, 0); } else this.draw(i, p);
    }
    this.go();
  };
  private paint() { for (let i = 0; i < this.cells.length; i++) if (!this.busy.has(i)) this.draw(i, 0); }
  private draw(i: number, p: number) {
    const { cols, w, h, gap, rowGap, at } = this.look, c = this.cells[i], d = this.d, x = this.x, col = i % cols, W = Math.round(w * d), H = Math.round(h * d), half = Math.round(H / 2);
    const X = Math.round((at?.[col] ?? col) * (w + gap) * d), Y = Math.round(Math.floor(i / cols) * (h + rowGap) * d), now = this.tile(c.now);
    x.clearRect(X, Y, W, H);
    if (!p) { x.drawImage(now, X, Y); return; }
    const next = this.tile(c.next), e = p * p * (3 - 2 * p), turn = Math.abs(Math.cos(e * Math.PI));
    x.drawImage(next, 0, 0, W, half, X, Y, W, half); x.drawImage(now, 0, half, W, H - half, X, Y + half, W, H - half);
    const up = e < 0.5, fh = Math.max(1, (up ? half : H - half) * turn), fy = up ? Y + half - fh : Y + half;
    x.drawImage(up ? now : next, 0, up ? 0 : half, W, up ? half : H - half, X, fy, W, fh);
    x.globalAlpha = (1 - turn) * 0.45; x.fillStyle = "#000"; x.fillRect(X, fy, W, fh); x.globalAlpha = 1; // the leaf darkens as it tips
  }
  private v = (n: string) => this.css.getPropertyValue(n).trim();
  private tile({ c, tone }: Tile) {
    const key = c + tone, had = this.art.get(key); if (had) return had;
    const { w, h } = this.look, d = this.d, W = Math.round(w * d), H = Math.round(h * d), a = document.createElement("canvas"), x = a.getContext("2d")!, half = Math.round(H / 2), full = tone.startsWith("fill:");
    a.width = W; a.height = H; x.beginPath(); x.roundRect(0, 0, W, H, Math.min(8 * d, W * 0.16)); x.clip();
    x.fillStyle = full ? this.v(tone.slice(5)) : this.v("--flap"); x.fillRect(0, 0, W, half);
    x.fillStyle = full ? this.v(tone.slice(5)) : this.v("--flap-low"); x.fillRect(0, half, W, H - half);
    const cut = () => { x.fillStyle = this.v("--flap-cut"); x.fillRect(0, half - Math.round(d / 2), W, Math.max(1, Math.round(d))); };
    if (w < 36) cut(); // behind small letters, so they stay easy to read
    if (c !== " ") {
      x.fillStyle = full ? this.v(tone === "fill:--accent" ? "--accent-ink" : "--bg") : this.v(tone || "--ink"); x.font = `600 ${Math.min(H * 0.66, W * 1.18)}px "Geist Mono Variable", ui-monospace, monospace`; x.textAlign = "center"; x.textBaseline = "alphabetic";
      const m = x.measureText("H"); x.fillText(c, W / 2, H / 2 + m.actualBoundingBoxAscent / 2);
    }
    if (w >= 36) cut();
    this.art.set(key, a); return a;
  }
  dispose() { this.gone = true; cancelAnimationFrame(this.raf); this.theme.disconnect(); }
}
export const word = (t: string, n = t.length, tone = "", right = false): Tile[] => { const s = [...t.toUpperCase()].slice(0, n), pad = Array.from({ length: n - s.length }, () => BLANK), on = s.map((c) => ({ c, tone })); return right ? [...pad, ...on] : [...on, ...pad]; };
/** A domain, its extension quieter than its name. One that doesn't fit ends in a dot leader. */
export const nameTiles = (d: string, n: number): Tile[] => { const t = d.length > n ? `${d.slice(0, n - 1)}…` : d, dot = t.indexOf("."); return word(t, n).map((x, i) => (dot >= 0 && i >= dot && i < t.length ? { ...x, tone: "--ink-3" } : x)); };
