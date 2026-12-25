import { motion } from "motion/react";
import { useState } from "react";
import { api, queryClient } from "@/lib/api";
import { useSession } from "@/lib/store";
import { calm } from "@/lib/util";
import { Mark } from "@/shell";
import { Button, Field, Input } from "@/ui/controls";

export async function loadSession() {
  const s = await api("/api/auth/state");
  useSession.getState().set({ user: s.user ? String(s.user.username ?? s.user) : null, setupNeeded: s.setup_needed, version: s.version });
}
const EASE = [0.16, 1, 0.3, 1] as const;
export function Login() {
  const setup = useSession((s) => s.setupNeeded), [err, setErr] = useState(""), [busy, setBusy] = useState(false), [inside, setInside] = useState(false);
  return (
    <div className="glow grid h-full p-4 lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
      <motion.div aria-hidden className="tile-grad relative hidden overflow-hidden rounded-[2.25rem] lg:block" style={{ transformOrigin: "left center" }} initial={{ opacity: 0, scale: 0.94 }} animate={inside ? { opacity: 1, scale: 2.4 } : { opacity: 1, scale: 1 }} transition={{ duration: inside ? 0.55 : 0.9, ease: inside ? [0.5, 0, 0.2, 1] : EASE }}>
        <motion.div animate={{ opacity: inside ? 0 : 1 }} transition={{ duration: 0.15 }} className="absolute inset-x-12 bottom-12 text-[min(8.5rem,8.6vw)] leading-[0.95] font-[650] tracking-[-0.06em]">
          {["Names", "drop.", "You catch."].map((w, i) => <span key={w} className="block overflow-hidden pb-[0.12em]"><motion.span className="block" initial={{ y: "105%" }} animate={{ y: 0 }} transition={{ duration: 0.9, delay: 0.2 + i * 0.12, ease: EASE }}>{w}</motion.span></span>)}
        </motion.div>
      </motion.div>
      <div className="grid place-items-center overflow-y-auto p-6">
        <motion.form initial={{ opacity: 0, y: 20 }} animate={{ opacity: inside ? 0 : 1, y: 0 }} transition={{ duration: inside ? 0.2 : 0.7, delay: inside ? 0 : 0.25, ease: EASE }} className="t-login w-full max-w-sm" onSubmit={async (e) => {
          e.preventDefault(); const f = new FormData(e.currentTarget); setBusy(true); setErr("");
          try {
            await api(`/api/auth/${setup ? "setup" : "login"}`, { method: "POST", body: { username: f.get("username"), password: f.get("password") } }); queryClient.clear();
            if (!calm()) { setInside(true); await new Promise((r) => setTimeout(r, 480)); }
            await loadSession();
          } catch (x) { setErr((x as Error).message); setBusy(false); setInside(false); }
        }}>
          <Mark className="size-14" />
          <h1 className="mt-7 text-5xl leading-none font-[650] tracking-[-0.05em]">{setup ? "Create your sign-in" : "Sign in"}</h1>
          {setup && <p className="mt-3 text-ink-2">It protects the console on this machine. Use 8 or more characters.</p>}
          <div className="mt-9 space-y-5">
            <Field label="Username"><Input name="username" autoComplete="username" required defaultValue="admin" className="h-13 text-base" /></Field>
            <Field label="Password"><Input name="password" type="password" autoFocus autoComplete={setup ? "new-password" : "current-password"} required minLength={8} className="h-13 text-base" /></Field>
            {err && <p role="alert" className="text-bad">{err}</p>}
            <Button type="submit" variant="primary" busy={busy} className="h-13 w-full text-base">{setup ? "Create and sign in" : "Sign in"}</Button>
          </div>
        </motion.form>
      </div>
    </div>
  );
}
