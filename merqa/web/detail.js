// One question: its footage, a chance to answer it, and the answer.
import { AXES, clock, db, detail, h, hours, label, num, plural, utc, utcDay, utcTime } from './data.js';
import { FootageMap } from './map.js';
import { Player, ahead } from './player.js';

const FIND = new Set(['find_all', 'find_one', 'find_first', 'find_last']);
const plain = s => String(s).toLowerCase().replace(/[^\p{L}\p{N}]/gu, '');

export class Detail {
  constructor(box, { address, spoil }) {
    this.box = box; this.address = address; this.spoil = spoil;
    addEventListener('keydown', e => {
      if (box.hidden || e.target.closest('input,select,textarea') || e.ctrlKey || e.metaKey || e.altKey) return;
      const k = e.key, p = this.player;
      if (k === 'Escape' && !document.fullscreenElement) location.hash = this.address({ q: null });
      else if ((k === 'n' || k === 'p') && this[k]) location.hash = this.address({ q: this[k].id });
      else if (k === ' ' && !e.target.closest('button,a,summary')) { e.preventDefault(); p?.toggle(); }
      else if (k === 'ArrowLeft' || k === 'ArrowRight') { e.preventDefault(); p?.seek(p.t + (k === 'ArrowLeft' ? -1 : 1) * (e.shiftKey ? 1 : 5)); }
      else if (k === ',' || k === '.') p?.next(k === ',' ? -1 : 1);
    });
  }
  close() { this.player?.stop(); this.player = null; this.id = null; this.box.replaceChildren(); }
  redraw() { this.player?.draw(); this.map?.draw(); }

  async show(q, id, list) {
    if (this.id === id) return;
    this.player?.stop(); this.player = null; this.id = id;
    if (!q) return this.box.replaceChildren(h('div', { class: 'missing' }, h('h1', {}, 'There’s no question with that address'), h('a', { href: this.address({ q: null }) }, 'See all the questions')));
    const i = list.indexOf(q); this.q = q; this.p = i > 0 ? list[i - 1] : null; this.n = i >= 0 ? list[i + 1] : list[0];
    const link = (to, text) => to ? h('a', { href: this.address({ q: to.id }) }, text) : h('span', { 'aria-disabled': 'true' }, text);
    const stage = h('div', { class: 'stage' }), side = h('div', { class: 'side' });
    this.box.replaceChildren(h('nav', { class: 'crumbs' }, h('a', { href: this.address({ q: null }) }, '← All questions'), h('span', { class: 'grow' }), i >= 0 && h('span', { class: 'pos' }, `${num(i + 1)} of ${num(list.length)}`), link(this.p, 'Previous'), link(this.n, 'Next')), h('div', { class: 'split' }, stage, side));
    side.append(h('h1', {}, q.q));
    let d; try { d = await detail(q); } catch (e) { console.error(e); stage.append(h('p', { class: 'empty' }, 'This question’s details didn’t load. Reload the page to try again.')); return; }
    if (this.id !== id) return;
    this.d = d; this.shown = false; this.guess = null;
    this.player = new Player(stage, { moved: (c, t) => { this.map?.playing(c); this.spot = { clip: c, t }; }, open: (c, t) => this.open(c, t) });
    this.angles = h('div', { class: 'angles' }); stage.append(this.angles);
    this.map = new FootageMap(stage, (c, t) => this.open(c, t)); 
    side.append(this.standing(), this.asked(), this.answer = h('section', { class: 'answer' }), this.takes(), this.about());
    this.map.set(d.scope, d.clips); this.player.mark([]);
    this.first(); this.reveal(this.spoil());
  }

  ids() { return [...new Set(this.d.scope.map(s => s.clip))]; }
  // Where to begin: together if the cameras must be combined, and never at the answer.
  first() {
    const ids = this.ids(), { clips, scope } = this.d, can = ids.filter(i => clips[i].k), one = can[0] || ids[0];
    const with_ = this.q.devices === 'combine' ? can.filter(i => i !== one && ahead(clips[one], clips[i]) != null && this.together(one, i)).slice(0, 5) : [];
    this.play([one, ...with_], scope.find(s => s.clip === one).start, false);
  }
  together(a, b) { const c = this.d.clips, k = ahead(c[a], c[b]); return k != null && -k < c[a].len && c[b].len > k; }
  play(ids, t, go) {
    this.player.load(this.d.clips, ids, t, { scope: this.d.scope.filter(s => s.clip === ids[0]), still: this.q.category === 'audio_only' && this.q.c === 1 ? this.q.still : null, play: go });
    this.map.playing(ids[0]); this.others(ids);
  }
  open(c, t, go = true) { this.play([c], t, go); }

