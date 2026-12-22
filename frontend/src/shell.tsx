import { useQueryClient } from "@tanstack/react-query";
import { Activity, BellRing, BookOpenText, CalendarClock, CalendarDays, CircleUserRound, Gauge, KeyRound, LogOut, MapPin, Menu, Moon, PanelLeft, Search, SearchCheck, Settings, ShieldCheck, SlidersHorizontal, Sun, Sunrise, Tag as TagIcon, Zap } from "lucide-react";
import { Command } from "cmdk";
import { AnimatePresence, motion } from "motion/react";
import { Dialog } from "radix-ui";
import { type ReactNode, useEffect, useState } from "react";
import { toast } from "sonner";
import { Link, useLocation } from "wouter";
import { api, useData } from "@/lib/api";
import { ACCENTS, applyTheme, openScore, toggleTheme, usePrefs, useSession, useUi } from "@/lib/store";
import { cn } from "@/lib/util";
import { Button, Kbd, PopClose, Popover, spring, Tip } from "@/ui/controls";
import { useNow } from "@/ui/rail";
import { CaughtHost, useCatches } from "@/fx/caught";
import { useLabels } from "@/ui/list";
import { ScoreSheet } from "@/ui/score-sheet";

type Item = { to: string; label: string; icon: typeof Zap; badge?: (s: any) => number; live?: (s: any) => boolean };
const NAV: [string, Item[]][] = [
  ["", [{ to: "/", label: "Today", icon: Sunrise }]],
  ["Find names", [
    { to: "/drops", label: "Daily drops", icon: CalendarDays },
    { to: "/closeouts", label: "Expired closeouts", icon: TagIcon },
    { to: "/geo", label: "City + service", icon: MapPin },
    { to: "/words", label: "Dictionary words", icon: BookOpenText }]],
  ["Catch them", [
    { to: "/watch", label: "Auto-register", icon: ShieldCheck, badge: (s) => s.watches.available + s.watches.registering },
    { to: "/schedule", label: "Scheduled windows", icon: CalendarClock, badge: (s) => s.schedules.running + s.schedules.armed + s.schedules.queued, live: (s) => s.schedules.running > 0 },
    { to: "/race", label: "Manual race", icon: Zap, live: (s) => s.races_running > 0 }]],
  ["Research", [
    { to: "/score", label: "Domain scoring", icon: Gauge },
    { to: "/rules", label: "Scoring rules", icon: SlidersHorizontal },
    { to: "/check", label: "Availability checker", icon: SearchCheck },
    { to: "/prices", label: "Price alerts", icon: BellRing, badge: (s) => s.alerts_24h }]],
  ["Setup", [
    { to: "/accounts", label: "Registrar accounts", icon: KeyRound },
    { to: "/settings", label: "Settings", icon: Settings }]],
];
export const PAGES = NAV.flatMap(([, i]) => i);
export const useSummary = () => useData("/api/summary", 2000);

const Mark = () => (
  <svg viewBox="0 0 32 32" className="size-8 shrink-0" aria-hidden>
    <rect width="32" height="32" rx="9" fill="var(--accent)" />
    <circle cx="16" cy="10.5" r="3.6" fill="var(--accent-ink)" />
    <path d="M7.5 15.5a8.5 8.5 0 0 0 17 0" fill="none" stroke="var(--accent-ink)" strokeWidth="3" strokeLinecap="round" />
  </svg>
);

