// The rules of the theme check. check.mjs puts this file into the app's page, before the app starts.
//
// faults() goes through everything that can be seen and returns what is wrong: [rule, place, words, amount].
// The amount (pixels, or contrast) only says how bad it is.
// letters() returns the texts with their colours and then takes all letters away: judge(), in a page of its own, sees on a
// picture of what is left the grounds they stand on.
window.looks = (() => {
  const POPUP = '[role=dialog],[role=alertdialog],[data-radix-popper-content-wrapper]>*,[data-sonner-toast],[role=status][aria-label^=Caught],.bar';
  const SHEET = '[role=dialog],[role=alertdialog]';
  const TILE = '.t-fig,.t-hero,.t-clock,.t-todo,section';
  const CONTROL = 'button,a,input,textarea,[role=tab],[role=combobox],[role=slider],[role=menuitem]', CHART = '.recharts-wrapper';
  const WHOLE = 'button,a,h1,h2,h3,label,.t-fig,.t-hero,.t-clock,.t-head'; // no dots in these; in a table or list they are by design
  const HIDDEN = 'script,style,.sr-only,option,.digit,[data-gone]';

  const tidy = (s) => (s ?? '').trim().replace(/\s+/g, ' ');
  const label = (e) => tidy(e.getAttribute?.('aria-label') || e.placeholder || e.textContent || e.tagName), words = (e) => label(e).slice(0, 34);
  const meet = (a, b) => ({ left: Math.max(a.left, b.left), right: Math.min(a.right, b.right), top: Math.max(a.top, b.top), bottom: Math.min(a.bottom, b.bottom) });
  const wide = (r) => r.right - r.left, high = (r) => r.bottom - r.top;
  const EVERYWHERE = { left: -1e9, right: 1e9, top: -1e9, bottom: 1e9 };

  // ---- read once per element and look
  let styles, boxes, areas;
  const forget = () => { styles = new Map(); boxes = new Map(); areas = new Map(); };
  const box = (e) => { let r = boxes.get(e); if (!r) boxes.set(e, (r = e.getBoundingClientRect())); return r; };
  const css = (e) => {
    let s = styles.get(e);
    if (!s) {
      const c = getComputedStyle(e), x = c.overflowX, y = c.overflowY;
      styles.set(e, (s = { cutsX: x !== 'visible', cutsY: y !== 'visible', scrolls: /auto|scroll/.test(x + y), dots: c.textOverflow === 'ellipsis', clamp: c.webkitLineClamp !== 'none', place: c.position, shows: c.display, tilt: c.transform,
        edged: parseFloat(c.borderLeftWidth) > 0 || c.boxShadow !== 'none', solid: c.backgroundImage !== 'none' || !/^rgba\(.*, 0\)$|transparent/.test(c.backgroundColor) }));
    }
    return s;
  };
  const cutter = (e) => { for (let x = e; x && x !== document.body; x = x.parentElement) if (css(x).cutsX || css(x).cutsY) return x; return null; };
  /** A scrolling box without its scroll bars. */
  const inner = (e) => { const b = box(e), left = b.left + e.clientLeft, top = b.top + e.clientTop; return { left, top, right: left + e.clientWidth, bottom: top + e.clientHeight }; };
  /** The part of the window an element can be seen in. */
  const area = (e) => {
    if (!e || e === document.body) return EVERYWHERE;
    let a = areas.get(e);
    if (!a) { a = css(e).place === 'fixed' ? EVERYWHERE : area(e.parentElement); if (css(e).cutsX || css(e).cutsY) a = meet(a, css(e).scrolls ? inner(e) : box(e)); areas.set(e, a); }
    return a;
  };
  const visible = (e) => e.checkVisibility({ opacityProperty: true, visibilityProperty: true });
  const range = document.createRange();
  const inkOf = (n) => { range.selectNodeContents(n); return range; };

  /** What is open on top of the page. Of several sheets only the front one, unless all are asked for: the others had their turn before. */
  const tops = (all = false) => {
    const on = [...document.querySelectorAll(POPUP)].filter((e) => visible(e) && e.childElementCount), front = on.filter((e) => e.matches(SHEET)).at(-1);
    return on.filter((e) => !on.some((o) => o !== e && o.contains(e)) && (all || e === front || !e.matches(SHEET)));
  };
  /** Every text, line by line, and every icon. A large drawing, such as the ring around a score, may have words in it. */
  function inks(roots) {
    const out = [];
    for (const root of roots) {
      const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
      for (let n; (n = walk.nextNode());) {
        const e = n.parentElement;
        if (!n.data.trim() || e.closest(HIDDEN) || !visible(e)) continue;
        const lines = [...inkOf(n).getClientRects()].filter((r) => r.width > 1 && r.height > 1);
        if (lines.length) out.push({ e, n, lines, all: range.getBoundingClientRect(), text: tidy(n.data).slice(0, 34) });
      }
      for (const e of root.querySelectorAll('svg,number-flow-react')) if (visible(e) && !e.closest(HIDDEN) && box(e).width > 4 && !(e.tagName === 'svg' && box(e).width > 48)) out.push({ e, lines: [box(e)], all: box(e), icon: e.tagName === 'svg', text: e.tagName === 'svg' ? 'icon' : 'number' });
    }
    return out;
  }
  /** Where something is, in words a person can find it by. */
  function place(e) {
    if (e.closest('.t-head,header')) return 'top bar';
    const cell = e.closest('[role=cell]');
    if (cell) { const i = [...cell.parentElement.children].indexOf(cell), head = cell.closest('[role=table]')?.querySelector('[role=columnheader]')?.parentElement; return `table, column «${tidy(head?.children[i]?.textContent) || 'buttons'}»`; }
    const tile = e.closest('.t-fig'), row = e.closest('.t-row'), part = e.closest('[role=dialog],[role=alertdialog],section,.bg-panel,.t-hero,.t-clock');
    if (tile) return `tile «${tidy(tile.querySelector('.t-label')?.textContent)}»`;
    const head = tidy(part?.querySelector('h1,h2,h3')?.textContent).slice(0, 34);
    return part?.matches('.t-hero') ? 'big tile' : part?.matches('.t-clock') ? 'clock tile' : head ? `«${head}»${row ? ', list' : ''}` : 'page';
  }

  /** A row there is no room for: a tile's list shows as many as fit, and the others wait out of sight. */
  const spare = (e) => { const row = e.closest('.t-list > *'); return !!row && box(row).left >= box(row.parentElement).right - 2; };

  // ---------------------------------------------------------------- what can be wrong
  function faults() {
    forget();
    const out = [], say = (rule, e, text, amount = 0) => { const r = box(e); out.push([rule, place(e), text, Math.round(amount * 10) / 10, [r.left, r.top, r.width, r.height]]); };
    const open = tops(), roots = open.length ? open : [document.body], seen = inks(roots), main = document.querySelector('#main');
    const controls = roots.flatMap((r) => [...r.querySelectorAll(CONTROL)]).filter((e) => visible(e) && !e.closest('.sr-only,[data-gone]') && box(e).width > 2);
    for (const i of seen) cut(i, say);
    for (const e of [...seen.filter((i) => !i.icon), ...controls.map((e) => ({ e, all: box(e), text: words(e), control: true }))]) inTile(e, say);
    for (const e of controls) if (e.matches('button,a') && !css(e).cutsX && css(e).shows !== 'inline' && e.clientWidth && e.scrollWidth > e.clientWidth + 2) say('words wider than the button', e, words(e), e.scrollWidth - e.clientWidth);
    onTop(seen, controls, say);
    covered(controls, say);
    if (open.length) for (const e of open) window_(e, say);
    else if (main && document.querySelector('.t-head')) frame(main, say);
    return out;
  }
  /** Only the top of the window. */
  function bar() {
    forget();
    const out = [];
    frame(document.querySelector('#main'), (rule, e, text, amount = 0) => { const r = box(e); out.push([rule, 'top bar', text, Math.round(amount * 10) / 10, [r.left, r.top, r.width, r.height]]); });
    return out;
  }

  /** Cut off at a side, above or below, or shortened with dots where that is not meant. */
  function cut({ e, all: r, text, icon }, say) {
    if (icon && !e.closest('button,a')) return;
    if (spare(e)) return;
    for (let c = cutter(e); c; c = cutter(c.parentElement)) {
      const s = css(c), b = box(c);
      if (s.scrolls) return;
      const side = Math.max(r.right - b.right, b.left - r.left), up = Math.max(r.bottom - b.bottom, b.top - r.top);
      if (s.cutsX && side > 1.5) {
        if (!s.dots) say('cut off at the side', e, text, side);
        else if (e.closest(WHOLE) && !e.closest('[role=cell],.t-row')) say('shortened with dots', e, text, side);
        return;
      }
      if (s.clamp) { if (up > 2 && e.closest(WHOLE) && !e.closest('[role=cell],.t-row')) say('shortened with dots', e, text, up); return; }
      if (s.cutsY && up > (s.cutsX ? Math.max(2, r.height * 0.3) : 2)) return say('cut off above or below', e, text, up);
      if (css(c).place === 'fixed') return;
    }
  }

  /** Out of its tile, or so close to its edge that it looks like a mistake. */
  function inTile({ e, all: r, text, control }, say) {
    const t = e.closest(TILE);
    if (!t || t === e || spare(e)) return;
    for (let x = e; x !== t; x = x.parentElement) {
      if (css(x).scrolls || css(x).place === 'fixed') return;
      if (css(x).cutsX) r = meet(r, { ...EVERYWHERE, left: box(x).left, right: box(x).right });
      if (css(x).cutsY) r = meet(r, { ...EVERYWHERE, top: box(x).top, bottom: box(x).bottom });
    }
    if (wide(r) < 1 || high(r) < 1) return;
    const b = box(t), m = css(t).tilt === 'none' ? null : new DOMMatrix(css(t).tilt), tilt = m ? Math.abs(Math.atan2(m.b, m.a)) : 0, air = control ? 0 : high(r) * 0.17; // a letter is lower than its line
    const least = css(t).solid || css(t).edged ? 4 - Math.min(3, tilt * 60) : -1, near = Math.min(r.left - b.left, b.right - r.right, r.top + air - b.top, b.bottom - r.bottom + air);
    if (near < least && wide(area(e)) > 0) say(near < 0 ? 'out of its tile' : 'too close to the edge of its tile', e, text, near < 0 ? -near : near);
  }

  /** Texts, icons and controls that lie over each other, or words of two columns that touch. */
  function onTop(seen, controls, say) {
    const all = [];
    for (const i of seen) for (const l of i.lines.slice(0, 4)) {
      const pad = i.icon ? 0 : l.height * 0.22, r = meet({ left: l.left, right: l.right, top: l.top + pad, bottom: l.bottom - pad }, area(i.e)); // letters are lower than their line
      if (wide(r) > 2 && high(r) > 2) all.push({ ...i, r });
    }
    for (const e of controls) if (e.matches('input,textarea,[role=slider]')) { // where its words are: icons stand in the space before and after them
      const b = box(e), c = getComputedStyle(e), r = meet({ left: b.left + parseFloat(c.paddingLeft), right: b.right - parseFloat(c.paddingRight), top: b.top, bottom: b.bottom }, area(e));
      if (wide(r) > 2 && high(r) > 4) all.push({ e, r, control: true, text: words(e) });
    }
    all.sort((a, b) => a.r.top - b.r.top);
    const line = (x) => { let e = x.e; while (e && css(e).shows.startsWith('inline') && !/flex|grid/.test(css(e.parentElement).shows)) e = e.parentElement; return e; };
    for (let i = 0; i < all.length; i++) for (let j = i + 1; j < all.length && all[j].r.top < all[i].r.bottom; j++) {
      const a = all[i], b = all[j];
      if (a.e === b.e || a.e.contains(b.e) || b.e.contains(a.e)) continue;
      const w = Math.min(a.r.right, b.r.right) - Math.max(a.r.left, b.r.left), h = Math.min(a.r.bottom, b.r.bottom) - Math.max(a.r.top, b.r.top);
      if (h < 3 || w < -2 || (a.text.length === 1 && b.text.length === 1)) continue; // the letters of one word may fly in one by one
      if (w >= 2) { if (!hides(a, b)) say('lies on top of something', a.e, `${a.text}» and «${b.text}`, w); }
      else if (!a.control && !b.control && line(a) !== line(b) && !hides(a, b) && a.e.closest('button,a') !== (b.e.closest('button,a') ?? 0)) say('touches the words beside it', a.e, `${a.text}» and «${b.text}`, -w);
    }
  }
  /** One of the two is on a layer with a ground of its own, so the other can't be seen there: rows below a table's fixed heading or column. */
  function hides(a, b) {
    const up = (x, other) => { let solid = false; for (let e = x.e; e && !e.contains(other.e); e = e.parentElement) { solid ||= css(e).solid; if (solid && /sticky|fixed|absolute/.test(css(e).place)) return true; } return false; };
    return up(a, b) || up(b, a);
  }

  /** Every button and field can be reached: nothing lies over its middle. */
  function covered(controls, say) {
    for (const e of controls) {
      const r = box(e), a = area(e), x = (r.left + r.right) / 2, y = (r.top + r.bottom) / 2;
      if (x < Math.max(0, a.left) || x > Math.min(innerWidth - 1, a.right) || y < Math.max(0, a.top) || y > Math.min(innerHeight - 1, a.bottom) || e.disabled) continue;
      const at = document.elementFromPoint(x, y);
      if (!at || e.contains(at) || at.contains(e) || at.closest('label')?.contains(e) || e.closest('label')?.contains(at)) continue;
      let layer = false;
      for (let c = at; c && !c.contains(e); c = c.parentElement) if (/sticky|fixed/.test(css(c).place)) layer = true; // a table's heading over its rows, the bar of ticked names
      if (!layer) say('covered by something else', e, `${words(e)}» under «${words(at)}`, 0);
    }
  }

  /** A sheet, menu or message: whole in the window, with its close button in reach. */
  function window_(e, say) {
    const r = box(e), off = Math.max(-r.left, -r.top, r.right - innerWidth, r.bottom - innerHeight), x = e.querySelector('[aria-label=Close]');
    if (off > 1) say('sticks out of the window', e, words(e), off);
    if (x && !e.matches('[data-sonner-toast]') && ![e, ...e.querySelectorAll('*')].some((c) => c.scrollTop > 0 && c.contains(x))) { const q = box(x), at = document.elementFromPoint((q.left + q.right) / 2, (q.top + q.bottom) / 2); if (!at || !x.contains(at)) say("its close button can't be reached", e, words(e)); }
  }

  /** The window: logo, menu and tools at the top, whole, side by side, and the page starts below them. */
  function frame(main, say) {
    const W = innerWidth, H = innerHeight, head = document.querySelector('.t-head'), bar = [...head.querySelectorAll('.t-logo,.t-nav>a,.t-tools>*,.t-sub a'), document.querySelector('[role=group][aria-label=Window]')].filter((e) => e && visible(e) && box(e).width);
    for (const e of bar) {
      const r = box(e), off = Math.max(-r.left, -r.top, r.right - W, r.bottom - H);
      if (off > 1) say('sticks out of the window', e, words(e), off);
      for (let c = cutter(e.parentElement); c; c = cutter(c.parentElement)) { const b = box(c), by = Math.max(b.left - r.left, r.right - b.right, b.top - r.top, r.bottom - b.bottom); if (by > 1) { say('cut off in the top bar', e, words(e), by); break; } }
      for (const [x, y] of [[0.5, 0.5], [0.12, 0.5], [0.88, 0.5], [0.5, 0.2], [0.5, 0.8]]) {
        const px = r.left + r.width * x, py = r.top + r.height * y, at = px >= 0 && py >= 0 && px < W && py < H ? document.elementFromPoint(px, py) : e;
        if (at && !e.contains(at) && !at.contains(e)) { say('covered by something else', e, `${words(e)}» under «${words(at)}`); break; }
      }
    }
    for (let i = 0; i < bar.length; i++) for (let j = i + 1; j < bar.length; j++) { const m = meet(box(bar[i]), box(bar[j])); if (wide(m) > 1.5 && high(m) > 1.5 && !bar[i].contains(bar[j])) say('lies on top of something', bar[i], `${words(bar[i])}» and «${words(bar[j])}`, wide(m)); }
    const low = bar.filter((e) => e.matches('.t-logo,.t-tools>*') || e.closest('.t-nav')).filter((e) => box(e).top > 100 && !e.closest('.t-nav')); // a menu may stand at the side or the bottom, the logo and tools may not
    if (W >= 1024 && low.length) say('not at the top of the window', low[0], words(low[0]), box(low[0]).top);
    const m = box(main), page = main.querySelector('.page'), first = [...(page?.children ?? [])].flatMap((e) => (css(e).shows === 'contents' ? [...e.children] : [e])).filter((e) => visible(e) && box(e).height), win = bar.find((e) => e.matches('[role=group]'));
    if (main.scrollWidth > main.clientWidth + 1 || document.documentElement.scrollWidth > W + 1) say('wider than the window', main, 'the page', Math.max(main.scrollWidth - main.clientWidth, document.documentElement.scrollWidth - W));
    if (main.clientHeight < H * 0.55) say('hardly any room for the page', main, 'the page', main.clientHeight);
    if (main.scrollTop === 0) for (const e of first) {
      if (box(e).top < m.top - 0.5) say('starts above the page', e, words(e), m.top - box(e).top);
      if (win) { const o = meet(box(e), box(win)); if (wide(o) > 1 && high(o) > 1 && box(e).top >= 0) say('lies under the window buttons', e, words(e), wide(o)); }
    }
  }

  // ---------------------------------------------------------------- can it be read?
  const bare = new CSSStyleSheet(), solidly = new CSSStyleSheet(), stamp = Object.assign(document.createElement('i'), { id: 'looks-now' });
  bare.replaceSync('*{-webkit-text-fill-color:transparent!important;text-shadow:none!important}');
  solidly.replaceSync('[data-sonner-toast]{pointer-events:auto!important}'); // over a sheet a message lets clicks through, so it would seem not to be there
  let moment = 0;
  /** Texts that can be seen whole, at most three of a kind: [words, x, y, width, height, colour, opacity, place]. Then the
   *  letters vanish, and a small mark in the corner gets a new colour: a picture without it is of the moment before. */
  function letters(changed = true) {
    document.adoptedStyleSheets = [rest, solidly];
    if (changed) forget(); // else faults() has just read it all
    const open = tops(), out = [], kinds = new Map(), full = (k) => (kinds.get(k) ?? 0) >= 3, count = (k) => kinds.set(k, (kinds.get(k) ?? 0) + 1);
    const put = (e, r, colour, text) => { let o = 1; for (let x = e; x; x = x.parentElement) o *= +getComputedStyle(x).opacity; out.push([text, r.left, r.top, wide(r), high(r), colour, o, place(e)]); };
    const free = (e, r) => [[0.5, 0.5], [0.02, 0.1], [0.98, 0.1], [0.02, 0.9], [0.98, 0.9]].every(([x, y]) => {
      const at = document.elementFromPoint(r.left + wide(r) * x, r.top + high(r) * y);
      if (!at) return false;
      if (e.contains(at) || at.contains(e)) return true;
      for (let c = at; c && !c.contains(e); c = c.parentElement) if (css(c).solid) return false;
      return true;
    });
    for (const { e, lines, icon, text } of inks(open.length ? open : [document.body])) {
      if (icon || e.closest('[disabled],[aria-disabled=true],[data-off]')) continue; // what is switched off is faint on purpose
      let k = ''; for (let x = e, i = 0; x && i < 3; x = x.parentElement, i++) k += x.className + '>';
      if (full(k)) continue;
      const r = lines.find((q) => q.width > 3 && q.height > 5), a = area(e), s = getComputedStyle(e);
      if (!r || r.left < Math.max(0, a.left - 2) || r.top < Math.max(0, a.top - 2) || r.right > Math.min(innerWidth, a.right + 2) || r.bottom > Math.min(innerHeight, a.bottom + 2)) continue;
      if (s.webkitTextStrokeWidth !== '0px' || /^rgba\(.*, 0\)$|transparent/.test(s.webkitTextFillColor)) continue; // drawn as an outline or a picture
      if (free(e, r)) { count(k); put(e, r, s.webkitTextFillColor, text); }
    }
    for (const e of document.querySelectorAll('input:not([type=checkbox],[type=range]),textarea')) {
      const r = box(e), empty = !e.value;
      if (full('field' + empty) || r.width < 20 || r.top < 0 || r.bottom > innerHeight || e.disabled || !visible(e) || (empty && !e.placeholder) || document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2) !== e) continue;
      count('field' + empty);
      const s = getComputedStyle(e, empty ? '::placeholder' : null);
      put(e, { left: r.left + 12, right: r.left + Math.min(72, r.width - 4), top: r.top + 4, bottom: r.top + Math.min(34, r.height - 4) }, s.webkitTextFillColor, (empty ? 'hint: ' : 'typed: ') + (e.value || e.placeholder).slice(0, 20));
    }
    for (const r of open.length ? open : [document.body]) for (const e of r.querySelectorAll('i,span')) { // the small dots that say of what kind something is
      if (e.textContent || !css(e).solid || e.closest('[data-off],.sr-only,.t-clock') || !visible(e)) continue; // on the bar of the day they lie over each other
      const b = box(e), a = area(e), k = 'dot' + e.className + e.parentElement.className + getComputedStyle(e).backgroundColor;
      if (wide(b) < 4 || wide(b) > 14 || high(b) < 4 || high(b) > 14 || b.top < Math.max(4, a.top) || b.left < Math.max(4, a.left) || b.bottom > Math.min(innerHeight - 4, a.bottom) || b.right > Math.min(innerWidth - 4, a.right) || full(k) || !free(e, b)) continue;
      count(k); put(e, b, 'dot', tidy(e.parentElement.textContent).slice(0, 34) || 'dot');
    }
    const mark = [moment & 15, (moment >> 4) & 15, (moment >> 8) & 15].map((v) => v * 16 + 8);
    moment = (moment + 1) % 4096;
    stamp.style.cssText = `position:fixed;right:0;bottom:0;width:4px;height:4px;z-index:2147483647;pointer-events:none;background:rgb(${mark})`;
    document.documentElement.append(stamp);
    document.adoptedStyleSheets = [rest, bare];
    return { all: out, mark };
  }
  /** Puts the letters back. */
  function dress() { document.adoptedStyleSheets = [rest]; }

  /** Runs in another page: how far each text stands out from the grounds that are really behind it, by the picture. Large
   *  letters can be fainter. Null when the picture was taken a moment too early. */
  async function judge([png, { all: parts, mark }, least, large]) {
    const im = await createImageBitmap(await (await fetch('data:image/png;base64,' + png)).blob()), c = (window.paper ??= document.createElement('canvas'));
    if (c.width !== im.width || c.height !== im.height) { c.width = im.width; c.height = im.height; }
    const g = c.getContext('2d', { willReadFrequently: true }), one = (window.drop ??= document.createElement('canvas').getContext('2d', { willReadFrequently: true })), known = (window.colours ??= new Map());
    g.drawImage(im, 0, 0); im.close();
    const now = g.getImageData(c.width - 2, c.height - 2, 1, 1).data;
    if (mark.some((v, i) => Math.abs(v - now[i]) > 4)) return null;
    const rgba = (s) => { if (!known.has(s)) { one.clearRect(0, 0, 1, 1); one.fillStyle = s; one.fillRect(0, 0, 1, 1); known.set(s, [...one.getImageData(0, 0, 1, 1).data]); } return known.get(s); };
    const light = (v) => [0.2126, 0.7152, 0.0722].reduce((s, f, i) => { const x = v[i] / 255; return s + f * (x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4); }, 0);
    const contrast = (a, b) => { const [x, y] = [light(a), light(b)]; return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
    const mix = (ink, ground, f) => [0, 1, 2].map((i) => ink[i] * f + ground[i] * (1 - f));
    const out = [];
    for (const [text, x, y, w, h, colour, opacity, where] of parts) {
      if (colour === 'dot') { // its middle against what is around it
        const d = g.getImageData(Math.floor(x) - 3, Math.floor(y) - 3, Math.ceil(w) + 6, Math.ceil(h) + 6), at = (i, j) => { const n = (j * d.width + i) * 4; return [...d.data.slice(n, n + 3)]; }, count = new Map();
        for (let i = 0; i < d.width; i++) for (let j = 0; j < d.height; j++) if (i < 1 || j < 1 || i > d.width - 2 || j > d.height - 2) { const k = at(i, j).join(); count.set(k, (count.get(k) ?? 0) + 1); }
        const ground = [...count].sort((a, b) => b[1] - a[1])[0][0].split(',').map(Number), c = contrast(at(d.width >> 1, d.height >> 1), ground);
        if (c < 1.45) out.push(['hard to see', where, text, Math.round(c * 100) / 100, [x, y, w, h]]);
        continue;
      }
      const ink = rgba(colour), f = (ink[3] / 255) * opacity, pieces = Math.max(1, Math.round(w / 40));
      let low = 99;
      for (let i = 0; i < pieces; i++) { // piece by piece, as the ground may change below a long text
        const d = g.getImageData(Math.floor(x + (w * i) / pieces), Math.floor(y), Math.max(2, Math.floor(w / pieces)), Math.max(2, Math.floor(h))).data, count = new Map(), all = d.length / 4;
        for (let j = 0; j < d.length; j += 4) { const k = ((d[j] >> 3) << 10) | ((d[j + 1] >> 3) << 5) | (d[j + 2] >> 3); count.set(k, (count.get(k) ?? 0) + 1); }
        const grounds = [...count].sort((a, b) => b[1] - a[1]).slice(0, 5).filter(([, n], i) => i === 0 || n > all * 0.16).map(([k]) => [(k >> 10) * 8 + 4, ((k >> 5) & 31) * 8 + 4, (k & 31) * 8 + 4]);
        for (const s of grounds) low = Math.min(low, contrast(mix(ink, s, f), s));
      }
      if (low < (h > 40 ? large : least)) out.push(['hard to read', where, text, Math.round(low * 100) / 100, [x, y, w, h]]);
    }
    return out;
  }

  // ---------------------------------------------------------------- moving around
  const frames = (n = 2) => new Promise((done) => { const next = () => (n-- > 0 ? requestAnimationFrame(next) : done()); next(); });
  const worn = document.createElement('style'); // not an adopted sheet: the browser leaves out the fonts of those
  /** Puts a theme on, as the app does, without loading the page again. */
  async function wear([id, dark, text, own]) {
    const root = document.documentElement;
    dress();
    worn.textContent = text && text.replace(/url\((?!["']?(?:\/|\w+:))(["']?)/g, 'url($1/static/themes/') + '[data-original]{display:none!important}'; // what only Original has: the app takes it out
    document.head.append(worn);
    for (const [k, v] of Object.entries(own)) if (text) root.style.removeProperty(k); else root.style.setProperty(k, v);
    root.classList.toggle('dark', dark);
    await fonts();
    document.fonts.dispatchEvent(new Event('loadingdone')); // the top bar fits itself to the new letters
    await frames(1);
    if (document.querySelector('[data-radix-popper-content-wrapper]')) document.querySelector('[aria-haspopup][aria-expanded=true],[role=combobox][aria-expanded=true]')?.scrollIntoView({ block: 'nearest' }); // the button of an open menu is in sight: you have just pressed it
    for (let i = 0, was = '', now; i < 12 && (now = places()) !== was; i++) { was = now; await frames(1); } // a table and a menu look for their place again when something gets a new size
  }
  const places = () => [...document.querySelectorAll('.t-head,.t-nav,.t-sub,.page>*,[role=table],[role=row],[data-radix-popper-content-wrapper]')].map((e) => Object.values(e.getBoundingClientRect().toJSON()).join()).join();
  /** All letters the page and the theme know, loaded: a browser only begins with that when it draws, too late for measuring. */
  const fonts = () => Promise.all([...document.fonts].filter((f) => f.status !== 'loaded').map((f) => f.load().catch(() => {})));
  const rest = new CSSStyleSheet();
  rest.replaceSync('*,*::before,*::after{animation:none!important;transition:none!important;caret-color:transparent!important}');
  document.adoptedStyleSheets = [rest]; // from the start: what fades or slides in is there at once
  /** The app as it is, only without what moves. */
  async function still() { await fonts(); await frames(); }
  /** A message vanishes after four seconds: a copy of it stays. */
  function keep() { for (const t of document.querySelectorAll('[data-sonner-toaster]')) if (t.childElementCount) { t.after(t.cloneNode(true)); t.style.display = 'none'; } }
  /** The middle of the second row of the page's list. */
  function row() { const r = document.querySelectorAll('#main [role=row]:has([role=cell]),#main .t-row')[1]?.getBoundingClientRect(); return r && r.top > 0 && r.bottom < innerHeight ? [r.left + r.width / 2, r.top + r.height / 2] : null; }
  async function differ([a, b]) {
    const [x, y] = await Promise.all([a, b].map(async (png) => { const im = await createImageBitmap(await (await fetch('data:image/png;base64,' + png)).blob()), c = new OffscreenCanvas(im.width, im.height).getContext('2d'); c.drawImage(im, 0, 0); return c.getImageData(0, 0, im.width, im.height).data; }));
    let n = 0; for (let i = 0; i < x.length; i += 4) if (Math.abs(x[i] - y[i]) + Math.abs(x[i + 1] - y[i + 1]) + Math.abs(x[i + 2] - y[i + 2]) > 24) n++;
    return (n / (x.length / 4)) * 100;
  }

  /** The app as it is in its own window, and settled: data there, nothing loading, nothing moving. */
  const moving = () => { const all = document.getAnimations().filter((a) => a.playState === 'running' && a.effect?.getComputedTiming().endTime !== Infinity); all.forEach((a) => a.finish()); return all.length > 0; }; // what slides in from a script is put at its end
  const ready = () => {
    if (moving() || document.fonts.status !== 'loaded') return false;
    if (document.querySelector('.t-login')) return true;
    return document.documentElement.classList.contains('frameless') && tidy(document.querySelector('#main')?.textContent).length > 20 && !document.querySelector('[aria-busy=true],[class*="shimmer"]');
  };

  // ---------------------------------------------------------------- finding what opens
  /** A control by what it is: the same button in each row of a list counts once, and one column to sort by is enough. */
  const plain = (t) => t.replace(/[\w-]+(\.[a-z]{2,12})+\b/gi, 'NAME').replace(/[\d.,:]+/g, '#');
  const key = (e) => (e.closest('[role=columnheader]') ? 'button | table | a column heading' : e.matches(CHART) ? `chart | ${plain(place(e))} | a point of the chart` : `${e.getAttribute('role') ?? e.type ?? e.tagName} | ${plain(place(e))} | ${plain(e.title || label(e)).slice(0, 60)}`);
  /** What can be pressed or filled in here. The top bar belongs to Today; links lead to pages that are looked at anyway. */
  const things = () => {
    forget();
    const open = tops(), roots = open.length ? open : [...(location.pathname === '/' ? [document.querySelector('.t-tools')] : []), document.querySelector('#main')];
    return roots.flatMap((r) => [...(r?.querySelectorAll(`${CONTROL},${CHART}`) ?? [])]).filter((e) => visible(e) && !e.disabled && !e.matches('a[href],[type=file],[type=range],[type=date],[type=time]') && !e.closest('[role=group][aria-label=Window]') && box(e).width > 4);
  };
  const keys = () => {
    const seen = {}, alike = /^(combobox|text|number|search|textarea) /; // of the fields and drop-downs two are enough
    return [...new Set(things().map(key))].filter((k) => !/ \| (Close|Cancel|Clear)$/.test(k) && (!alike.test(k) || (seen[k.split(' ')[0]] = (seen[k.split(' ')[0]] ?? 0) + 1) <= 2));
  };
  /** Where to press for a key, what to type, whether to only point at it, and whether a second press takes it back. */
  function find(k) {
    const e = things().find((x) => key(x) === k);
    if (!e) return null;
    e.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    const r = e.getBoundingClientRect(), type = e.matches('textarea') ? 'amberbay.com\nquietharbor.net\nhoustonroofing.com' : e.matches('input') ? (e.type === 'number' ? '12' : /address|server/i.test(e.placeholder) ? 'https://drop.example.com' : 'har') : '';
    return { x: r.left + r.width / 2, y: r.top + (e.matches(CHART) ? r.height / 2 : Math.min(r.height / 2, 30)), type, hover: e.matches(`[aria-label="More information"],${CHART}`), twice: e.matches('[role=checkbox],[role=switch],[aria-pressed]') };
  }
  /** What is on the screen now: its kinds of texts, the title of what is open, one number for all of it, and what can be pressed. */
  function state() {
    forget();
    const open = tops(true), kinds = new Set(), roots = open.length ? open : [document.body];
    for (const { e } of inks(roots)) { let k = ''; for (let x = e, i = 0; x && i < 3; x = x.parentElement, i++) k += (x.getAttribute('class') ?? '') + '>'; kinds.add(k); }
    const top = open.map((e) => (e.matches('.a-dialog') ? 'question' : `${e.getAttribute('role') ?? 'message'} ${plain(tidy(e.querySelector('h2')?.textContent))}`)).join(', ');
    let all = 7; for (const e of document.body.querySelectorAll('*')) { const c = e.getAttribute('class') ?? e.tagName; for (let i = 0; i < c.length; i += 3) all = (all * 31 + c.charCodeAt(i)) | 0; }
    const tab = document.querySelector('#main [role=tab][aria-selected=true]');
    return { at: location.pathname, top, kinds: [...kinds], all, keys: keys(), tab: tab && key(tab), empty: tidy(document.querySelector('#main [data-empty]')?.textContent).slice(0, 80) };
  }

  /** Every page of the menu: each main point, then the pages below it. */
  async function pages() {
    const out = [];
    for (const a of document.querySelectorAll('.t-nav>a')) { a.click(); await frames(3); const sub = [...document.querySelectorAll('.t-sub a')].map((x) => x.getAttribute('href')); out.push(...(sub.length ? sub : [a.getAttribute('href')])); }
    return [...new Set(out)];
  }

  return { faults, bar, letters, dress, judge, differ, wear, still, keep, row, frames, fonts, ready, pages, find, state };
})();
