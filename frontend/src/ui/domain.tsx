import { ArrowUpRight, Check, Copy, Heart, ShieldAlert } from "lucide-react";
import { type CSSProperties, type ReactNode, useLayoutEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { openScore, usePrefs } from "@/lib/store";
import { cn, dateText, dtm, utcMs, gradeOf, gradeTone, safeHref, statusOf, tldBonus, type Tone, copyText } from "@/lib/util";
import { Tip, toneText } from "./controls";
import { canHide, HideButton } from "./hide";
import { StarButton } from "./star";
import { openPrice } from "./price";

const TINT: Record<Tone, string> = {
  ok: "bg-ok/12 text-ok", warn: "bg-warn/13 text-warn", bad: "bg-bad/12 text-bad", info: "bg-info/12 text-info",
  accent: "bg-accent/14 text-accent-text", neutral: "bg-hover text-ink-2",
};
export const Tag = ({ tone = "neutral", children, className }: { tone?: Tone; children: ReactNode; className?: string }) => <span className={cn("inline-flex h-5.5 shrink-0 items-center rounded-full px-2 text-2xs font-medium whitespace-nowrap", TINT[tone], className)}>{children}</span>;

export function Status({ s, label }: { s?: string | null; label?: string }) {
  const [text, tone] = statusOf(s), live = s === "running" || s === "registering";
  return (
    <span className="inline-flex items-center gap-2 whitespace-nowrap">
      <span className={cn("relative size-2 rounded-full bg-current", tone === "neutral" ? "text-ink-3" : toneText(tone))}>
        {live && <span className="absolute inset-0 animate-[ping-soft_1.8s_ease-out_infinite] rounded-full bg-current opacity-60" />}
      </span>
      <span className={tone === "neutral" ? "text-ink-2" : "text-ink"}>{label ?? text}</span>
    </span>
  );
}

const yours = dateText({ dateStyle: "full", timeStyle: "short" });
/** When a sale ends (or a name drops): the UTC date and time, and how long is left. */
export function Ends({ at }: { at?: string | null }) {
  const t = utcMs(at), left = t - Date.now(), h = left / 36e5;
  if (!at || isNaN(t)) return null;
  return (
    <span className="num whitespace-nowrap text-ink-2" title={`${yours(t)}, your time`}>
      {dtm(at)} <span className={cn("ml-1 text-xs", left <= 0 ? "text-ink-3" : h < 6 ? "font-medium text-warn" : "text-ink-3")}>{left <= 0 ? "ended" : h < 1 ? `${Math.max(1, Math.round(h * 60))}m left` : h < 48 ? `${Math.floor(h)}h left` : `${Math.floor(h / 24)}d left`}</span>
    </span>
  );
}

/** For a `fit` box, whose letters take their size from their number (`--n`): also how wide they really are in this theme's
 * type, in em (`--w`), so a name with many wide letters, such as wowmommy.com, stays inside its tile. */
export function useWidth() {
  const box = useRef<HTMLDivElement>(null), look = usePrefs((p) => p.look);
  useLayoutEffect(() => {
    const line = box.current!.firstElementChild!, fit = () => {
      const wide = [...line.children].reduce((w, e) => w + (e as HTMLElement).offsetWidth, 0);
      box.current?.style.setProperty("--w", (wide * 1.004 / parseFloat(getComputedStyle(line).fontSize)).toFixed(3));
    };
    fit(); document.fonts.addEventListener("loadingdone", fit);
    return () => document.fonts.removeEventListener("loadingdone", fit);
  }, [look]);
  return box;
}
/** A name as big as its tile allows, `most` at most. Give it the name as its key where the name changes in place. */
export function BigName({ name, least = 9, most, as: Line = "div", dim, className }: { name: string; least?: number; most: string; as?: "h1" | "h2" | "div"; dim?: boolean; className?: string }) {
  const dot = dim ? name.indexOf(".") : name.length;
  return <div ref={useWidth()} className="fit" style={{ "--n": Math.max(least, name.length), "--max": most } as CSSProperties}><Line className={cn("leading-[1.15] font-[650] tracking-[-0.055em]", className)}><span title="Double-click to copy" className="domain-name whitespace-nowrap select-text">{name.slice(0, dot)}{dim && <span className="opacity-60">{name.slice(dot)}</span>}</span></Line></div>;
}

/** The name is always plain, selectable text: double-click copies it. Copy and the marketplace link sit beside it. */
export function DomainName({ name, link, children }: { name: string; link?: string | null; children?: ReactNode }) {
  const [done, setDone] = useState(false), href = safeHref(link), dot = name.indexOf(".");
  return (
    <span className="group/name relative flex max-w-full min-w-0 items-center gap-1">
      <span title="Double-click to copy" className="domain-name truncate text-[1.03em] font-medium select-text">{name.slice(0, dot)}<span className="text-ink-3">{name.slice(dot)}</span></span>
      {href && <a href={href} target="_blank" rel="noopener noreferrer" aria-label={`Open listing for ${name}`} title="Open listing" className="name-link grid size-6 shrink-0 place-items-center rounded-md text-ink-3 hover:bg-hover hover:text-accent-text"><ArrowUpRight className="size-3.5" /></a>}
      {children}
      <span className="name-acts"><StarButton name={name} />
      {canHide() && <HideButton name={name} />}
      <button type="button" aria-label={`Copy ${name}`} title="Copy" className="grid size-6 shrink-0 place-items-center rounded-md text-ink-3 opacity-0 transition-opacity group-hover/name:opacity-100 hover:bg-hover hover:text-ink focus-visible:opacity-100"
        onClick={async (e) => { e.stopPropagation(); await copyText(name); setDone(true); setTimeout(() => setDone(false), 1200); }}>
        {done ? <Check className="size-3.5 text-ok" /> : <Copy className="size-3.5" />}
      </button></span>
    </span>
  );
}
/** Double-clicking a name anywhere copies it. Dragging over a table copies only the domain names, one per line. */
export function installCopy() {
  document.addEventListener("dblclick", async (e) => {
    const el = (e.target as Element).closest?.<HTMLElement>(".domain-name"), name = el?.dataset.name ?? el?.textContent?.trim();
    if (!el || !name) return;
    getSelection()?.removeAllRanges();
    try { await copyText(name); } catch (x) { toast.error((x as Error).message); return; }
    el.removeAttribute("data-copied"); void el.offsetWidth; el.setAttribute("data-copied", "");
    setTimeout(() => el.removeAttribute("data-copied"), 720);
    toast.success(`Copied ${name}`, { id: "copied", duration: 1600 });
  });
  const at = (n: Node, off: number, end: boolean) => n.nodeType === Node.TEXT_NODE ? n.parentElement?.closest(".domain-name")
    : (n as Element).closest?.(".domain-name") ?? (n.childNodes[off - Number(end)] as Element)?.closest?.(".domain-name");
  document.addEventListener("copy", (e) => {
    const sel = getSelection();
    if (!e.clipboardData || !sel?.rangeCount || sel.isCollapsed || (e.target as Element).closest?.("input, textarea")) return;
    const r = sel.getRangeAt(0), a = at(r.startContainer, r.startOffset, false), b = at(r.endContainer, r.endOffset, true);
    if (!a || !b) return;
    const root = r.commonAncestorContainer as Element;
    const names = a === b ? [a] : [...root.querySelectorAll(".domain-name")].filter((x) => r.intersectsNode(x));
    e.clipboardData.setData("text/plain", names.map((x) => x.textContent).join("\n"));
    e.preventDefault();
  });
}

/** For sorting: names of equal score with your kind of name first. */
export const rank = (r: any) => (r.score == null ? null : r.score + (r.taste ?? 0) / 100);
export function ScoreBadge({ score, domain, row }: { score?: number | null; domain?: string; row?: any }) {
  if (score === null || score === undefined) return <span className="text-ink-3">–</span>;
  const g = gradeOf(score), bonus = row ? tldBonus(row) : null;
  const badge = <span className={cn("num inline-flex items-baseline gap-1 text-[1.0625rem] leading-7 font-[650] tracking-[-0.03em]", toneText(gradeTone(g)))}>{score}<span className="text-xs font-medium tracking-normal opacity-70">{g}</span></span>;
  return (
    <span className="inline-flex items-center gap-1.5">
      {domain ? <button type="button" title="Why this score?" onClick={(e) => openScore(domain, e.currentTarget)} className="-mx-2 rounded-full px-2 transition-[background,transform] hover:bg-hover active:scale-95">{badge}</button> : badge}
      {!!bonus && <Tip text={`Bonus beside the score: also taken in .${(row.all_list ?? row.tld_list).join(", .")}. .com, .ai and .io give 6, .net, .org, .app and .co 5, seven more 4 each, 12 at most.`}>
        <span className="num text-xs font-medium text-ok">+{bonus}</span></Tip>}
      {row?.listed ? <button type="button" title="On a list of phishing sites" aria-label={`${domain} is on a list of phishing sites`} onClick={(e) => { e.stopPropagation(); openPrice(domain!); }} className="text-bad"><ShieldAlert className="size-4" /></button>
        : row?.taste ? <button type="button" title="Your kind of name" aria-label={`${domain}: your kind of name`} onClick={(e) => { e.stopPropagation(); openPrice(domain!); }} className="text-warn/80"><Heart className="size-3 fill-current" /></button> : null}
    </span>
  );
}
export const ValueBadge = ({ v }: { v?: number | null }) => v === null || v === undefined ? <span className="text-ink-3">–</span>
  : <span className="flex items-center gap-2"><span className={cn("num w-6 text-right font-semibold", v >= 80 ? "text-ok" : v >= 60 ? "text-ink" : "text-ink-3")}>{v}</span>
    <span className="h-1 w-9 overflow-hidden rounded-full bg-line"><span className={cn("block h-full rounded-full", v >= 80 ? "bg-ok" : "bg-ink-3")} style={{ width: `${v}%` }} /></span></span>;

/** How many other extensions of the name are registered, and which. */
export function TldCount({ r }: { r: any }) {
  if (r.tlds === undefined || r.tlds === null) return <Tip text="Not counted: only the best names are looked up"><span className="text-ink-3">–</span></Tip>;
  const n = +r.tlds, bonus = tldBonus(r);
  let of: number | undefined, tip: ReactNode;
  if (r.quick) {
    of = r.all_checked;
    tip = <>A quick look at 12 common extensions over DNS. Taken in {n}{n ? <>: <b>.{r.all_list.join(", .")}</b></> : ""}. The best names get an exact count.</>;
  } else if (Array.isArray(r.all_list)) { // registries where they answer (exact), DNS for the rest of the top 50
    of = r.all_checked;
    tip = <>Taken in {n} of the {r.all_checked} extensions that answered{r.all_list.length ? <>: <b>.{r.all_list.join(", .")}</b></> : ""}. The major ones are asked at their registries (exact), .ai, .info, .io and the rest of the top 50 over DNS (a name registered without nameservers reads as free).{r.all_checked < r.all_of ? ` ${r.all_of - r.all_checked} didn't answer.` : ""}</>;
  } else if (r.tld_list) {
    of = r.tld_checked < r.tld_of ? r.tld_checked : undefined;
    tip = <>Other extensions taken: <b>{r.tld_list.join(", ") || "none"}</b>{r.tld_checked < r.tld_of ? ` (${r.tld_of - r.tld_checked} registries didn't answer)` : ""}{bonus ? `. Bonus +${bonus} beside the score.` : ""}</>;
  } else tip = `Registered in ${n} other extension(s), any extension (Estibot's count in GoDaddy's file)`;
  return <Tip text={tip}><span className="num cursor-help"><b className={cn("font-semibold", n >= 5 ? "text-ok" : n >= 2 ? "text-ink" : "text-ink-3")}>{n}</b>{of !== undefined && <span className="text-ink-3">/{of}</span>}</span></Tip>;
}
export const Coupon = ({ code }: { code?: string | null }) => (code ? <Tag className="ml-1">coupon {code}</Tag> : null);

/** The verdict without its opening phrase, which the score already says: what lifts the name, and what holds it back. */
export function Why({ r }: { r: any }) {
  const v = String(r.verdict ?? ""), up = v.match(/best: ([^;)]+)/)?.[1], down = v.match(/held back by: ([^;)]+)/)?.[1];
  return <span title={v}>{r.note && <span className="text-accent-text">{r.note}. </span>}{up || down ? <>{up}{down && <span className="text-warn">{up && ", "}but {down}</span>}</> : v}</span>;
}

/** How likely someone else takes the name at the drop. */
export const Rivals = ({ p }: { p?: number | null }) => p === null || p === undefined ? <span className="text-ink-3">–</span>
  : <span className={cn("num font-medium", p >= 0.45 ? "text-warn" : p >= 0.25 ? "text-ink" : "text-ok")}>{Math.round(p * 100)}%</span>;
export const RIVALS_TIP = "Chance that someone else takes it the moment it drops. Learned from 4,515 names that dropped on 22 and 23 December 2026, and from your own lists every day after";
