import { ExternalLink } from "lucide-react";
import { api, refresh, setData } from "@/lib/api";
import { ago, int } from "@/lib/util";
import { Button, confirm, Section, Switch, SwitchRow, Working } from "./controls";
import { forgetPrices } from "./price";
import { dayName } from "./reports";

const PATH = "/api/reports";
const some = (k: number) => `${int(k)} sale${k === 1 ? "" : "s"}`;

/** NameHot's sales, which the app reads by itself every day. `bio`: may it learn from what NameBio reported? */
export function NameHot({ n, bio }: { n: any; bio: boolean }) {
  const every = n.sales + n.twins, theirs = !bio && n.learns ? n.namebio : 0;
  const all = async (method: string, body?: unknown) => { const s = await api(`${PATH}/namehot`, { method, body }); setData(PATH, () => s); await refresh("/api/estimates", "/api/summary"); };
  const learn = async (learns: boolean) => { const s = await api(`${PATH}/source`, { method: "PUT", body: { source: "NameHot", learns } }); setData(PATH, () => s); forgetPrices(); };
  const remove = async () => {
    if (!(await confirm({ title: `Remove all ${some(every)} from NameHot?`, body: "Your own reports and finds stay. NameHot is not read again until you switch it on.", action: "Remove", danger: true }))) return;
    await all("DELETE"); forgetPrices();
  };
  return (
    <Section title="Sales from NameHot" sub="DropCatch reads the new ones by itself, every day. A sale that is in your reports or finds too is kept once." action={<Switch checked={n.enabled} label="Read NameHot's sales every day" onChange={(on) => all("PUT", { on })} />}>
      {every > 0 && <p className="text-ink-2"><b className="num font-semibold text-ink">{some(n.sales)}</b> since {dayName(n.first, true)}.{n.twins > 0 && ` ${int(n.twins)} more ${n.twins === 1 ? "is" : "are"} in your own lists and only ${n.twins === 1 ? "counts" : "count"} there.`}</p>}
      {n.running ? <div className="mt-2 flex items-center gap-3 text-ink-3"><Working />{n.doing && <span className="num">Reading {n.doing}</span>}</div>
        : !n.enabled ? <p className="mt-2 text-ink-3">Switched off.{every > 0 && " What it has read stays."}</p>
        : n.message ? <p className="mt-2 text-warn">{n.message}. It tries again by itself.</p>
        : <p className="mt-2 text-ink-3">{n.updated ? `Last read ${ago(n.updated)}, ${n.new ? `${int(n.new)} new` : "nothing new"}.` : "It begins a few minutes after the app opens."}</p>}
      <div className="mt-4 flex flex-wrap items-center gap-2">
        {n.enabled && <Button size="sm" disabled={n.running} onClick={() => all("POST")}>Read now</Button>}
        {!n.enabled && every > 0 && <Button size="sm" variant="danger" onClick={remove}>Remove its sales</Button>}
        <a href={n.site} target="_blank" rel="noopener noreferrer" className="inline-flex h-8 items-center gap-1.5 rounded-full px-3 text-[0.8125rem] font-semibold text-ink-2 hover:bg-hover hover:text-ink"><ExternalLink className="size-3.5" />NameHot.com</a>
      </div>
      {(n.enabled || every > 0) && <div className="mt-4 border-t border-line pt-4"><SwitchRow title="Learn from NameHot sales" checked={n.learns} onChange={learn}>
        {n.learns ? "The score learns from the names, and the price estimates from the prices. Not from auctions, nor from prices people post themselves: those are mostly their best ones." : "Off: the sales only show beside names like them."}
        {theirs > 0 && ` ${int(theirs)} came from NameBio and teach nothing until "Learn from NameBio sales" is on.`}</SwitchRow></div>}
    </Section>
  );
}
