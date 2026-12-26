import { useCallback, useMemo } from "react";
import { create } from "zustand";
import { persist } from "zustand/middleware";
import { THEMES } from "./themes";

export type Sort = { col: string; dir: 1 | -1 };
type Theme = "dark" | "light" | "system";
/** Colour sets: the gradient's three stops and the loud tile. */
export const COLOURS: Record<string, [name: string, a: string, b: string, c: string, pop: string]> = {
  sunset: ["Sunset", "#7a3cff", "#ff4d8d", "#ff9a5a", "#c8ff4d"],
  ocean: ["Ocean", "#2440ff", "#0a8fdc", "#16c4a4", "#ffe14d"],
  forest: ["Forest", "#0a6b52", "#1b9a58", "#93c93b", "#ffd24d"],
  ember: ["Ember", "#b0164f", "#f0492f", "#ffa53d", "#7deaff"],
  grape: ["Grape", "#3f2bff", "#8f3ffc", "#ea5fd2", "#5dffc3"],
  graphite: ["Graphite", "#3a3d4c", "#575c70", "#868da3", "#ffffff"],
};

interface Prefs {
  theme: Theme; accent: string;
  look: string; lookDark: boolean; // the theme: "original" or a file of /static/themes. Colours and light or dark belong to Original only.
  filters: Record<string, any>; sorts: Record<string, Sort | null>;
  reminded: string; // the last day whose sales report the app has asked for in its bar
  set: (p: Partial<Prefs>) => void;
}
export const usePrefs = create<Prefs>()(persist(
  (set) => ({ theme: "dark", accent: "sunset", look: "original", lookDark: true, filters: {}, sorts: {}, reminded: "", set }),
  { name: "dropcatch-ui", version: 2, migrate: (p: any) => ({ ...p, accent: "sunset", collapsed: undefined, scene: undefined }) },
));

/** A page's filters: remembered between visits and restarts. `keep`: what is no filter (the open tab, the account to buy with). */
export function useFilters<T extends object>(key: string, defaults: T, keep: (keyof T)[] = []) {
  const saved = usePrefs((s) => s.filters[key]);
  const value: T = useMemo(() => ({ ...defaults, ...saved }), [saved]); // eslint-disable-line
  const set = useCallback((p: Partial<T>) => {
    const s = usePrefs.getState();
    s.set({ filters: { ...s.filters, [key]: { ...defaults, ...s.filters[key], ...p } } });
  }, [key]); // eslint-disable-line
  const more = useMemo(() => {
    const all = Object.keys(defaults) as (keyof T)[], bare = { ...defaults, ...Object.fromEntries(keep.map((k) => [k, value[k]])) } as T;
    return {
      /** Takes every filter off. Null while none is on. */
      clear: all.some((k) => value[k] !== bare[k]) ? () => set(bare) : null,
      /** For a number tile: a tap shows exactly the names it counts, a second tap takes that off again. */
      tile: (own: Partial<T>, then?: () => void) => {
        const want = { ...bare, ...own }, on = all.every((k) => value[k] === want[k]);
        return { on, onClick: () => { set(on ? bare : want); then?.(); } };
      },
    };
  }, [value]); // eslint-disable-line
  return [value, set, more] as const;
}

interface Session {
  user: string | null | undefined; setupNeeded: boolean; version: string;
  setUser: (u: string | null) => void; set: (p: Partial<Session>) => void;
}
export const useSession = create<Session>((set) => ({
  user: undefined, setupNeeded: false, version: "", setUser: (user) => set({ user }), set,
}));

/** What one page hands to another, and overlays that can open from anywhere. */
interface Ui {
  score: string | null; from: DOMRect | null; palette: boolean; nav: boolean; themes: boolean;
  watchNames: string; lookup: string; window: { domain: string; drop?: string } | null;
  /** `whole`: where every name of the list is, when it is longer than `rows`. `deep`: what a deep check found out. */
  scored: { rows: any[]; total: number; grades: Record<string, number> | null; whole?: string | null; version?: string; deep?: Record<string, any> };
  set: (p: Partial<Ui>) => void;
}
export const useUi = create<Ui>((set) => ({
  score: null, from: null, palette: false, nav: false, themes: false, watchNames: "", lookup: "", window: null,
  scored: { rows: [], total: 0, grades: null }, set,
}));
/** Opens a name's score page. It grows out of the row or tile you clicked. */
export const openScore = (domain: string, at?: Element | null) => useUi.getState().set({ score: domain, from: (at?.closest("[data-tile], [role=row]") ?? at)?.getBoundingClientRect() ?? null });

