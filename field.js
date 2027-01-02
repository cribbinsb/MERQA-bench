// Every question as a dot: left to right by how much footage it has to search, in rows by any axis.
import { AXES, SENSES, canvas, css, db, h, hours, label, num, tip } from './data.js';

const BANDS = [['tiny', 10 / 3600, 5 / 60, 1.15], ['small', 5 / 60, 1, 1.45], ['medium', 1, 10, 1.15], ['large', 10, 100, 1.05], ['huge', 100, 1000, 1.15]];
const TICKS = [[1 / 60, '1 min'], [.25, '15 min'], [3, '3 h'], [30, '30 h'], [200, '200 h'], [700, '700 h']];
const still = matchMedia('(prefers-reduced-motion: reduce)');

export class Field {
  constructor(box, { open, toggle }) {
    this.box = box; this.open = open; this.toggle = toggle; this.pos = new Map(); this.key = '';
    this.plot = h('div', { class: 'plot' }); this.lanes = h('div', { class: 'lanes' }); this.heads = h('div', { class: 'bandheads' });
    box.replaceChildren(this.heads, h('div', { class: 'fieldwrap' }, this.lanes, this.plot));
    this.plot.addEventListener('pointermove', e => this.hover(e));
    this.plot.addEventListener('pointerleave', () => { this.hot = null; tip(); this.draw(); });
    this.plot.addEventListener('click', e => { const q = this.at(e); if (q) { tip(); this.open(q); } });
  }

  update(axis, pool, match, picked) {
    this.match = match; this.picked = picked;
    const w = this.plot.clientWidth, key = `${axis}|${w}|${pool.length}`;
    if (key !== this.key && w) { this.key = key; this.layout(axis, pool, w); }
    this.labels(axis); this.go();
  }

  layout(axis, pool, w) {
    const s = this.s = w < 520 ? 2.4 : w < 900 ? 4 : 5, total = BANDS.reduce((a, b) => a + b[3], 0), gap = 14;
    let x = 0;
    this.bands = BANDS.map(([name, lo, hi, share]) => { const width = share / total * w, b = { name, lo, hi, x0: x + gap / 2, x1: x + width - gap / 2 }; x += width; return b; });
    const order = Object.keys(AXES[axis].values), groups = new Map(order.map(v => [v, []]));
    for (const q of pool) groups.get(q[axis])?.push(q);
    let y = 0; this.rows = []; const next = new Map();
    for (const [v, list] of groups) {
      if (!list.length) continue;
      const need = this.bands.map(b => list.filter(q => q.haystack === b.name).length / Math.floor((b.x1 - b.x0) / s));
      const rows = Math.max(3, Math.ceil(Math.max(...need) * 1.35) + 1), height = Math.max(26, rows * s + 14);
      this.rows.push({ v, y, height, n: list.length });
      for (const b of this.bands) this.pack(list.filter(q => q.haystack === b.name), b, y + height / 2, rows, s, next);
      y += height;
    }
    this.height = y;
    this.from = this.pos.size ? new Map([...next.keys()].map(q => [q, this.now?.get(q) || this.pos.get(q) || next.get(q)])) : null;
    this.pos = next; this.t0 = performance.now();
    this.near = new Map();
    for (const [q, p] of next) { const k = `${p[0] / 12 | 0},${p[1] / 12 | 0}`; this.near.has(k) ? this.near.get(k).push(q) : this.near.set(k, [q]); }
  }

  // Each dot goes to the nearest free place to where it belongs, without leaving its size band.
  pack(list, b, mid, rows, s, out) {
    const cols = Math.floor((b.x1 - b.x0) / s), taken = new Uint8Array(cols * rows), half = rows >> 1, l0 = Math.log(b.lo), l1 = Math.log(b.hi);
    const try_ = (c, r) => { if (c < 0 || r < 0 || c >= cols || r >= rows || taken[r * cols + c]) return false; taken[r * cols + c] = 1; this.spot = [b.x0 + (c + .5) * s, mid + (r - (rows - 1) / 2) * s]; return true; };
    for (const q of list.sort((a, c) => a.sense.localeCompare(c.sense) || a.h - c.h)) {
      const c0 = Math.min(cols - 1, Math.max(0, Math.round((Math.log(Math.max(q.h, b.lo)) - l0) / (l1 - l0) * (cols - 1))));
      search: for (let d = 0; ; d++) for (let dc = 0; dc * 2 <= d; dc++) {
        const dr = d - dc * 2;
        if (dr > rows) continue;
        for (const [c, r] of [[c0 + dc, half + dr], [c0 - dc, half - dr], [c0 + dc, half - dr], [c0 - dc, half + dr]]) if (try_(c, r)) break search;
        if (d > cols * 2 + rows) break search;
      }
      out.set(q, this.spot);
    }
  }

  labels(axis) {
    const on = (a, v) => this.picked[a]?.has(v);
    this.lanes.replaceChildren(...this.rows.map(r => h('button', { type: 'button', style: { height: r.height + 'px' }, 'aria-pressed': String(!!on(axis, r.v)), title: AXES[axis].values[r.v]?.[1] || null, onclick: () => this.toggle(axis, r.v) },
      h('span', {}, label(axis, r.v)), h('i', {}, num(r.n)))));
    this.heads.replaceChildren(h('span', { class: 'corner' }), h('div', { class: 'heads' }, this.bands.map(b => h('button', { type: 'button', style: { left: b.x0 - 7 + 'px', width: b.x1 - b.x0 + 14 + 'px' }, 'aria-pressed': String(!!on('haystack', b.name)), onclick: () => this.toggle('haystack', b.name) },
      h('b', {}, label('haystack', b.name)), h('span', {}, AXES.haystack.values[b.name][1])))));
  }

