import { AnimatePresence, motion } from "motion/react";
import { Download } from "lucide-react";
import { toast } from "sonner";
import { PageHead, useSummary } from "@/shell";
import { api, refresh, useData } from "@/lib/api";
import { Button, confirm, Field, Input, Section, Select, Skeleton, spring, SwitchRow, Tick } from "@/ui/controls";
import { ago, cn, saveFile } from "@/lib/util";
import { setDaily, useDraft } from "@/ui/list";
import { queryClient } from "@/lib/api";
import { useState } from "react";
import { BackupFields } from "@/ui/backup";
import { SpendingFields } from "@/ui/spending";
import { UpdateStatus } from "@/ui/update";
import { AvoidFields } from "@/ui/avoid";

const CONTACT = [["first_name", "First name"], ["last_name", "Last name"], ["organization", "Organization"], ["email", "Email"], ["phone", "Phone", "+1.5555550100"], ["address1", "Address"], ["address2", "Address, second line"], ["city", "City"], ["state", "State or province"], ["postal_code", "Postal code"], ["country", "Country", "2 letters, such as US"]];
const EVENTS = [["caught", "A name is caught"], ["available", "A watched name is free"], ["lost", "A name is lost"], ["backorder", "A backordered name dropped"], ["price_change", "A price moves"], ["daily_list", "A daily list is ready"], ["plan", "The best names dropping today, each morning"], ["renewal", "A name you own is about to expire"], ["update", "A new version is out"], ["precheck", "Something would stop a purchase today"], ["offer", "An offer waits for you"], ["filter", "A new name fits one of my filters"], ["weekly", "A summary every Monday"], ["report", "A day's sales are waiting to be pasted"]];
const GROUPS = ["spending", "updates", "contact", "smtp", "notify", "telegram", "sedo", "godaddy_auctions", "window", "droptimes", "boost", "backup", "trademarks", "avoid", "quiet", "blocklist", "taste", "buyers"];
export default function SettingsPage() {
  const { data } = useData("/api/settings"), [gen, setGen] = useState(0);
  if (!data) return <><PageHead title="Settings" /><Skeleton className="h-64" /><Skeleton className="h-64" /></>;
  return <Form key={gen} data={data} again={() => setGen(gen + 1)} />;
}
function Form({ data, again }: { data: any; again: () => void }) {
  const [d, set, dirty] = useDraft<any>(data), { data: sum } = useSummary();
  const g = (k: string, p: any) => set({ [k]: { ...d[k], ...p } });
  const inp = (grp: string, k: string, label: string, opt: { type?: string; hint?: string; ph?: string; min?: number; max?: number; disabled?: boolean } = {}) => (
    <Field key={k} label={label} hint={opt.hint}><Input placeholder={opt.ph} min={opt.min} max={opt.max} disabled={opt.disabled} type={opt.type ?? "text"} autoComplete="off" value={d[grp]?.[k] ?? ""} onChange={(e) => g(grp, { [k]: opt.type === "number" && e.target.value !== "" ? +e.target.value : e.target.value })} /></Field>);
  const save = async () => {
    const body = Object.fromEntries(GROUPS.map((k) => [k, d[k]]));
    for (const [k, n] of [["port", d.smtp?.port]]) if (n === "") throw new Error(`Enter the SMTP ${k}`);
    if ([...Object.values(d.window ?? {}), ...Object.values(d.droptimes ?? {}), ...Object.values(d.boost ?? {})].some((v) => v === "")) throw new Error("Fill in all the drop window settings");
    await api("/api/settings", { method: "PUT", body });
  };
  const done = async () => { await queryClient.refetchQueries({ queryKey: ["/api/settings"] }); again(); await refresh("/api/summary"); };
  const grid = "grid gap-4 sm:grid-cols-2 lg:grid-cols-3";
  return (
    <>
      <PageHead title="Settings" />
      <Section title="Updates" sub="New versions come from this project's GitHub releases. Your data, accounts and settings are kept."><UpdateStatus />
        <div className="mt-4 flex flex-wrap gap-x-8 gap-y-3"><Tick checked={!!d.updates.check} onChange={(check) => g("updates", { check })}>Look for new versions every few hours</Tick><Tick checked={!!d.updates.auto} onChange={(auto) => g("updates", { auto })} tip="Only when no race or window is running or due within the hour. DropCatch closes for a few seconds and starts again in the tray.">Install them by itself when nothing is about to drop</Tick></div></Section>
      <Section title="Spending limits" sub="Hold back what DropCatch buys by itself: auto-register, scheduled windows and races. A name you register with the Register button is still bought. Days and months are UTC."><SpendingFields d={d.spending} set={(p) => g("spending", p)} /></Section>
      <Section title="Never buy by itself" sub="Names about these are left to you, whatever they score. You can still register one with the Register button. Scores don't change."><AvoidFields d={d.avoid} set={(p) => g("avoid", p)} />
        <div className="mt-5 flex flex-wrap gap-x-8 gap-y-3 border-t border-line pt-5"><Tick checked={!!d.blocklist.enabled} onChange={(enabled) => g("blocklist", { enabled })}>Download the list of phishing sites every day and mark names on it</Tick>{!!d.blocklist.enabled && <Tick checked={!!d.blocklist.block} onChange={(block) => g("blocklist", { block })}>Don't buy a name on it by itself</Tick>}</div></Section>
      <DailyLists />
      <AskClaude />
      <Section title="Backups" sub="A copy of everything DropCatch knows: accounts, watches, portfolio and history."><BackupFields d={d.backup} set={(p) => g("backup", p)} /></Section>
      <Section title="Trademark check" sub={<>Keeps auto-register away from made-up words that are someone's EU trademark. Ordinary words are only noted. It needs a free key: sign up at <a className="text-ink underline" href="https://dev.euipo.europa.eu/" target="_blank" rel="noopener noreferrer">dev.euipo.europa.eu</a>, create an app and subscribe it to Trademark Search. EUIPO asks for proof of identity first. The US register isn't covered: it has no free search by word.</>}>
        <div className={grid}>{inp("trademarks", "client_id", "EUIPO client ID")}{inp("trademarks", "client_secret", "EUIPO client secret", { type: "password" })}</div><div className="mt-4"><Tick checked={!!d.trademarks.block} onChange={(block) => g("trademarks", { block })} tip="If the register doesn't answer, the name is bought as usual. Your own Register button always works.">Don't auto-register a trademarked made-up word</Tick></div></Section>
      <Section title="Registrant contact" sub="Sent with each registration by registrars that ask for it: Namecheap, GoDaddy, Gandi, Route 53, OpenSRS, Vercel and Internet.bs."><div className={grid}>{CONTACT.map(([k, l, hint]) => inp("contact", k, l, { ph: hint }))}</div></Section>
      <Section title="Alerts" sub="Sent by email and Telegram."><div className="flex flex-wrap gap-x-8 gap-y-3">{EVENTS.map(([k, l]) => <Tick key={k} checked={!!d.notify[k]} onChange={(v) => g("notify", { [k]: v })}>{l}</Tick>)}</div>
        <div className="mt-5 flex flex-wrap items-center gap-x-6 gap-y-3 border-t border-line pt-5"><Tick checked={!!d.quiet.enabled} onChange={(enabled) => g("quiet", { enabled })}>Quiet hours</Tick>{!!d.quiet.enabled && <><Select plain prefix="From" value={String(d.quiet.from)} onChange={(v) => g("quiet", { from: +v })} options={HOURS} /><Select plain prefix="To" value={String(d.quiet.to)} onChange={(v) => g("quiet", { to: +v })} options={HOURS} /></>}<span className="text-ink-3">{d.quiet.enabled ? "This PC's time. Catches, free names and purchase problems still come through; the rest waits and comes as one message." : "Holds minor alerts overnight."}</span></div>
        <Weekly /></Section>
      <Section title="Email" sub="Any SMTP server. For Gmail use smtp.gmail.com, port 587 and an app password." action={<Button onClick={async () => { await save(); await api("/api/settings/test-email", { method: "POST" }); await done(); toast.success("Test email sent"); }}>Send a test</Button>}>
        <div className={grid}>{inp("smtp", "host", "Server")}{inp("smtp", "port", "Port", { type: "number" })}{inp("smtp", "username", "Username")}{inp("smtp", "password", "Password", { type: "password" })}{inp("smtp", "from", "From")}{inp("smtp", "to", "Send alerts to")}</div>
        <div className="mt-4"><Tick checked={!!d.smtp.starttls} onChange={(starttls) => g("smtp", { starttls })}>Use STARTTLS</Tick></div></Section>
      <Section title="Telegram" sub={<>Message <b className="text-ink">@BotFather</b>, send <code className="font-mono text-ink">/newbot</code> and paste the token here. Open your new bot, press Start, then find your chat ID. For a group, add the bot and send a message there first.</>}
        action={<div className="flex gap-2"><Button onClick={async () => { await save(); const r = await api("/api/settings/telegram-chat", { method: "POST" }); await done(); toast.success(`Chat found${r.name ? `: ${r.name}` : ""}. Now send a test.`); }}>Find my chat ID</Button><Button onClick={async () => { await save(); await api("/api/settings/test-telegram", { method: "POST" }); await done(); toast.success("Test message sent"); }}>Send a test</Button></div>}>
        <div className={grid}>{inp("telegram", "bot_token", "Bot token", { type: "password" })}{inp("telegram", "chat_id", "Chat ID")}</div><div className="mt-4"><Tick checked={d.telegram.enabled !== false} onChange={(enabled) => g("telegram", { enabled })}>Send alerts to Telegram</Tick></div>
        <div className="mt-3"><Tick checked={!!d.telegram.buttons} onChange={(buttons) => g("telegram", { buttons })} tip="Register asks once more and shows the price. Only your own private chat with the bot gets the buttons.">Add Register, Skip and Stop all buying buttons</Tick></div>
        {!!d.telegram.buttons && <p className={cn("mt-2 max-w-[80ch]", sum?.telegram?.error ? "text-bad" : "text-ink-3")}>{sum?.telegram?.error ? `The buttons don't work now: ${sum.telegram.error}.` : /^\d+$/.test(String(d.telegram.chat_id ?? "").trim()) || !d.telegram.chat_id ? "DropCatch must be running to act on a press. If you also have it on a server, switch the buttons on in one of the two." : "That chat ID is a group. Buttons only go to a private chat, because anyone in a group could press them."}</p>}</Section>
      <Section title="Marketplace keys" sub="For price alerts."><div className={grid}>{inp("sedo", "partner_id", "Sedo partner ID")}{inp("sedo", "sign_key", "Sedo sign key", { type: "password" })}{inp("godaddy_auctions", "api_key", "GoDaddy Auctions API key", { type: "password" })}</div></Section>
      <Section title="Automatic drop windows" sub="When a watched name enters pending delete, a window is scheduled around its predicted drop."><div className={grid}>{inp("window", "lead_minutes", "Start before (minutes)", { type: "number" })}{inp("window", "after_minutes", "Keep going after (minutes)", { type: "number" })}{inp("window", "interval_ms", "Request every (ms)", { type: "number" })}</div>
        <div className="mt-6 grid gap-x-12 gap-y-6 lg:grid-cols-2">
          <div><Tick checked={!!d.droptimes.focus} onChange={(focus) => g("droptimes", { focus })}>Ask fastest around the moment a name should drop</Tick><p className="mt-1.5 mb-4 max-w-[62ch] text-ink-3">For .com and .net the moment comes from the name's place in that day's deletion run. For other extensions it is learned from the names you lose. Requests are sent less often before it. A registrar's own request limit still applies.</p>
            {d.droptimes.focus && <><Tick checked={d.droptimes.live !== false} onChange={(live) => g("droptimes", { live })}>Follow the day's .com and .net run while it goes</Tick><p className="mt-1.5 mb-4 max-w-[62ch] text-ink-3">A run can be up to a minute early or late. While names you race for are near, the app asks the registry about one name every ten seconds, sees how far the run is, and moves your windows' fast part with it. It asks nothing when you race for no .com or .net name.</p></>}
            {inp("droptimes", "fast_ms", "Then request every (ms)", { type: "number", min: 20, disabled: !d.droptimes.focus })}</div>
          <div><Tick checked={d.boost.spread !== false} onChange={(spread) => g("boost", { spread })}>Spread names that drop together over your accounts</Tick><p className="mt-1.5 mb-5 max-w-[62ch] text-ink-3">For names set to Best for the name. One stays with your usual account unless that is crowded when it drops, and never moves to an account known to charge over 1.5 times as much.</p>
            <Tick checked={d.boost.switch !== false} onChange={(v) => g("boost", { switch: v })}>Go on with another account when one refuses</Tick><p className="mt-1.5 mb-5 max-w-[62ch] text-ink-3">When an account is out of money, blocked or refuses three times in a row in the middle of a race, the next one in your order takes over.</p>
            <Tick checked={!!d.boost.enabled} onChange={(enabled) => g("boost", { enabled })}>Send the best names through several accounts at once</Tick><p className="mt-1.5 mb-4 max-w-[62ch] text-ink-3">Accounts with about the same limit take turns: two that each allow a request a second ask for the name every half second. A registry gives a name to one registrar only. While one account has an open order for it, the others wait. A registrar that charges before it knows may still take the money first and refund it.</p>
            <div className="grid gap-4 sm:grid-cols-2">{inp("boost", "min_score", "For names scoring at least", { type: "number", min: 0, max: 100, disabled: !d.boost.enabled })}{inp("boost", "accounts", "Accounts at once, at most", { type: "number", min: 2, max: 10, disabled: !d.boost.enabled })}</div></div>
        </div></Section>
      <Section title="Lists and hints"><div className="flex flex-wrap items-center gap-x-8 gap-y-3"><Tick checked={!!d.taste.enabled} onChange={(enabled) => g("taste", { enabled })}>Mark names like the ones I starred or bought</Tick><Tick checked={d.buyers.auto !== false} onChange={(auto) => g("buyers", { auto })} tip="Up to 100 names a day: the ones you starred, watch or own, then the best of Daily drops. DropCatch opens the front page of each site on the same name, writes to nobody, and waits while a race is on or close.">Look for possible buyers by itself</Tick></div></Section>
      <AnimatePresence>{dirty && <motion.div initial={{ y: 60, opacity: 0 }} animate={{ y: 0, opacity: 1 }} exit={{ y: 60, opacity: 0 }} transition={spring} className="sticky bottom-0 z-20 flex items-center justify-between gap-4 rounded-full border border-line-strong bg-raised py-2.5 pr-2.5 pl-6 shadow-pop"><span className="text-ink-2">You have unsaved changes</span><div className="flex gap-2"><Button variant="ghost" onClick={again}>Discard</Button><Button variant="primary" onClick={async () => { await save(); await done(); toast.success("Settings saved"); }}>Save settings</Button></div></motion.div>}</AnimatePresence>
    </>
  );
}

const HOURS = Array.from({ length: 24 }, (_, h) => [String(h), `${String(h).padStart(2, "0")}:00`] as [string, string]);
/** The weekly summary as it would be sent now. */
function Weekly() {
  const [open, setOpen] = useState(false), { data } = useData(open ? "/api/weekly" : null);
  return <div className="mt-4"><Button size="sm" onClick={() => setOpen(!open)}>{open ? "Hide this week" : "See this week's summary"}</Button>{open && data && <div className="mt-3 max-w-[70ch] rounded-xl border border-line p-4"><b className="font-medium">{data.subject}</b><pre className="mt-2 font-sans whitespace-pre-wrap text-ink-2">{data.text}</pre><Button size="sm" className="mt-3" onClick={async () => { const r = await api("/api/weekly/send", { method: "POST" }); if (r.error) throw new Error(r.error); toast.success("Sent"); }}>Send it now</Button></div>}</div>;
}
/** Connects the Claude app on this PC (dropcatch/claude.py). Works at once, unlike the form around it. */
function AskClaude() {
  const { data } = useData("/api/claude", 10_000);
  if (!data) return null;
  const get = async () => {
    if (data.made && !(await confirm({ title: "Get a new file?", body: "The connection you have now stops working until you open the new file with the Claude app.", action: "Get new file" }))) return;
    const r = await api("/api/claude/file", { method: "POST" });
    saveFile(r.file, Uint8Array.from(atob(r.b64), (c) => c.charCodeAt(0)), "application/octet-stream");
    await refresh("/api/claude"); toast.success("File saved to your downloads", { description: "Open it with the Claude app." });
  };
  const off = async () => { if (await confirm({ title: "Disconnect Claude?", body: "Claude can't look anything up in DropCatch from then on. You can also remove DropCatch from the extensions in the Claude app.", action: "Disconnect", danger: true })) { await api("/api/claude", { method: "DELETE" }); await refresh("/api/claude"); } };
  return (
    <Section title="Ask Claude" sub="Chat with the Claude app on this PC about which names to buy. It looks up names, scores, prices and possible buyers here, and can't buy or change anything. What it looks up is sent to Claude as part of your chat; your registrar accounts and keys never are."
      action={<div className="flex gap-2">{data.made && <Button variant="danger" onClick={off}>Disconnect</Button>}<Button onClick={get}><Download className="size-4" />{data.made ? "New file" : "Get the file"}</Button></div>}>
      {data.last ? <p className="text-ink-2" role="status">Connected. Claude last looked something up {ago(data.last)}.</p> : <>
        <ol className="max-w-[72ch] list-decimal space-y-1.5 pl-5 text-ink-2"><li>Get the file with the button here.</li><li>In the Claude app for Windows or Mac, open Settings, then Extensions, Advanced settings, and choose Install Extension. Pick <b className="font-medium text-ink">{data.file}</b> from your downloads.</li><li>Start a new chat and ask, for example: "Which names in DropCatch are worth buying under $50?"</li></ol>
        {data.made && <p className="mt-3 text-ink-3" role="status">You got the file {ago(data.made)}. Claude hasn't asked anything yet.</p>}</>}
      <p className="mt-3 text-ink-3">DropCatch must be running while you ask.</p>
    </Section>
  );
}
/** Saved at once, unlike the form around it. */
function DailyLists() {
  const { data } = useData("/api/daily");
  if (!data) return null;
  const off = data.lists.filter((l: any) => !l.on);
  return <Section title="Daily lists"><SwitchRow title="Refresh every list daily" checked={data.all} onChange={(on) => setDaily(on, data.lists)}>{data.all ? "On for all of them. Change the hours in each page's list settings." : `Off for ${off.map((l: any) => l.label).join(", ")}`}</SwitchRow></Section>;
}
