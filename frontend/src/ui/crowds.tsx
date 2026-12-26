import { Users } from "lucide-react";
import { useState } from "react";
import { api, refresh } from "@/lib/api";
import { clock } from "@/lib/util";
import { Button, Sheet, Tick } from "./controls";
import { DomainName, ScoreBadge, Tag } from "./domain";
import { AccountSelect, useAccounts, useLabels } from "./list";

type Crowd = { account: string; at: string; names: { domain: string; every: number }[] };
const again = () => refresh("/api/plan", "/api/watches", "/api/schedules");
/** Moments at which one account has to ask for so many names that some wait seconds between two requests. */
export function Crowds({ list, rows, open, setOpen }: { list: Crowd[]; rows: any[]; open: boolean; setOpen: (o: boolean) => void }) {
  const label = useLabels(), { on, real } = useAccounts(), [busy, setBusy] = useState(""), by = new Map(rows.map((r) => [r.domain, r]));
  const save = async (domain: string, body: object) => { setBusy(domain); try { await api(`/api/plan/${domain}`, { method: "PUT", body }); await again(); } finally { setBusy(""); } };
  const n = new Set(list.flatMap((c) => c.names.map((x) => x.domain))).size;
  return (
    <>
      {list.length > 0 && <div className="flex flex-wrap items-center gap-x-4 gap-y-2 t-note rounded-[1.25rem] border border-warn/40 bg-warn/8 px-5 py-3"><Users className="size-4 shrink-0 text-warn" /><p className="min-w-0 grow"><b className="font-semibold">{list.length === 1 ? "One crowded moment" : `${list.length} crowded moments`}.</b> <span className="text-ink-2">{n} names drop so close together that their account can't ask for all of them often enough.</span></p><Button size="sm" onClick={() => setOpen(true)}>Choose who goes first</Button></div>}
      <Sheet wide open={open} onClose={() => setOpen(false)} title="Crowded moments" sub="Names that drop within 90 seconds of each other share the requests of one account.">
        {!list.length ? <p className="text-ink-2">No account has too much to do at one moment.</p> : <div className="space-y-6">
          <p className="text-ink-2">Put the name you want most first: it then gets about four times as many requests as the others.{real && on.length > 1 ? " Or let another account race for one of them." : " A second registrar account would give each name more requests."}</p>
          {list.map((c) => <section key={c.account + c.at} aria-label={`${clock(c.at)} at ${label(c.account)}`}><h3 className="font-semibold"><span className="num">{clock(c.at)} UTC</span>, {label(c.account)}</h3>
            <ul className="mt-2 divide-y divide-line rounded-[1.25rem] border border-line px-4">{c.names.map((x) => { const r = by.get(x.domain) ?? {}; return (
              <li key={x.domain} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3"><span className="min-w-0 grow basis-52"><span className="flex items-center gap-2"><DomainName name={x.domain} />{r.score != null && <ScoreBadge score={r.score} domain={x.domain} row={r} />}</span><span className="num block text-[0.8125rem] text-ink-3">asked for about every {x.every < 9.95 ? x.every.toFixed(1) : Math.round(x.every)} s</span></span>
                {r.racing ? <><Tick checked={!!r.first} onChange={(first) => save(x.domain, { first })}>Goes first</Tick>{on.length > 1 && <div className={busy === x.domain ? "opacity-60" : ""}><AccountSelect size="sm" value={r.chosen ?? c.account} onChange={(registrar) => save(x.domain, { registrar })} /></div>}</> : <Tag tone="neutral">Not set up yet</Tag>}</li>); })}</ul></section>)}</div>}
      </Sheet>
    </>
  );
}