  // Other cameras that were recording at this moment.
  others(ids) {
    const c = this.d.clips, me = ids[0], t = this.player.t;
    const near = this.ids().filter(i => i !== me && c[i].k && c[i].d === c[me].d && c[i].g === c[me].g && ahead(c[me], c[i]) != null && t + ahead(c[me], c[i]) >= 0 && t + ahead(c[me], c[i]) < c[i].len).slice(0, 40);
    this.angles.hidden = !near.length; if (!near.length) return;
    this.angles.replaceChildren(h('span', {}, 'Play alongside'), ...near.map(i => h('button', { type: 'button', 'aria-pressed': String(ids.includes(i)), onclick: () => { const now = this.player.views.map(v => v.id), next = now.includes(i) ? now.filter(x => x !== i) : [...now.slice(0, 5), i], on = this.player.on; this.play(next, this.player.t, on); } }, String(c[i].cam || i))));
  }

  asked() {
    const d = this.d, n = this.ids().length, end = d.now && new Date(d.now), nominal = this.d.clips[d.scope[0].clip].nominal;
    return h('div', { class: 'asked' }, d.rule && h('p', { class: 'rule' }, d.rule), h('p', { class: 'scope' }, `Covers ${hours(this.q.h)} of footage in ${plural(n, 'recording')}${this.q.n > 1 ? `, from ${plural(this.q.n, 'camera')}` : ''}.`, end && ` Asked at ${utcTime(end)}${nominal ? ` on day ${end.getUTCDate()}` : ` UTC on ${utcDay(end)}`}.`));
  }

  right(g) {
    const { d, q } = this, v = d.value;
    if (FIND.has(q.type)) return this.wanted().some(e => e.some(x => x.clip === g.clip && g.t >= x.start - 1 && g.t <= x.end + 1));
    return g === 'cant_tell' || v === 'cant_tell' ? g === v : q.type === 'read_text' ? [v].flat().some(x => plain(x) === plain(g)) : String(v) === String(g);
  }
  // Moments in time order. First and last questions want just one of them.
  wanted() {
    const at = x => (utc(this.d.clips[x.clip], 0)?.getTime() || 0) / 1000 + x.start, all = [...(this.d.events || [])].sort((a, b) => Math.min(...a.map(at)) - Math.min(...b.map(at)));
    return this.q.type === 'find_first' ? all.slice(0, 1) : this.q.type === 'find_last' ? all.slice(-1) : all;
  }

  reveal(on) {
    if (!this.d || this.box.hidden || !this.player) return;
    this.shown = on; const list = this.wanted();
    const marks = on ? [...list.flat(), ...(this.d.ignore || []).map(x => ({ ...x, ignore: true }))] : [];
    this.player.mark(marks); this.map.mark(marks); this.drawAnswer(list);
  }

