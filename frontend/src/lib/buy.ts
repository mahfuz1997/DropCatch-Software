import { toast } from "sonner";
import { create } from "zustand";
import { celebrate, hush } from "@/fx/caught";
import { api, refresh } from "./api";
import { restate } from "./lists";
import { day, int, statusOf } from "./util";

/** Buying names by hand, one or several, from whatever list. What is in here is shown by ui/register-window.tsx. It is kept
 *  apart from that window: the orders go on when you close it, and other names can be bought meanwhile. */
const MOST = 50, AT_ONCE = 3; // names in one go; questions, or orders, under way at the same time

/** `on`: ticked. `q`: what the account and the registry say, once they have. `sure`: you were told about a trademark.
 *  `step` and `say`: what became of the order. `open`: nobody knows yet. `tries`: not yours, but DropCatch goes on by itself. */
export type Buy = { domain: string; on: boolean; touched?: boolean; sure?: boolean; q?: any; step?: "waits" | "ordered" | "yours" | "simulated" | "open" | "no"; say?: string; tries?: boolean };
/** The names of one press of Register. `left`: what is said about the others you had ticked. `stop`: why the rest isn't ordered. */
export type Lot = { id: number; phase: "pick" | "buy" | "over"; rows: Buy[]; account: string; left: string; stop: string | null; started?: () => void };
export const useBuy = create<{ open: boolean; id: number; lots: Lot[] }>(() => ({ open: false, id: 0, lots: [] }));
const lot = (id: number) => useBuy.getState().lots.find((l) => l.id === id)!;
const set = (id: number, p: Partial<Lot>) => useBuy.setState((s) => ({ lots: s.lots.map((l) => (l.id === id ? { ...l, ...p } : l)) }));
const put = (id: number, domain: string, p: Partial<Buy>) => set(id, { rows: lot(id).rows.map((r) => (r.domain === domain ? { ...r, ...p } : r)) });
const watched = (id: number) => { const s = useBuy.getState(); return s.open && s.id === id; };
/** `work` for each, a few at a time, in order. */
async function each<T>(list: T[], work: (x: T) => Promise<void>) {
  let next = 0;
  await Promise.all(Array.from({ length: Math.min(AT_ONCE, list.length) }, async () => { while (next < list.length) await work(list[next++]); }));
}

// ------------------------------------------------------------------ which names can be bought
const HELD: Record<string, string> = { secured: "yours", owned: "yours", taken: "taken", active: "taken", lost: "taken", expired: "later", grace: "later", redemption: "later", pending_delete: "later", "for sale": "sold", auction: "sold" };
/** What stands in the way of a name, by its row in a list. */
function held(r: any) {
  const s = r.state ?? r.status, at = day(r.drop_day || r.drop || r.drops), why = HELD[s] ?? (s === "available" ? undefined : ["closeout", "auction"].includes(r.kind) ? "sold" : r.kind === "expiring" ? "later" : undefined);
  return why === "later" && at && at <= new Date().toISOString().slice(0, 10) ? undefined : why; // its day has come: it may be free by now
}
/** Free as far as its list knows. Undefined: nobody has looked, so it is worth asking. */
export const isFree = (r: any) => (r.state ?? r.status) === "available" || (held(r) ? false : undefined);
/** The rows behind the ticked names. One that isn't in the list any more is only a name. */
export function ticked(names: Set<string>, rows: any[]): any[] {
  if (!names.size) return [];
  const by = new Map(rows.filter((r) => names.has(r.domain)).map((r) => [r.domain, r]));
  return [...names].filter((n) => n.includes(".")).map((domain) => by.get(domain) ?? { domain });
}
const SAY: [string, (n: number) => string][] = [["later", (n) => `${int(n)} not free yet`], ["taken", (n) => `${int(n)} taken`], ["sold", (n) => `${int(n)} for sale elsewhere`], ["yours", (n) => `${int(n)} yours already`]];
const sum = (rows: any[]) => SAY.map(([k, say]) => [rows.filter((r) => held(r) === k).length, say] as const).filter(([n]) => n).map(([n, say]) => say(n)).join(", ");
/** Can it be ordered, by what the account and the registry have just said? `one`: you look at this name alone, so it also
 *  can where only the account says no. */
export const canBuy = (q: any, one?: boolean) => !q.owned && (q.available !== false || (!!one && (q.state ?? "available") === "available"));