function Nav({ mini, onGo }: { mini?: boolean; onGo?: () => void }) {
  const [at] = useLocation(), { data: s } = useSummary();
  return (
    <nav className="flex-1 overflow-x-hidden overflow-y-auto px-2.5 pb-4 [scrollbar-width:none]" aria-label="Pages">
      {NAV.map(([head, items], g) => (
        <div key={g} className={g ? "mt-4" : ""}>
          {head && (mini ? <div className="mx-3 mb-2 border-t border-line" /> : <div className="mb-1 px-2.5 text-xs text-ink-3">{head}</div>)}
          {items.map(({ to, label, icon: Icon, badge, live }) => {
            const on = at === to, n = s && badge?.(s), hot = s && live?.(s);
            const link = (
              <Link key={to} href={to} onClick={onGo} aria-current={on ? "page" : undefined} aria-label={label}
                className={cn("relative flex h-8.5 items-center gap-2.5 rounded-lg px-2.5 font-medium transition-colors", on ? "text-ink" : "text-ink-2 hover:bg-hover hover:text-ink", mini && "justify-center px-0")}>
                {on && <motion.span layoutId={onGo ? "nav-m" : "nav"} transition={spring} className="absolute inset-0 rounded-lg border border-line bg-raised shadow-panel" />}
                <Icon className={cn("relative size-4 shrink-0 transition-colors", on && "text-accent-text")} />
                {!mini && <span className="relative truncate">{label}</span>}
                {hot ? <span className={cn("relative size-2 rounded-full bg-accent", mini ? "absolute top-1.5 right-2" : "ml-auto")}><span className="absolute inset-0 animate-[ping-soft_1.8s_ease-out_infinite] rounded-full bg-accent" /></span>
                  : n ? <span className={cn("num relative rounded-md bg-accent/14 px-1.5 text-2xs leading-4.5 font-semibold text-accent-text", mini ? "absolute top-0.5 right-0.5 px-1" : "ml-auto")}>{n}</span> : null}
              </Link>);
            return mini ? <Tip key={to} side="right" text={label}>{link}</Tip> : link;
          })}
        </div>))}
    </nav>
  );
}

function Clock() {
  const t = new Date(useNow()).toISOString();
  return <Tip text={`${t.slice(0, 10)}, all drop times are UTC`} side="bottom"><span className="num hidden cursor-default text-ink-2 sm:block"><b className="font-semibold text-ink">{t.slice(11, 19)}</b> UTC</span></Tip>;
}
function Appearance() {
  const { accent, theme, scene, set } = usePrefs();
  return (
    <Popover align="end" className="w-64" trigger={<Button variant="ghost" size="icon" aria-label="Account and appearance"><CircleUserRound className="size-4.5" /></Button>}>
      <div className="text-xs text-ink-3">Signed in as <b className="text-ink">{useSession((s) => s.user)}</b></div>
      <div className="mt-4 mb-2 text-xs font-medium text-ink-2">Accent</div>
      <div className="flex gap-2">{ACCENTS.map((c) => <button key={c} type="button" aria-label={`Accent ${c}`} aria-pressed={accent === c} onClick={() => { set({ accent: c }); applyTheme(); }} className={cn("size-6 rounded-full ring-offset-2 ring-offset-raised transition-transform hover:scale-110", accent === c && "ring-2 ring-ink")} style={{ background: c }} />)}</div>
      <label className="mt-4 flex items-center gap-2 text-ink-2"><input type="checkbox" className="accent-[var(--accent)]" checked={theme === "system"} onChange={(e) => { set({ theme: e.target.checked ? "system" : document.documentElement.classList.contains("dark") ? "dark" : "light" }); applyTheme(); }} />Follow Windows' light or dark mode</label>
      <label className="mt-2 flex items-center gap-2 text-ink-2"><input type="checkbox" className="accent-[var(--accent)]" checked={scene} onChange={(e) => set({ scene: e.target.checked })} />3D water scene</label>
      <PopClose asChild><Button variant="ghost" className="mt-3 w-full justify-start px-2" onClick={async () => { await api("/api/auth/logout", { method: "POST" }); useSession.getState().setUser(null); }}><LogOut className="size-4" />Log out</Button></PopClose>
      <div className="mt-2 border-t border-line pt-3 text-xs text-ink-3">DropCatch {useSession((s) => s.version)}</div>
    </Popover>
  );
}

