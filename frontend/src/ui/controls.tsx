import NumberFlow from "@number-flow/react";
import { Check, ChevronDown, Info, LoaderCircle, Search, Upload, X } from "lucide-react";
import { Collapsible, Dialog, Popover as RPop, Select as RSelect, Slot, Switch as RSwitch } from "radix-ui";
import { type ComponentProps, type KeyboardEvent, type ReactNode, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Link } from "wouter";
import { create } from "zustand";
import { calm, cn, type Tone } from "@/lib/util";

export const spring = { type: "spring", stiffness: 480, damping: 38, mass: 0.8 } as const;

// ------------------------------------------------------------------ buttons
const VARIANT = {
  primary: "bg-ink text-bg hover:opacity-88",
  plain: "bg-hover text-ink border border-line-strong hover:bg-line-strong",
  ghost: "text-ink-2 hover:text-ink hover:bg-hover",
  danger: "text-bad border border-bad/35 bg-bad/10 hover:bg-bad/20",
  white: "bg-white text-[#17122a] hover:bg-white/88", // on the gradient tile
  shade: "bg-black/22 text-white hover:bg-black/34",
  dark: "bg-pop-ink text-pop hover:opacity-88", // on the loud tile
};
type ButtonProps = Omit<ComponentProps<"button">, "onClick"> & {
  variant?: keyof typeof VARIANT; size?: "sm" | "md" | "lg" | "icon"; busy?: boolean;
  onClick?: (e: React.MouseEvent<HTMLButtonElement>) => unknown;
};
/** Runs its action, spins until the action is done and reports a failure. */
export function Button({ variant = "plain", size = "md", busy, onClick, className, children, disabled, ...p }: ButtonProps) {
  const [on, setOn] = useState(false), alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  const wait = on || busy;
  return (
    <button type="button" {...p} disabled={disabled || wait} aria-busy={wait || undefined}
      onClick={async (e) => {
        try {
          const r = onClick?.(e);
          if (r instanceof Promise) { setOn(true); await r; }
        } catch (err) { toast.error((err as Error).message); } finally { if (alive.current) setOn(false); }
      }}
      className={cn("inline-flex shrink-0 items-center justify-center gap-1.5 rounded-full font-semibold whitespace-nowrap transition-[background,color,filter,transform,opacity] duration-150 select-none active:scale-[0.95] disabled:opacity-55 disabled:active:scale-100",
        size === "sm" ? "h-8 px-3.5 text-[0.8125rem]" : size === "icon" ? "size-8" : size === "lg" ? "h-12 px-6 text-base" : "h-10 px-4.5", VARIANT[variant], className)}>
      {wait && <LoaderCircle className="size-3.5 animate-spin" />}
      {!(wait && size === "icon") && children}
    </button>
  );
}
/** Wrap any async handler that isn't on a Button. */
export const act = <A extends unknown[]>(fn: (...a: A) => unknown) => async (...a: A) => {
  try { await fn(...a); } catch (e) { toast.error((e as Error).message); }
};