// ------------------------------------------------------------------ theme
const isDark = (t: Theme) => t === "dark" || (t === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
export function applyTheme() {
  const { theme, accent, look, lookDark } = usePrefs.getState(), el = document.documentElement, own = look !== "original";
  el.classList.toggle("dark", own ? lookDark : isDark(theme));
  const [, a, b, c, pop] = COLOURS[accent] ?? COLOURS.sunset;
  Object.entries({ "--accent": a, "--g2": b, "--g3": c, "--pop": pop }).forEach(([k, v]) => (own ? el.style.removeProperty(k) : el.style.setProperty(k, v)));
  paintTitleBar();
}
export const useFrame = create<{ own: boolean; max: boolean }>(() => ({ own: false, max: false }));
/** In the desktop app the page takes the place of Windows' title bar. Where that isn't possible, the bar gets its colour. */
async function paintTitleBar() {
  const bridge = (window as any).pywebview?.api?.titlebar, el = document.documentElement;
  if (!bridge) return;
  const own = !!(await bridge(getComputedStyle(el).getPropertyValue("--bg").trim()));
  el.classList.toggle("frameless", own); el.classList.toggle("in-app", !own);
  useFrame.setState({ own });
}
window.addEventListener("pywebviewready", paintTitleBar);
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", applyTheme);

type Spot = { x: number; y: number };
/** The new look opens as a circle from the button you pressed. */
function reveal(go: () => unknown, at?: Spot) {
  const el = document.documentElement;
  if (!document.startViewTransition || document.hidden) return void go();
  el.style.setProperty("--vx", `${at?.x ?? innerWidth / 2}px`);
  el.style.setProperty("--vy", `${at?.y ?? 0}px`);
  document.startViewTransition(async () => { await go(); });
}
const themeSheet = () => document.getElementById("look") as HTMLLinkElement | null;
/** A theme's stylesheet or picture. Its address changes with what is in the files, so after an update the new ones show at once. */
export const themeFile = (name: string) => `/static/themes/${name}?v=${import.meta.env.THEMES}`;
/** Resolves once the sheet and the letters it uses are there, so nothing jumps. A slow disk is waited for a moment only. */
const arrived = (l: HTMLLinkElement) => Promise.race([
  new Promise<boolean>((done) => { l.onload = () => { document.body?.offsetHeight; document.fonts.ready.then(() => done(true)); }; l.onerror = () => done(false); }),
  new Promise<boolean>((done) => setTimeout(() => done(true), 1200)),
]);
let asked = 0;
/** Puts a theme on. Its sheet and fonts are read only now, and those of the one before are dropped: only one is ever in memory. */
export function setLook(look: string, dark: boolean, at?: Spot) {
  const mine = ++asked;
  if (look === usePrefs.getState().look) return;
  reveal(async () => {
    if (mine !== asked) return;
    const old = themeSheet();
    if (look !== "original") {
      const l = Object.assign(document.createElement("link"), { rel: "stylesheet", href: themeFile(`${look}.css`) }), there = arrived(l);
      document.head.append(l);
      if (!(await there) || mine !== asked) { l.remove(); return; }
      old?.remove(); l.id = "look";
    } else old?.remove();
    usePrefs.getState().set({ look, lookDark: dark }); applyTheme();
  }, at);
}
/** At the start: a theme that was taken out gives way to Original, also where an installer left its file behind. */
export async function firstLook() {
  const l = themeSheet(), { look, set } = usePrefs.getState();
  const there = l && THEMES.some(([id]) => id === look) && (l.sheet || await arrived(l));
  if (!there && look !== "original") { l?.remove(); set({ look: "original" }); }
  applyTheme();
}

export function toggleTheme(at?: Spot) {
  const el = document.documentElement, next: Theme = el.classList.contains("dark") ? "light" : "dark";
  const go = () => { usePrefs.getState().set({ theme: next }); applyTheme(); };
  reveal(go, at);
}
