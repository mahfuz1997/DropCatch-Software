// Every page but Today. They are one file of their own, read right after the first screen is there (main.tsx).
import type { ComponentType } from "react";
import Accounts from "./accounts";
import Backorders from "./backorders";
import CalendarPage from "./calendar";
import Check from "./check";
import Closeouts from "./closeouts";
import Decisions from "./decisions";
import Drops from "./drops";
import Filters from "./filters";
import Geo from "./geo";
import { Brands, Short } from "./kinds";
import Offers from "./offers";
import Plan from "./plan";
import Portfolio from "./portfolio";
import Prices from "./prices";
import Race from "./race";
import Results from "./results";
import Rules from "./rules";
import Sales from "./sales";
import Schedule from "./schedule";
import Score from "./score";
import ServerPage from "./server";
import Settings from "./settings";
import Shortlist from "./shortlist";
import Watch from "./watch";
import Words from "./words";

export default { "/drops": Drops, "/closeouts": Closeouts, "/geo": Geo, "/words": Words, "/short": Short, "/brands": Brands, "/filters": Filters, "/decisions": Decisions, "/calendar": CalendarPage, "/shortlist": Shortlist, "/plan": Plan, "/offers": Offers, "/watch": Watch, "/schedule": Schedule, "/race": Race, "/backorders": Backorders, "/server": ServerPage, "/score": Score, "/rules": Rules, "/prices": Prices, "/sales": Sales, "/check": Check, "/portfolio": Portfolio, "/results": Results, "/accounts": Accounts, "/settings": Settings } as Record<string, ComponentType>;