// ------------------------------------------------------------------ fields
const FIELD = "w-full rounded-[0.875rem] border border-line-strong bg-field text-ink transition-[border,box-shadow,background] placeholder:text-ink-3 hover:border-ink-3/50 focus:border-accent-text focus:bg-panel focus:outline-none focus:ring-3 focus:ring-accent/20";
export const Input = ({ className, ...p }: ComponentProps<"input">) => <input {...p} className={cn(FIELD, "h-10 px-3.5", className)} />;
export const Textarea = ({ className, ...p }: ComponentProps<"textarea">) => <textarea spellCheck={false} {...p} className={cn(FIELD, "min-h-28 resize-y px-3.5 py-2.5 font-mono text-[0.8125rem] leading-relaxed", className)} />;
/** Enter presses the button below a box of names, Shift + Enter starts a new line. Names still being counted are waited for. */
export function useEnter(counted: boolean, any: boolean) {
  const button = useRef<HTMLButtonElement>(null), [want, setWant] = useState(false);
  useEffect(() => { if (want && counted) { setWant(false); if (any) button.current?.click(); } }, [want, counted, any]);
  return { button, onKeyDown: (e: KeyboardEvent<HTMLTextAreaElement>) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); setWant(true); } } };
}
export function Field({ label, hint, children, className }: { label: ReactNode; hint?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <label className={cn("flex min-w-0 flex-col gap-1.5", className)}>
      <span className="text-[0.8125rem] font-medium text-ink-2">{label}</span>
      {children}
      {hint && <span className="text-xs text-ink-3">{hint}</span>}
    </label>
  );
}
export function SearchBox({ value, onChange, placeholder = "Filter names", className }: { value: string; onChange: (v: string) => void; placeholder?: string; className?: string }) {
  const [v, setV] = useState(value), sent = useRef(value);
  useEffect(() => { if (value !== sent.current) { sent.current = value; setV(value); } }, [value]);
  const send = (t: string) => { sent.current = t; onChange(t); };
  useEffect(() => { const t = v.trim().toLowerCase(); if (t === sent.current) return; const id = setTimeout(() => send(t), 120); return () => clearTimeout(id); }, [v]); // eslint-disable-line
  return (
    <div className={cn("group relative w-56", className)}>
      <Search className="pointer-events-none absolute top-1/2 left-3.5 size-3.5 -translate-y-1/2 text-ink-3" />
      <Input data-search value={v} onChange={(e) => setV(e.target.value)} placeholder={placeholder} aria-label={placeholder} className="h-9 rounded-full pr-7 pl-8.5"
        onKeyDown={(e) => e.key === "Escape" && e.currentTarget.blur()} />
      {v ? <button type="button" aria-label="Clear" onClick={() => { setV(""); send(""); }} className="absolute top-1/2 right-2 grid size-5 -translate-y-1/2 place-items-center rounded text-ink-3 hover:bg-hover hover:text-ink"><X className="size-3" /></button>
        : <Kbd className="pointer-events-none absolute top-1/2 right-3 -translate-y-1/2 group-focus-within:opacity-0">/</Kbd>}
    </div>
  );
}
export const Kbd = ({ children, className }: { children: ReactNode; className?: string }) => <kbd className={cn("rounded border border-line-strong px-1 font-sans text-2xs leading-4 text-ink-3", className)}>{children}</kbd>;

