import NumberFlow from "@number-flow/react";
import { Check, ChevronDown, Info, LoaderCircle, Search, X } from "lucide-react";
import { motion } from "motion/react";
import { Checkbox as RCheck, Collapsible, Dialog, Popover as RPop, Select as RSelect, Switch as RSwitch, Tooltip as RTip } from "radix-ui";
import { type ComponentProps, type ReactNode, useEffect, useId, useRef, useState } from "react";
import { toast } from "sonner";
import { create } from "zustand";
import { cn, type Tone } from "@/lib/util";

export const spring = { type: "spring", stiffness: 480, damping: 38, mass: 0.8 } as const;

// ------------------------------------------------------------------ buttons
const VARIANT = {
  primary: "bg-accent text-accent-ink hover:brightness-110 shadow-[0_1px_0_rgb(255_255_255/0.18)_inset,0_6px_16px_-8px_var(--accent)]",
  plain: "bg-raised text-ink border border-line-strong hover:bg-hover",
  ghost: "text-ink-2 hover:text-ink hover:bg-hover",
  danger: "text-bad border border-bad/30 bg-bad/8 hover:bg-bad/15",
};
type ButtonProps = Omit<ComponentProps<"button">, "onClick"> & {
  variant?: keyof typeof VARIANT; size?: "sm" | "md" | "icon"; busy?: boolean;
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
      className={cn("inline-flex shrink-0 items-center justify-center gap-1.5 rounded-lg font-medium whitespace-nowrap transition-[background,color,filter,transform,opacity] duration-150 select-none active:scale-[0.97] disabled:opacity-55 disabled:active:scale-100",
        size === "sm" ? "h-7 px-2.5 text-xs" : size === "icon" ? "size-8" : "h-9 px-3.5", VARIANT[variant], className)}>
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
const FIELD = "w-full rounded-lg border border-line-strong bg-field text-ink transition-[border,box-shadow,background] placeholder:text-ink-3 hover:border-ink-3/50 focus:border-accent-text focus:bg-panel focus:outline-none focus:ring-3 focus:ring-accent/20";
export const Input = ({ className, ...p }: ComponentProps<"input">) => <input {...p} className={cn(FIELD, "h-9 px-3", className)} />;
export const Textarea = ({ className, ...p }: ComponentProps<"textarea">) => <textarea spellCheck={false} {...p} className={cn(FIELD, "min-h-28 resize-y px-3 py-2 font-mono text-[0.8125rem] leading-relaxed", className)} />;
export function Field({ label, hint, children, className }: { label: ReactNode; hint?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <label className={cn("flex min-w-0 flex-col gap-1.5", className)}>
      <span className="text-xs font-medium text-ink-2">{label}</span>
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
      <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-ink-3" />
      <Input data-search value={v} onChange={(e) => setV(e.target.value)} placeholder={placeholder} aria-label={placeholder} className="h-8 pr-7 pl-8"
        onKeyDown={(e) => e.key === "Escape" && e.currentTarget.blur()} />
      {v ? <button type="button" aria-label="Clear" onClick={() => { setV(""); send(""); }} className="absolute top-1/2 right-1.5 grid size-5 -translate-y-1/2 place-items-center rounded text-ink-3 hover:bg-hover hover:text-ink"><X className="size-3" /></button>
        : <Kbd className="pointer-events-none absolute top-1/2 right-2 -translate-y-1/2 group-focus-within:opacity-0">/</Kbd>}
    </div>
  );
}
export const Kbd = ({ children, className }: { children: ReactNode; className?: string }) => <kbd className={cn("rounded border border-line-strong px-1 font-sans text-2xs leading-4 text-ink-3", className)}>{children}</kbd>;

export type Opt = [value: string, label: ReactNode];
const NONE = "__all";
export function Select({ value, onChange, options, className, label, prefix, size = "md", plain }: { plain?: boolean; value: string; onChange: (v: string) => void; options: Opt[]; className?: string; label?: string; prefix?: string; size?: "sm" | "md" }) {
  return (
    <RSelect.Root value={value || NONE} onValueChange={(v) => onChange(v === NONE ? "" : v)}>
      <RSelect.Trigger aria-label={label ?? prefix} className={cn("group flex min-w-0 items-center justify-between gap-2 rounded-lg border border-line-strong bg-field text-left transition-colors hover:border-ink-3/50 focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-accent/25", size === "sm" ? "h-8 px-2.5" : "h-9 px-3", value && prefix && !plain && "border-accent/45 bg-accent/8", className)}>
        <span className="flex min-w-0 gap-1.5 truncate">{prefix && <span className="text-ink-3">{prefix}</span>}<span className="truncate"><RSelect.Value /></span></span>
        <ChevronDown className="size-3.5 shrink-0 text-ink-3 transition-transform duration-200 group-data-[state=open]:rotate-180" />
      </RSelect.Trigger>
      <RSelect.Portal>
        <RSelect.Content position="popper" sideOffset={6} className="a-pop z-[70] max-h-[min(22rem,var(--radix-select-content-available-height))] min-w-[var(--radix-select-trigger-width)] overflow-hidden rounded-xl border border-line-strong bg-raised p-1 shadow-pop">
          <RSelect.Viewport>
            {options.map(([v, l]) => (
              <RSelect.Item key={v} value={v || NONE} className="flex h-8 cursor-pointer items-center justify-between gap-4 rounded-lg px-2.5 outline-none select-none data-[highlighted]:bg-hover data-[state=checked]:font-medium">
                <RSelect.ItemText>{l}</RSelect.ItemText>
                <RSelect.ItemIndicator><Check className="size-3.5 text-accent-text" /></RSelect.ItemIndicator>
              </RSelect.Item>
            ))}
          </RSelect.Viewport>
        </RSelect.Content>
      </RSelect.Portal>
    </RSelect.Root>
  );
}
export function Switch({ checked, onChange, label, disabled }: { checked: boolean; onChange: (v: boolean) => unknown; label: string; disabled?: boolean }) {
  return (
    <RSwitch.Root checked={checked} onCheckedChange={act(onChange)} aria-label={label} disabled={disabled}
      className="relative h-[1.375rem] w-10 shrink-0 rounded-full bg-line-strong transition-colors duration-200 data-[state=checked]:bg-accent disabled:opacity-50 block">
      <RSwitch.Thumb className="block size-4 translate-x-[3px] rounded-full bg-white shadow-md transition-transform duration-250 ease-[cubic-bezier(0.34,1.5,0.6,1)] data-[state=checked]:translate-x-[21px]" />
    </RSwitch.Root>
  );
}
export function CheckMark({ checked, onChange, label, onClick }: { checked: boolean | "indeterminate"; onChange?: (v: boolean) => unknown; label: string; onClick?: (e: React.MouseEvent) => void }) {
  return (
    <RCheck.Root checked={checked} onCheckedChange={(v) => act(async () => onChange?.(v === true))()} onClick={onClick} aria-label={label}
      className="grid size-4 shrink-0 place-items-center rounded-[5px] border border-line-strong bg-field transition-colors duration-150 hover:border-ink-3 data-[state=checked]:border-accent data-[state=checked]:bg-accent data-[state=indeterminate]:border-accent data-[state=indeterminate]:bg-accent">
      <RCheck.Indicator className="text-accent-ink">{checked === "indeterminate" ? <span className="block h-0.5 w-2 rounded bg-current" /> : <Check className="size-3" strokeWidth={3.5} />}</RCheck.Indicator>
    </RCheck.Root>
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
export function Tabs({ value, onChange, options, className }: { value: string; onChange: (v: string) => void; options: [string, ReactNode, (number | string)?][]; className?: string }) {
  const id = useId();
  return (
    <div role="tablist" className={cn("flex max-w-full gap-0.5 overflow-x-auto rounded-xl border border-line bg-sunk p-1 [scrollbar-width:none]", className)}>
      {options.map(([k, l, n]) => (
        <button key={k} type="button" role="tab" aria-selected={k === value} onClick={() => onChange(k)}
          className={cn("relative h-7 shrink-0 rounded-lg px-3 font-medium whitespace-nowrap transition-colors", k === value ? "text-ink" : "text-ink-3 hover:text-ink")}>
          {k === value && <motion.span layoutId={id} transition={spring} className="absolute inset-0 rounded-lg border border-line bg-raised shadow-panel" />}
          <span className="relative">{l}{n !== undefined && n !== 0 && <span className="num ml-1.5 text-xs text-ink-3">{typeof n === "number" ? n.toLocaleString("en-US") : n}</span>}</span>
        </button>
      ))}
    </div>
  );
}

// ------------------------------------------------------------------ surfaces
export const Panel = ({ className, ...p }: ComponentProps<"section">) => <section {...p} className={cn("rounded-2xl border border-line bg-panel shadow-panel", className)} />;
export function Section({ title, sub, action, children, className }: { title: ReactNode; sub?: ReactNode; action?: ReactNode; children?: ReactNode; className?: string }) {
  return (
    <Panel className={cn("p-5", className)}>
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-3 sm:flex-nowrap">
        <div className="min-w-0"><h2 className="text-[0.9375rem] font-semibold tracking-tight">{title}</h2>{sub && <p className="mt-0.5 max-w-[72ch] text-ink-3">{sub}</p>}</div>
        {action}
      </div>
      {children && <div className="mt-4">{children}</div>}
    </Panel>
  );
}
const TEXT: Record<Tone, string> = { ok: "text-ok", warn: "text-warn", bad: "text-bad", info: "text-info", accent: "text-accent-text", neutral: "text-ink-2" };
export const toneText = (t: Tone) => TEXT[t];
export type StatItem = { label: string; value: number | string; tone?: Tone; tip?: string };
/** One strip of figures. Numbers roll to their new value instead of jumping. */
export function Stats({ items, className, loading }: { items: StatItem[]; className?: string; loading?: boolean }) {
  return (
    <Panel className={cn("grid grid-cols-2 overflow-hidden sm:flex", className)}>
      {items.map((s) => (
        <div key={s.label} title={s.tip} className="-mr-px -mb-px min-w-0 flex-1 border-r border-b border-line px-5 py-3.5">
          <div className="truncate text-xs text-ink-3">{s.label}</div>
          <div className={cn("num mt-0.5 truncate text-[1.375rem] leading-8 font-semibold tracking-tight", s.tone && s.value ? TEXT[s.tone] : "")}>
            {loading ? <Skeleton className="my-1.5 h-5 w-16" /> : typeof s.value === "number" ? <NumberFlow value={s.value} locales="en-US" /> : s.value}
          </div>
        </div>
      ))}
    </Panel>
  );
}
export function Fold({ title, children, open }: { title: ReactNode; children: ReactNode; open?: boolean }) {
  return (
    <Collapsible.Root defaultOpen={open} className="rounded-xl border border-line">
      <Collapsible.Trigger className="group flex w-full items-center justify-between gap-3 rounded-xl px-3.5 py-2.5 text-left font-medium text-ink-2 hover:text-ink">
        {title}<ChevronDown className="size-4 text-ink-3 transition-transform duration-250 group-data-[state=open]:rotate-180" />
      </Collapsible.Trigger>
      <Collapsible.Content className="a-fold overflow-hidden"><div className="px-3.5 pb-3.5">{children}</div></Collapsible.Content>
    </Collapsible.Root>
  );
}
export function Empty({ icon: Icon, title, children, action }: { icon: React.ComponentType<{ className?: string }>; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center px-6 py-14 text-center">
      <Icon className="size-7 text-ink-3" />
      <div className="mt-3 text-[0.9375rem] font-semibold">{title}</div>
      {children && <p className="mt-1 max-w-[46ch] text-ink-3">{children}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}
export const Skeleton = ({ className }: { className?: string }) => <div className={cn("animate-[shimmer_1.6s_ease-in-out_infinite] rounded-lg bg-line", className)} />;
export const Working = () => <div className="h-0.5 overflow-hidden rounded-full bg-line" role="progressbar"><div className="h-full w-1/3 animate-[slide-bar_1.3s_ease-in-out_infinite] rounded-full bg-accent" /></div>;

// ------------------------------------------------------------------ floating
export function Tip({ text, children, side = "top" }: { text: ReactNode; children: ReactNode; side?: "top" | "right" | "bottom" | "left" }) {
  return (
    <RTip.Root>
      <RTip.Trigger asChild>{children}</RTip.Trigger>
      <RTip.Portal><RTip.Content side={side} sideOffset={6} collisionPadding={10} className="a-pop z-[80] max-w-80 rounded-lg border border-line-strong bg-raised px-2.5 py-1.5 text-xs text-ink shadow-pop">{text}</RTip.Content></RTip.Portal>
    </RTip.Root>
  );
}
export const Hint = ({ children }: { children: ReactNode }) => <Tip text={children}><button type="button" aria-label="More information" className="mt-0.5 text-ink-3 hover:text-ink"><Info className="size-3.5" /></button></Tip>;
export function Popover({ trigger, children, className, align = "start" }: { trigger: ReactNode; children: ReactNode; className?: string; align?: "start" | "end" | "center" }) {
  return (
    <RPop.Root>
      <RPop.Trigger asChild>{trigger}</RPop.Trigger>
      <RPop.Portal><RPop.Content align={align} sideOffset={8} collisionPadding={12} className={cn("a-pop z-[60] rounded-2xl border border-line-strong bg-raised p-4 shadow-pop outline-none", className)}>{children}</RPop.Content></RPop.Portal>
    </RPop.Root>
  );
}
export const PopClose = RPop.Close;
export function Sheet({ open, onClose, title, sub, children, footer, wide }: { open: boolean; onClose: () => void; title: ReactNode; sub?: ReactNode; children: ReactNode; footer?: ReactNode; wide?: boolean }) {
  return (
    <Dialog.Root open={open} onOpenChange={(o) => !o && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="a-overlay fixed inset-0 z-40 bg-black/45 backdrop-blur-[2px]" />
        <Dialog.Content aria-describedby={undefined} className={cn("a-sheet fixed inset-y-2 right-2 z-50 flex w-[calc(100vw-1rem)] flex-col overflow-hidden rounded-2xl border border-line-strong bg-panel shadow-pop outline-none", wide ? "max-w-[46rem]" : "max-w-[30rem]")}>
          <header className="flex items-start justify-between gap-4 border-b border-line px-6 py-4">
            <div className="min-w-0"><Dialog.Title className="truncate text-base font-semibold tracking-tight">{title}</Dialog.Title>{sub && <div className="mt-0.5 text-ink-3">{sub}</div>}</div>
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
type Ask = { title: string; body?: string; action: string; danger?: boolean };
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
        <Dialog.Overlay className="a-overlay fixed inset-0 z-[90] bg-black/50 backdrop-blur-[2px]" />
        <Dialog.Content aria-describedby={undefined} className="a-dialog fixed top-1/2 left-1/2 z-[91] w-[min(26rem,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2 rounded-2xl border border-line-strong bg-raised p-6 shadow-pop outline-none">
          <Dialog.Title className="text-base font-semibold tracking-tight">{a?.title}</Dialog.Title>
          {a?.body && <p className="mt-1.5 text-ink-2">{a.body}</p>}
          <div className="mt-5 flex justify-end gap-2">
            <Button onClick={() => end(false)}>Cancel</Button>
            <Button variant={a?.danger ? "danger" : "primary"} onClick={() => end(true)}>{a?.action}</Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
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