  go() {
    cancelAnimationFrame(this.raf);
    const step = () => { if (this.draw()) this.raf = requestAnimationFrame(step); };
    step();
  }

  draw() {
    if (!this.bands || !this.plot.clientWidth) return false;
    const { g, w } = canvas(this.plot, this.height + 22), t = this.from && !still.matches ? Math.min(1, (performance.now() - this.t0) / 650) : 1, e = 1 - (1 - t) ** 3;
    const line = css('--line'), dim = css('--dim'), ink = css('--ink-2'), col = { eyes: css('--eyes'), ears: css('--ears'), both: css('--both') };
    g.strokeStyle = line; g.lineWidth = 1; g.beginPath();
    for (const r of this.rows) { g.moveTo(0, r.y + r.height - .5); g.lineTo(w, r.y + r.height - .5); }
    for (const b of this.bands.slice(1)) { const x = Math.round(b.x0 - 7) + .5; g.moveTo(x, 0); g.lineTo(x, this.height); }
    g.stroke();
    g.fillStyle = ink; g.font = `500 12px "Barlow Semi Condensed", sans-serif`; g.textAlign = 'center';
    let last = -99; for (const [hr, name] of TICKS) { const b = this.bands.find(b => hr >= b.lo && hr < b.hi), x = b.x0 + (Math.log(hr) - Math.log(b.lo)) / (Math.log(b.hi) - Math.log(b.lo)) * (b.x1 - b.x0); if (x - last < 40) continue; last = x; g.fillText(name, x, this.height + 16); g.fillRect(x, this.height, 1, 4); }
    const rad = this.s * .4, now = t < 1 ? new Map() : null;
    const put = (list, colour) => { g.fillStyle = colour; g.beginPath(); for (const [x, y] of list) { g.moveTo(x + rad, y); g.arc(x, y, rad, 0, 7); } g.fill(); };
    const sets = { off: [], eyes: [], ears: [], both: [] };
    for (const [q, p] of this.pos) {
      let at = p;
      if (t < 1) { const f = this.from.get(q); at = [f[0] + (p[0] - f[0]) * e, f[1] + (p[1] - f[1]) * e]; now.set(q, at); }
      sets[this.match.has(q) ? q.sense : 'off'].push(at);
    }
    this.now = now;
    put(sets.off, dim); for (const k in col) put(sets[k], col[k]);
    if (this.hot) { const [x, y] = this.pos.get(this.hot); g.strokeStyle = css('--ink'); g.lineWidth = 2; g.beginPath(); g.arc(x, y, rad + 3, 0, 7); g.stroke(); }
    return t < 1;
  }

  at(e) {
    const r = this.plot.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top; let best = null, d = 100;
    for (let i = -1; i < 2; i++) for (let j = -1; j < 2; j++) for (const q of this.near?.get(`${(x / 12 | 0) + i},${(y / 12 | 0) + j}`) || []) {
      const p = this.pos.get(q), k = (p[0] - x) ** 2 + (p[1] - y) ** 2 + (this.match.has(q) ? 0 : 30);
      if (k < d) { d = k; best = q; }
    }
    return best;
  }

  hover(e) {
    const q = this.at(e);
    if (q !== this.hot) { this.hot = q; this.draw(); this.plot.style.cursor = q ? 'pointer' : ''; }
    if (!q) return tip();
    tip(e, h('p', {}, q.q), h('small', {}, `${hours(q.h)} to search · ${label('understanding', q.understanding)} · ${label('reasoning', q.reasoning)} · ${label('s', q.s)}`));
  }
}

export const legend = () => h('div', { class: 'legend' }, Object.entries(SENSES).map(([k, v]) => h('span', {}, h('i', { class: k }), v)));

export function table(box, rowAxis, colAxis, list, pick) {
  const rows = Object.keys(AXES[rowAxis].values), cols = Object.keys(AXES[colAxis].values), vals = (q, a) => AXES[a].many ? q[a] : [q[a]], n = {};
  for (const q of list) for (const r of vals(q, rowAxis)) for (const c of vals(q, colAxis)) n[r + '|' + c] = (n[r + '|' + c] || 0) + 1;
  const used = (a, other, flip) => a.filter(v => other.some(o => n[flip ? `${o}|${v}` : `${v}|${o}`]));
  const R = used(rows, cols), C = used(cols, rows, true), max = Math.max(1, ...Object.values(n));
  box.replaceChildren(h('div', { class: 'scroll' }, h('table', { class: 'cross' },
    h('thead', {}, h('tr', {}, h('th', {}), C.map(c => h('th', { scope: 'col', title: AXES[colAxis].values[c][1] || null }, label(colAxis, c))))),
    h('tbody', {}, R.map(r => h('tr', {}, h('th', { scope: 'row', title: AXES[rowAxis].values[r][1] || null }, label(rowAxis, r)), C.map(c => {
      const k = n[`${r}|${c}`] || 0, share = Math.sqrt(k / max);
      return h('td', {}, k ? h('button', { type: 'button', class: share > .62 ? 'strong' : '', style: { '--share': Math.round(8 + 92 * share) + '%' }, 'aria-label': `${label(rowAxis, r)}, ${label(colAxis, c)}: ${k} questions`, onclick: () => pick(r, c) }, num(k)) : h('span', {}, '–'));
    })))))), R.length ? '' : h('p', { class: 'empty' }, 'No questions match these filters.'));
}