/** `note`: a few words beside the option, seen only while the menu is open. */
export type Opt = [value: string, label: ReactNode, note?: string];
const NONE = "__all";
export function Select({ value, onChange, options, className, label, prefix, size = "md", plain }: { plain?: boolean; value: string; onChange: (v: string) => void; options: Opt[]; className?: string; label?: string; prefix?: string; size?: "sm" | "md" }) {
  const [near, setNear] = useState(false), ready = () => setNear(true); // its choices, 200 countries say, are made when you come near it, not with the page
  return (
    <RSelect.Root value={value || NONE} onValueChange={(v) => onChange(v === NONE ? "" : v)} onOpenChange={(o) => o && ready()}>
      <RSelect.Trigger onPointerEnter={ready} onFocus={ready} aria-label={label ?? prefix} className={cn("group flex min-w-0 items-center justify-between gap-2 border border-line-strong bg-field text-left transition-colors hover:border-ink-3/50 focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-accent/25", size === "sm" ? "h-9 rounded-full px-3.5" : "h-10 rounded-[0.875rem] px-3.5", value && prefix && !plain && "border-accent/45 bg-accent/8", className)}>
        <span className="flex min-w-0 gap-1.5 truncate">{prefix && <span className="text-ink-3">{prefix}</span>}<span className="truncate"><RSelect.Value>{options.find(([v]) => v === value)?.[1] ?? ""}</RSelect.Value></span></span>
        <ChevronDown className="size-3.5 shrink-0 text-ink-3 transition-transform duration-200 group-data-[state=open]:rotate-180" />
      </RSelect.Trigger>
      {near && <RSelect.Portal>
        <RSelect.Content position="popper" sideOffset={6} className="a-pop z-[70] max-h-[min(22rem,var(--radix-select-content-available-height))] min-w-[var(--radix-select-trigger-width)] overflow-hidden rounded-2xl border border-line-strong bg-raised p-1.5 shadow-pop">
          <RSelect.Viewport>
            {options.map(([v, l, note]) => (
              <RSelect.Item key={v} value={v || NONE} className="flex h-9 cursor-pointer items-center justify-between gap-4 rounded-[0.625rem] px-2.5 outline-none select-none data-[highlighted]:bg-hover data-[state=checked]:font-medium">
                <span className="flex items-center gap-3 whitespace-nowrap"><RSelect.ItemText>{l}</RSelect.ItemText>{note && <span className="text-xs font-normal text-ink-3">{note}</span>}</span>
                <RSelect.ItemIndicator><Check className="size-3.5 text-accent-text" /></RSelect.ItemIndicator>
              </RSelect.Item>
            ))}
          </RSelect.Viewport>
        </RSelect.Content>
      </RSelect.Portal>}
    </RSelect.Root>
  );
}
export function Switch({ checked, onChange, label, disabled }: { checked: boolean; onChange: (v: boolean) => unknown; label: string; disabled?: boolean }) {
  return (
    <RSwitch.Root checked={checked} onCheckedChange={act(onChange)} aria-label={label} disabled={disabled}
      className="relative h-6.5 w-11.5 shrink-0 rounded-full bg-line-strong transition-colors duration-200 data-[state=checked]:bg-[image:var(--grad)] disabled:opacity-50 block">
      <RSwitch.Thumb className="block size-5 translate-x-[3px] rounded-full bg-white shadow-md transition-transform duration-250 ease-[cubic-bezier(0.34,1.5,0.6,1)] data-[state=checked]:translate-x-[23px]" />
    </RSwitch.Root>
  );
}
export function CheckMark({ checked, onChange, label, onClick }: { checked: boolean | "indeterminate"; onChange?: (v: boolean) => unknown; label: string; onClick?: (e: React.MouseEvent) => void }) {
  return (
    <button type="button" role="checkbox" aria-checked={checked === "indeterminate" ? "mixed" : checked} data-state={checked === "indeterminate" ? "indeterminate" : checked ? "checked" : "unchecked"} aria-label={label}
      onClick={(e) => { onClick?.(e); void act(async () => onChange?.(checked !== true))(); }}
      className="grid size-4.5 shrink-0 place-items-center rounded-[6px] border border-line-strong bg-field transition-colors duration-150 hover:border-ink-3 data-[state=checked]:border-accent data-[state=checked]:bg-accent data-[state=indeterminate]:border-accent data-[state=indeterminate]:bg-accent">
      {checked && <span className="text-accent-ink">{checked === "indeterminate" ? <span className="block h-0.5 w-2 rounded bg-current" /> : <Check className="size-3" strokeWidth={3.5} />}</span>}
    </button>
  );
}
export function Tick({ checked, onChange, children, tip }: { checked: boolean; onChange: (v: boolean) => unknown; children: ReactNode; tip?: string }) {
  const id = useId();
  return (
    <span className="inline-flex items-start gap-2">
      <span className="pt-0.5"><CheckMark checked={checked} onChange={onChange} label={typeof children === "string" ? children : id} /></span>
      <span className="cursor-pointer select-none" onClick={act(async () => onChange(!checked))}>{children}</span>
      {tip && <Hint>{tip}</Hint>}
    </span>
  );
}
export function SwitchRow({ title, children, checked, onChange }: { title: string; children?: ReactNode; checked: boolean; onChange: (v: boolean) => unknown }) {
  return (
    <div className="flex items-start justify-between gap-6">
      <div className="min-w-0"><div className="font-medium">{title}</div>{children && <div className="text-xs text-ink-3">{children}</div>}</div>
      <Switch checked={checked} onChange={onChange} label={title} />
    </div>
  );
}

