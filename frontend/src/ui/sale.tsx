import { useState } from "react";
import { toast } from "sonner";
import { api, refresh, useData } from "@/lib/api";
import { usd } from "@/lib/util";
import { Button, confirm, Field, Input, Select } from "@/ui/controls";

/** Sends a name's visitors to its sale page, and lists it on the registrar's own marketplace. */
export function SalePanel({ r }: { r: any }) {
  const { data: regs } = useData<any[]>("/api/registrars"), { data: places } = useData<any>("/api/selling/places"), [to, setTo] = useState(r.sale_page && ["afternic", "sedo"].includes(r.sale_page) ? r.sale_page : "afternic"), [hosts, setHosts] = useState("");
  const reg = regs?.find((x) => x.key === r.registrar), place = places?.[to];
  const point = async () => {
    const list = place?.hosts ?? hosts.split(/[\s,]+/).filter(Boolean);
    if (!(await confirm({ title: `Point ${r.domain} at ${place?.label ?? "these name servers"}?`, body: `${reg.label} changes its name servers to ${list.join(" and ")}. A website or email on this name stops working. ${place ? `List the name at ${place.label} first, or its page may show nothing.` : ""}`, action: "Change name servers" }))) return;
    await api(`/api/portfolio/${r.id}/nameservers`, { method: "POST", body: { to, hosts: list } }); await refresh("/api/portfolio");
    toast.success(`${r.domain} now points at ${place?.label ?? "your name servers"}`, { description: "It can take a few hours until everyone sees it." });
  };
  const sell = async () => {
    if (!(await confirm({ title: `List ${r.domain} for ${usd(r.asking)}?`, body: `It goes on the ${reg.lists_sale} at your asking price. Anyone can buy it at once at that price, and the sale is binding.`, action: "List it" }))) return;
    await api(`/api/portfolio/${r.id}/list`, { method: "POST" }); await refresh("/api/portfolio"); toast.success(`${r.domain} is listed`);
  };
  return (
    <div className="space-y-4 rounded-xl border border-line p-4"><div className="font-medium">Sale page</div>
      {r.sale_page && <p className="text-ink-2">Set to {places?.[r.sale_page]?.label ?? r.sale_page}.</p>}{r.listed && <p className="text-ink-2">Listed: {r.listed}.</p>}
      {!reg ? <p className="text-ink-3">Choose the registrar this name is at above and save, then DropCatch can set this up there.</p> : <>
        {reg.sets_ns ? <div className="flex flex-wrap items-end gap-3"><Field label="Send visitors to" className="min-w-40 flex-1"><Select value={to} onChange={setTo} options={[...Object.entries<any>(places ?? {}).map(([k, p]) => [k, p.label] as [string, string]), ["own", "Other name servers"]]} /></Field><Button disabled={to === "own" && !hosts.trim()} onClick={point}>Point it there</Button></div> : <p className="text-ink-3">{reg.label} can't be told from here. Change the name servers on its website{place && ` to ${place.hosts.join(" and ")}`}.</p>}
        {to === "own" && reg.sets_ns && <Input aria-label="Name servers" placeholder="ns1.example.com ns2.example.com" value={hosts} onChange={(e) => setHosts(e.target.value)} />}
        {place && <p className="text-ink-3">{place.label} shows a page only for names listed with it. <a className="underline" href={place.page} target="_blank" rel="noopener noreferrer">How it works</a></p>}
        {reg.lists_sale && <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4"><span className="text-ink-2">{r.asking ? `List it on the ${reg.lists_sale} for ${usd(r.asking)}` : `Save an asking price to list it on the ${reg.lists_sale}`}</span><Button disabled={!r.asking} onClick={sell}>List it</Button></div>}</>}
    </div>);
}
