#!/usr/bin/env node
// Opens every page of the app, and everything that opens on it, in every theme and says what is cut off, lies on top
// of something else, sticks out or can't be read. New pages, sheets and menus are found by themselves.
//
//   cd frontend
//   npm run looks                      everything (GitHub does this on every push, in parts)
//   npm run looks -- --page /sales     one page and what it opens, in every theme (several: /sales,/drops)
//   npm run looks -- --look zen,paper  these themes only
//   npm run looks -- --quick           Original and the few themes that together use every shape there is
//   npm run looks -- --part 2/6        the second of six parts
//   npm run looks -- --list            only says what it would look at
//
// It needs Python with the app's packages, and once: npm ci && npx playwright install --only-shell chromium
// The app it opens is tools/looks/demo.py: made-up names, nothing is sent anywhere, nothing is bought.
// What it finds is either put right, or listed in known.json with the reason why it stays: at (page), rule, place and
// text (as patterns), looks (their ids), from (the least contrast that is accepted), why.
import { spawn } from 'node:child_process';
import { appendFileSync, mkdirSync, openSync, readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { createServer } from 'node:net';
import { availableParallelism } from 'node:os';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';

const here = (f) => fileURLToPath(new URL(f, import.meta.url)), read = (f) => readFileSync(here(f), 'utf8');
const { chromium } = createRequire(here('../../frontend/package.json'))('playwright');
const text = { type: 'string' }, yes = { type: 'boolean' };
const { values: ask } = parseArgs({ options: { page: text, look: text, part: { ...text, default: '1/1' }, quick: yes, list: yes, url: text, out: { ...text, default: here('out') }, lanes: { ...text, default: String(Math.min(8, availableParallelism())) } } });
const began = Date.now(), wait = (ms) => new Promise((r) => setTimeout(r, ms)), said = (s) => console.log(`${String(Math.round((Date.now() - began) / 1000)).padStart(4)} s  ${s}`);

const START = '2026-09-23T11:04:00Z'; // the app's clock in every run: a Wednesday in September, an hour before the drop
const AHEAD = (Date.parse(START) - began) / 1000;
const LEAST = 3, LARGE = 1.6; // contrast: less than this can't be read well, or in letters as large as a heading
const WINDOW = [1304, 852], FULL = [1920, 1032], SMALL = [960, 640], TALL = [1920, 0]; // the desktop window as it opens, on a whole screen, as small as it goes, and high enough for the whole page

// ------------------------------------------------------------------ the themes
const THEMES = JSON.parse(read('../themes.json'));
const OWN = Object.fromEntries(['--accent', '--g2', '--g3', '--pop'].map((k, i) => [k, read('../../frontend/src/lib/store.ts').match(/sunset: \[([^\]]+)\]/)[1].match(/#[0-9a-f]{6}/g)[i]]));
const LOOKS = [{ id: 'original', name: 'Original', dark: true, css: '' }, { id: 'original', name: 'Original (light)', dark: false, css: '' }, ...THEMES.map((t) => ({ id: t.id, name: t.name, dark: t.dark, css: read(`../../dropcatch/web/static/themes/${t.id}.css`) }))];
/** The fewest themes that between them use every layout and every shape of tools/themes.json. */
function few() {
  const uses = new Map(THEMES.map((t) => [t.id, new Set(['form', 'lines', 'rows', 'gap', 'foot', 'size', 'big'].flatMap((k) => String(t[k] ?? '').split(' ').filter(Boolean).map((w) => `${k} ${w}`)))]));
  const left = new Set([...uses.values()].flatMap((s) => [...s])), out = [], gives = ([, u]) => [...u].filter((x) => left.has(x)).length;
  while (left.size) { const [id, u] = [...uses].reduce((a, b) => (gives(b) > gives(a) ? b : a)); out.push(id); u.forEach((x) => left.delete(x)); }
  return out;
}
const FEW = ['original', ...few()], chosen = ask.look?.split(',') ?? (ask.quick ? FEW : null), looks = LOOKS.filter((l) => !chosen || chosen.includes(l.id)), fewer = ask.look ? looks : looks.filter((l) => FEW.includes(l.id));

// ------------------------------------------------------------------ the app
async function demo() {
  if (ask.url) return { url: ask.url, stop() {} };
  const port = await new Promise((done) => { const s = createServer().listen(0, '127.0.0.1', () => { const { port: p } = s.address(); s.close(() => done(p)); }); });
  const log = openSync(`${ask.out}/app.log`, 'w'), app = spawn(process.env.PYTHON ?? (process.platform === 'win32' ? 'python' : 'python3'), [here('demo.py'), String(port), String(AHEAD)], { stdio: ['ignore', log, log] });
  const url = `http://127.0.0.1:${port}`, stop = () => app.kill();
  process.on('exit', stop);
  for (let i = 0; i < 1200; i++) {
    if (app.exitCode !== null) throw new Error(`the made-up app did not start:\n${readFileSync(`${ask.out}/app.log`, 'utf8').slice(-2000)}`);
    if (await fetch(`${url}/api/summary`).then((r) => r.ok, () => false)) return { url, stop };
    await wait(100);
  }
  throw new Error('the made-up app did not answer within two minutes');
}

/** One browser: the app's page, and a page that judges the pictures of it meanwhile. */
async function lane(url) {
  const browser = await chromium.launch({ ignoreDefaultArgs: ['--hide-scrollbars'], args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1', // no other computer can be reached
    '--font-render-hinting=none'] }); // letters as wide as in the desktop window, on every computer: not rounded to whole pixels
  let p, q, cx, cdp, busy, last, mine, changed;
  const L = {
    browser, errors: new Set(),
    /** A new, empty browser window: at the start, and after something went wrong in the old one. */
    async renew() {
      await cx?.close().catch(() => {});
      cx = await browser.newContext({ viewport: { width: WINDOW[0], height: WINDOW[1] }, reducedMotion: 'reduce', timezoneId: 'UTC', locale: 'en-US', permissions: ['clipboard-read', 'clipboard-write'] });
      await cx.addInitScript(read('page.js'));
      await cx.addInitScript((ahead) => {
        if (location.protocol === 'about:') return;
        localStorage.clear(); // every opening starts with Original and no filters
        const prefs = sessionStorage.getItem('prefs'), D = Date;
        if (prefs) localStorage.setItem('dropcatch-ui', prefs);
        window.Date = class extends D { constructor(...a) { if (a.length) super(...a); else super(D.now() + ahead); } static now() { return D.now() + ahead; } };
        window.pywebview = { api: { titlebar: async () => true, frame_command: async () => false } }; // as in the desktop window, which has no title bar of its own
        const t = setInterval(() => { if (document.documentElement?.classList.contains('frameless')) clearInterval(t); else window.dispatchEvent(new Event('pywebviewready')); }, 20);
      }, AHEAD * 1000);
      p = L.p = await cx.newPage(); q = await cx.newPage(); cdp = await cx.newCDPSession(p);
      busy = 0; last = 0; mine = {};
      const call = (r) => /fetch|xhr/.test(r.resourceType());
      p.on('request', (r) => { if (call(r)) { busy++; last = Date.now(); } });
      for (const e of ['requestfinished', 'requestfailed']) p.on(e, (r) => { if (call(r)) { busy = Math.max(0, busy - 1); last = Date.now(); } });
      p.on('framenavigated', (f) => { if (f === p.mainFrame()) busy = 0; });
      p.on('popup', (x) => x.close().catch(() => {}));
      p.on('dialog', (d) => d.dismiss().catch(() => {}));
      p.on('pageerror', (e) => L.errors.add(`${new URL(p.url()).pathname}: ${e.message.split('\n')[0].slice(0, 200)}`));
      p.on('response', (r) => { changed ||= r.headers()['x-demo'] === 'pressed'; if (r.status() === 500 || (r.status() === 404 && !changed)) L.errors.add(`${r.status()} ${r.request().method()} ${r.url().replace(url, '')}`); });
    },
    /** Opens a page in its situation and goes the way to what it opens. What you change there happens in a copy of the app
     *  (demo.py), so that every opening shows the same: after a change the app may ask for something that isn't here. */
    async open(view, [width, height] = WINDOW) {
      if (mine.answers !== view.answers) {
        await p.unrouteAll();
        if (view.answers) await p.route('**/api/**', async (r) => { const path = new URL(r.request().url()).pathname, asked = `${r.request().method()} ${path}`, change = Object.entries(view.answers).find(([k]) => (k.startsWith('/') ? asked.startsWith('GET ') && path.endsWith(k) : asked.startsWith(k))); try { await (change ? change[1](r, L) : r.continue()); } catch { /* the page was closed meanwhile */ } });
      }
      if (mine.demo !== view.demo) await p.setExtraHTTPHeaders(view.demo ? { 'x-demo': view.demo } : {});
      if (mine.prefs !== view.prefs) { // what the app remembers of the last time: a theme, or what was typed
        if (!p.url().startsWith(url)) await p.goto(`${url}/api/summary`);
        await p.evaluate((x) => (x ? sessionStorage.setItem('prefs', JSON.stringify({ state: x, version: 2 })) : sessionStorage.removeItem('prefs')), view.prefs);
      }
      mine = view; L.won = changed = false; L.n = 0; L.most = 2500;
      await p.setViewportSize({ width, height: height || FULL[1] });
      await p.goto(url + view.at);
      await L.settle();
      L.most = view.most ?? L.most; // where something is meant to stay unanswered
      await view.after?.(L);
      for (const s of view.steps ?? []) if (!(await L.press(s))) throw new Error(`${view.at} (${view.name}): «${named(s)}» is not there any more`);
      if (height) return;
      await p.setViewportSize({ width, height: await p.evaluate(() => { const m = document.querySelector('#main'); return Math.min(4600, Math.max(2200, innerHeight + (m ? m.scrollHeight - m.clientHeight : 0))); }) });
      await L.settle();
    },
    /** Waits until nothing is loading and nothing moves. */
    async settle(most = L.most) {
      const end = Date.now() + most;
      for (let calm = 0; calm < 2 && Date.now() < end;) { // twice in a row: a page may be drawn a moment before it asks for its data
        calm = !busy && Date.now() - last > 30 && await p.evaluate(() => looks.ready()).catch(() => false) ? calm + 1 : 0;
        if (calm < 2) await wait(20);
      }
      await p.evaluate(async () => { await looks.fonts(); await looks.frames(2); });
    },
    state: () => p.evaluate(() => looks.state()),
    async press(key) {
      const at = await p.evaluate((k) => looks.find(k), key);
      if (!at) return null;
      if (at.type) await p.evaluate(() => document.activeElement?.blur());
      if (at.hover) { await p.mouse.move(at.x - 30, at.y); await p.mouse.move(at.x, at.y); await wait(320); } else await p.mouse.click(at.x, at.y);
      if (at.type) await p.keyboard.insertText(at.type);
      await wait(at.type ? 300 : 30); // a list is filtered a moment after the last letter
      await L.settle();
      return at;
    },
    /** Takes a press back: Escape closes, a second press unticks, typed words are deleted, the tab before is chosen again. */
    async undo(key, at, was, is) {
      if (is.top !== was.top) await p.keyboard.press('Escape');
      else if (at.twice) await L.press(key);
      else if (at.type) { await p.mouse.click(at.x, at.y); await p.keyboard.press('ControlOrMeta+a'); await p.keyboard.press('Delete'); await p.evaluate(() => document.activeElement?.blur()); await wait(150); }
      else if (at.hover) await p.mouse.move(2, 400);
      else if (is.tab !== was.tab && was.tab) await L.press(was.tab);
      await L.settle();
    },
    /** One look: what is wrong with the layout and, with `picture`, what can't be read. */
    async judge(look, picture, rules = 'faults') {
      const { bad, parts } = await p.evaluate(async ([l, pic, f]) => { await looks.wear(l); return { bad: looks[f](), parts: pic ? looks.letters(false) : null }; }, [[look.id, look.dark, look.css, OWN], picture, rules]);
      return picture ? [...bad, ...await L.unread(parts)] : bad;
    },
    async unread(parts) {
      for (let i = 0; i < 100; i++) { const bad = await q.evaluate((a) => looks.judge(a), [await L.shot(), parts, LEAST, LARGE]); if (bad) return bad; late++; await wait(10); }
      throw new Error('the browser gave no picture of the page as it is now');
    },
    shot: async () => (await cdp.send('Page.captureScreenshot', { format: 'png', optimizeForSpeed: true })).data,
    /** How many of a hundred points differ between two pictures. */
    differ: (a, b) => q.evaluate((two) => looks.differ(two), [a, b]),
    /** A picture of what was found, with a frame around it. */
    async picture(name, at) {
      await p.evaluate(async () => { looks.dress(); await looks.frames(); });
      if (at) await p.evaluate(([x, y, w, h]) => { const d = document.createElement('div'); d.id = 'looks-mark'; d.style.cssText = `position:fixed;left:${x - 4}px;top:${y - 4}px;width:${w + 8}px;height:${h + 8}px;outline:3px solid #f0f;outline-offset:2px;z-index:99999;pointer-events:none`; document.body.append(d); }, at);
      await p.screenshot({ path: `${ask.out}/${name}` });
      if (at) await p.evaluate(() => document.getElementById('looks-mark').remove());
    },
  };
  await L.renew();
  return L;
}
const named = (key) => key.split(' | ')[2] ?? key;

/** Does all jobs, each in the next free browser, and gives the answers in the order of the jobs. */
async function all(jobs) {
  const out = [];
  let next = 0, told = Date.now();
  await Promise.all(lanes.map(async (L) => {
    while (next < jobs.length) {
      const n = next++;
      if (Date.now() - told > 30000) { told = Date.now(); said(`${n} of ${jobs.length} done${found.size ? `, ${found.size} things found` : ''}`); }
      for (let again = true; ; again = false) {
        try { out[n] = await jobs[n](L); break; } catch (e) {
          await L.renew();
          if (!again) { trouble.add(`The check itself stumbled: ${e.message.split('\n')[0]}`); break; }
        }
      }
    }
  }));
  return out;
}

// ------------------------------------------------------------------ what to look at
/** Situations that the made-up names don't show, made by changing the app's answers on their way to the browser. */
const json = (f) => async (r, L) => { const a = await r.fetch(), j = await a.json(); f(j, L); await r.fulfill({ response: a, json: j }); };
const LONG = ['internationalbusinessinsurance.com', 'commercialrealestateinvestments.net', 'veterinaryemergencyhospital.org', 'residentialsolarinstallation.com', 'professionalweddingphotography.com', 'affordablehomeimprovements.com', 'northcarolinapersonalinjury.com', 'worldwidefreightforwarding.com'];
const NEWS = { current: '0.98.0', latest: '0.99.0', available: true, ready: true, blocked: '', phase: 'idle', progress: 0, error: '', published: '2026-09-22T06:00:00Z', page: 'https://github.com/mahfuz1997/DropCatch-Software/releases', notes: '## New\n- A first thing that is new, with a few words about it.\n- A second one: `code` and **bold** words.\n\n## Fixed\n- Something small.' };
const everything = (s) => {
  Object.assign(s, { active_runs: 2, practice: true, backorders: 2, renewals: 14, alerts_24h: 5, reports: { ...s.reports, days: ['2026-09-19', '2026-09-20', '2026-09-22'] }, clock: { ok: false, offset: -4.2, checked: null, source: '', wrong: true }, server: { linked: true, error: 'It did not answer for 20 minutes' }, switches: { schedule_enabled: false, watch_enabled: false, price_enabled: true } });
  Object.assign(s.update, { ready: true, available: true, latest: NEWS.latest }); Object.assign(s.backup, { ok: false, message: 'The folder D:\\DropCatch copies could not be opened' });
  s.spending.stopped = true; s.watches.needs_attention = 3;
};
const FULLEST = { '/api/summary': json(everything), '/api/updates': json((u) => { Object.assign(u, NEWS); }), '/api/drops': json((d) => { d.state.ok = false; }) };
/** What an account can say about names, and what can become of the orders. To those after them it hasn't answered yet. */
const OFFERS = [{ trademark: 'NORTHERN LANTERN is a registered EU trademark of Northern Lantern Trading and Shipping GmbH', price: 1480, premium: true, warning: 'A premium name: the registry sets its own price, often every year again', twins: [{ domain: 'northern-lantern.com', how: 'with a hyphen', state: 'yours' }] },
  { available: null, state: null, price: null, renewal: null, message: 'The price could not be read: the account gave no answer in time' }, { price_guess: true, twins: [{ domain: 'harbourlights.com', how: 'the British spelling', state: 'watched' }] }, { price: 1289.5, renewal: 1289.5, renewal_usual: false, currency: 'EUR' },
  { available: false, state: 'taken' }, { available: false, state: 'pending_delete' }, { available: false, state: 'available' }, { owned: true }];
const ORDERS = [{ ok: true, status: 'secured', message: 'registered', label: 'NameSilo' }, { ok: false, status: 'taken', message: 'someone else has it', label: 'NameSilo' }, { ok: false, status: 'available', message: 'NameSilo: the registry is busy with maintenance until 14:00 UTC, send the order again after that', label: 'NameSilo', tries: true },
  { ok: false, status: 'unknown', message: 'NameSilo: the request timed out. It may have gone through: DropCatch asks again in a minute', label: 'NameSilo', open: true }];
const offers = { 'GET /api/quote/': (r, L) => { const o = OFFERS[L.n++]; return o && json((q) => { Object.assign(q, o); })(r, L); }, '/api/shortlist': json((s) => { s.rows.slice(0, 10).forEach((r, i) => Object.assign(r, { state: 'available', ordered: null, watch: null }, i < LONG.length && { domain: LONG[i] })); }) };
/** Presses Register: for the first free name of the list, or for all of them together. */
const buy = (all, until) => async (L) => {
  if (all) await L.p.getByRole('checkbox', { name: 'Select all shown' }).click();
  await L.p.locator(all ? '.bar' : '[role=row]').getByRole('button', { name: 'Register', exact: true }).first().click();
  if (until) await L.p.getByText(until).waitFor();
  await L.settle();
};
const SITUATIONS = [
  { name: 'everything at once', answers: FULLEST, sizes: [WINDOW, FULL] },
  { name: 'long names and big numbers', sizes: [WINDOW, FULL], answers: { '/api/summary': json((s) => { s.watches.queued = 12480; }), '/counts': (r) => r.fulfill({ json: { counts: [128450], here: true } }), '/api/drops': json((d) => {
    for (const k of ['expiring', 'dropped']) d.state.rows.filter((r) => r.kind === k && (k === 'expiring' || r.status === 'available')).slice(0, 8).forEach((r, i) => Object.assign(r, { domain: (k === 'dropped' ? 'my' : '') + LONG[i], score: 100 - i, type: 'City + service' }));
    const e = d.state.rows.find((r) => r.kind === 'expiring'); for (let i = 0; i < 24000; i++) d.state.rows.push({ ...e, domain: `n${i}.com`, score: 40 });
  }) } },
  { name: 'while the lists are read', answers: { '/api/drops': json((d) => { Object.assign(d.state, { running: true, progress: 'Scoring 312,000 of 581,049 names', rows: d.state.rows.filter((r) => r.kind === 'dropped') }); }) } },
  { name: 'a name was caught', answers: { '/api/summary': json((s, L) => { if (L.won) s.watches.secured += 1; }), '/api/watches': json((w, L) => { if (L.won) Object.assign(w[0], { status: 'secured', domain: LONG[0], registrar: 'namesilo' }); }) }, async after(L) {
    L.won = true;
    await L.p.waitForSelector('[role=status][aria-label^=Caught]', { timeout: 30000 });
    await L.p.evaluate(() => { Object.defineProperty(document, 'hidden', { get: () => true }); document.dispatchEvent(new Event('visibilitychange')); }); // it waits while you are away
    await L.settle();
  } },
  { name: 'sign in', demo: 'out', sizes: [WINDOW, FULL, SMALL] },
  { at: '/shortlist', name: 'Register while all buying is stopped', answers: { ...FULLEST, ...offers }, sizes: [WINDOW, SMALL], after: buy(false) },
  { at: '/shortlist', name: 'Register for names of every kind', answers: offers, sizes: [WINDOW, SMALL], most: 300, after: buy(true, /^8 of \d+ prices read$/) },
  { at: '/shortlist', name: 'names being ordered', sizes: [WINDOW, SMALL], most: 300, answers: { '/api/shortlist': offers['/api/shortlist'], 'POST /api/drops/register': (r, L) => L.n < ORDERS.length && r.fulfill({ json: ORDERS[L.n++] }) }, async after(L) {
    await buy(true)(L);
    await L.p.getByRole('button', { name: /^Register \d/ }).click();
    await L.p.getByText(/^4 of \d+ done/).waitFor();
    await L.settle();
  } },
  { at: '/race', name: 'after a race', prefs: { filters: { race: { run: 1 } } }, sizes: [TALL, WINDOW] },
  { at: '/race', name: 'during a race', prefs: { filters: { race: { run: 1, domains: LONG.join('\n') } } }, sizes: [TALL, WINDOW], answers: { '/api/races/1': json((r) => { Object.assign(r, { status: 'running', started_at: '2026-09-23T11:01:20Z', ended_at: null }); }) } },
].map((s) => ({ at: '/', sizes: [WINDOW], ...s }));

/** Finds what opens: every different control is pressed once in Original, on the pages, on what that opened, and on what
 *  that opened. Each place with texts of a new kind is a view to look at: in all themes, or with only a few new ones in the few. */
async function explore(pages) {
  const kinds = new Set(), tried = new Map(), fresh = (v) => { const n = v.kinds.filter((k) => !kinds.has(k)).length; v.kinds.forEach((k) => kinds.add(k)); return n; };
  const starts = [...pages.map((at) => ({ at })), ...SITUATIONS.filter((s) => pages.includes(s.at)), ...pages.map((at) => ({ at, name: 'on the first day', demo: 'fresh', sizes: [WINDOW] }))];
  const first = (await all(starts.map((v) => async (L) => { await L.open(v); return { ...v, ...await L.state() }; }))).filter(Boolean), views = [];
  for (const v of first) { v.news = fresh(v); if (!v.name && v.empty && !known(v.at, 'original', 'is empty', '', v.empty)) trouble.add(`${v.at} is empty: «${v.empty}». Give it something to show in fill(), tools/looks/demo.py`); if (v.name && (v.news || v.sizes.length > 1)) views.push({ ...v, small: v.demo === 'fresh' && v.news < 4 }); }
  let ways = first.filter((v) => v.demo !== 'fresh'), presses = 0;
  for (let deep = 1; deep <= 3 && ways.length; deep++) {
    const turns = [];
    for (const v of ways) {
      const where = v.top.startsWith('dialog') ? 'sheets' : v.at, done = tried.get(where) ?? tried.set(where, new Set()).get(where), keys = v.keys.filter((k) => !done.has(k));
      keys.forEach((k) => done.add(k)); presses += keys.length;
      for (let i = 0; i < keys.length; i += 10) turns.push([v, keys.slice(i, i + 10)]);
    }
    ways = (await all(turns.map(([v, keys]) => (L) => pressEach(L, v, keys)))).flat().filter((v) => v && (v.news = fresh(v)));
    views.push(...ways.map((v) => ({ ...v, small: v.news < 4 })));
  }
  return { views, presses };
}
/** Presses these controls one after the other, each time from the same state, and says what each of them showed. */
async function pressEach(L, view, keys) {
  const out = [], same = (a, b) => a.at === b.at && a.top === b.top && a.all === b.all;
  let was = null;
  for (const key of keys) {
    if (!was) { await L.open(view); was = await L.state(); }
    const at = await L.press(key), is = await L.state();
    if (same(was, is)) continue;
    if (at && is.at === view.at) out.push({ ...view, ...is, steps: [...view.steps ?? [], key], name: [view.name, named(key)].filter(Boolean).join(' > '), sizes: [WINDOW] });
    if (at) await L.undo(key, at, was, is);
    if (!same(was, await L.state())) was = null; // the page is opened again
  }
  return out;
}

// ------------------------------------------------------------------ what was found
const KNOWN = JSON.parse(read('known.json')).map((k) => ({ ...k, used: 0 })), found = new Map(), trouble = new Set();
function known(at, look, rule, place, words, amount) {
  const k = KNOWN.find((x) => (!x.at || x.at === at) && !(amount < x.from) && (!x.rule || x.rule === rule) && (!x.place || new RegExp(x.place).test(place)) && (!x.text || new RegExp(x.text).test(words)) && (!x.looks || x.looks.includes(look)));
  if (k) k.used++;
  return !!k;
}
let seen = 0, late = 0;
async function record(L, view, size, look, bad) {
  for (const [rule, place, words, amount, at] of bad) {
    const id = [view.at, view.name ?? '', rule, place, place.startsWith('table') ? '' : words.replace(/\d+/g, '#')].join('|');
    let f = found.get(id);
    if (!f) {
      found.set(id, (f = { view, rule, place, words, amount, size, looks: new Set() }));
      if (found.size <= 60) { f.picture = `${found.size}.png`; await L.picture(f.picture, at); }
    }
    f.looks.add(look.name);
    if (/^hard/.test(rule) ? amount < f.amount : amount > f.amount) Object.assign(f, { amount, words, size });
  }
}
/** One view in one size, in all looks. */
async function look(L, view, size, picture, rules) {
  await L.open(view, size);
  await L.p.evaluate(() => looks.keep());
  if (picture && !view.steps) { const r = await L.p.evaluate(() => looks.row()); if (r) await L.p.mouse.move(...r); } // with the mouse on a row of the list
  for (const l of view.small ? fewer : looks) {
    const wrong = async () => (await L.judge(l, picture, rules)).filter(([rule, place, words, amount]) => !known(view.at, l.id, rule, place, words, amount));
    let bad = await wrong();
    if (bad.length) { await wait(200); const again = await wrong(); bad = again.filter((b) => bad.some((a) => a.slice(0, 3).join() === b.slice(0, 3).join())); } // what was only there for a moment is no fault
    await record(L, view, size, l, bad); seen++;
  }
}

/** Breaks the app on purpose, one way after the other. Each must be noticed, or the rules have gone blind. */
const PLANTED = [
  ['/', 'sticks out of the window', '.t-head{transform:translateY(-40px)}'], ['/', 'cut off in the top bar', '.t-nav{max-width:200px!important;overflow:hidden!important}'], ['/', 'covered by something else', '#main{margin-top:-60px!important;position:relative;z-index:99;background:#777}'],
  ['/', 'wider than the window', '.page{width:calc(100vw + 40px)!important;max-width:none!important}'], ['/', 'starts above the page', '.page{margin-top:-90px!important}'], ['/', 'cut off above or below', '.t-fig{height:26px!important;overflow:hidden!important}'], ['/', 'out of its tile', 'section h2{position:relative;left:-90px}'],
  ['/', 'too close to the edge of its tile', '.t-fig{padding:0!important}'], ['/', 'lies on top of something', '.t-label{margin-bottom:-34px!important}'], ['/', 'words wider than the button', '#main button{width:34px!important;padding:0!important;overflow:visible!important;white-space:nowrap}'],
  ['/', 'cut off at the side', '.t-label{width:24px;overflow:hidden;white-space:nowrap;text-overflow:clip}'], ['/', 'shortened with dots', '.t-label{width:44px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}'], ['/', 'hard to read', '.t-label{color:color-mix(in srgb,currentColor 14%,transparent)!important}'],
  ['/drops', 'touches the words beside it', '[role=columnheader],[role=columnheader] *{padding:0!important;margin:0!important}[role=columnheader]{display:flex!important;justify-content:flex-start!important}[role=columnheader]:nth-child(odd){justify-content:flex-end!important}'], ['/drops', "its close button can't be reached", '[role=dialog]{transform:translateY(-70px)!important}', 'List settings'],
];
async function prove(L) {
  let now = '';
  for (const [at, rule, css, sheet] of PLANTED) {
    if (now !== at + sheet) { await L.open({ at }); if (sheet) await L.press((await L.state()).keys.find((k) => k.endsWith(sheet))); now = at + sheet; }
    const parts = await L.p.evaluate((c) => { document.head.append(Object.assign(document.createElement('style'), { id: 'planted', textContent: c })); return looks.letters(); }, css);
    const bad = [...await L.p.evaluate(() => looks.faults()), ...rule === 'hard to read' ? await L.unread(parts) : []];
    await L.p.evaluate(() => document.getElementById('planted').remove());
    if (!bad.some(([r]) => r === rule)) trouble.add(`The check has gone blind: with ${css} on ${at} nothing was «${rule}». The app's classes have changed; tools/looks/page.js has to follow`);
  }
}
/** The check puts themes on in a quicker way than the app does. Both must look the same. */
async function sameAsTheApp(L, l) {
  await L.open({ at: '/accounts', prefs: { theme: l.dark ? 'dark' : 'light', accent: 'sunset', look: l.id, lookDark: l.dark } }); await L.p.evaluate(() => looks.still());
  const real = await L.shot();
  await L.open({ at: '/accounts' }); await L.judge(l, false);
  const off = await L.differ(real, await L.shot());
  if (off > 0.2) trouble.add(`${l.name} looks different in the app than in this check (${off.toFixed(1)} of 100 points). wear() in tools/looks/page.js has to follow applyTheme()`);
}

// ------------------------------------------------------------------ the run
mkdirSync(ask.out, { recursive: true });
const { url, stop } = await demo(), lanes = await Promise.all(Array.from({ length: Number(ask.lanes) }, () => lane(url)));
await lanes[0].open({ at: '/' });
const [part, parts] = ask.part.split('/').map(Number), rest = parts - 1; // Today, which takes longest, is a part of its own, and the quick pages at the end of the menu go with the long ones at its start
const pages = (await lanes[0].p.evaluate(() => looks.pages())).filter((at) => !ask.page || ask.page.split(',').includes(at)).filter((_, i) => !rest || part === (i <= rest ? i + 1 : parts - ((i - 1) % rest)));
const themes = looks.filter((l) => l.css).length, WHERE = `${looks.some((l) => !l.css) ? 'Original (dark and light) and ' : ''}${themes} ${themes === 1 ? 'theme' : 'themes'}`;
said(`${pages.length} pages in ${WHERE}, ${lanes.length} browsers`);
const { views, presses } = await explore(pages);
said(`pressed ${presses} different controls: ${views.length} more views, ${views.filter((v) => v.small).length} of them small changes`);
if (ask.list) for (const v of [...pages.map((at) => ({ at })), ...views]) console.log(`  ${v.small ? '·' : '*'} ${v.at}${v.name ? `  ${v.name}` : ''}${v.news ? `  (${v.news})` : ''}`);
else {
  const jobs = [];
  for (const at of pages) jobs.push([{ at }, TALL, true]);
  for (const v of views) jobs.push(...v.sizes.map((s) => [v, s, true]));
  for (const at of pages) jobs.push(...[[WINDOW[0], 0], WINDOW, FULL, SMALL].map((s) => [{ at }, s, at === '/' && s[1] && s !== SMALL]));
  if (pages.includes('/')) jobs.push(...[960, 1100, 1200, 1366, 1536, 1680, 2048, 2560].map((w) => [{ at: '/', name: 'top bar with everything on', answers: FULLEST }, [w, 800], false, 'bar']));
  const checks = pages.includes('/') || ask.page ? [prove, ...looks.filter((l) => pages.includes('/') || l.name === 'Original (light)' || l.id === FEW[1]).map((l) => (L) => sameAsTheApp(L, l))] : [];
  await all([...checks, ...jobs.map((j) => (L) => look(L, ...j))]);
}

// ------------------------------------------------------------------ the report
const lines = [...trouble, ...new Set(lanes.flatMap((L) => [...L.errors].map((e) => `The app reported an error: ${e}`)))], many = (n) => n.toLocaleString('en-US');
for (const f of [...found.values()].sort((a, b) => b.looks.size - a.looks.size)) {
  const names = [...f.looks], where = names.length === looks.length ? WHERE : names.length > 9 ? `${names.slice(0, 8).join(', ')} and ${names.length - 8} more` : names.join(', ');
  lines.push(`${f.view.at}${f.view.name ? ` (${f.view.name})` : ''}, ${f.place}: «${f.words}» ${f.rule}${f.amount ? ` (${/^hard/.test(f.rule) ? `contrast ${f.amount}` : `${f.amount} px`})` : ''}, ${f.size[0]}×${f.size[1] || 'the whole page'}. In ${where}.${f.picture ? ` Picture ${f.picture}` : ''}`);
}
if (!ask.list) {
  const sum = `${pages.length} pages and ${views.length} more views in ${WHERE}: ${many(seen)} pictures of the app, ${many(presses)} controls pressed: ${lines.length ? `${lines.length} things to look at` : 'nothing is cut off, overlaps or is hard to read'}`;
  said(sum); for (const l of lines) console.log(`  - ${l}`);
  const old = KNOWN.filter((k) => !k.used && pages.includes(k.at) && !ask.look && !ask.quick); if (old.length) console.log(`  No longer seen, so it can go from known.json: ${old.map((k) => JSON.stringify(k)).join(', ')}`);
  if (process.env.GITHUB_STEP_SUMMARY) appendFileSync(process.env.GITHUB_STEP_SUMMARY, [`### Themes, part ${ask.part}: ${sum}`, ...lines.map((l) => `- ${l}`), ''].join('\n'));
}
await Promise.all(lanes.map((L) => L.browser.close())); stop();
process.exitCode = lines.length ? 1 : 0;
