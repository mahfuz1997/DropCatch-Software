import { ANY_ESTIMATE, forgetPrices, PriceSheet } from "@/ui/price";
import { ThemesHost } from "@/ui/themes";
import { useQueryClient } from "@tanstack/react-query";
import { Activity, BellRing, BookOpenText, BriefcaseBusiness, CalendarClock, CalendarDays, CalendarRange, CaseSensitive, Check, CircleUserRound, ClipboardList, FileSpreadsheet, Filter, Globe, FlaskConical, Gauge, Hourglass, KeyRound, ListChecks, LogOut, MapPin, Menu, MessageSquareText, Moon, OctagonX, Palette as Palette2, Search, SearchCheck, Server, Settings, ShieldCheck, ShoppingCart, SlidersHorizontal, Sparkles, Sun, Star, Sunrise, Tag as TagIcon, Trophy, Zap } from "lucide-react";
import { Command } from "cmdk";
import { AnimatePresence, motion } from "motion/react";
import { Dialog } from "radix-ui";
import { type ReactNode, useEffect, useLayoutEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Link, useLocation } from "wouter";
import { api, ask as asked, useData } from "@/lib/api";
import { applyTheme, COLOURS, openScore, toggleTheme, usePrefs, useSession, useUi } from "@/lib/store";
import { THEMES } from "@/lib/themes";
import { cn } from "@/lib/util";
import { Button, Kbd, PopClose, Popover, Slide, type Spot, spring, Tip } from "@/ui/controls";
import { useNow } from "@/ui/rail";
import { CaughtHost, useCatches } from "@/fx/caught";
import { useLabels } from "@/ui/list";
import { ScoreSheet } from "@/ui/score-sheet";
import { CompareHost } from "@/ui/compare";
import { registerNames } from "@/lib/buy";
import { RegisterHost } from "@/ui/register-window";
import { loadStars } from "@/ui/star";
import { stopBuying } from "@/ui/spending";
import { ReportBar } from "@/ui/reports";
import { UpdateHost, UpdatePill } from "@/ui/update";

type Item = { to: string; label: string; icon: typeof Zap; badge?: (s: any) => number; live?: (s: any) => boolean };
const NAV: [string, Item[]][] = [
  ["", [{ to: "/", label: "Today", icon: Sunrise }]],
  ["Find names", [
    { to: "/drops", label: "Daily drops", icon: CalendarDays },
    { to: "/closeouts", label: "Expired closeouts", icon: TagIcon },
    { to: "/geo", label: "City + service", icon: MapPin },
    { to: "/words", label: "Dictionary words", icon: BookOpenText },
    { to: "/short", label: "Short names", icon: CaseSensitive },
    { to: "/brands", label: "Brand names", icon: Sparkles },
    { to: "/livetwins", label: "Live Twins", icon: Globe },
    { to: "/filters", label: "My filters", icon: Filter },
    { to: "/shortlist", label: "Shortlist", icon: Star }]],
  ["Catch them", [
    { to: "/plan", label: "Day plan", icon: ClipboardList },
    { to: "/watch", label: "Auto-register", icon: ShieldCheck, badge: (s) => s.watches.available + s.watches.registering },
    { to: "/schedule", label: "Scheduled windows", icon: CalendarClock, badge: (s) => s.schedules.running + s.schedules.armed + s.schedules.queued, live: (s) => s.schedules.running > 0 },
    { to: "/race", label: "Manual race", icon: Zap, live: (s) => s.races_running > 0 },
    { to: "/backorders", label: "Backorders", icon: Hourglass, badge: (s) => s.backorders },
    { to: "/decisions", label: "Decisions", icon: ListChecks }]],
  ["Research", [
    { to: "/score", label: "Domain scoring", icon: Gauge },
    { to: "/rules", label: "Scoring rules", icon: SlidersHorizontal },
    { to: "/check", label: "Availability checker", icon: SearchCheck },
    { to: "/sales", label: "Sales reports", icon: FileSpreadsheet, badge: (s) => s.reports.days.length },
    { to: "/prices", label: "Price alerts", icon: BellRing, badge: (s) => s.alerts_24h }]],
  ["Your names", [
    { to: "/portfolio", label: "Portfolio", icon: BriefcaseBusiness, badge: (s) => s.renewals },
    { to: "/offers", label: "Offers", icon: MessageSquareText, badge: (s) => s.offers },
    { to: "/calendar", label: "Calendar", icon: CalendarRange },
    { to: "/results", label: "Results", icon: Trophy }]],
  ["Setup", [
    { to: "/accounts", label: "Registrar accounts", icon: KeyRound },
    { to: "/server", label: "My server", icon: Server },
    { to: "/settings", label: "Settings", icon: Settings }]],
];
export const PAGES = NAV.flatMap(([, i]) => i);
export const useSummary = () => useData("/api/summary", 2000);

