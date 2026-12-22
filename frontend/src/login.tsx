import { motion } from "motion/react";
import { useState } from "react";
import { api, queryClient } from "@/lib/api";
import { useSession } from "@/lib/store";
import { Button, Field, Input } from "@/ui/controls";

export async function loadSession() {
  const s = await api("/api/auth/state");
  useSession.getState().set({ user: s.user ? String(s.user.username ?? s.user) : null, setupNeeded: s.setup_needed, version: s.version });
}
/** A name falling into the catcher: the mark, set in motion. */
function Catch() {
  return (
    <svg viewBox="0 0 120 96" className="mx-auto h-24" aria-hidden>
      {[60].map((x, i) => <motion.circle key={x} cx={x} r="9" fill="var(--accent)" initial={{ cy: -8, opacity: 0 }} animate={{ cy: [-10, 46, 38, 44], opacity: [0, 1, 1, 1] }} transition={{ duration: 0.9, delay: 0.25 + i * 0.16, times: [0, 0.62, 0.8, 1], ease: ["easeIn", "easeOut", "easeIn"] }} />)}
      <motion.path d="M22 48a38 38 0 0 0 76 0" fill="none" stroke="var(--ink)" strokeWidth="8" strokeLinecap="round" initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ duration: 0.6, ease: [0.22, 1, 0.36, 1] }} />
    </svg>
  );
}
export function Login() {
  const setup = useSession((s) => s.setupNeeded), [err, setErr] = useState(""), [busy, setBusy] = useState(false);
  return (
    <div className="grid h-full place-items-center overflow-y-auto p-6">
      <motion.form initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.45, ease: [0.22, 1, 0.36, 1] }} className="w-full max-w-sm" onSubmit={async (e) => {
        e.preventDefault(); const f = new FormData(e.currentTarget); setBusy(true); setErr("");
        try { await api(`/api/auth/${setup ? "setup" : "login"}`, { method: "POST", body: { username: f.get("username"), password: f.get("password") } }); queryClient.clear(); await loadSession(); } catch (x) { setErr((x as Error).message); setBusy(false); }
      }}>
        <Catch />
        <h1 className="mt-6 text-center text-2xl font-semibold tracking-tight">{setup ? "Create your sign-in" : "Welcome back"}</h1>
        <p className="mt-1 text-center text-ink-3">{setup ? "It protects the console on this machine. Use 8 or more characters." : "Sign in to DropCatch"}</p>
        <div className="mt-7 space-y-4">
          <Field label="Username"><Input name="username" autoComplete="username" required defaultValue="admin" className="h-11" /></Field>
          <Field label="Password"><Input name="password" type="password" autoFocus autoComplete={setup ? "new-password" : "current-password"} required minLength={8} className="h-11" /></Field>
          {err && <p role="alert" className="text-bad">{err}</p>}
          <Button type="submit" variant="primary" busy={busy} className="h-11 w-full">{setup ? "Create and sign in" : "Sign in"}</Button>
        </div>
      </motion.form>
    </div>
  );
}
