import { useState } from "react";
import { toast } from "sonner";
import { api, useData } from "@/lib/api";
import { fileB64 } from "@/lib/util";
import { Button, Field, FileButton, Input } from "./controls";

function save(file: string, data: BlobPart, type: string) {
  const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([data], { type })); a.download = file; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 10_000);
}
export function Selling({ rows }: { rows: any[] }) {
  const { data } = useData("/api/settings"), [mail, setMail] = useState<string | null>(null), email = mail ?? data?.selling?.email ?? "", own = rows.filter((r) => r.status === "owned"), priced = own.filter((r) => r.asking > 0).length;
  const [res, setRes] = useState<any>(null);
  return (
    <div className="space-y-8">
      <p className="text-ink-2">{priced} of your {own.length} {own.length === 1 ? "name has" : "names have"} an asking price. Set it with the pencil next to a name.</p>
      <section className="space-y-4"><div><h3 className="text-lg font-semibold">List them on a marketplace</h3><p className="mt-1 text-ink-3">Download the bulk upload template from Afternic, Sedo or another marketplace and choose it here. DropCatch fills in your names and prices, and you upload the result.</p></div>
        <FileButton variant="primary" accept=".csv,.xlsx,.txt" onFiles={async ([f]) => { setRes(null); const r = await api("/api/selling/template", { method: "POST", body: { b64: await fileB64(f) } }); save(`${f.name.replace(/\.\w+$/, "")}-filled.csv`, r.csv, "text/csv"); setRes(r); toast.success(`${r.names} ${r.names === 1 ? "name" : "names"} filled in`); }}>Choose the template</FileButton>
        {res && <div className="rounded-2xl border border-line px-4 py-3 text-ink-2"><p>Filled in: <b className="font-medium text-ink">{res.filled.join(", ")}</b></p>{res.blank.length > 0 && <p className="mt-1">Left blank for you: {res.blank.join(", ")}</p>}</div>}</section>
      <section className="space-y-4 border-t border-line pt-6"><div><h3 className="text-lg font-semibold">Make "for sale" pages</h3><p className="mt-1 text-ink-3">A page for each name with its price and a button to write to you. You need web hosting to put them online; the file explains how. Your address is visible on the pages.</p></div>
        <Field label="Email for buyers"><Input type="email" value={email} onChange={(e) => setMail(e.target.value)} /></Field>
        <Button disabled={!email || !own.length} onClick={async () => { const r = await api("/api/selling/site", { method: "POST", body: { email } }); save("for-sale-pages.zip", Uint8Array.from(atob(r.b64), (c) => c.charCodeAt(0)), "application/zip"); toast.success(`Pages made for ${r.names} ${r.names === 1 ? "name" : "names"}`); }}>Download the pages</Button></section>
    </div>
  );
}