export const Mark = ({ className }: { className?: string }) => (
  <svg viewBox="0 0 32 32" className={cn("size-9 shrink-0", className)} aria-hidden>
    <defs><linearGradient id="mark" x2="1" y2="1"><stop stopColor="var(--accent)" /><stop offset="1" stopColor="var(--g2)" /></linearGradient></defs>
    <rect width="32" height="32" rx="10" fill="url(#mark)" />
    <circle cx="16" cy="10.5" r="3.6" fill="#fff" />
    <path d="M7.5 15.5a8.5 8.5 0 0 0 17 0" fill="none" stroke="#fff" strokeWidth="3" strokeLinecap="round" />
  </svg>
);
/** `on`: it stands on the chosen tab, which has the colour of the letters. A theme says --dot and --dot-on where its own colour could hardly be seen there. */
const Live = ({ on }: { on?: boolean }) => <span className={cn("relative size-2 shrink-0 rounded-full", on ? "bg-(--dot-on,var(--g2))" : "bg-(--dot,var(--g2))")}><span className="absolute inset-0 animate-[ping-soft_1.8s_ease-out_infinite] rounded-full bg-inherit" /></span>;
const Count = ({ n }: { n: number }) => <span className="num shrink-0 rounded-full bg-(--g2) px-1.5 text-2xs leading-4.5 font-bold text-white">{n}</span>;

/** The five groups in one pill, and the pages of the open group under it. */
function TopNav() {
  const [at] = useLocation(), { data: s } = useSummary(), last = useRef<Record<string, string>>({}), was = useRef<Spot | null>(null);
  const open = NAV.find(([, items]) => items.some((i) => i.to === at)) ?? NAV[0];
  if (open) last.current[open[0]] = at;
  return (
    <nav aria-label="Pages" className="hidden flex-col items-center lg:flex">
      <div data-bar className="t-nav flex rounded-full border border-line bg-panel p-1.5 shadow-panel">
        {NAV.map(([head, items]) => {
          const on = head === open[0], n = s ? items.reduce((t, i) => t + (i.badge?.(s) || 0), 0) : 0, live = s && items.some((i) => i.live?.(s));
          return (
            <Link key={head} href={last.current[head] ?? items[0].to} aria-current={on ? "true" : undefined} className={cn("relative flex h-10 items-center gap-2 rounded-full px-2.5 text-[0.9375rem] xl:px-3.5 font-medium whitespace-nowrap transition-colors duration-200 2xl:px-5", on ? "text-bg" : "text-ink-2 hover:text-ink")}>
              {on && <Slide was={was} className="absolute inset-0 rounded-full bg-ink" />}
              <span className="relative">{head || "Today"}</span><span className="relative flex empty:hidden">{live ? <Live on={on} /> : n ? <Count n={n} /> : null}</span>
            </Link>);
        })}
      </div>
    </nav>
  );
}
function SubNav() {
  const [at] = useLocation(), { data: s } = useSummary(), open = NAV.find(([, items]) => items.some((i) => i.to === at)), was = useRef<Spot | null>(null);
  if (!open || open[1].length < 2) return null;
  return (
    <div key={open[0]} data-bar className="t-sub hidden shrink-0 justify-center gap-1 pb-1 lg:flex">
      {open[1].map(({ to, label, badge, live }, i) => {
        const on = to === at, n = s && badge?.(s), hot = s && live?.(s);
        return (
          <motion.span key={to} initial={{ opacity: 0, y: -8 }} animate={{ opacity: 1, y: 0 }} transition={{ ...spring, delay: i * 0.03 }}>
            <Link href={to} aria-current={on ? "page" : undefined} className={cn("relative flex h-8 items-center gap-2 px-3.5 font-medium transition-colors", on ? "text-ink" : "text-ink-3 hover:text-ink")}>
              {label}{hot ? <Live /> : n ? <Count n={n} /> : null}
              {on && <Slide was={was} bar={open[0]} className="absolute inset-x-3.5 bottom-0 h-0.75 rounded-full bg-[image:var(--grad)]" />}
            </Link>
          </motion.span>);
      })}
    </div>
  );
}
/** The same pages as a list, for narrow windows. */
function SideNav({ onGo }: { onGo: () => void }) {
  const [at] = useLocation(), { data: s } = useSummary();
  return (
    <nav className="flex-1 overflow-y-auto px-3 pb-4" aria-label="Pages">
      {NAV.map(([head, items]) => (
        <div key={head} className="mt-4 first:mt-0">
          {head && <div className="mb-1 px-3.5 text-[0.8125rem] text-ink-3">{head}</div>}
          {items.map(({ to, label, icon: Icon, badge, live }) => {
            const on = at === to, n = s && badge?.(s);
            return <Link key={to} href={to} onClick={onGo} aria-current={on ? "page" : undefined} aria-label={label} className={cn("flex h-11 items-center gap-3 rounded-full px-3.5 font-medium", on ? "bg-ink text-bg" : "text-ink-2 hover:bg-hover hover:text-ink")}><Icon className="size-4.5" /><span className="flex-1">{label}</span>{s && live?.(s) ? <Live on={on} /> : n ? <Count n={n} /> : null}</Link>;
          })}
        </div>))}
    </nav>
  );
}