// ------------------------------------------------------------------ tabs
export type Spot = { bar: string; x: number; w: number };
/** The mark under the chosen tab of a [data-bar]: it slides over from the one before. `was`: where it stood last, kept by the bar; `bar`: which bar that was.
 *  It is measured when the frame is about to be drawn, as every earlier look makes the browser lay out the whole page once more. */
export function Slide({ was, bar = "", className }: { was: { current: Spot | null }; bar?: string; className: string }) {
  const el = useRef<HTMLSpanElement>(null);
  useLayoutEffect(() => {
    const frame = requestAnimationFrame(() => {
      const me = el.current!, all = me.closest("[data-bar]")!.getBoundingClientRect(), r = me.getBoundingClientRect(), old = was.current, now = { bar, x: r.x - all.x, w: r.width };
      was.current = now;
      if (old && old.bar === bar && old.x !== now.x && !calm()) me.animate([{ transform: `translateX(${old.x - now.x}px)`, width: `${old.w}px` }, { transform: "none", width: `${now.w}px` }], { duration: 340, easing: "cubic-bezier(0.22, 1, 0.36, 1)" });
    });
    return () => cancelAnimationFrame(frame);
  }, []); // eslint-disable-line
  return <span ref={el} className={className} />;
}
export function Tabs({ value, onChange, options, className }: { value: string; onChange: (v: string) => void; options: [string, ReactNode, (number | string)?][]; className?: string }) {
  const was = useRef<Spot | null>(null);
  return (
    <div role="tablist" data-bar className={cn("flex max-w-full gap-0.5 overflow-x-auto rounded-full border border-line bg-sunk p-1 [scrollbar-width:none]", className)}>
      {options.map(([k, l, n]) => (
        <button key={k} type="button" role="tab" aria-selected={k === value} onClick={() => onChange(k)}
          className={cn("relative h-8 shrink-0 rounded-full px-4 font-medium whitespace-nowrap transition-colors duration-200", k === value ? "text-bg" : "text-ink-3 hover:text-ink")}>
          {k === value && <Slide was={was} className="absolute inset-0 rounded-full bg-ink" />}
          <span className="relative">{l}{n !== undefined && n !== 0 && <span className="num ml-1.5 text-xs opacity-65">{typeof n === "number" ? n.toLocaleString("en-US") : n}</span>}</span>
        </button>
      ))}
    </div>
  );
}

