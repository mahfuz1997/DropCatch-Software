import { toast } from "sonner";
import { api, refresh, useData } from "@/lib/api";
import { ago, cn, int, when } from "@/lib/util";
import { Button, confirm, Field, Fold, Input, Tick } from "./controls";

const mb = (n?: number) => (n ? `${n < 1e6 ? Math.max(1, Math.round(n / 1e3)) + " KB" : (n / 1e6).toFixed(1) + " MB"}` : "");
const again = () => refresh("/api/backup", "/api/summary");
export function BackupFields({ d, set }: { d: any; set: (p: any) => void }) {
  const { data: b } = useData("/api/backup", 15_000), files: any[] = b?.files ?? [];
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <p className={cn(b?.ok === false ? "text-warn" : "text-ink-2")}>{!b ? "" : b.ok === false ? `The last backup had a problem: ${b.message}` : b.at ? <>Last backup {ago(b.at)}, {mb(b.size)}. {b.second ? "Kept in both folders." : "Kept on this disk only."}</> : "The first backup is made within a few minutes."}</p>
        <Button onClick={async () => { await api("/api/backup", { method: "POST" }); await again(); toast.success("Backup made"); }}>Back up now</Button></div>
      {b?.pending && <div className="flex flex-wrap items-center gap-3 t-note rounded-2xl border border-warn/35 bg-warn/8 px-5 py-3.5"><span className="min-w-0 flex-1 basis-64"><b>A backup is ready to be restored.</b> Quit DropCatch from its tray icon and start it again.</span><Button size="sm" onClick={async () => { await api("/api/backup/restore", { method: "DELETE" }); await again(); }}>Don't restore</Button></div>}
      <div className="flex flex-wrap gap-x-8 gap-y-3"><Tick checked={!!d.enabled} onChange={(enabled) => set({ enabled })}>Back up every day</Tick></div>
      <div className="grid gap-4 sm:grid-cols-[1fr_10rem]"><Field label="Second folder" hint={<>On another disk or in a synced folder, so a broken disk doesn't take your data with it.{b?.suggest && !d.folder && <> <button type="button" className="font-medium text-ink underline" onClick={() => set({ folder: b.suggest })}>Use OneDrive</button></>}</>}><Input placeholder="D:\Backups" value={d.folder ?? ""} onChange={(e) => set({ folder: e.target.value })} /></Field>
        <Field label="Keep the newest"><Input type="number" min={1} max={365} value={d.keep ?? ""} onChange={(e) => set({ keep: e.target.value === "" ? "" : +e.target.value })} /></Field></div>
      <p className="text-ink-3">A backup holds everything, your registrar keys included. Keep the folder private.</p>
      <p className="text-ink-3">After the day's backup DropCatch tidies its history: request lines older than 90 days are packed (you can still open them), and scores older than 30 days are deleted for names that were only on a list. Names you own, watch, starred, ordered or raced for keep everything.{b?.tidied?.day && ` Last on ${b.tidied.day}: ${int(b.tidied.packed)} lines packed, ${int(b.tidied.forgotten)} scores deleted.`}</p>
      {files.length > 0 && <Fold title={`Restore a backup (${files.length})`}><ul className="divide-y divide-line">{files.slice(0, 60).map((f) => <li key={f.name} className="flex items-center justify-between gap-4 py-2"><span className="num">{when(f.at)}<span className="ml-3 text-ink-3">{mb(f.size)}{f.place === "second" ? ", second folder" : ""}</span></span>
        <Button size="sm" onClick={async () => { if (!(await confirm({ title: "Restore this backup?", body: "Everything goes back to how it was then, the next time DropCatch starts. The current data is kept in the backups folder.", action: "Restore", danger: true }))) return; await api("/api/backup/restore", { method: "POST", body: { name: f.name } }); await again(); }}>Restore</Button></li>)}</ul></Fold>}
    </div>
  );
}
