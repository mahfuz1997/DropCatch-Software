import "./index.css";
import { QueryClientProvider } from "@tanstack/react-query";
import { MotionConfig } from "motion/react";
import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { Toaster } from "sonner";
import { WindowFrame } from "@/ui/window-frame";
import { Redirect, Route, Switch } from "wouter";
import { queryClient } from "@/lib/api";
import { firstLook, useSession } from "@/lib/store";
import { Button, ConfirmHost } from "@/ui/controls";
import { installCopy } from "@/ui/domain";
import { loadSession, Login } from "./login";
import Accounts from "./pages/accounts";
import Backorders from "./pages/backorders";
import CalendarPage from "./pages/calendar";
import Check from "./pages/check";
import Closeouts from "./pages/closeouts";
import Decisions from "./pages/decisions";
import Drops from "./pages/drops";
import Filters from "./pages/filters";
import Geo from "./pages/geo";
import { Brands, Short } from "./pages/kinds";
import Offers from "./pages/offers";
import Plan from "./pages/plan";
import Portfolio from "./pages/portfolio";
import Prices from "./pages/prices";
import Sales from "./pages/sales";
import Race from "./pages/race";
import Results from "./pages/results";
import Rules from "./pages/rules";
import Schedule from "./pages/schedule";
import Score from "./pages/score";
import ServerPage from "./pages/server";
import Settings from "./pages/settings";
import Shortlist from "./pages/shortlist";
import Today from "./pages/today";
import Watch from "./pages/watch";
import Words from "./pages/words";
import { Shell } from "./shell";

const PAGES = { "/": Today, "/drops": Drops, "/closeouts": Closeouts, "/geo": Geo, "/words": Words, "/short": Short, "/brands": Brands, "/filters": Filters, "/decisions": Decisions, "/calendar": CalendarPage, "/shortlist": Shortlist, "/plan": Plan, "/offers": Offers, "/watch": Watch, "/schedule": Schedule, "/race": Race, "/backorders": Backorders, "/server": ServerPage, "/score": Score, "/rules": Rules, "/prices": Prices, "/sales": Sales, "/check": Check, "/portfolio": Portfolio, "/results": Results, "/accounts": Accounts, "/settings": Settings };

function App() {
  const user = useSession((s) => s.user), [err, setErr] = useState("");
  const load = () => loadSession().then(() => setErr(""), (e) => setErr(e.message));
  useEffect(() => { load(); }, []);
  if (user === undefined) return err ? <div className="grid h-full place-content-center gap-4 text-center"><p>{err}</p><Button onClick={load}>Try again</Button></div> : null;
  if (user === null) return <Login />;
  return <Shell><Switch>{Object.entries(PAGES).map(([p, C]) => <Route key={p} path={p}><C /></Route>)}<Route><Redirect to="/" replace /></Route></Switch></Shell>;
}

const NOTE_BUTTON = { height: "1.75rem", padding: "0 0.75rem", borderRadius: "999px", fontWeight: 600 };
installCopy();
firstLook().then(() => createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={queryClient}>
    <MotionConfig reducedMotion="user">
      <App />
      <ConfirmHost />
      <WindowFrame />
      <Toaster position="bottom-right" offset={20} toastOptions={{ style: { background: "var(--raised)", color: "var(--ink)", border: "1px solid var(--line-strong)", borderRadius: "0.875rem", boxShadow: "var(--shadow-pop)", fontFamily: "var(--font-sans)" },
        actionButtonStyle: { ...NOTE_BUTTON, background: "var(--ink)", color: "var(--bg)" }, cancelButtonStyle: { ...NOTE_BUTTON, background: "transparent", color: "var(--ink-2)" }, classNames: { success: "[&_[data-icon]]:text-ok", error: "[&_[data-icon]]:text-bad", description: "!text-ink-2" } }} />
    </MotionConfig>
  </QueryClientProvider>,
));