// ------------------------------------------------------------------ the window
/** Opens the window for these rows of a list. `started`: once you have pressed Register there, such as to take the ticks off. */
export function registerNames(list: any[], account = "auto", started?: () => void) {
  const rows = [...new Map(list.map((r) => [r.domain, r])).values()], may = rows.filter((r) => isFree(r) !== false);
  if (!may.length) {
    const one = rows.length === 1 && rows[0].domain, later = rows.some((r) => held(r) === "later") ? `Press Watch to be told when ${one ? "it is" : "they are"} free.` : "";
    toast(one ? { later: `${one} isn't free yet`, taken: `${one} is taken`, sold: `${one} is for sale elsewhere`, yours: `${one} is yours already` }[held(rows[0])!] : "None of these names is free now",
      { id: "none-free", description: [one ? "" : `${sum(rows)}.`, later].filter(Boolean).join(" ") || undefined });
    return;
  }
  if (may.length > 1) may.sort((a, b) => (b.score ?? 0) - (a.score ?? 0));
  const out = sum(rows), left = [may.length > MOST ? `The best ${MOST} of ${int(may.length)}: register the others after these.` : "", out && `Left out: ${out}.`].filter(Boolean).join(" ");
  const id = useBuy.getState().id + 1, fresh: Lot = { id, phase: "pick", account, left, stop: null, started, rows: may.slice(0, MOST).map((r) => ({ domain: r.domain, on: true })) };
  useBuy.setState((s) => ({ open: true, id, lots: [...s.lots.filter((l) => l.phase === "buy" || l.id > id - 5), fresh] }));
  void ask(id);
}
let turn = 0; // another account, other names, or the window closed: the answers to earlier questions don't count any more
/** What each name costs, and whether it is free. `keep`: what was said about the order stays. */
async function ask(id: number, keep?: boolean) {
  const mine = ++turn, { rows, account } = lot(id), many = rows.length > 1;
  set(id, { rows: rows.map((r) => ({ ...r, q: undefined, step: undefined, ...(!keep && { say: undefined }) })) });
  await each(rows, async ({ domain }) => {
    if (mine !== turn) return;
    const q = await api(`/api/quote/${encodeURIComponent(domain)}?registrar=${encodeURIComponent(account)}${many ? "&many=true" : ""}`).catch((e) => ({ twins: [], message: e.message }));
    if (mine !== turn) return;
    const r = lot(id).rows.find((x) => x.domain === domain)!;
    put(id, domain, { q, on: canBuy(q) && (r.touched ? r.on : !(many && (q.premium || q.trademark))) }); // these two are yours to decide
    restate({ [domain]: q.owned ? "secured" : q.state });
  });
}
export function payWith(id: number, account: string) { set(id, { account }); void ask(id); }
export const tick = (id: number, domain: string, on: boolean) => put(id, domain, { on, touched: true });
export const tickAll = (id: number, on: boolean) => set(id, { rows: lot(id).rows.map((r) => (r.q && !canBuy(r.q) ? r : { ...r, on, touched: true })) });
export const halt = (id: number) => set(id, { stop: "Not ordered: you pressed Stop" });
export function show(id: number) { toast.dismiss(`buy${id}`); useBuy.setState({ open: true, id }); }
export function close() {
  const { id } = useBuy.getState();
  useBuy.setState({ open: false });
  if (lot(id)?.phase === "buy") note(id); else turn++;
}
const undone = (r: Buy) => r.step === "waits" || r.step === "ordered", not = (r: Buy) => r.step === "no" || r.step === "open";
/** The orders go on while the window is closed. */
function note(id: number) {
  const go = lot(id).rows.filter((r) => r.step), done = go.filter((r) => !undone(r)).length;
  toast.loading(go.length === 1 ? `Registering ${go[0].domain}` : `Registering names: ${done} of ${go.length} done`, { id: `buy${id}`, duration: Infinity, action: { label: "Show", onClick: () => show(id) } });
}

