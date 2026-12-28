import { Check, Clock, LoaderCircle, X } from "lucide-react";
import { Dialog } from "radix-ui";
import { type ReactNode, useRef } from "react";
import { Link } from "wouter";
import { useData } from "@/lib/api";
import { again, type Buy, canBuy, close, halt, type Lot, missed, money, order, payWith, tick, tickAll, total, useBuy } from "@/lib/buy";
import { cn, statusOf } from "@/lib/util";
import { Button, CheckMark, Skeleton } from "./controls";
import { AccountSelect, useAccount, useAccounts, useLabels } from "./list";
import { stopBuying } from "./spending";

const usually = (q: any) => (q.renewal == null ? null : `${q.renewal_usual ? "usually " : ""}${money(q.renewal, q.renewal_usual ? "USD" : q.currency)}`);
const first = (q: any) => (q.price == null ? null : `${q.price_guess ? "about " : ""}${money(q.price, q.currency)}`);
const big = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
/** What to know before you buy it: why it can't be bought, what else it costs, a trademark, nearly the same name. */
function Notes({ q, one }: { q: any; one?: boolean }) {
  const no = q.owned ? "You already have this name" : q.available !== false ? "" : q.state && q.state !== "available" ? (one ? { taken: "Someone else has it", secured: "You already have this name" }[q.state as string] ?? `Not free yet: ${statusOf(q.state)[0].toLowerCase()}` : statusOf(q.state)[0]) : `${q.label} says it isn't available now`;
  if (no) return <p className="text-warn">{no}</p>;
  return <>
    {q.price == null && q.message && <p className="text-ink-3">{q.message}</p>}
    {q.available === null && <p className="text-ink-3">The registry doesn't answer, so it may be taken</p>}
    {q.coupon && <p className="text-ink-3">{one ? <>Coupon {q.coupon} goes with the order. The price here is without it</> : <>With coupon {q.coupon}, not counted in the price</>}</p>}
    {q.warning && <p className="text-warn">{q.warning}</p>}
    {q.trademark && <p className="text-warn">{q.trademark}</p>}
    {q.twins?.map((t: any) => <p key={t.domain} className="text-warn">Nearly the same as {t.domain}: {t.how}, {t.state}</p>)}
  </>;
}

/** One name: its price now, and every year after. */
function One({ r }: { r: Buy }) {
  const { q } = r, line = (what: string, text: string | null) => <div className="flex justify-between gap-4"><span>{what}</span><b className="num font-semibold text-ink">{text ?? "Not told"}</b></div>;
  return (
    <div className="mt-4 min-h-19 space-y-1.5 rounded-2xl border border-line px-4 py-3 text-ink-2" aria-busy={!q}>
      {q ? <>{line("First year", first(q))}{line("Every year after", usually(q))}<Notes q={q} one /></> : <p className="text-ink-3">Reading the price…</p>}
      {r.say && !(q && !canBuy(q, true)) && <div role="alert"><p className={r.step === "open" ? "text-warn" : "text-bad"}>{big(r.say)}</p>{r.tries && <p>DropCatch goes on trying: see Auto-register.</p>}</div>}
    </div>
  );
}

const STEP = { waits: ["Waiting", Clock, "text-ink-3"], ordered: ["Ordering", LoaderCircle, "text-ink-2"], yours: ["Registered", Check, "text-ok"], simulated: ["Simulated", Check, "text-accent-text"], open: ["No answer yet", Clock, "text-warn"], no: ["Not registered", X, "text-bad"] } as const;
/** One of several names. */
function Line({ id, r, picking, auto }: { id: number; r: Buy; picking: boolean; auto: boolean }) {
  const { q } = r, [step, Icon, tone] = STEP[r.step ?? "waits"];
  return (
    <li className="flex items-start gap-3 px-4 py-3">
      {!picking ? <Icon aria-hidden className={cn("mt-0.5 size-4.5 shrink-0", tone, r.step === "ordered" && "animate-spin")} /> : q && !canBuy(q) ? <X aria-hidden className="mt-0.5 size-4.5 shrink-0 text-ink-3" />
        : <span className="pt-0.5"><CheckMark label={`Register ${r.domain}`} checked={r.on} onChange={(on) => tick(id, r.domain, on)} /></span>}
      <div className="min-w-0 flex-1">
        <span title="Double-click to copy" className="domain-name font-medium [overflow-wrap:anywhere] select-text">{r.domain}</span>
        <div className="text-[0.8125rem]">{picking ? q && <>{auto && canBuy(q) && q.label && <p className="text-ink-3">At {q.label}</p>}<Notes q={q} /></> : r.say && <p className="text-ink-2">{big(r.say)}</p>}</div>
      </div>
      <div className="num shrink-0 text-right">
        {!picking ? <span className={cn("font-medium", tone)}>{step}</span> : !q ? <Skeleton className="mt-1 h-4 w-20" /> : canBuy(q) && <><div className="font-semibold">{first(q) ?? "Price not told"}</div>{q.renewal != null && <div className="text-[0.8125rem] text-ink-3">then {usually(q)} a year</div>}</>}
      </div>
    </li>
  );
}
function Sum({ rows }: { rows: Buy[] }) {
  const now = total(rows, "price"), year = total(rows, "renewal");
  return (
    <p className="mt-4 text-ink-2"><span className="num">{rows.length === 1 ? "1 name" : `${rows.length} names`}</span>{now.text && <>: <b className="num text-lg font-semibold text-ink">{now.about && "about "}{now.text}</b> now</>}
      {year.text && <span className="num">{now.text ? ", then " : ": "}{year.about && "usually "}{year.text} a year</span>}{now.none > 0 && !!now.text && <span className="text-warn">, {now.none === 1 ? "1 price isn't" : `${now.none} prices aren't`} told</span>}</p>
  );
}

const Box = ({ children, action }: { children: ReactNode; action?: ReactNode }) => <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-2xl border border-warn/35 bg-warn/8 px-4 py-2.5"><p className="min-w-0 flex-1 basis-60">{children}</p>{action}</div>;
function Body({ lot: { id, phase, rows, account, left, stop } }: { lot: Lot }) {
  const { data: s } = useData("/api/summary", 2000), { on } = useAccounts(), key = useAccount()(account), label = useLabels();
  const one = rows.length === 1 && rows[0], picking = phase === "pick", fake = key === "dryrun", held = !fake && !!s?.spending.stopped;
  const chosen = one ? [one] : rows.filter((r) => r.on), read = rows.filter((r) => r.q).length, waits = chosen.some((r) => !r.q);
  const go = rows.filter((r) => r.step), tries = go.filter((r) => r.tries && r.step === "no").length, done = go.filter((r) => r.step !== "waits" && r.step !== "ordered").length, got = go.filter((r) => r.step === "yours" || r.step === "simulated").length, more = missed(go).length;
  const open = rows.filter((r) => !r.q || canBuy(r.q)), ticks = open.filter((r) => r.on).length;
  const title = one ? `Register ${one.domain}?` : picking ? "Register these names?" : phase === "buy" ? "Registering names" : !got ? (go.some((r) => r.step === "open") ? "No name is yours yet" : "No name was registered") : got === go.length ? `All ${got} names are ${fake ? "simulated" : "yours"}` : `${got} of ${go.length} names are ${fake ? "simulated" : "yours"}`;
  const busy = !!one && phase === "buy";
  return (
    <>
      <Dialog.Title className="shrink-0 text-2xl font-semibold tracking-[-0.04em] [overflow-wrap:anywhere]">{title}</Dialog.Title>
      <div className="-mr-3 min-h-0 overflow-y-auto pr-3">
        <div className="mt-1.5 text-ink-2" aria-live="polite">
          {one ? fake ? <>This only simulates buying the name.</> : <>This buys the name now through {one.q?.label ?? (key === "auto" ? "the best account for it" : label(key))}.</> : picking ? fake ? <>Buying them is only simulated.</> : <>Each is bought now, at the price beside it.</> : phase === "buy" ? <span className="num">{done} of {go.length} done. You can close this window: the orders go on.</span>
            : <>{fake && got > 0 && "Simulated, so nothing was bought. "}{tries > 0 && `DropCatch goes on trying ${tries === 1 ? "the one" : `the ${tries}`} that ${tries === 1 ? "was" : "were"} refused: see Auto-register.`}</>}
          {picking && left && <> {left}</>}
        </div>
        {picking || one ? <>
          {on.length > 1 && <div className="mt-4 flex flex-wrap items-center gap-3"><AccountSelect size="sm" prefix="Buy with" value={account} onChange={(v) => payWith(id, v)} />{!one && read < rows.length && <span className="num text-ink-3">{read} of {rows.length} prices read</span>}</div>}
          {fake && <Box action={<Link href="/accounts" onClick={close} className="font-medium underline underline-offset-4">Registrar accounts</Link>}>Nothing is bought {on.length > 1 ? "with this one" : "until a registrar account is on"}.</Box>}
          {held && <Box action={<Button size="sm" onClick={() => stopBuying(false)}>Resume buying</Button>}>All buying is stopped.</Box>}
          {!fake && s?.practice && <Box>Practice mode is on, but this buys for real. It only holds back what DropCatch does by itself.</Box>}
        </> : null}
        {one ? <One r={one} /> : <div className="mt-4 rounded-2xl border border-line">
          {picking && <div className="flex items-center gap-3 border-b border-line px-4 py-2.5"><CheckMark label="Tick every name" checked={ticks === 0 ? false : ticks === open.length ? true : "indeterminate"} onChange={(v) => tickAll(id, v)} /><span className="num text-ink-3">{ticks} of {rows.length} ticked</span></div>}
          <ul className="divide-y divide-line">{(picking ? rows : go).map((r) => <Line key={r.domain} id={id} r={r} picking={picking} auto={key === "auto"} />)}</ul></div>}
      </div>
      {!one && picking && <Sum rows={chosen} />}
      <div className="mt-6 flex shrink-0 flex-wrap justify-end gap-2">
        {phase === "over" ? <>{more > 0 && <Button onClick={() => again(id)}>{more === go.length ? "Try again" : more === 1 ? "Try the other one again" : `Try the other ${more} again`}</Button>}<Button variant="primary" onClick={close}>Done</Button></>
          : phase === "buy" && !one ? <><Button disabled={stop !== null} onClick={() => halt(id)}>{stop !== null ? "Stopping" : "Stop"}</Button><Button variant="primary" onClick={close}>Close</Button></>
          : <><Button onClick={close}>{busy ? "Close" : "Cancel"}</Button>
            <Button variant="primary" busy={busy} disabled={held || (one ? !!one.q && !canBuy(one.q, true) : !chosen.length || waits)} onClick={() => { void order(id); }}>
              {busy ? "Registering" : one ? (one.sure || one.q?.trademark ? "Register all the same" : "Register name") : waits ? "Reading prices" : chosen.length === 1 ? "Register 1 name" : `Register ${chosen.length} names`}</Button></>}
      </div>
    </>
  );
}
/** Before you buy names, while they are ordered, and what became of each. */
export function RegisterHost() {
  const open = useBuy((s) => s.open), lot = useBuy((s) => s.lots.find((l) => l.id === s.id)), box = useRef<HTMLDivElement>(null);
  return (
    <Dialog.Root open={open && !!lot} onOpenChange={(o) => !o && close()}>
      <Dialog.Portal>
        <Dialog.Overlay className="a-overlay fixed inset-0 z-[62] bg-black/50" />
        <Dialog.Content ref={box} aria-describedby={undefined} onOpenAutoFocus={(e) => { e.preventDefault(); box.current?.focus(); }}
          className={cn("a-dialog fixed top-1/2 left-1/2 z-[63] flex max-h-[calc(100dvh-9rem)] w-[min(26rem,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2 flex-col rounded-[1.75rem] border border-line-strong bg-raised p-7 shadow-pop outline-none", lot && lot.rows.length > 1 && "w-[min(42rem,calc(100vw-2rem))]")}>
          {lot && <Body lot={lot} />}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