function Clock({ tight }: { tight: boolean }) {
  const { data: s } = useSummary(), c = s?.clock, off = c?.offset ?? 0, t = new Date(useNow(5000) + off * 1000).toISOString();
  return <Tip text={`${t.slice(0, 10)}, all drop times are UTC. ${c?.ok ? `Checked against internet ${c.source}: this PC is ${Math.abs(off).toFixed(2)} s ${off >= 0 ? "behind" : "ahead"}, and DropCatch corrects for it.` : "Not yet checked against internet time."}`} side="bottom"><span className={cn("t-time num hidden h-10 cursor-default items-center gap-1 rounded-full border border-line px-4 text-ink-2", tight ? "2xl:flex" : "xl:flex")}><b className="font-semibold text-ink">{t.slice(11, 16)}</b> UTC</span></Tip>;
}
function Appearance() {
  const { accent, theme, look, set } = usePrefs(), { data: s } = useSummary(), stopped = s?.spending.stopped;
  return (
    <Popover align="end" className="w-80" trigger={<Button variant="ghost" size="icon" aria-label="Account and appearance"><CircleUserRound className="size-4.5" /></Button>}>
      <div className="text-xs text-ink-3">Signed in as <b className="text-ink">{useSession((s) => s.user)}</b></div>
      <PopClose asChild><Button className="mt-4 w-full justify-between" onClick={() => useUi.getState().set({ themes: true })}><span className="flex items-center gap-2"><Palette2 className="size-4" />Themes</span><span className="font-medium text-ink-2">{look === "original" ? "Original" : THEMES.find(([id]) => id === look)?.[1]}</span></Button></PopClose>
      {look === "original" && <div data-original><div className="mt-4 mb-2 font-medium">Colours</div>
      <div className="grid grid-cols-3 gap-2">{Object.entries(COLOURS).map(([k, [name, a, b, c, pop]]) => (
        <button key={k} type="button" aria-label={`${name} colours`} aria-pressed={(COLOURS[accent] ? accent : "sunset") === k} onClick={() => { set({ accent: k }); applyTheme(); }} className="group text-left text-xs text-ink-2">
          <span className="relative block h-12 overflow-hidden rounded-xl transition-transform group-hover:scale-[1.04]" style={{ background: `linear-gradient(135deg, ${a}, ${b} 60%, ${c})` }}><i className="absolute right-1.5 bottom-1.5 size-3.5 rounded-[5px]" style={{ background: pop }} />{(COLOURS[accent] ? accent : "sunset") === k && <Check className="absolute top-1.5 left-1.5 size-4 text-white" strokeWidth={3} />}</span>{name}</button>))}</div>
      <label className="mt-4 flex items-center gap-2 text-ink-2"><input type="checkbox" className="accent-[var(--accent)]" checked={theme === "system"} onChange={(e) => { set({ theme: e.target.checked ? "system" : document.documentElement.classList.contains("dark") ? "dark" : "light" }); applyTheme(); }} />Follow Windows' light or dark mode</label></div>}
      <PopClose asChild><Button variant={stopped ? "plain" : "danger"} className="mt-4 w-full" onClick={() => stopBuying(!stopped)}><OctagonX className="size-4" />{stopped ? "Resume buying" : "Stop all buying"}</Button></PopClose>
      <PopClose asChild><Button variant="ghost" className="mt-1 w-full justify-start px-2" onClick={async () => { await api("/api/auth/logout", { method: "POST" }); forgetPrices(); useSession.getState().setUser(null); }}><LogOut className="size-4" />Log out</Button></PopClose>
      <div className="mt-2 border-t border-line pt-3 text-xs text-ink-3">DropCatch {useSession((s) => s.version)}</div>
    </Popover>
  );
}

/** Where a found name can be shown, by the list it is on. The others open their score. */
const PLACE: Record<string, string> = { Portfolio: "/portfolio", "Auto-register": "/watch", Shortlist: "/shortlist", Offers: "/offers" };
const SETTINGS: [string, string][] = [["Updates", "new version install"], ["Spending limits", "money budget day month"], ["Never buy by itself", "avoid adult gambling blocklist phishing"], ["Daily lists", "download refresh hour"], ["Backups", "copy restore"], ["Trademark check", "EUIPO brand"], ["Registrant contact", "address phone whois"], ["Alerts", "notify quiet hours night weekly summary"], ["Email", "smtp gmail"], ["Telegram", "bot chat"], ["Marketplace keys", "sedo godaddy api"], ["Automatic drop windows", "interval race accounts boost pace"], ["Lists and hints", "taste setup guide"]];
/** Scrolls to a part of Settings once the page is there. */
function showSection(label: string, tries = 40) {
  const h = [...document.querySelectorAll("#main h2")].find((x) => x.textContent === label);
  if (h) { h.scrollIntoView({ block: "start", behavior: "smooth" }); return; }
  if (tries) setTimeout(() => showSection(label, tries - 1), 50);
}
const DOMAIN = /^[^\s.]+(\.[^\s.]+)+$/;
function Palette() {
  const look = usePrefs((s) => s.look), open = useUi((s) => s.palette), set = useUi((s) => s.set), [, go] = useLocation(), [q, setQ] = useState("");
  const close = () => { set({ palette: false }); setQ(""); };
  const pick = (fn: () => unknown) => async () => { close(); try { await fn(); } catch (e) { toast.error((e as Error).message); } };
  const start = (path: string, to: string, msg: string, body?: unknown) => pick(async () => { await api(path, { method: "POST", body }); toast(msg); go(to); });
  const [found, setFound] = useState<any[]>([]), ask = q.trim();
  useEffect(() => {
    if (ask.length < 2) { setFound([]); return; }
    let on = true;
    const t = setTimeout(() => api<any[]>(`/api/search?q=${encodeURIComponent(ask)}`).then((r) => on && setFound(r), () => {}), 120);
    return () => { on = false; clearTimeout(t); };
  }, [ask]);
  const name = DOMAIN.test(q.trim()) ? q.trim().toLowerCase() : "";
  const row = "flex h-11 cursor-pointer items-center gap-3 rounded-[0.875rem] px-3.5 data-[selected=true]:bg-hover [&_svg]:size-4 [&_svg]:text-ink-3 data-[selected=true]:[&_svg]:text-accent-text";
  const group = "[&_[cmdk-group-heading]]:px-3 [&_[cmdk-group-heading]]:pt-3 [&_[cmdk-group-heading]]:pb-1 [&_[cmdk-group-heading]]:text-xs [&_[cmdk-group-heading]]:text-ink-3";
  const mine = found.filter((r) => r.in.some((w: string) => w !== "Scored")), scored = found.filter((r) => !mine.includes(r)).slice(0, 6);
  const themes = <Command.Item value="Themes: change the look and colours" className={row} onSelect={pick(() => set({ themes: true }))}><Palette2 />Themes</Command.Item>;
  const hits = (heading: string, list: any[]) => list.length > 0 && <Command.Group heading={heading} forceMount className={group}>{list.map((r) => <Command.Item forceMount key={r.domain} value={`found ${r.domain}`} className={row} onSelect={pick(() => { const to = r.in.map((w: string) => PLACE[w]).find(Boolean); if (!to) return openScore(r.domain); usePrefs.getState().set({ filters: { ...usePrefs.getState().filters, [to.slice(1)]: { ...usePrefs.getState().filters[to.slice(1)], q: r.domain, st: "", tab: "stars", ...ANY_ESTIMATE } } }); go(to); })}><Gauge /><span className="min-w-0 flex-1 truncate">{r.domain}</span><span className="text-xs text-ink-3">{r.in.join(", ")}</span><b className="num w-7 text-right font-semibold">{r.score ?? ""}</b></Command.Item>)}</Command.Group>;
  return (
    <Dialog.Root open={open} onOpenChange={(o) => (o ? set({ palette: true }) : close())}>
      <Dialog.Portal>
        <Dialog.Overlay className="a-overlay fixed inset-0 z-[60] bg-black/45" />
        <Dialog.Content aria-describedby={undefined} className="a-dialog fixed top-[34%] left-1/2 z-[61] w-[min(38rem,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2 overflow-hidden rounded-[1.75rem] border border-line-strong bg-raised shadow-pop outline-none">
          <Dialog.Title className="sr-only">Search and commands</Dialog.Title>
          <Command loop>
            <div className="flex items-center gap-3 border-b border-line px-6"><Search className="size-5 text-ink-3" /><Command.Input value={q} onValueChange={setQ} placeholder="Find a name, page or setting" className="h-16 flex-1 bg-transparent text-lg outline-none placeholder:text-ink-3" /><Kbd>Esc</Kbd></div>
            <Command.List className="max-h-[22rem] overflow-y-auto p-2">
              <Command.Empty className="px-3 py-8 text-center text-ink-3">Nothing matches. Type a full name such as example.com to look it up.</Command.Empty>
              {name && <Command.Group heading={name} forceMount className={group}>
                <Command.Item forceMount value={`${name} registry`} className={row} onSelect={pick(() => { set({ lookup: name }); go("/check"); })}><SearchCheck />Ask the registry about it</Command.Item>
                <Command.Item forceMount value={`${name} score`} className={row} onSelect={pick(() => openScore(name))}><Gauge />Score it</Command.Item>
                <Command.Item forceMount value={`${name} watch`} className={row} onSelect={pick(() => { set({ watchNames: name }); go("/watch"); })}><ShieldCheck />Watch it</Command.Item>
                <Command.Item forceMount value={`${name} register`} className={row} onSelect={pick(() => registerNames([{ domain: name }]))}><ShoppingCart />Register it, if it is free</Command.Item>
              </Command.Group>}
              {hits("Your names", mine)}
              <Command.Group heading="Pages" className={group}>{PAGES.map(({ to, label, icon: I }) => <Command.Item key={to} value={label} className={row} onSelect={pick(() => go(to))}><I />{label}</Command.Item>)}</Command.Group>
              {ask.length > 1 && <Command.Group heading="Settings" className={group}>{themes}{SETTINGS.map(([label, more]) => <Command.Item key={label} value={`${label} ${more} settings`} className={row} onSelect={pick(() => { go("/settings"); showSection(label); })}><Settings />{label}</Command.Item>)}</Command.Group>}
              <Command.Group heading="Actions" className={group}>
                <Command.Item className={row} onSelect={start("/api/drops/run", "/drops", "Downloading today's drop lists…")}><Activity />Run daily drops now</Command.Item>
                <Command.Item className={row} onSelect={start("/api/closeouts/run", "/closeouts", "Loading GoDaddy closeouts…", { source: "godaddy" })}><Activity />Load GoDaddy closeouts now</Command.Item>
                <Command.Item className={row} onSelect={start("/api/geo/find", "/geo", "Scanning today's lists…")}><Activity />Scan for city + service names</Command.Item>
                <Command.Item className={row} onSelect={start("/api/words/find", "/words", "Scanning today's lists…")}><Activity />Scan for dictionary words</Command.Item>
                <Command.Item className={row} onSelect={start("/api/short/find", "/short", "Scanning today's lists…")}><Activity />Scan for short names</Command.Item>
                <Command.Item className={row} onSelect={start("/api/brands/find", "/brands", "Scanning today's lists…")}><Activity />Scan for brand names</Command.Item>
                {ask.length < 2 && themes}
                {look === "original" && <Command.Item data-original className={row} onSelect={pick(() => toggleTheme())}><Sun />Switch light / dark</Command.Item>}
              </Command.Group>
              {hits("Scored before", scored)}
            </Command.List>
          </Command>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

/** The top section always fits its window, in every theme and with every button it can show. What gives way, step by step
 * and only as far as needed, is in index.css (data-fit). Measured as laid out: a button that is still growing counts in full. */
function useFit() {
  const top = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    const head = top.current!, [logo, menu, tools] = [".t-logo", ".t-nav", ".t-tools"].map((q) => head.querySelector<HTMLElement>(q)!);
    type Box = { left: number; right: number; top: number; bottom: number };
    const clear = (a: Box, b: Box) => a.right + 6 <= b.left || b.right + 6 <= a.left || a.bottom <= b.top || b.bottom <= a.top;
    const fit = () => {
      for (let n = 0; n < 7; n++) {
        head.dataset.fit = "123456".slice(0, n);
        const l = logo.getBoundingClientRect(), m = menu.getBoundingClientRect(), t = tools.getBoundingClientRect();
        const wide = [...tools.children].reduce((w, e) => w + ((e as HTMLElement).offsetWidth || -6) + 6, -6);
        const r = { left: t.right - wide, right: t.right, top: t.top, bottom: t.bottom };
        if (clear(l, r) && (!m.width || (clear(l, m) && clear(m, r)))) return;
      }
    };
    // Measuring makes the browser lay out the whole page at once, so not when only a digit or the mark of the open page moved
    const looks = () => `${tools.childElementCount} ${head.textContent!.replace(/\d/g, "0")}`;
    let was = looks();
    const size = new ResizeObserver(fit), inside = new MutationObserver(() => { const now = looks(); if (now !== was) { was = now; fit(); } }), off = usePrefs.subscribe((s, o) => { if (s.look !== o.look) fit(); });
    size.observe(head); inside.observe(head, { childList: true, characterData: true, subtree: true }); document.fonts.addEventListener("loadingdone", fit); fit();
    return () => { size.disconnect(); inside.disconnect(); off(); document.fonts.removeEventListener("loadingdone", fit); };
  }, []);
  return top;
}

export function Shell({ children }: { children: ReactNode }) {
  const [at] = useLocation(), ui = useUi(), look = usePrefs((p) => p.look), { data: s } = useSummary(), qc = useQueryClient();
  const page = PAGES.find((p) => p.to === at), top = useFit();
  useCatches(s, useLabels());
  useEffect(() => { loadStars().catch(() => {}); }, []);
  useEffect(() => { document.title = page ? `${page.label} · DropCatch` : "DropCatch"; }, [page]);
  useEffect(() => { // Load the big lists in the background, so the first visit to each page is instant.
    const t = setTimeout(async () => { for (const p of ["drops", "closeouts", "geo", "words"]) await qc.prefetchQuery({ ...asked(`/api/${p}?rows=true`), staleTime: 60_000 }); }, 900);
    return () => clearTimeout(t);
  }, [qc]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); useUi.getState().set({ palette: !useUi.getState().palette }); return; }
      if (e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey && !/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName ?? "")) {
        const box = document.querySelector<HTMLInputElement>("main [data-search]");
        if (box) { e.preventDefault(); box.focus(); box.select(); }
      }
    };
    addEventListener("keydown", key);
    return () => removeEventListener("keydown", key);
  }, []);
  return (
    <div className="t-shell glow flex h-full flex-col">
      <Dialog.Root open={ui.nav} onOpenChange={(nav) => ui.set({ nav })}>
        <Dialog.Portal><Dialog.Overlay className="a-overlay fixed inset-0 z-40 bg-black/50" />
          <Dialog.Content aria-describedby={undefined} className="a-nav fixed inset-y-0 left-0 z-50 flex w-72 flex-col border-r border-line bg-panel outline-none">
            <Dialog.Title className="flex h-18 items-center gap-2.5 px-5 text-lg font-semibold tracking-tight"><Mark />DropCatch</Dialog.Title><SideNav onGo={() => ui.set({ nav: false })} />
          </Dialog.Content></Dialog.Portal>
      </Dialog.Root>
      <header ref={top} data-fit="" className="t-head grid h-20 shrink-0 grid-cols-[1fr_auto] items-center gap-4 px-4 sm:px-6 lg:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] xl:px-10 frameless:pr-38 frameless:sm:pr-40 frameless:xl:pr-44 frameless:select-none frameless:lg:grid-cols-[auto_minmax(0,1fr)_auto]">
        <div className="flex min-w-0 items-center gap-2.5">
          <Button variant="ghost" size="icon" className="t-menu -ml-1 lg:hidden" aria-label="Menu" onClick={() => ui.set({ nav: true })}><Menu className="size-5" /></Button>
          <Link href="/" className="t-logo flex items-center gap-2.5" aria-label="DropCatch, go to Today"><Mark /><span className="t-name text-xl font-semibold tracking-[-0.03em] max-sm:hidden max-xl:lg:hidden">DropCatch</span></Link>
        </div>
        <TopNav />
        <div className="t-tools flex items-center justify-end gap-1.5">
          <AnimatePresence>{!!s?.active_runs && <motion.span initial={{ opacity: 0, scale: 0.8 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0, scale: 0.8 }} transition={spring} title={`${s.active_runs} running now`} className="tile-grad num flex h-10 items-center gap-1.5 rounded-full px-3.5 text-[0.8125rem] font-semibold whitespace-nowrap"><Zap className="size-3.5 fill-current" />{s.active_runs}<span className="t-word max-2xl:hidden">running</span></motion.span>}</AnimatePresence>
          <button type="button" aria-label="Look up a domain or jump to a page" onClick={() => ui.set({ palette: true })} className="flex h-10 items-center gap-2 rounded-full border border-line px-3.5 text-ink-2 transition-colors hover:border-line-strong hover:text-ink"><Search className="size-4" /><span className="t-word max-2xl:hidden">Search</span><Kbd className="t-word whitespace-nowrap max-2xl:hidden">Ctrl K</Kbd></button>
          {s?.practice && <Tip text="Practice mode: DropCatch buys nothing by itself." side="bottom"><Link href="/decisions" onClick={() => { const p = usePrefs.getState(); p.set({ filters: { ...p.filters, decisions: { ...p.filters.decisions, tab: "practice" } } }); }} aria-label="Practice mode is on" className="flex h-10 items-center gap-2 rounded-full bg-accent/14 px-3.5 font-medium whitespace-nowrap text-accent-text"><FlaskConical className="size-4" /><span className="t-word max-2xl:hidden">Practice</span></Link></Tip>}
          {s?.spending.stopped && <Tip text="All buying is stopped. Press to resume." side="bottom"><span><Button size="sm" variant="danger" aria-label="Resume buying" className="t-wordy h-10 max-2xl:w-10 max-2xl:px-0" onClick={() => stopBuying(false)}><OctagonX className="size-4" /><span className="t-word max-2xl:hidden">Resume buying</span></Button></span></Tip>}
          <UpdatePill u={s?.update} />
          <Clock tight={!!s?.spending.stopped} />
          {look === "original" && <Button data-original variant="ghost" size="icon" aria-label="Switch light or dark" onClick={(e) => { const b = e.currentTarget.getBoundingClientRect(); toggleTheme({ x: b.x + b.width / 2, y: b.y + b.height / 2 }); }}><Moon className="size-4.5 dark:hidden" /><Sun className="hidden size-4.5 dark:block" /></Button>}
          <Appearance />
        </div>
      </header>
      <SubNav />
      <ReportBar r={s?.reports} />
      <main className="relative min-h-0 flex-1 overflow-x-hidden overflow-y-auto" id="main">
        <div key={at} className={cn(at === "/" && "t-today", "page mx-auto flex min-h-full max-w-[110rem] flex-col gap-4 px-4 pt-2 pb-6 sm:px-6 xl:px-10")}>{children}</div>
      </main>
      <ScoreSheet />
      <PriceSheet />
      <CompareHost />
      <RegisterHost />
      <UpdateHost />
      <CaughtHost />
      <ThemesHost />
      <Palette />
    </div>
  );
}

export function PageHead({ title, sub, children }: { title: string; sub?: ReactNode; children?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3 pt-1 pb-1">
      <div className="t-said min-w-0"><h1 className="t-title text-[2.5rem] leading-[1.1] font-[650] tracking-[-0.05em]">{title}</h1>{sub && <div className="mt-1 max-w-[90ch] text-ink-2">{sub}</div>}</div>
      {children && <div className="t-acts flex flex-wrap items-center gap-2">{children}</div>}
    </div>
  );
}