  drawAnswer(list) {
    const { d, q, guess: g } = this, done = this.shown, find = FIND.has(q.type), pick = v => { this.guess = v; this.reveal(true); };
    const verdict = g != null && done && h('p', { class: 'verdict ' + (this.right(g) ? 'yes' : 'no') }, this.right(g) ? 'That’s right.' : find ? 'Not there. The marked moments are the ones we have.' : 'That’s not the answer we have.');
    const button = (v, text, key) => h('button', { type: 'button', class: 'opt' + (done && String(d.value) === v ? ' right' : done && g === v ? ' wrong' : ''), 'aria-pressed': String(g === v), onclick: () => pick(v) }, key && h('b', {}, key), h('span', {}, text), done && String(d.value) === v && h('i', {}, 'Answer'));
    const kids = [];
    if (q.type === 'choice') kids.push(...Object.entries(d.options).map(([k, t]) => button(k, t, k)));
    else if (q.type === 'yes_no') kids.push(button('yes', 'Yes'), button('no', 'No'));
    else if (!find && !done) kids.push(h('form', { class: 'type', onsubmit: e => { e.preventDefault(); const v = e.target.v.value.trim(); if (v) pick(v); } }, h('input', { name: 'v', inputmode: q.type === 'count' ? 'numeric' : 'text', placeholder: q.type === 'count' ? 'How many?' : 'What does it say?', 'aria-label': 'Your answer', autocomplete: 'off' }), h('button', { type: 'submit' }, 'Check')));
    else if (!find) kids.push(h('p', { class: 'value' }, d.value === 'cant_tell' ? 'Can’t tell' : [d.value].flat().join(' or ')));
    if (!find && (['choice', 'yes_no'].includes(q.type) || !done)) kids.push(button('cant_tell', 'Can’t tell from this footage'));
    if (find && !done) kids.push(h('button', { type: 'button', class: 'main', onclick: () => pick({ ...this.spot }) }, 'It’s at this moment'), h('p', { class: 'hint' }, 'Find it in the footage, stop there, and choose this to check.'));
    if (!done) kids.push(h('button', { type: 'button', class: 'show', onclick: () => this.reveal(true) }, 'Show the answer'));
    else {
      if (list.length) kids.push(h('h2', {}, find ? q.type === 'find_first' ? 'The first time' : q.type === 'find_last' ? 'The last time' : list.length === 1 ? 'The moment' : q.type === 'find_one' ? `Any of these ${list.length} moments` : `${num(list.length)} moments` : 'Where to look'), this.moments(list));
      else kids.push(h('p', { class: 'hint' }, find ? 'It doesn’t happen in this footage.' : d.value === 'no' || d.value === 'cant_tell' || d.value === 0 ? 'There’s nothing to point at, as nothing in the footage shows it.' : 'No times were recorded for this answer.'));
      if (d.ignore?.length) kids.push(h('p', { class: 'hint' }, `${plural(d.ignore.length, 'unclear moment')} ${d.ignore.length === 1 ? 'counts' : 'count'} neither for nor against. They’re grey on the timeline.`));
      kids.push(h('button', { type: 'button', class: 'show', onclick: () => { this.guess = null; this.reveal(false); } }, 'Hide the answer'));
    }
    this.answer.replaceChildren(h('h2', { class: 'hide' }, 'Answer'), verdict || '', ...kids);
  }

  moments(list) {
    const c = this.d.clips;
    return h('ol', { class: 'moments' }, list.slice(0, 300).map(e => {
      const x = e.find(v => c[v.clip].k) || e[0], ids = [...new Set([x, ...e].map(v => v.clip))].filter((i, n) => !n || (c[i].k && ahead(c[x.clip], c[i]) != null)), d = utc(c[x.clip], x.start);
      const beside = this.q.devices === 'combine' ? this.ids().filter(i => i !== x.clip && c[i].k && this.together(x.clip, i)) : [];
      const go = v => this.play([...new Set([...v, ...beside])].slice(0, 6), Math.max(0, x.start - 2), true);
      return h('li', {}, h('button', { type: 'button', onclick: () => go([x.clip]) }, h('b', {}, `${clock(x.start)} to ${clock(x.end)}`), h('span', {}, [c[x.clip].cam, d && !c[x.clip].nominal && `${utcTime(d)} UTC`].filter(Boolean).join(' · ')), this.ids().length > 1 && h('small', {}, `In ${x.clip}`)), ids.length > 1 && h('button', { type: 'button', class: 'all', onclick: () => go(ids.slice(0, 6)) }, `${ids.length} views`));
    }));
  }

  takes() {
    const q = this.q, row = a => { const vs = AXES[a].many ? q[a] : [q[a]]; return [h('dt', { title: AXES[a].about }, AXES[a].name), h('dd', {}, vs.map(v => h('a', { href: this.address({ q: null, text: '', picked: { [a]: new Set([v]) } }), title: 'See all of these' }, label(a, v))), vs.length === 1 && AXES[a].values[vs[0]]?.[1] ? h('small', {}, AXES[a].values[vs[0]][1]) : '')]; };
    return h('section', { class: `takes ${q.sense}` }, h('h2', {}, 'What it takes'), h('dl', {}, ['verification', 'understanding', 'reasoning', 'haystack', 'devices', 'type', 'category', 'needs', 'steps'].map(row)));
  }