// ------------------------------------------------------------------ the orders
export async function order(id: number) {
  const { phase, rows, account, started } = lot(id), many = rows.length > 1, go = rows.filter((r) => !many || r.on);
  if (phase === "buy" || !go.length) return;
  turn++;
  set(id, { phase: "buy", stop: null, rows: rows.map((r) => (go.includes(r) ? { ...r, step: "waits" as const, say: undefined, tries: undefined } : r)) });
  started?.();
  if (many) hush(go.map((r) => r.domain)); // told in the window, not one after the other over the whole screen
  await each(go, async ({ domain, q, sure }) => {
    const { stop } = lot(id);
    if (stop !== null) return put(id, domain, { step: "no", say: stop });
    put(id, domain, { step: "ordered" });
    const x: any = await api("/api/drops/register", { method: "POST", body: { domain, registrar: account, account: q?.registrar, price: q?.price, free: q?.available === true, sure: sure || !!q?.trademark } })
      .catch((e) => ({ ok: false, status: "unknown", message: e.message }));
    const fake = x.ok && x.status !== "secured", gone = !x.ok && !["available", "unknown"].includes(x.status);
    put(id, domain, x.ok ? { step: fake ? "simulated" : "yours", say: x.no_coupon || undefined } : { step: x.open ? "open" : "no", say: x.message || statusOf(x.status)[0], tries: x.tries, sure: sure || x.ask, ...(gone && { q: { twins: [], ...q, available: false, state: x.status } }) });
    restate({ [domain]: x.status });
    if (x.account && many) set(id, { stop: `Not ordered: ${x.label} refuses every order now` });
    if (many) { if (!watched(id)) note(id); return; }
    toast.dismiss(`buy${id}`);
    if (x.ok) { if (watched(id)) useBuy.setState({ open: false }); celebrate(domain, account, x.label, fake); if (x.no_coupon) toast.warning(`The coupon didn't count for ${domain}`, { description: x.no_coupon, duration: Infinity, closeButton: true }); }
    else if (!watched(id)) toast[x.open ? "message" : "error"](x.open ? `No answer yet for ${domain}` : `${domain} was not registered`, { description: x.message });
  });
  const got = lot(id).rows.filter((r) => r.step === "yours" || r.step === "simulated").length, open = lot(id).rows.filter((r) => r.step === "open").length;
  set(id, { phase: many || got ? "over" : "pick" });
  if (many) {
    hush(lot(id).rows.filter(not).map((r) => r.domain), true);
    if (!watched(id)) toast[got ? "success" : open ? "message" : "error"](`${got} of ${go.length} names registered${open ? `, ${open} without an answer yet` : ""}`, { id: `buy${id}`, duration: 10_000, action: { label: "Show", onClick: () => show(id) } });
  } else if (!got && watched(id) && !lot(id).rows[0].q) void ask(id, true);
  void refresh("/api/drops", "/api/geo", "/api/words", "/api/short", "/api/brands", "/api/shortlist", "/api/filters", "/api/livetwins", "/api/watches", "/api/summary", "/api/score/domain");
}
/** Those that weren't bought once more, with new prices. */
export const missed = (rows: Buy[]) => rows.filter((r) => not(r) && (!r.q || canBuy(r.q)));
export function again(id: number) {
  set(id, { phase: "pick", stop: null, left: "", started: undefined, rows: missed(lot(id).rows).map(({ domain, sure }) => ({ domain, sure, on: true, touched: true })) });
  void ask(id);
}

/** You are told when they are free. A name that DropCatch buys by itself already stays as it is. */
export async function watchNames(names: string[], registrar: string) {
  const { added } = await api("/api/watches", { method: "POST", body: { domains: names, every_min: 60, registrar, mode: "notify", auto_window: false, keep: true } }), had = names.length - added;
  const there = had > 0 && `${names.length === 1 ? names[0] : added ? int(had) : "These names"} ${had === 1 ? "is" : "are"} on Auto-register already`;
  if (!added) toast(there || "Nothing to watch");
  else toast.success(added === 1 ? `Watching ${names.length === 1 ? names[0] : "1 name"}. You'll be alerted when it drops.` : `Watching ${int(added)} names. You'll be alerted when they drop.`, { description: there || undefined });
}

// ------------------------------------------------------------------ money
const cents = (v: number) => v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
export const money = (v: number, currency?: string) => (currency && currency !== "USD" ? `${cents(v)} ${currency}` : `$${cents(v)}`);
/** The prices read so far together, each currency by itself. `about`: some are a guess. `none`: how many aren't told. */
export function total(rows: Buy[], what: "price" | "renewal") {
  const by: Record<string, number> = {};
  let about = false, none = 0;
  for (const { q } of rows) {
    if (!q) continue;
    if (q[what] == null) { none++; continue; }
    const c = what === "renewal" && q.renewal_usual ? "USD" : q.currency || "USD";
    by[c] = (by[c] ?? 0) + q[what]; about ||= what === "price" ? q.price_guess : q.renewal_usual;
  }
  return { text: Object.entries(by).map(([c, v]) => money(v, c)).join(" + "), about, none };
}
