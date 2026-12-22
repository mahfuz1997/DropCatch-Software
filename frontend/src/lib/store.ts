import { useCallback, useMemo } from "react";
import { create } from "zustand";
import { persist } from "zustand/middleware";

export type Sort = { col: string; dir: 1 | -1 };
type Theme = "dark" | "light" | "system";
export const ACCENTS = ["#3d5afe", "#0f9d8a", "#ff5a36", "#d6409f", "#e0a100", "#7c5cff"];

interface Prefs {
  theme: Theme; accent: string; collapsed: boolean; scene: boolean;
  filters: Record<string, any>; sorts: Record<string, Sort | null>;
  set: (p: Partial<Prefs>) => void;
}
export const usePrefs = create<Prefs>()(persist(
  (set) => ({ theme: "dark", accent: ACCENTS[0], collapsed: false, scene: true, filters: {}, sorts: {}, set }),
  { name: "dropcatch-ui", version: 1 },
));

/** A page's filters: remembered between visits and restarts. */
export function useFilters<T extends object>(key: string, defaults: T): [T, (p: Partial<T>) => void] {
  const saved = usePrefs((s) => s.filters[key]);
  const value = useMemo(() => ({ ...defaults, ...saved }), [saved]); // eslint-disable-line
  const set = useCallback((p: Partial<T>) => {
    const s = usePrefs.getState();
    s.set({ filters: { ...s.filters, [key]: { ...defaults, ...s.filters[key], ...p } } });
  }, [key]); // eslint-disable-line
  return [value, set];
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
  score: string | null; palette: boolean; nav: boolean;
  watchNames: string; lookup: string; window: { domain: string; drop?: string } | null;
  scored: { rows: any[]; total: number; grades: Record<string, number> | null };
  set: (p: Partial<Ui>) => void;
}
export const useUi = create<Ui>((set) => ({
  score: null, palette: false, nav: false, watchNames: "", lookup: "", window: null,
  scored: { rows: [], total: 0, grades: null }, set,
}));
export const openScore = (domain: string) => useUi.getState().set({ score: domain });

// ------------------------------------------------------------------ theme
const luminance = (hex: string) => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const isDark = (t: Theme) => t === "dark" || (t === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
export function applyTheme() {
  const { theme, accent } = usePrefs.getState(), el = document.documentElement;
  el.classList.toggle("dark", isDark(theme));
  el.style.setProperty("--accent", accent);
  el.style.setProperty("--accent-ink", luminance(accent) > 0.3 ? "#101218" : "#ffffff");
}
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", applyTheme);

export function toggleTheme(at?: { x: number; y: number }) {
  const el = document.documentElement, next: Theme = el.classList.contains("dark") ? "light" : "dark";
  const go = () => { usePrefs.getState().set({ theme: next }); applyTheme(); };
  if (!document.startViewTransition || document.hidden) return go();
  el.style.setProperty("--vx", `${at?.x ?? innerWidth / 2}px`);
  el.style.setProperty("--vy", `${at?.y ?? 0}px`);
  document.startViewTransition(go);
}