// ------------------------------------------------------------------ surfaces
export const Panel = ({ className, ...p }: ComponentProps<"section">) => <section {...p} className={cn("rounded-[1.75rem] border border-line bg-panel shadow-panel", className)} />;
export function Section({ title, sub, action, children, className }: { title: ReactNode; sub?: ReactNode; action?: ReactNode; children?: ReactNode; className?: string }) {
  return (
    <Panel className={cn("p-6", className)}>
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-3 sm:flex-nowrap">
        <div className="min-w-0"><h2 className="text-xl font-semibold tracking-[-0.03em]">{title}</h2>{sub && <p className="mt-0.5 max-w-[72ch] text-ink-3">{sub}</p>}</div>
        {action}
      </div>
      {children && <div className="mt-4">{children}</div>}
    </Panel>
  );
}
const TEXT: Record<Tone, string> = { ok: "text-ok", warn: "text-warn", bad: "text-bad", info: "text-info", accent: "text-accent-text", neutral: "text-ink-2" };
export const toneText = (t: Tone) => TEXT[t];
/** `onClick`: a tap shows the names behind the number (`on` while it does). `to`: they are on another page. */
export type StatItem = { label: string; value: number | string; tone?: Tone; tip?: string; onClick?: () => void; on?: boolean; to?: string };
/** One tile a figure. Numbers roll to their new value; the first good one is the loud tile. */
export function Stats({ items, className, loading, loud }: { items: StatItem[]; className?: string; loading?: boolean; loud?: string }) {
  const pop = loud ?? items.find((s) => s.tone === "ok" && s.value)?.label;
  return (
    <div className={cn("tiles grid grid-cols-2 gap-4 sm:flex sm:flex-wrap", className)}>
      {items.map((s) => <Figure key={s.label} {...s} loading={loading} loud={!loading && s.label === pop} className="flex flex-col justify-between" />)}
    </div>
  );
}
export function Figure({ label, value, tone, tip, loud, loading, className, big, onClick, on, to }: StatItem & { loud?: boolean; loading?: boolean; className?: string; big?: boolean }) {
  const chars = Math.max(3, (typeof value === "number" ? value.toLocaleString("en-US") : typeof value === "string" ? value : "").length); // long numbers shrink to fit narrow tiles
  const look = cn("t-fig min-w-0 flex-1 overflow-hidden rounded-[1.75rem] border px-6 py-4 text-left shadow-panel sm:min-w-36", loud ? "tile-pop sm:flex-[1.35]" : "border-line bg-panel",
    (onClick || to) && "tile-tap block", on && "tile-on", className);
  const body = <>
      <div className={cn("t-label -mr-4 py-[0.125em] leading-[1.25] font-medium", loud ? "opacity-75" : "text-ink-2")}>{label}</div>
      <div className="@container"><div style={{ "--most": `${Math.floor(155 / chars)}cqw`, fontSize: `min(${big ? 4.25 : 2.5}rem, var(--most))` } as React.CSSProperties} className={cn("t-num num mt-0.5 truncate leading-[1.15] font-[650] tracking-[-0.05em]", big && "leading-[1.05]", !loud && tone && value ? TEXT[tone] : "")}>
        {loading ? <Skeleton className="my-2 h-7 w-20" /> : typeof value === "number" ? <NumberFlow value={value} locales="en-US" /> : <span className="inline-block py-[0.2em]">{value}</span>}
      </div></div></>;
  const said = loading ? label : `${label}: ${typeof value === "number" ? value.toLocaleString("en-US") : value}`; // or each rolling digit is read out by itself
  if (to) return <Link href={to} aria-label={said} title={tip} className={look}>{body}</Link>;
  if (onClick) return <button type="button" aria-label={said} title={tip} aria-pressed={on} onClick={onClick} className={look}>{body}</button>;
  return <div title={tip} className={look}>{body}</div>;
}
export function Fold({ title, children, open }: { title: ReactNode; children: ReactNode; open?: boolean }) {
  return (
    <Collapsible.Root defaultOpen={open} className="rounded-[1.25rem] border border-line">
      <Collapsible.Trigger className="group flex w-full items-center justify-between gap-3 rounded-[1.25rem] px-4.5 py-3 text-left font-medium text-ink-2 hover:text-ink">
        {title}<ChevronDown className="size-4 text-ink-3 transition-transform duration-250 group-data-[state=open]:rotate-180" />
      </Collapsible.Trigger>
      <Collapsible.Content className="a-fold overflow-hidden"><div className="px-4.5 pb-4.5">{children}</div></Collapsible.Content>
    </Collapsible.Root>
  );
}
export function Empty({ icon: Icon, title, children, action }: { icon: React.ComponentType<{ className?: string }>; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div data-empty className="flex flex-col items-center px-6 py-14 text-center">
      <span className="tile-grad grid size-14 place-items-center rounded-[1.25rem]"><Icon className="size-6" /></span>
      <div className="mt-4 text-xl font-semibold tracking-[-0.03em]">{title}</div>
      {children && <p className="mt-1 max-w-[46ch] text-ink-3">{children}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}
export const Skeleton = ({ className }: { className?: string }) => <div className={cn("animate-[shimmer_1.6s_ease-in-out_infinite] rounded-lg bg-line", className)} />;
export const Working = () => <div className="h-1.5 overflow-hidden rounded-full bg-line" role="progressbar"><div className="h-full w-1/3 animate-[slide-bar_1.3s_ease-in-out_infinite] rounded-full bg-[image:var(--grad)]" /></div>;

// ------------------------------------------------------------------ floating
let tipSeen = 0; // moving from one hint to the next shows it at once
/** A hint on hover or keyboard focus. Costs nothing until it opens: lists have hundreds of them. */
export function Tip({ text, children, side = "top" }: { text: ReactNode; children: ReactNode; side?: "top" | "right" | "bottom" | "left" }) {
  const el = useRef<HTMLElement>(null), timer = useRef(0), id = useId(), [open, setOpen] = useState(false);
  const show = (ms: number) => { clearTimeout(timer.current); timer.current = window.setTimeout(() => setOpen(true), Date.now() - tipSeen < 300 ? 0 : ms); };
  const hide = () => { clearTimeout(timer.current); if (open) { tipSeen = Date.now(); setOpen(false); } };
  useEffect(() => () => clearTimeout(timer.current), []);
  return (
    <>
      <Slot.Root ref={el} aria-describedby={open ? id : undefined} onPointerEnter={(e) => e.pointerType !== "touch" && show(250)} onPointerLeave={hide} onPointerDown={hide} onBlur={hide}
        onFocus={(e) => (e.target as Element).matches(":focus-visible") && show(0)}>{children}</Slot.Root>
      {open && <RPop.Root open onOpenChange={hide}><RPop.Anchor virtualRef={el as React.RefObject<HTMLElement>} /><RPop.Portal>
        <RPop.Content id={id} role="tooltip" side={side} sideOffset={6} collisionPadding={10} onOpenAutoFocus={(e) => e.preventDefault()} onCloseAutoFocus={(e) => e.preventDefault()}
          className="a-pop pointer-events-none z-[80] max-w-80 rounded-xl border border-line-strong bg-raised px-2.5 py-1.5 text-xs text-ink shadow-pop outline-none">{text}</RPop.Content></RPop.Portal></RPop.Root>}
    </>
  );
}
export const Hint = ({ children }: { children: ReactNode }) => <Tip text={children}><button type="button" aria-label="More information" className="mt-0.5 text-ink-3 hover:text-ink"><Info className="size-3.5" /></button></Tip>;
export function Popover({ trigger, children, className, align = "start" }: { trigger: ReactNode; children: ReactNode; className?: string; align?: "start" | "end" | "center" }) {
  return (
    <RPop.Root>
      <RPop.Trigger asChild>{trigger}</RPop.Trigger>
      <RPop.Portal><RPop.Content align={align} sideOffset={8} collisionPadding={12} className={cn("a-pop z-[60] max-h-[var(--radix-popover-content-available-height)] overflow-y-auto rounded-[1.5rem] border border-line-strong bg-raised p-5 shadow-pop outline-none", className)}>{children}</RPop.Content></RPop.Portal>
    </RPop.Root>
  );
}
export const PopClose = RPop.Close;
export function Sheet({ open, onClose, title, sub, children, footer, wide }: { open: boolean; onClose: () => void; title: ReactNode; sub?: ReactNode; children: ReactNode; footer?: ReactNode; wide?: boolean }) {
  return (
    <Dialog.Root open={open} onOpenChange={(o) => !o && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="a-overlay fixed inset-0 z-40 bg-black/45" />
        <Dialog.Content aria-describedby={undefined} className={cn("a-sheet fixed inset-y-2 frameless:top-17 right-2 z-50 flex w-[calc(100vw-1rem)] flex-col overflow-hidden rounded-[1.75rem] border border-line-strong bg-panel shadow-pop outline-none", wide ? "max-w-[46rem]" : "max-w-[30rem]")}>
          <header className="flex items-start justify-between gap-4 border-b border-line px-6 py-4">
            <div className="min-w-0"><Dialog.Title className="truncate text-2xl font-semibold tracking-[-0.04em]">{title}</Dialog.Title>{sub && <div className="mt-0.5 text-ink-3">{sub}</div>}</div>
            <Dialog.Close asChild><Button variant="ghost" size="icon" aria-label="Close"><X className="size-4" /></Button></Dialog.Close>
          </header>
          <div className="flex-1 overflow-y-auto px-6 py-5">{children}</div>
          {footer && <footer className="flex flex-wrap items-center justify-end gap-2 border-t border-line px-6 py-3.5">{footer}</footer>}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

// ------------------------------------------------------------------ confirm
type Ask = { title: string; body?: ReactNode; action: string; danger?: boolean };
const useAsk = create<{ ask: Ask | null; done?: (v: boolean) => void }>(() => ({ ask: null }));
export const confirm = (ask: Ask) => new Promise<boolean>((done) => useAsk.setState({ ask, done }));
export function ConfirmHost() {
  const { ask, done } = useAsk(), last = useRef(ask);
  if (ask) last.current = ask;
  const end = (v: boolean) => { done?.(v); useAsk.setState({ ask: null, done: undefined }); };
  const a = last.current;
  return (
    <Dialog.Root open={!!ask} onOpenChange={(o) => !o && end(false)}>
      <Dialog.Portal>
        <Dialog.Overlay className="a-overlay fixed inset-0 z-[90] bg-black/50" />
        <Dialog.Content aria-describedby={undefined} className="a-dialog fixed top-1/2 left-1/2 z-[91] w-[min(26rem,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2 rounded-[1.75rem] border border-line-strong bg-raised p-7 shadow-pop outline-none">
          <Dialog.Title className="text-2xl font-semibold tracking-[-0.04em] break-words">{a?.title}</Dialog.Title>
          {a?.body && <div className="mt-1.5 text-ink-2">{a.body}</div>}
          <div className="mt-7 flex justify-end gap-2">
            <Button onClick={() => end(false)}>Cancel</Button>
            <Button variant={a?.danger ? "danger" : "primary"} onClick={() => end(true)}>{a?.action}</Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
/** While this is on the page, a file let go anywhere in the window goes to onFile. */
export function DropFile({ accept, onFile, children }: { accept: string; onFile: (f: File) => unknown; children: ReactNode }) {
  const [over, setOver] = useState(false), [busy, setBusy] = useState(false), take = useRef<(f: File) => unknown>(null);
  take.current = act(async (f: File) => { if (busy) return; setBusy(true); try { await onFile(f); } finally { setBusy(false); } });
  useEffect(() => {
    let depth = 0;
    const file = (e: DragEvent) => !!e.dataTransfer?.types.includes("Files");
    const on: Record<string, (e: DragEvent) => void> = {
      dragenter: (e) => { if (file(e)) { depth++; setOver(true); } },
      dragleave: (e) => { if (file(e) && --depth <= 0) { depth = 0; setOver(false); } },
      dragover: (e) => { if (file(e)) e.preventDefault(); },
      drop: (e) => { if (!file(e)) return; e.preventDefault(); depth = 0; setOver(false); const f = e.dataTransfer?.files[0]; if (f) take.current?.(f); },
    };
    for (const k in on) window.addEventListener(k, on[k] as EventListener);
    return () => { for (const k in on) window.removeEventListener(k, on[k] as EventListener); };
  }, []);
  return (
    <div className={cn("flex flex-wrap items-center gap-x-4 gap-y-2.5 rounded-xl border border-dashed px-4 py-3", over ? "border-ink bg-hover" : "border-line-strong")}>
      <div className="min-w-0 flex-1 basis-72">{over ? <span className="font-medium">Let go to add the file</span> : busy ? "Reading the file…" : children}</div>
      <FileButton accept={accept} onFiles={([f]) => take.current?.(f)}><Upload className="size-4" />Choose file</FileButton>
    </div>
  );
}
export function FileButton({ accept, multiple, onFiles, children, variant }: { accept: string; multiple?: boolean; onFiles: (f: File[]) => unknown; children: ReactNode; variant?: ButtonProps["variant"] }) {
  const ref = useRef<HTMLInputElement>(null), [busy, setBusy] = useState(false);
  return (
    <>
      <input ref={ref} type="file" accept={accept} multiple={multiple} hidden onChange={act(async (e: React.ChangeEvent<HTMLInputElement>) => {
        const files = [...(e.target.files ?? [])]; e.target.value = "";
        if (files.length) { setBusy(true); try { await onFiles(files); } finally { setBusy(false); } }
      })} />
      <Button variant={variant} busy={busy} onClick={() => ref.current?.click()}>{children}</Button>
    </>
  );
}