const DOMAIN = /^[^\s.]+(\.[^\s.]+)+$/;
function Palette() {
  const open = useUi((s) => s.palette), set = useUi((s) => s.set), [, go] = useLocation(), [q, setQ] = useState("");
  const close = () => { set({ palette: false }); setQ(""); };
  const pick = (fn: () => unknown) => async () => { close(); try { await fn(); } catch (e) { toast.error((e as Error).message); } };
  const start = (path: string, to: string, msg: string, body?: unknown) => pick(async () => { await api(path, { method: "POST", body }); toast(msg); go(to); });
  const name = DOMAIN.test(q.trim()) ? q.trim().toLowerCase() : "";
  const row = "flex h-10 cursor-pointer items-center gap-3 rounded-lg px-3 data-[selected=true]:bg-hover [&_svg]:size-4 [&_svg]:text-ink-3 data-[selected=true]:[&_svg]:text-accent-text";
  const group = "[&_[cmdk-group-heading]]:px-3 [&_[cmdk-group-heading]]:pt-3 [&_[cmdk-group-heading]]:pb-1 [&_[cmdk-group-heading]]:text-xs [&_[cmdk-group-heading]]:text-ink-3";
  return (
    <Dialog.Root open={open} onOpenChange={(o) => (o ? set({ palette: true }) : close())}>
      <Dialog.Portal>
        <Dialog.Overlay className="a-overlay fixed inset-0 z-[60] bg-black/45 backdrop-blur-[3px]" />
        <Dialog.Content aria-describedby={undefined} className="a-dialog fixed top-[34%] left-1/2 z-[61] w-[min(38rem,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2 overflow-hidden rounded-2xl border border-line-strong bg-raised shadow-pop outline-none">
          <Dialog.Title className="sr-only">Search and commands</Dialog.Title>
          <Command loop>
            <div className="flex items-center gap-3 border-b border-line px-5"><Search className="size-4 text-ink-3" /><Command.Input value={q} onValueChange={setQ} placeholder="Go to a page, or type a domain name" className="h-13 flex-1 bg-transparent text-[0.9375rem] outline-none placeholder:text-ink-3" /><Kbd>Esc</Kbd></div>
            <Command.List className="max-h-[22rem] overflow-y-auto p-2">
              <Command.Empty className="px-3 py-8 text-center text-ink-3">Nothing matches. Type a full name such as example.com to look it up.</Command.Empty>
              {name && <Command.Group heading={name} forceMount className={group}>
                <Command.Item forceMount value={`${name} registry`} className={row} onSelect={pick(() => { set({ lookup: name }); go("/check"); })}><SearchCheck />Ask the registry about it</Command.Item>
                <Command.Item forceMount value={`${name} score`} className={row} onSelect={pick(() => openScore(name))}><Gauge />Score it</Command.Item>
                <Command.Item forceMount value={`${name} watch`} className={row} onSelect={pick(() => { set({ watchNames: name }); go("/watch"); })}><ShieldCheck />Watch it</Command.Item>
              </Command.Group>}
              <Command.Group heading="Pages" className={group}>{PAGES.map(({ to, label, icon: I }) => <Command.Item key={to} value={label} className={row} onSelect={pick(() => go(to))}><I />{label}</Command.Item>)}</Command.Group>
              <Command.Group heading="Actions" className={group}>
                <Command.Item className={row} onSelect={start("/api/drops/run", "/drops", "Downloading today's drop lists…")}><Activity />Run daily drops now</Command.Item>
                <Command.Item className={row} onSelect={start("/api/closeouts/run", "/closeouts", "Loading GoDaddy closeouts…", { source: "godaddy" })}><Activity />Load GoDaddy closeouts now</Command.Item>
                <Command.Item className={row} onSelect={start("/api/geo/find", "/geo", "Scanning today's lists…")}><Activity />Scan for city + service names</Command.Item>
                <Command.Item className={row} onSelect={start("/api/words/find", "/words", "Scanning today's lists…")}><Activity />Scan for dictionary words</Command.Item>
                <Command.Item className={row} onSelect={pick(() => toggleTheme())}><Sun />Switch light / dark</Command.Item>
              </Command.Group>
            </Command.List>
          </Command>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  const [at] = useLocation(), { collapsed, set } = usePrefs(), ui = useUi(), { data: s } = useSummary(), qc = useQueryClient();
  const page = PAGES.find((p) => p.to === at);
  useCatches(s, useLabels());
  useEffect(() => { document.title = page ? `${page.label} · DropCatch` : "DropCatch"; }, [page]);
  useEffect(() => { // Load the big lists in the background, so the first visit to each page is instant.
    const t = setTimeout(async () => { for (const p of ["drops", "closeouts", "geo", "words"]) await qc.prefetchQuery({ queryKey: [`/api/${p}?rows=true`], queryFn: () => api(`/api/${p}?rows=true`), staleTime: 60_000 }); }, 900);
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
    <div className="flex h-full">
      <aside className={cn("hidden shrink-0 flex-col border-r border-line bg-sunk transition-[width] duration-300 ease-[cubic-bezier(0.22,1,0.36,1)] lg:flex", collapsed ? "w-16" : "w-60")}>
        <div className={cn("flex h-15 items-center gap-2.5 px-4", collapsed && "justify-center px-0")}><Mark />{!collapsed && <span className="text-[0.9375rem] font-semibold tracking-tight">DropCatch</span>}</div>
        <Nav mini={collapsed} />
      </aside>
      <Dialog.Root open={ui.nav} onOpenChange={(nav) => ui.set({ nav })}>
        <Dialog.Portal><Dialog.Overlay className="a-overlay fixed inset-0 z-40 bg-black/45 lg:hidden" />
          <Dialog.Content aria-describedby={undefined} className="a-nav fixed inset-y-0 left-0 z-50 flex w-64 flex-col border-r border-line bg-sunk outline-none lg:hidden">
            <Dialog.Title className="flex h-15 items-center gap-2.5 px-4 text-[0.9375rem] font-semibold"><Mark />DropCatch</Dialog.Title><Nav onGo={() => ui.set({ nav: false })} />
          </Dialog.Content></Dialog.Portal>
      </Dialog.Root>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-15 shrink-0 items-center gap-2 border-b border-line px-4 sm:px-6">
          <Button variant="ghost" size="icon" className="lg:hidden" aria-label="Menu" onClick={() => ui.set({ nav: true })}><Menu className="size-4.5" /></Button>
          <Button variant="ghost" size="icon" className="-ml-2 hidden lg:inline-flex" aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} onClick={() => set({ collapsed: !collapsed })}><PanelLeft className="size-4.5" /></Button>
          <button type="button" onClick={() => ui.set({ palette: true })} className="flex h-9 w-full max-w-md min-w-0 items-center gap-2.5 rounded-lg border border-line-strong bg-panel px-3 text-ink-3 transition-colors hover:border-ink-3/50 hover:text-ink-2">
            <Search className="size-4 shrink-0" /><span className="truncate">Look up a domain or jump to a page</span><span className="ml-auto hidden items-center gap-1 sm:flex"><Kbd>Ctrl</Kbd><Kbd>K</Kbd></span>
          </button>
          <div className="ml-auto flex shrink-0 items-center gap-1.5">
            <AnimatePresence>{!!s?.active_runs && <motion.span initial={{ opacity: 0, scale: 0.9 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0, scale: 0.9 }} className="num mr-2 flex items-center gap-2 rounded-full bg-accent/14 px-3 py-1 text-xs font-semibold whitespace-nowrap text-accent-text"><Zap className="size-3.5 fill-current" />{s.active_runs} running</motion.span>}</AnimatePresence>
            <span className="mr-2 max-sm:hidden"><Clock /></span>
            <Button variant="ghost" size="icon" aria-label="Switch light or dark" onClick={(e) => { const b = e.currentTarget.getBoundingClientRect(); toggleTheme({ x: b.x + b.width / 2, y: b.y + b.height / 2 }); }}><Moon className="size-4.5 dark:hidden" /><Sun className="hidden size-4.5 dark:block" /></Button>
            <Appearance />
          </div>
        </header>
        <main className="relative min-h-0 flex-1 overflow-x-hidden overflow-y-auto" id="main">
          <motion.div key={at} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.32, ease: [0.22, 1, 0.36, 1] }} className="flex min-h-full flex-col gap-4 p-4 sm:p-6">{children}</motion.div>
        </main>
      </div>
      <ScoreSheet />
      <CaughtHost />
      <Palette />
    </div>
  );
}

export function PageHead({ title, sub, children }: { title: string; sub?: ReactNode; children?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
      <div className="min-w-0"><h1 className="text-xl leading-7 font-semibold tracking-tight">{title}</h1>{sub && <div className="max-w-[100ch] text-ink-3">{sub}</div>}</div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </div>
  );
}
