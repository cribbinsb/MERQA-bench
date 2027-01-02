// All the footage a question covers, on one map. Recordings with known times are laid out by camera and time; others are laid end to end.
import { canvas, clock, css, h, label, tip, utc, utcDay, utcTime } from './data.js';

export class FootageMap {
  constructor(box, open) {
    this.box = h('div', { class: 'map' }); this.side = h('div', { class: 'mapside' }); this.note = h('p', { class: 'mapnote' });
    this.el = h('section', { class: 'mapbox' }, this.note, h('div', { class: 'mapwrap' }, this.side, this.box)); box.append(this.el); this.marks = [];
    this.box.addEventListener('pointermove', e => { const r = this.at(e); this.box.style.cursor = r ? 'pointer' : ''; r ? tip(e, h('p', {}, r.c.cam ? String(r.c.cam) : label('s', r.c.d)), h('small', {}, r.id, h('br'), this.when(r))) : tip(); });
    this.box.addEventListener('pointerleave', () => tip()); this.box.addEventListener('click', e => { const r = this.at(e); if (r) { tip(); open(r.id, r.t); } });
  }
  when({ c, t }) { const d = utc(c, t); return (d && !c.nominal ? `${utcTime(d)} UTC, ${utcDay(d)} · ` : '') + `${clock(t)} into the clip`; }

  set(scope, clips) {
    this.scope = scope; this.clips = clips; this.marks = []; const ids = new Set(scope.map(s => s.clip)); this.el.hidden = ids.size < 2;
    if (ids.size < 2) return;
    const all = scope.map(s => ({ ...s, c: clips[s.clip] })), sets = new Set(all.map(s => s.c.d));
    const timed = sets.size === 1 && all.every(s => s.c.utc), synced = !timed && all.every(s => s.c.sync && s.c.sync === all[0].c.sync);
    this.lanes = timed || synced;
    if (this.lanes) {
      for (const s of all) { const z = timed ? Date.parse(s.c.utc) / 1000 : 0; s.a = z + s.start; s.b = z + s.end; s.row = s.c.cam ? String(s.c.cam) : s.clip; }
      this.rows = [...new Set(all.map(s => s.row))].sort((a, b) => a.localeCompare(b, 'en', { numeric: true }));
      this.runs = []; // stretches of time with footage; the gaps between them are closed up
      for (const s of [...all].sort((a, b) => a.a - b.a)) { const r = this.runs.at(-1); if (r && s.a - r.b < 120) r.b = Math.max(r.b, s.b); else this.runs.push({ a: s.a, b: s.b }); }
    }
    this.all = all; this.key = null; this.draw();
  }

  draw() {
    if (this.el.hidden || !this.box.clientWidth) return;
    // Where everything goes only changes with the width. A mix has nearly 10,000 recordings, so it's worked out once.
    if (this.key === this.box.clientWidth) { const { g } = canvas(this.box, this.high); this.paint(g); return this.times?.(g); }
    this.cells = []; this.times = null; this.key = this.box.clientWidth; this.lanes ? this.byTime() : this.endToEnd();
  }

  byTime() {
    const row = this.rows.length > 14 ? 11 : 18, total = this.runs.reduce((n, r) => n + r.b - r.a, 0), gap = Math.min(8, 160 / this.runs.length), { g, w } = canvas(this.box, this.high = this.rows.length * row + 20);
    const scale = (w - gap * (this.runs.length - 1)) / total; let x = 0;
    for (const r of this.runs) { r.x = x; x += (r.b - r.a) * scale + gap; }
    this.side.hidden = false; this.side.replaceChildren(...this.rows.map(r => h('span', { style: { height: row + 'px' }, title: r }, r)));
    const nominal = this.all[0].c.nominal;
    this.note.textContent = `${this.rows.length === 1 ? 'One camera' : this.rows.length + ' cameras'}, by time${this.runs.length > 1 ? '. Gaps with no footage are closed up' : ''}. Choose a place to play it.`;
    for (const s of this.all) { const r = this.runs.find(r => s.a >= r.a && s.a <= r.b); this.cells.push({ id: s.clip, c: s.c, x: r.x + (s.a - r.a) * scale, y: this.rows.indexOf(s.row) * row, w: Math.max(1.5, (s.b - s.a) * scale), h: row - 2, t0: s.start, t1: s.end }); }
    this.paint(g); this.times = g => this.ticks(g, w, this.rows.length * row + 14, nominal); this.times(g);
  }

