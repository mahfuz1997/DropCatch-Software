import { clsx, type ClassValue } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

const merge = extendTailwindMerge({ extend: { classGroups: { "font-size": [{ text: ["2xs"] }] } } });
export const cn = (...c: ClassValue[]) => merge(clsx(c));

/** toLocaleString makes a new formatter for every call, twenty times the work of using one again, and a table has hundreds of dates. */
export function dateText(options: Intl.DateTimeFormatOptions, locale?: string) {
  let f: Intl.DateTimeFormat | undefined, zone = 0;
  return (d: number | Date) => {
    const now = locale ? 0 : new Date().getTimezoneOffset(); // the computer may travel while the window stays open
    if (!f || now !== zone) { f = new Intl.DateTimeFormat(locale, options); zone = now; }
    return isNaN(+d) ? "Invalid Date" : f.format(d);
  };
}
const whole = new Intl.NumberFormat("en-US"), dollars = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 }), exact = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });
/** "24 Dec", in UTC. */
export const shortDay = dateText({ day: "numeric", month: "short", timeZone: "UTC" }, "en-GB");
const weekDay = dateText({ weekday: "short", day: "numeric", month: "short", timeZone: "UTC" }, "en-GB"), mine = dateText({ dateStyle: "medium", timeStyle: "short" });
export const int = (n: number | null | undefined) => whole.format(n ?? 0);
export const dt = (iso?: string | null) => (iso ? iso.slice(0, 16).replace("T", " ") : "–");
/** For tables, where the year would only be noise. */
export const dtm = (iso?: string | null) => { const d = iso ? new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : iso.replace(" ", "T") + "Z") : null; return !d || isNaN(+d) ? iso ?? "" : `${shortDay(d)}, ${d.toISOString().slice(11, 16)}`; };
export const day = (iso?: string | null) => (iso ? iso.slice(0, 10) : "");
export const clock = (iso?: string | null) => (iso ? iso.slice(11, 19) : "–");
export const when = (iso?: string | null) => (iso ? mine(new Date(iso)) : "");
export const hms = (sec: number) => {
  const s = Math.max(0, Math.floor(sec)), p = (n: number) => String(n).padStart(2, "0");
  return `${p(Math.floor(s / 3600))}:${p(Math.floor(s / 60) % 60)}:${p(s % 60)}`;
};
export function ago(iso?: string | null) {
  if (!iso) return "–";
  const s = (Date.now() - Date.parse(iso)) / 1000, a = Math.abs(s);
  const t = a < 60 ? `${Math.floor(a)}s` : a < 3600 ? `${Math.floor(a / 60)}m` : a < 172800 ? `${Math.floor(a / 3600)}h` : `${Math.floor(a / 86400)}d`;
  return s >= 0 ? `${t} ago` : `in ${t}`;
}
export const until = (iso?: string | null) => (iso && Date.parse(iso) <= Date.now() ? "now" : ago(iso).replace("in ", ""));

export const tldOf = (domain: string) => domain.split(".").slice(1).join(".");
export const uniq = <T,>(a: T[]) => [...new Set(a.filter((x) => x !== undefined && x !== null && x !== ("" as T)))].sort();
export const people = (n?: number) => (n ? (n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e3 ? Math.round(n / 1e3) + "k" : String(n)) : "");

