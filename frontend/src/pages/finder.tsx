import { ArrowLeft, Play, Upload } from "lucide-react";
import { type ReactNode, useState } from "react";
import { toast } from "sonner";
import { api, refresh } from "@/lib/api";
import { cash, num } from "@/lib/util";
import { Button, FileButton, Section, Textarea, Tick, useEnter } from "@/ui/controls";
import { ConfigSheet, Found, NumFields, RunLine, useNames } from "@/ui/list";

export const where = (x: any) => x.kind === "closeout" ? `${x.source === "dynadot" ? "Dynadot" : "GoDaddy"} closeout ${cash(x.price)}`
  : x.kind === "auction" ? `GoDaddy auction ${x.price ?? ""}${x.bids ? `, ${x.bids} bids` : ""}` : x.kind === "dropped" ? "Dropped" : x.kind === "expiring" ? "Expiring" : "Pasted";
/** The price asked for an offer. A dropped or expiring name costs the registration alone, so it always fits. */
export const paidUpTo = (x: any, max: number) => !max || !["closeout", "auction"].includes(x.kind) || (num(x.price) ?? 0) <= max;
export const FIND_STATUS: [string, string][] = [["", "All"], ["available", "Free now"], ["dropping", "Dropping soon"], ["for sale", "Closeouts"], ["auction", "Auctions"], ["taken", "Taken"]];
export const PASTE_STATUS: [string, string][] = [["", "All"], ["available", "Free now"], ["expired", "Expired"], ["redemption", "Redemption"], ["pending_delete", "Pending delete"], ["taken", "Taken"], ["not checked", "Not checked"]];

type Kind = "geo" | "words" | "short" | "brands";
export const scan = (kind: Kind) => async () => { await api(`/api/${kind}/find`, { method: "POST" }); toast("Scanning today's lists…"); await refresh(`/api/${kind}?`); };
export const ScanButton = ({ kind, running }: { kind: Kind; running?: boolean }) => <Button variant="primary" busy={running} onClick={scan(kind)}>{!running && <Play className="size-3.5 fill-current" />}{running ? "Scanning" : "Scan now"}</Button>;
export const scanLine = (f: any, what: string) => (
  <RunLine daily st={f} working={f.progress || "Reading today's lists."} idle="Not scanned yet." errors={(f.sources ?? []).filter((s: any) => !s.ok)}
    done={<span title={(f.sources ?? []).filter((s: any) => s.ok).map((s: any) => `${s.name}: ${(s.found ?? 0).toLocaleString()} of ${(s.names ?? 0).toLocaleString()}`).join("\n")}><b className="num font-medium text-ink">{(f.total ?? 0).toLocaleString()}</b> names read, <b className="num font-medium text-ink">{(f.found ?? 0).toLocaleString()}</b> {what} found.</span>} />
);

/** Paste or drop a list of names to evaluate. Shrinks once there are results to look at. */
export function PasteBox({ kind, p, hint, placeholder, found: what, checkTop }: { kind: Kind; p: any; hint: string; placeholder: string; found: string; checkTop: number }) {
  const [text, setText] = useState(""), found = useNames(text, "list"), [check, setCheck] = useState(true), [edit, setEdit] = useState(!p.rows?.length);
  const enter = useEnter(!found.busy, !!found.total);
  const send = async (t: string) => {
    const r = await api(`/api/${kind}/paste`, { method: "POST", body: { text: t, check } });
    toast(`Evaluating ${r.names.toLocaleString()} names…`); await refresh(`/api/${kind}?`); setEdit(false);
  };
  const line = <RunLine st={p} working={p.progress || "Working."} idle="" done={<><b className="num font-medium text-ink">{(p.total ?? 0).toLocaleString()}</b> names, <b className="num font-medium text-ink">{(p.found ?? 0).toLocaleString()}</b> {what}.</>} />;
  if (!edit) return <div className="t-line flex flex-wrap items-center justify-between gap-3">{line}<Button size="sm" onClick={() => setEdit(true)}>Evaluate another list</Button></div>;
  return (
    <Section title="Paste a list to evaluate" sub={hint} action={!!p.rows?.length && <Button size="sm" variant="ghost" onClick={() => setEdit(false)}><ArrowLeft className="size-3.5" />Back to results</Button>}>
      <Textarea onKeyDown={enter.onKeyDown} value={text} onChange={(e) => setText(e.target.value)} placeholder={placeholder} className="min-h-44" aria-label="Names to evaluate" /><Found of={found} />
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <Button ref={enter.button} variant="primary" busy={p.running} disabled={!found.total || found.busy} onClick={() => send(text)}>Evaluate</Button>
        <FileButton accept=".csv,.txt" onFiles={async ([f]) => send(await f.text())}><Upload className="size-4" />Open a file</FileButton>
        <Tick checked={check} onChange={setCheck}>{`Ask the registry about the best ${checkTop}`}</Tick>
      </div>
      {p.running && <div className="mt-4">{line}</div>}
    </Section>
  );
}

export function ScanConfig({ kind, open, onClose, data, extra }: { kind: Kind; open: boolean; onClose: () => void; data: any; extra?: (d: any, set: (p: any) => void) => ReactNode }) {
  const c = data?.config;
  return (
    <ConfigSheet open={open} onClose={onClose} title="Scan settings" cfg={c} daily="Scan every day"
      onSave={async (d) => { await api(`/api/${kind}`, { method: "PUT", body: d }); await refresh(`/api/${kind}`); toast.success("Settings saved"); }}>
      {(d, set) => <>
        <div className="flex flex-col gap-2.5"><div className="font-medium">Lists to search</div>
          {Object.entries<string>(data.sources).map(([k, l]) => <Tick key={k} checked={!!d.sources[k]} onChange={(on) => set({ sources: { ...d.sources, [k]: on } })}>{l + (k === "dynadot" && !data.dynadot_account ? " (add your Dynadot account first)" : "")}</Tick>)}</div>
        {extra?.(d, set)}
        <NumFields d={d} set={set} rows={[{ k: "hour_utc", label: "Scan at (UTC hour)", max: 23 }, { k: "check_top", label: "Ask the registry about the best", max: 2000 }, { k: "keep", label: "Keep at most", min: 100, max: 20000 }]} />
      </>}
    </ConfigSheet>
  );
}