  about() {
    const { q, d } = this, lic = [...new Set(this.ids().map(i => d.clips[i].lic).filter(Boolean))], kin = (d.kin || []).map(i => db.byId.get(i)).filter(Boolean).sort((a, b) => a.h - b.h);
    return h('section', { class: 'about' }, kin.length ? [h('h2', {}, 'Also asked over other footage'), h('ul', {}, kin.map(k => h('li', {}, h('a', { href: this.address({ q: k.id }) }, `${hours(k.h)}, ${label('s', k.s)}`), k.q !== q.q && h('small', {}, k.q))))] : '',
      h('h2', {}, 'About this question'), h('dl', {}, h('dt', {}, 'Footage from'), h('dd', {}, label('s', q.s)), h('dt', {}, 'Made'), h('dd', {}, label('made', q.made), h('small', {}, AXES.made.values[q.made]?.[1] || '')), h('dt', {}, 'Checked for misses'), h('dd', {}, { source: 'By the source dataset', watched: 'By watching it all' }[d.complete] || 'Not recorded'),
        h('dt', {}, 'Footage licence'), h('dd', {}, lic.length > 3 ? `${lic.length} different licences` : lic.join('; ')), h('dt', {}, 'ID'), h('dd', { class: 'id' }, `${q.id}, version ${q.v}`)),
      ...this.past());
  }

  // At the top of every question: its version, whether it's been verified, and by what.
  standing() {
    const { q, d } = this, now = (d.reviews || []).filter(r => r.version === q.v), who = [...new Set(now.map(r => r.by))];
    return h('p', { class: `standing ${q.verification}` }, h('b', {}, label('verification', q.verification)), ` Version ${q.v}, ${d.log.at(-1)?.date || ''}. ${who.length ? `Checked by ${who.join(', ')}. ` : 'Checked by nothing yet. '}`,
      h('button', { type: 'button', onclick: () => { const x = this.box.querySelector('.past'); x.open = true; this.box.querySelector('#past').scrollIntoView({ behavior: 'smooth' }); } }, `History (${plural(d.log.length, 'change')}, ${plural(d.reviews?.length || 0, 'check')})`));
  }

  // Where the question came from, every change to it, and who has checked it.
  past() {
    const { q, d } = this, f = d.from, verdict = { right: 'Right', wrong: 'Wrong', unclear: 'Couldn’t confirm it', bad: 'A poor question' }, saw = { footage: 'saw the footage', frames: 'saw still frames', transcript: 'read the transcript', 'text only': 'saw only the text', labels: 'looked at the labels, not the footage' };
    const old = (k, v) => v == null ? 'none' : typeof v === 'string' || typeof v === 'number' ? String(v) : k === 'options' ? Object.entries(v).map(([l, t]) => `${l}: ${t}`).join('; ') : null;
    const rows = [['From', f.url ? h('a', { href: f.url, target: '_blank', rel: 'noopener' }, f.name) : f.name], ['ID there', f.id], ['Question by', f.wrote], ['Answer by', f.answers], ['What we changed', f.changed], ['Writer’s check', f.checked], ['Terms', f.terms]].filter(r => r[1]);
    return [h('h2', {}, 'Where it came from'), h('dl', {}, rows.flatMap(([a, b]) => [h('dt', {}, a), h('dd', {}, b)])),
      h('h2', { id: 'past' }, 'Verification and history'), h('p', {}, h('b', {}, label('verification', q.verification)), h('small', {}, AXES.verification.values[q.verification][1])),
      h('details', { class: 'past' }, h('summary', {}, `${d.reviews ? plural(d.reviews.length, 'review') + ' and ' : ''}${plural(d.log.length, 'change')}`), h('p', { class: 'hint' }, 'These can give away the answer.'),
      d.reviews ? h('h3', {}, 'Reviews') : '', d.reviews ? h('ul', { class: 'log' }, [...d.reviews].reverse().map(r => h('li', {}, `${verdict[r.verdict]}${r.part ? ', for part of it' : ''}`, h('small', {}, `${r.date}, ${r.version ? `version ${r.version}` : 'an unpublished draft'}. ${r.by} (${{ person: 'a person', model: 'an AI model', program: 'an automatic check' }[r.kind]}) ${saw[r.saw]}.`), r.note && h('p', {}, r.note)))) : '',
      h('h3', {}, 'Changes'), h('ul', { class: 'log' }, [...d.log].reverse().map(x => h('li', {}, `Version ${x.version}: ${x.why}`, h('small', {}, `${x.date}, ${x.change} by ${x.by}`), Object.entries(x.was || {}).map(([k, v]) => h('p', {}, old(k, v) === null ? `The ${k} changed` : `The ${k} was: ${old(k, v)}`))))))];
  }
}
