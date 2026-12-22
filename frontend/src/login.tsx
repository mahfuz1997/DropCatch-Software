import { motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { calm, FlapBoard, type Tile } from "@/fx/flap-engine";
import { api, queryClient } from "@/lib/api";
import { useSession } from "@/lib/store";
import { Button, Field, Input } from "@/ui/controls";

export async function loadSession() {
  const s = await api("/api/auth/state");
  useSession.getState().set({ user: s.user ? String(s.user.username ?? s.user) : null, setupNeeded: s.setup_needed, version: s.version });
}
/** A wall of blank tiles that spells its message above the form, and turns over where the pointer goes. */
function useWall(message: string, leaving: boolean) {
  const ref = useRef<HTMLCanvasElement>(null), board = useRef<FlapBoard | null>(null), [box, setBox] = useState({ w: innerWidth, h: innerHeight });
  const w = box.w < 640 ? 24 : 44, h = Math.round(w * 1.4), cols = Math.ceil((box.w + 4) / (w + 4)), rows = Math.ceil((box.h + 4) / (h + 4));
  useEffect(() => {
    const b = new FlapBoard(ref.current!), size = () => setBox({ w: innerWidth, h: innerHeight }), move = (e: PointerEvent) => { if (!(e.target as Element).closest("form")) b.touch(e.clientX, e.clientY, "fill:--accent"); };
    board.current = b; addEventListener("resize", size); addEventListener("pointermove", move);
    return () => { b.dispose(); removeEventListener("resize", size); removeEventListener("pointermove", move); };
  }, []);
  useEffect(() => { board.current!.size({ cols, rows, w, h, gap: 4, rowGap: 4 }); }, [cols, rows, w, h]);
  useEffect(() => {
    const row = Math.max(0, Math.floor((box.h / 2 - 215) / (h + 4)) - 1), from = Math.floor((cols - message.length) / 2);
    const tiles: Tile[] = Array.from({ length: cols * rows }, (_, i) => { const c = (i % cols) - from; return leaving ? { c: " ", tone: "fill:--accent" } : { c: Math.floor(i / cols) === row ? message[c] ?? " " : " ", tone: "" }; });
    const mx = cols / 2, my = rows / 2;
    board.current!.show(tiles, leaving ? (c, r) => Math.hypot(c - mx, (r - my) * 1.4) * 22 : (c) => Math.max(0, c - from) * 40, leaving ? 0 : 3);
  }, [message, leaving, cols, rows, w]); // eslint-disable-line
  return ref;
}
export function Login() {
  const setup = useSession((s) => s.setupNeeded), [err, setErr] = useState(""), [busy, setBusy] = useState(false), [leaving, setLeaving] = useState(false);
  const wall = useWall(err ? "TRY AGAIN" : setup ? "HELLO" : "WELCOME BACK", leaving);
  return (
    <div className="relative h-full overflow-hidden">
      <canvas ref={wall} aria-hidden className="absolute top-0 left-0" />
      <div className="relative grid h-full place-items-center overflow-y-auto p-6">
        <motion.form initial={{ opacity: 0, y: 14 }} animate={leaving ? { opacity: 0, scale: 0.97 } : { opacity: 1, y: 0 }} transition={{ duration: leaving ? 0.2 : 0.45, ease: [0.22, 1, 0.36, 1] }} className="w-full max-w-sm rounded-2xl border border-line-strong bg-bg p-7 shadow-pop" onSubmit={async (e) => {
          e.preventDefault(); const f = new FormData(e.currentTarget); setBusy(true); setErr("");
          try { await api(`/api/auth/${setup ? "setup" : "login"}`, { method: "POST", body: { username: f.get("username"), password: f.get("password") } }); queryClient.clear(); if (!calm()) { setLeaving(true); await new Promise((r) => setTimeout(r, 620)); } await loadSession(); } catch (x) { setErr((x as Error).message); setBusy(false); setLeaving(false); }
        }}>
          <h1 className="text-xl font-semibold tracking-tight">{setup ? "Create your sign-in" : "Sign in to DropCatch"}</h1>
          {setup && <p className="mt-1 text-ink-3">It protects the console on this machine. Use 8 or more characters.</p>}
          <div className="mt-6 space-y-4">
            <Field label="Username"><Input name="username" autoComplete="username" required defaultValue="admin" className="h-11" /></Field>
            <Field label="Password"><Input name="password" type="password" autoFocus autoComplete={setup ? "new-password" : "current-password"} required minLength={8} className="h-11" /></Field>
            {err && <p role="alert" className="text-bad">{err}</p>}
            <Button type="submit" variant="primary" busy={busy} className="h-11 w-full">{setup ? "Create and sign in" : "Sign in"}</Button>
          </div>
        </motion.form>
      </div>
    </div>
  );
}