export const num = (v: unknown): number | null => {
  const n = typeof v === "number" ? v : parseFloat(String(v ?? "").replace(/[^0-9.-]/g, ""));
  return isNaN(n) ? null : n;
};
export const cash = (v: unknown) => (typeof v === "number" ? "$" + exact.format(v) : String(v ?? ""));
export const safeHref = (u?: string | null) => (u && /^https?:\/\//i.test(u) ? u : undefined);

export const gradeOf = (s: number) => (s >= 85 ? "A+" : s >= 75 ? "A" : s >= 62 ? "B" : s >= 50 ? "C" : s >= 35 ? "D" : "F");
export type Tone = "ok" | "warn" | "bad" | "info" | "accent" | "neutral";
export const gradeTone = (g: string): Tone => (({ "A+": "ok", A: "ok", B: "info", C: "warn" }) as Record<string, Tone>)[g] ?? "bad";

// Bonus points beside the score (not part of it): the name is also taken in the major extensions.
/** Bonus points beside the score, 12 at most. The same table as dropcatch/tldcount.py. */
const BONUS: Record<string, number> = { com: 6, ai: 6, io: 6, net: 5, org: 5, app: 5, co: 5, info: 4, biz: 4, us: 4, de: 4, uk: 4, shop: 4, online: 4 };
export function tldBonus(r: any): number | null {
  const list = Array.isArray(r.all_list) ? r.all_list : r.tld_list;
  return Array.isArray(list) ? Math.min(12, list.reduce((a: number, t: string) => a + (BONUS[t] ?? 0), 0)) : null;
}

export function saveCsv(file: string, head: string[], rows: unknown[][]) {
  const text = [head, ...rows].map((r) => r.map((v) => `"${String(v ?? "").replace(/"/g, '""')}"`).join(",")).join("\n");
  saveFile(file, text, "text/csv");
}
export const csvOf = (file: string, cols: string[], rows: any[]) => saveCsv(file, cols, rows.map((r) => cols.map((c) => r[c])));

export const fileB64 = (f: File) => new Promise<string>((ok, no) => {
  const r = new FileReader();
  r.onload = () => ok(String(r.result).split(",", 2)[1] ?? "");
  r.onerror = () => no(new Error("The file could not be read"));
  r.readAsDataURL(f);
});

export const STATUS: Record<string, [string, Tone]> = {
  available: ["Free now", "ok"], secured: ["Registered", "ok"], caught: ["Caught", "ok"], rising: ["Rising", "ok"],
  registering: ["Registering", "accent"], running: ["Running", "accent"], armed: ["Armed", "accent"],
  "for sale": ["For sale", "info"], auction: ["In auction", "info"], expired: ["Expired (grace)", "info"], grace: ["Expired (grace)", "info"], redemption: ["Redemption", "info"],
  pending_delete: ["Pending delete", "warn"], needs_attention: ["Needs attention", "warn"], rate_limited: ["Rate limited", "warn"],
  alert: ["Alert", "bad"], falling: ["Falling", "bad"], lost: ["Lost", "bad"], missed: ["Missed", "bad"], error: ["Error", "bad"], timeout: ["Timeout", "bad"],
  bo_placed: ["Waiting", "info"], bo_caught: ["Caught by service", "warn"], bo_won: ["Won", "ok"], bo_lost: ["Lost", "bad"], bo_free: ["Still free", "info"], bo_cancelled: ["Cancelled", "neutral"],
  owned: ["Owned", "ok"], sold: ["Sold", "accent"], gone: ["Let go", "neutral"], free: ["Still free", "info"], kept: ["Renewed by owner", "neutral"], ours: ["Yours", "ok"], checking: ["Checking", "neutral"],
  offer_open: ["Needs an answer", "warn"], offer_answered: ["You answered", "info"], offer_accepted: ["Agreed", "ok"], offer_paid: ["Paid", "ok"], offer_transferred: ["Handed over", "ok"], practiced: ["Practised", "accent"], offer_declined: ["Declined", "neutral"], offer_gone: ["Went quiet", "neutral"],
  active: ["Taken", "neutral"], taken: ["Taken", "neutral"], queued: ["Queued", "neutral"], paused: ["Paused", "neutral"], "not checked": ["Not checked", "neutral"],
};
export const statusOf = (s?: string | null): [string, Tone] => {
  const k = String(s ?? "unknown"), t = k.replace(/_/g, " ");
  return STATUS[k] ?? [t.charAt(0).toUpperCase() + t.slice(1), "neutral"];
};
export const DROPPING = ["expired", "redemption", "pending_delete"];
export const CLOSED = ["secured", "lost", "needs_attention"];

/** The clipboard API needs https or localhost; a console opened over plain http (a VPS on your network) copies the old way. */
export async function copyText(text: string) {
  if (navigator.clipboard) return navigator.clipboard.writeText(text);
  const t = Object.assign(document.createElement("textarea"), { value: text, style: "position:fixed;opacity:0" });
  document.body.append(t); t.select();
  const ok = document.execCommand("copy"); t.remove();
  if (!ok) throw new Error("Copying was blocked by the browser");
}
/** No movement asked for in Windows, or nobody is looking. */
export const calm = () => document.hidden || matchMedia("(prefers-reduced-motion: reduce)").matches;
/** "Tomorrow", "Thu 24 Dec": a deletion day, in UTC like the registry. */
export const dropDay = (d: string) => { const n = Math.round((Date.parse(d) - Date.parse(new Date().toISOString().slice(0, 10))) / 864e5); return n === 0 ? "Today" : n === 1 ? "Tomorrow" : weekDay(new Date(d)).replace(",", ""); };
/** An ISO time in UTC, whatever way the list wrote it. */
export const utcMs = (iso?: string | null) => (iso ? Date.parse(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : iso.replace(" ", "T") + "Z") : NaN);
export const longDay = (at: string) => { const D = 864e5, days = Math.floor(Date.parse(at) / D) - Math.floor(Date.now() / D); return days <= 0 ? "today" : days === 1 ? "tomorrow" : `on ${shortDay(new Date(at))}`; };
/** NameHot's own page about a sale: its rules ask for this link wherever one of its sales is shown. */
export const hotPage = (domain: string) => `https://namehot.com/sale/${encodeURIComponent(domain)}`;
/** What NameHot says of a price. "reported": told by the seller or someone else. "seen": the last bid it saw in an auction. */
export const HOW_SURE: Record<string, string> = { reported: "reported sale", seen: "last price seen", confirmed: "confirmed sale" };
export const usd = (v?: number | null) => (v == null ? "–" : `$${dollars.format(v)}`);
/** Does a status fit a filter that may name several ("taken,expired")? */
export const inSt = (st: string, status: string) => !st || st.split(",").includes(status);
/** Saves something made in the page as a file in the downloads. */
export function saveFile(file: string, data: BlobPart, type: string) {
  const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([data], { type })); a.download = file; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 10_000);
}
