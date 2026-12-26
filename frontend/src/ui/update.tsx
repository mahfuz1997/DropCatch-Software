import { Download } from "lucide-react";
import { type ReactNode, useEffect, useState } from "react";
import { toast } from "sonner";
import { create } from "zustand";
import { api, refresh, useData } from "@/lib/api";
import { useSession } from "@/lib/store";
import { ago, safeHref, when } from "@/lib/util";
import { Button, Sheet, Working } from "./controls";

const useOpen = create<{ open: boolean }>(() => ({ open: false }));
export const openUpdate = () => useOpen.setState({ open: true });
export const dismissResult = async () => { await api("/api/updates/seen", { method: "POST" }); await refresh("/api/summary", "/api/updates"); };
const busy = (u: any) => !!u && u.phase !== "idle";

export function UpdatePill({ u }: { u: any }) {
  if (!u?.ready && !busy(u)) return null;
  return <Button size="sm" variant="primary" aria-label={`Update to ${u.latest}`} title={`DropCatch ${u.latest} is out`} className="t-wordy h-10 max-2xl:w-10 max-2xl:px-0" onClick={openUpdate}><Download className="size-4" /><span className="t-word num max-2xl:hidden">{busy(u) ? "Updating" : "Update"} {u.latest}</span></Button>;
}
export function UpdateStatus() {
  const { data: u } = useData("/api/updates", 5000);
  if (!u) return null;
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div><div className="font-medium">You have DropCatch {u.current}{u.available ? `. Version ${u.latest} is out.` : u.ok ? ", the newest version." : "."}</div>
        <div className={u.ok === false ? "text-warn" : "text-ink-3"}>{u.ok === false ? `GitHub could not be reached: ${u.message}` : u.available && !u.ready ? "Its Windows build is still being made; it appears here when it's done." : u.checked ? `Checked ${ago(u.checked)}` : "Not checked yet"}</div></div>
      <div className="flex gap-2"><Button onClick={async () => { const r = await api("/api/updates/check", { method: "POST" }); await refresh("/api/updates", "/api/summary"); if (r.ok && !r.available) toast.success("You have the newest version"); }}>Check now</Button>{u.ready && <Button variant="primary" onClick={openUpdate}>Update to {u.latest}</Button>}</div>
    </div>
  );
}
/** The few marks our release notes use: headings, bullets, bold, code and links. */
function Notes({ text }: { text: string }) {
  const inline = (s: string): ReactNode[] => s.split(/(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\))/).map((p, i) => {
    const link = /^\[([^\]]+)\]\(([^)]+)\)$/.exec(p);
    return p.startsWith("**") ? <b key={i} className="text-ink">{p.slice(2, -2)}</b> : p.startsWith("`") ? <code key={i} className="font-mono text-[0.9em] text-ink">{p.slice(1, -1)}</code> : link ? <a key={i} className="underline" target="_blank" rel="noreferrer" href={safeHref(link[2])}>{link[1]}</a> : p;
  });
  return <div className="space-y-2 text-ink-2 select-text">{text.split(/\r?\n/).filter((l) => l.trim()).map((l, i) => /^#+ /.test(l) ? <h3 key={i} className="pt-2 text-base font-semibold text-ink">{inline(l.replace(/^#+ /, ""))}</h3> : /^\s*[-*] /.test(l) ? <div key={i} className="flex gap-2.5"><span className="mt-2 size-1.5 shrink-0 rounded-full bg-ink-3" /><span>{inline(l.replace(/^\s*[-*] /, ""))}</span></div> : <p key={i}>{inline(l)}</p>)}</div>;
}
export function UpdateHost() {
  const { open } = useOpen(), { data: u } = useData(open ? "/api/updates" : null, 700), had = useSession((s) => s.version), [gone, setGone] = useState(false);
  useEffect(() => { if (u?.phase === "restarting") setGone(true); }, [u?.phase]);
  useEffect(() => { // in a web browser this page outlives the old version: load the new one as soon as it answers
    if (!gone) return;
    const began = Date.now();
    const t = setInterval(async () => {
      try {
        const v = (await (await fetch("/api/auth/state")).json()).version;
        if (v !== had || Date.now() - began > 90_000) location.reload();
      } catch { /* still restarting */ }
    }, 1000);
    return () => clearInterval(t);
  }, [gone]); // eslint-disable-line
  const install = async () => { await api("/api/updates/install", { method: "POST" }); await refresh("/api/updates", "/api/summary"); };
  const step = gone || u?.phase === "restarting" ? "Restarting DropCatch. It comes back by itself in a few seconds." : u?.phase === "downloading" ? `Downloading, ${Math.round(u.progress * 100)}%` : u?.phase === "preparing" ? "Preparing the new version. DropCatch keeps running meanwhile." : "";
  return (
    <Sheet wide open={open} onClose={() => useOpen.setState({ open: false })} title={u?.latest ? `DropCatch ${u.latest}` : "Update"} sub={u && `You have ${u.current}.${u.published ? ` Released ${when(u.published)}.` : ""}`}
      footer={u && <>{safeHref(u.page) && <a href={safeHref(u.page)} target="_blank" rel="noreferrer" className="mr-auto text-ink-2 underline hover:text-ink">View on GitHub</a>}{!step && u.ready && !u.blocked && <Button variant="primary" onClick={install}>Install and restart</Button>}</>}>
      {step ? <div className="mb-6 space-y-2.5"><p className="font-medium" role="status">{step}</p>{u?.phase === "downloading" && !gone ? <div className="h-1.5 overflow-hidden rounded-full bg-line"><div className="h-full rounded-full bg-[image:var(--grad)] transition-[width]" style={{ width: `${u.progress * 100}%` }} /></div> : <Working />}</div>
        : u?.error ? <p className="mb-6 text-bad" role="alert">The update stopped: {u.error}. Your current version keeps running.</p> : u?.blocked ? <p className="mb-6 text-warn">{u.blocked}</p> : null}
      {u?.notes ? <Notes text={u.notes} /> : <p className="text-ink-3">No release notes.</p>}
    </Sheet>
  );
}