  ticks(g, w, y, nominal) {
    g.fillStyle = css('--ink-2'); g.font = '500 11.5px "Barlow Semi Condensed", sans-serif'; let edge = -1, day = '';
    for (const r of this.runs) {
      const d = this.all[0].c.utc ? new Date(r.a * 1000) : null, date = d && (nominal ? `Day ${d.getUTCDate()}` : d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' }));
      const text = d ? (date !== day ? date + ' ' : '') + utcTime(d).slice(0, 5) : '0:00', wide = g.measureText(text).width;
      if (r.x > edge && r.x + wide <= w) { g.fillText(text, r.x, y); edge = r.x + wide + 10; day = date; }
    }
  }

  endToEnd() {
    const w = this.box.clientWidth, total = this.all.reduce((n, s) => n + s.end - s.start, 0), names = new Map();
    for (const s of this.all) names.has(s.c.d) ? names.get(s.c.d).push(s) : names.set(s.c.d, [s]);
    const row = 14, lines = Math.max(names.size, Math.min(26, Math.ceil(this.all.length * 8 / w))), per = Math.max(total / lines, ...(names.size > 1 ? [0] : [0])), scale = w / per;
    let y = 0; const blocks = [];
    for (const [d, list] of names) {
      let x = 0; const top = y;
      for (const s of list) { let a = s.start; while (a < s.end - 1e-6) { if (x >= w - .5) { x = 0; y += row; } const len = Math.min(s.end - a, (w - x) / scale); this.cells.push({ id: s.clip, c: s.c, x, y, w: Math.max(.5, len * scale), h: row - 3, t0: a, t1: a + len }); x += len * scale; a += len; } }
      y += row; blocks.push([d, y - top]); if (names.size > 1) y += 6;
    }
    const { g } = canvas(this.box, this.high = y);
    this.side.hidden = names.size < 2; this.side.replaceChildren(...blocks.map(([d, n]) => h('span', { style: { height: n + 'px', 'margin-bottom': '6px' } }, label('s', d))));
    this.note.textContent = `${this.all.length.toLocaleString('en-GB')} recordings, laid end to end. Choose a place to play it.`;
    if (this.box.clientWidth !== w) return this.again ? null : (this.again = 1, this.draw(), this.again = 0);
    this.paint(g);
  }

  paint(g) {
    const on = css('--clip'), off = css('--clip-off'), here = css('--ink');
    for (const c of this.cells) { g.fillStyle = c.c.k ? on : off; g.fillRect(c.x, c.y, Math.max(1, c.w - (c.w > 4 ? 1 : 0)), c.h); }
    const by = new Map(); for (const c of this.cells) by.has(c.id) ? by.get(c.id).push(c) : by.set(c.id, [c]);
    g.fillStyle = css('--needle');
    for (const m of this.marks) if (!m.ignore) for (const c of by.get(m.clip) || []) { const a = Math.max(m.start, c.t0), b = Math.min(m.end, c.t1); if (b >= a) g.fillRect(c.x + (a - c.t0) / (c.t1 - c.t0) * c.w - .5, c.y - 1, Math.max(3, (b - a) / (c.t1 - c.t0) * c.w), c.h + 2); }
    g.strokeStyle = here; g.lineWidth = 2;
    for (const c of by.get(this.now) || []) { g.strokeRect(c.x - 1, c.y - 1, Math.max(4, c.w + 1), c.h + 2); }
  }
  mark(marks) { this.marks = marks; this.draw(); }
  playing(id) { if (id !== this.now) { this.now = id; this.draw(); } }
  at(e) { const r = this.box.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top; let best = null, d = 5; for (const c of this.cells || []) if (y >= c.y - 1 && y <= c.y + c.h + 2) { const k = x < c.x ? c.x - x : x > c.x + c.w ? x - c.x - c.w : 0; if (k < d) { d = k; best = c; } } return best && { id: best.id, c: best.c, t: best.t0 + Math.min(1, Math.max(0, (x - best.x) / best.w)) * (best.t1 - best.t0) }; }
}
