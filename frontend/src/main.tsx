import "./index.css";
import { QueryClientProvider } from "@tanstack/react-query";
import { MotionConfig } from "motion/react";
import { type ComponentType, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { Toaster } from "sonner";
import { WindowFrame } from "@/ui/window-frame";
import { Redirect, Route, Switch } from "wouter";
import { firstData, queryClient } from "@/lib/api";
import { firstLook, useSession } from "@/lib/store";
import { Button, ConfirmHost } from "@/ui/controls";
import { installCopy } from "@/ui/domain";
import { loadSession, Login } from "./login";
import Today from "./pages/today";
import { PAGES, Shell } from "./shell";

/** The other pages, once their file has been read. Each opens at once from then on. */
let rest: Record<string, ComponentType> | undefined, reading: Promise<void> | undefined;
const readRest = () => (reading ??= import("./pages/rest").then((m) => { rest = m.default; }, (e) => { reading = undefined; throw e; }));
/** Once nothing else is going on. Safari doesn't tell, so there it is a moment later. */
const whenQuiet = (f: () => void) => { if ("requestIdleCallback" in window) requestIdleCallback(f, { timeout: 600 }); else setTimeout(f, 200); };
const Failed = ({ text, again }: { text: string; again: () => void }) => <div className="grid h-full place-content-center gap-4 text-center"><p>{text}</p><Button onClick={again}>Try again</Button></div>;
function Page({ at }: { at: string }) {
  const C = rest?.[at], [err, setErr] = useState(false), [, there] = useState(false);
  useEffect(() => { if (!C) readRest().then(() => there(true), () => setErr(true)); }, []); // eslint-disable-line
  return C ? <C /> : err ? <Failed text="DropCatch isn't answering. Check that it is still running." again={() => location.reload()} /> : null;
}

function App() {
  const user = useSession((s) => s.user), [err, setErr] = useState("");
  const load = () => loadSession().then(() => setErr(""), (e) => setErr(e.message));
  useEffect(() => { if (user === undefined) load(); else whenQuiet(() => readRest().catch(() => {})); }, [user]); // eslint-disable-line
  if (user === undefined) return err ? <Failed text={err} again={load} /> : null;
  if (user === null) return <Login />;
  return <Shell><Switch>{PAGES.map(({ to }) => <Route key={to} path={to}>{to === "/" ? <Today /> : <Page at={to} />}</Route>)}<Route><Redirect to="/" replace /></Route></Switch></Shell>;
}

const NOTE_BUTTON = { height: "1.75rem", padding: "0 0.75rem", borderRadius: "999px", fontWeight: 600 };
installCopy();
// The letters of this look are read before the first text is laid out: a theme's own ones, or Original's plain Latin ones
document.fonts.forEach((f) => { if (document.getElementById("look") ? f.unicodeRange === "U+0-10FFFF" : f.family.includes("Geist Variable") && f.unicodeRange.startsWith("U+0-FF")) f.load().catch(() => {}); });
/** Who is signed in, what the first screen shows and, for any page but Today, its file. Whatever fails here is asked for again on the screen itself, which says why. */
const ready = Promise.allSettled([loadSession().then(firstData), location.pathname !== "/" && readRest()]);
firstLook().then(() => Promise.race([ready, new Promise((r) => setTimeout(r, 400))])).then(() => createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={queryClient}>
    <MotionConfig reducedMotion="user">
      <App />
      <ConfirmHost />
      <WindowFrame />
      {/* The buttons of a message work over an open window too, and pressing one doesn't close that window */}
      <div className="contents" onPointerDown={(e) => e.stopPropagation()}>
        <Toaster position="bottom-right" offset={20} style={{ pointerEvents: "auto" }} toastOptions={{ style: { background: "var(--raised)", color: "var(--ink)", border: "1px solid var(--line-strong)", borderRadius: "0.875rem", boxShadow: "var(--shadow-pop)", fontFamily: "var(--font-sans)" },
          actionButtonStyle: { ...NOTE_BUTTON, background: "var(--ink)", color: "var(--bg)" }, cancelButtonStyle: { ...NOTE_BUTTON, background: "transparent", color: "var(--ink-2)" }, classNames: { success: "[&_[data-icon]]:text-ok", error: "[&_[data-icon]]:text-bad", description: "!text-ink-2" } }} />
      </div>
    </MotionConfig>
  </QueryClientProvider>,
));
