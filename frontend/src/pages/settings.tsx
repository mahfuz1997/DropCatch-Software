import { AnimatePresence, motion } from "motion/react";
import { toast } from "sonner";
import { PageHead } from "@/shell";
import { api, refresh, useData } from "@/lib/api";
import { Button, Field, Input, Section, Skeleton, spring, Tick } from "@/ui/controls";
import { useDraft } from "@/ui/list";
import { queryClient } from "@/lib/api";
import { useState } from "react";
import { BackupFields } from "@/ui/backup";
import { SpendingFields } from "@/ui/spending";
import { UpdateStatus } from "@/ui/update";

const CONTACT = [["first_name", "First name"], ["last_name", "Last name"], ["organization", "Organization"], ["email", "Email"], ["phone", "Phone", "+1.5555550100"], ["address1", "Address"], ["address2", "Address, second line"], ["city", "City"], ["state", "State or province"], ["postal_code", "Postal code"], ["country", "Country", "2 letters, such as US"]];
const EVENTS = [["caught", "A name is caught"], ["available", "A watched name is free"], ["lost", "A name is lost"], ["backorder", "A backordered name dropped"], ["price_change", "A price moves"], ["daily_list", "A daily list is ready"], ["renewal", "A name you own is about to expire"], ["update", "A new version is out"]];
const GROUPS = ["spending", "updates", "contact", "smtp", "notify", "telegram", "sedo", "godaddy_auctions", "window", "backup", "trademarks"];
export default function SettingsPage() {
  const { data } = useData("/api/settings"), [gen, setGen] = useState(0);
  if (!data) return <><PageHead title="Settings" /><Skeleton className="h-64" /><Skeleton className="h-64" /></>;
  return <Form key={gen} data={data} again={() => setGen(gen + 1)} />;
}
function Form({ data, again }: { data: any; again: () => void }) {
  const [d, set, dirty] = useDraft<any>(data);
  const g = (k: string, p: any) => set({ [k]: { ...d[k], ...p } });
  const inp = (grp: string, k: string, label: string, opt: { type?: string; hint?: string; ph?: string } = {}) => (
    <Field key={k} label={label} hint={opt.hint}><Input placeholder={opt.ph} type={opt.type ?? "text"} autoComplete="off" value={d[grp]?.[k] ?? ""} onChange={(e) => g(grp, { [k]: opt.type === "number" && e.target.value !== "" ? +e.target.value : e.target.value })} /></Field>);
  const save = async () => {
    const body = Object.fromEntries(GROUPS.map((k) => [k, d[k]]));
    for (const [k, n] of [["port", d.smtp?.port]]) if (n === "") throw new Error(`Enter the SMTP ${k}`);
    if (Object.values(d.window ?? {}).some((v) => v === "")) throw new Error("Fill in all three window settings");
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
      <Section title="Backups" sub="A copy of everything DropCatch knows: accounts, watches, portfolio and history."><BackupFields d={d.backup} set={(p) => g("backup", p)} /></Section>
      <Section title="Trademark check" sub={<>Keeps auto-register away from made-up words that are someone's EU trademark. Ordinary words are only noted. It needs a free key: sign up at <a className="text-ink underline" href="https://dev.euipo.europa.eu/" target="_blank" rel="noopener noreferrer">dev.euipo.europa.eu</a>, create an app and subscribe it to Trademark Search. EUIPO asks for proof of identity first. The US register isn't covered: it has no free search by word.</>}>
        <div className={grid}>{inp("trademarks", "client_id", "EUIPO client ID")}{inp("trademarks", "client_secret", "EUIPO client secret", { type: "password" })}</div><div className="mt-4"><Tick checked={!!d.trademarks.block} onChange={(block) => g("trademarks", { block })} tip="If the register doesn't answer, the name is bought as usual. Your own Register button always works.">Don't auto-register a trademarked made-up word</Tick></div></Section>
      <Section title="Registrant contact" sub="Sent with each registration by registrars that ask for it: Namecheap, GoDaddy, Gandi and Route 53."><div className={grid}>{CONTACT.map(([k, l, hint]) => inp("contact", k, l, { ph: hint }))}</div></Section>
      <Section title="Alerts" sub="Sent by email and Telegram."><div className="flex flex-wrap gap-x-8 gap-y-3">{EVENTS.map(([k, l]) => <Tick key={k} checked={!!d.notify[k]} onChange={(v) => g("notify", { [k]: v })}>{l}</Tick>)}</div></Section>
      <Section title="Email" sub="Any SMTP server. For Gmail use smtp.gmail.com, port 587 and an app password." action={<Button onClick={async () => { await save(); await api("/api/settings/test-email", { method: "POST" }); await done(); toast.success("Test email sent"); }}>Send a test</Button>}>
        <div className={grid}>{inp("smtp", "host", "Server")}{inp("smtp", "port", "Port", { type: "number" })}{inp("smtp", "username", "Username")}{inp("smtp", "password", "Password", { type: "password" })}{inp("smtp", "from", "From")}{inp("smtp", "to", "Send alerts to")}</div>
        <div className="mt-4"><Tick checked={!!d.smtp.starttls} onChange={(starttls) => g("smtp", { starttls })}>Use STARTTLS</Tick></div></Section>
      <Section title="Telegram" sub={<>Message <b className="text-ink">@BotFather</b>, send <code className="font-mono text-ink">/newbot</code> and paste the token here. Open your new bot, press Start, then find your chat ID. For a group, add the bot and send a message there first.</>}
        action={<div className="flex gap-2"><Button onClick={async () => { await save(); const r = await api("/api/settings/telegram-chat", { method: "POST" }); await done(); toast.success(`Chat found${r.name ? `: ${r.name}` : ""}. Now send a test.`); }}>Find my chat ID</Button><Button onClick={async () => { await save(); await api("/api/settings/test-telegram", { method: "POST" }); await done(); toast.success("Test message sent"); }}>Send a test</Button></div>}>
        <div className={grid}>{inp("telegram", "bot_token", "Bot token", { type: "password" })}{inp("telegram", "chat_id", "Chat ID")}</div><div className="mt-4"><Tick checked={d.telegram.enabled !== false} onChange={(enabled) => g("telegram", { enabled })}>Send alerts to Telegram</Tick></div></Section>
      <Section title="Marketplace keys" sub="For price alerts."><div className={grid}>{inp("sedo", "partner_id", "Sedo partner ID")}{inp("sedo", "sign_key", "Sedo sign key", { type: "password" })}{inp("godaddy_auctions", "api_key", "GoDaddy Auctions API key", { type: "password" })}</div></Section>
      <Section title="Automatic drop windows" sub="When a watched name enters pending delete, a window is scheduled around its predicted drop."><div className={grid}>{inp("window", "lead_minutes", "Start before (minutes)", { type: "number" })}{inp("window", "after_minutes", "Keep going after (minutes)", { type: "number" })}{inp("window", "interval_ms", "Request every (ms)", { type: "number" })}</div></Section>
      <AnimatePresence>{dirty && <motion.div initial={{ y: 60, opacity: 0 }} animate={{ y: 0, opacity: 1 }} exit={{ y: 60, opacity: 0 }} transition={spring} className="sticky bottom-0 z-20 flex items-center justify-between gap-4 rounded-full border border-line-strong bg-raised py-2.5 pr-2.5 pl-6 shadow-pop"><span className="text-ink-2">You have unsaved changes</span><div className="flex gap-2"><Button variant="ghost" onClick={again}>Discard</Button><Button variant="primary" onClick={async () => { await save(); await done(); toast.success("Settings saved"); }}>Save settings</Button></div></motion.div>}</AnimatePresence>
    </>
  );
}
