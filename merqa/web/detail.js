// One question: its footage, a chance to answer it, and the answer.
import { AXES, clock, db, detail, h, hours, label, num, plural, together, utc, utcDay, utcTime } from './data.js';
import { FootageMap } from './map.js';
import { Player, ahead } from './player.js';

const FIND = new Set(['find_all', 'find_one', 'find_first', 'find_last', 'alert']);
// How short answers and lists are marked. merqa/words.py is the original, and says what the wordings mean.
const SMALL = new Set('the a an at in on of to by into from inside outside it was is there their his her'.split(' ')), HEDGES = new Set('or either neither nor not maybe perhaps possibly probably unless'.split(' '));
const single = w => w.length > 3 && w.endsWith('s') && !w.endsWith('ss') ? w.slice(0, -1) : w;
const tokens = s => (String(s).normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase().replace(/’/g, "'").replace(/'s(?![\p{L}\p{N}_])|(?<=s)'(?=\s|$)/gu, '').match(/[\p{L}\p{N}]+/gu) || []).map(single);
const has = (said, wording) => {
  const want = wording.replace(/^=/, '').split(/\s+/).map(x => x.toLowerCase().split('|').map(single));
  return !(wording[0] === '=' && said.some(w => !SMALL.has(w) && !want.flat().includes(w))) && want.every(w => w.some(x => said.includes(x)));
};
const says = (reply, accept, reject = []) => { const said = tokens(reply); return said.length > 0 && said.length <= 25 && !said.some(w => HEDGES.has(w)) && !reject.some(w => has(said, w)) && accept.some(w => has(said, w)); };
const rowsIn = s => [...new Set((String(s).match(/\d+/g) || []).map(Number))].sort((a, b) => a - b); // row numbers, as merqa/table.py reads them
const lists = (reply, { accept, reject, ordered }) => {
  let said = String(reply).split(/[,;\n>→]|\band\b|\bthen\b/).filter(x => x.trim());
  if (said.length < accept.length) said = said.flatMap(x => x.split(/[+&]/)).filter(x => x.trim());
  const fit = (i, left) => i === said.length || left.some(k => says(said[i], accept[k], reject) && fit(i + 1, left.filter(x => x !== k)));
  return said.length === accept.length && (ordered ? said.every((x, i) => says(x, accept[i], reject)) : fit(0, accept.map((_, i) => i)));
};
const EVERY = new Set(['find_all', 'alert']); // these want every moment, so one is only a start
const said = v => v === 'cant_tell' ? 'Can’t tell' : v === 'didnt_happen' ? 'It didn’t happen' : v;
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
    side.append(this.parts(), h('h1', {}, q.q));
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

  ids() { return this.d.ids ??= [...new Set(this.d.scope.map(s => s.clip))]; }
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

  // Every part of a multi-part question, in order.
  parts() {
    const q = this.q, all = together(q), on = q.seq?.builds_on;
    if (!q.seq) return '';
    return h('nav', { class: 'parts', 'aria-label': 'Parts of this question' }, h('p', {}, h('b', {}, `Part ${q.seq.part} of ${q.seq.of}. `), 'Asked one at a time, in the same conversation.', on ? ` This one builds on part${on.length > 1 ? 's' : ''} ${on.join(' and ')}.` : ''),
      h('ol', {}, all.map(x => h('li', {}, x === q ? h('span', { 'aria-current': 'true' }, x.q) : h('a', { href: this.address({ q: x.id }) }, x.q)))));
  }

  asked() {
    const d = this.d, n = this.ids().length, end = d.now && new Date(d.now), nominal = this.d.clips[d.scope[0].clip].nominal;
    const p = d.picture, shot = p && (p.file ? h('img', { class: 'shot', src: p.file, alt: 'The picture that is part of this question, with one thing outlined in yellow' }) : h('p', { class: 'hint' }, `This question comes with a picture, which isn’t shown here.${p.clip ? ` It’s from ${p.clip} at ${clock(p.time)}.` : ''}`));
    return h('div', { class: 'asked' }, shot, d.rule && h('p', { class: 'rule' }, d.rule), d.table && this.table(), h('p', { class: 'scope' }, `Covers ${hours(this.q.h)} of footage${this.q.similar < this.q.h * .98 ? `, of which ${this.q.similar ? hours(this.q.similar) : 'none'} ${this.q.similar && hours(this.q.similar) !== '1 hour' ? 'are' : 'is'} from the same kind of camera,` : ''} in ${plural(n, 'recording')}${this.q.n > 1 ? `, from ${plural(this.q.n, 'camera')}` : ''}.${this.q.left !== undefined ? ` But the question ${this.q.seq?.part > 1 ? 'builds on a part that says' : 'first says'} where to look, which leaves about ${hours(this.q.left)} to search.` : ''}`, end && ` Asked at ${utcTime(end)}${nominal ? ` on day ${end.getUTCDate()}` : ` UTC on ${utcDay(end)}`}.`));
  }

  // The log or other table that comes with the question. Times are also given as the clock reads, which is all most people need.
  table() {
    const t = this.d.table, day = t.rows[0][0].slice(0, 10), same = t.rows.every(r => r[0].startsWith(day)), rows = t.rows.map((r, n) => h('tr', { 'data-row': n + 1 }, h('th', { scope: 'row' }, n + 1), r.map((x, k) => h('td', k ? {} : { title: x }, k ? x : (same ? '' : `${+x.slice(8, 10)} ${'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ')[x.slice(5, 7) - 1]} `) + x.slice(11, -1)))));
    return h('figure', { class: 'table' }, h('figcaption', {}, h('b', {}, t.title), ` ${t.about}`, this.d.from.key?.endsWith('-logs') && h('small', {}, 'We made this log up. The footage is real, but it came with no logs.')),
      h('div', { tabindex: 0, role: 'group', 'aria-label': t.title }, h('table', {}, h('thead', {}, h('tr', {}, h('th', {}, 'Row'), t.columns.map((c, k) => h('th', {}, k ? c[0].toUpperCase() + c.slice(1) : `Time, ${same ? `${day}, ` : ''}UTC`)))), h('tbody', {}, rows))));
  }

  right(g) {
    const { d, q } = this, v = d.value;
    if (g === 'didnt_happen') return FIND.has(q.type) ? !d.events?.length : v === g;
    if (FIND.has(q.type)) return this.wanted().some(e => e.some(x => x.clip === g.clip && g.t >= x.start - (d.within || 1) && g.t <= x.end + (d.within || 1)));
    if (g === 'cant_tell' || v === 'cant_tell') return g === v;
    if (q.type === 'duration') return g !== '' && Math.abs(Number(g) - v) <= d.within;
    if (q.type === 'estimate') return g !== '' && Math.abs(Number(g) - v) <= v * 0.1;
    if (q.type === 'short_answer') return says(g, d.accept, d.reject);
    if (q.type === 'choose_all') return [...g].sort().join() === [...v].join();
    if (q.type === 'list') return d.table ? String(rowsIn(g)) === String(v) : lists(g, d);
    return q.type === 'read_text' ? [v].flat().some(x => plain(x) === plain(g)) : String(v) === String(g);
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
    if (this.d.table && this.q.type === 'list') for (const r of this.box.querySelectorAll('[data-row]')) r.classList.toggle('right', on && [this.d.value].flat().includes(Number(r.dataset.row)));
    this.player.mark(marks); this.map.mark(marks); this.drawAnswer(list);
  }

  drawAnswer(list) {
    const { d, q, guess: g } = this, done = this.shown, find = FIND.has(q.type), pick = v => { this.guess = v; this.reveal(true); };
    const verdict = g != null && done && h('p', { class: 'verdict ' + (this.right(g) ? 'yes' : 'no') }, this.right(g) ? EVERY.has(q.type) && list.length > 1 ? `That’s one of the ${num(list.length)} moments.` : 'That’s right.' : q.type === 'estimate' && g !== 'cant_tell' && Math.abs(Number(g) - d.value) < d.value / 2 ? 'Close enough for some of the marks, but not all.' : q.type === 'choose_all' && Array.isArray(g) && Array.isArray(d.value) ? `You found ${g.filter(x => d.value.includes(x)).length} of the ${d.value.length}${g.some(x => !d.value.includes(x)) ? ', and picked some that didn’t happen then' : ''}.` : find ? 'Not there. The marked moments are the ones we have.' : 'That’s not the answer we have.');
    const button = (v, text, key) => h('button', { type: 'button', class: 'opt' + (done && String(d.value) === v ? ' right' : done && g === v ? ' wrong' : ''), 'aria-pressed': String(g === v), onclick: () => pick(v) }, key && h('b', {}, key), h('span', {}, text), done && String(d.value) === v && h('i', {}, 'Answer'));
    const kids = [];
    if (q.type === 'choose_all') {
      const all = Array.isArray(d.value) ? d.value : [], mine = new Set(Array.isArray(g) ? g : []);
      kids.push(...Object.entries(d.options).map(([k, t]) => h('button', { type: 'button', class: 'opt' + (done && all.includes(k) ? ' right' : done && mine.has(k) ? ' wrong' : ''), 'aria-pressed': String(mine.has(k)), disabled: done, onclick: e => { const b = e.currentTarget, on = !mine.has(k); on ? mine.add(k) : mine.delete(k); b.setAttribute('aria-pressed', String(on)); } }, h('b', {}, k), h('span', {}, t), done && all.includes(k) && h('i', {}, 'Answer'))));
      if (!done) kids.push(h('button', { type: 'button', class: 'main', onclick: () => mine.size && pick([...mine]) }, 'Check'));
    } else if (q.type === 'choice') kids.push(...Object.entries(d.options).map(([k, t]) => button(k, t, k)));
    else if (q.type === 'yes_no') kids.push(button('yes', 'Yes'), button('no', 'No'));
    else if (q.type === 'transcribe') done && kids.push(...(Array.isArray(d.value) ? d.value.map(t => h('p', { class: 'said' }, h('b', {}, `${t.speaker}: `), t.text)) : [h('p', { class: 'said' }, d.value)]));
    else if (!find && !done) kids.push(h('form', { class: 'type', onsubmit: e => { e.preventDefault(); const v = e.target.v.value.trim(); if (v) pick(v); } }, h('input', { name: 'v', inputmode: ['count', 'estimate'].includes(q.type) ? 'numeric' : q.type === 'duration' ? 'decimal' : 'text', placeholder: q.type === 'count' ? 'How many?' : q.type === 'estimate' ? 'About how many?' : q.type === 'duration' ? `How many ${d.unit}?` : q.type === 'short_answer' ? 'A few words' : q.type === 'list' ? 'Separate them with commas' : 'What does it say?', 'aria-label': 'Your answer', autocomplete: 'off' }), h('button', { type: 'submit' }, 'Check')));
    else if (!find) kids.push(h('p', { class: 'value' }, ['cant_tell', 'didnt_happen'].includes(d.value) ? said(d.value) : q.type === 'duration' ? `${num(d.value)} ${d.unit}, give or take ${num(d.within)}` : q.type === 'estimate' ? `About ${num(d.value)}` : q.type === 'list' ? d.value.join(d.ordered ? ', then ' : ', ') : [d.value].flat().join(' or ')));
    if (!find && q.type !== 'transcribe' && (['choice', 'yes_no', 'choose_all'].includes(q.type) || !done)) kids.push(button('cant_tell', 'Can’t tell from this footage'));
    // Allowed for every question, so that it's no clue
    if (q.type !== 'transcribe' && (['choice', 'yes_no', 'choose_all'].includes(q.type) || !done)) kids.push(button('didnt_happen', 'It didn’t happen'));
    if (find && !done) kids.push(h('button', { type: 'button', class: 'main', onclick: () => pick({ ...this.spot }) }, 'It’s at this moment'), h('p', { class: 'hint' }, 'Find it in the footage, stop there, and choose this to check.'));
    if (!done) kids.push(h('button', { type: 'button', class: 'show', onclick: () => this.reveal(true) }, 'Show the answer'));
    else {
      if (list.length) kids.push(h('h2', {}, find ? q.type === 'find_first' ? 'The first time' : q.type === 'find_last' ? 'The last time' : list.length === 1 ? 'The moment' : q.type === 'find_one' ? `Any of these ${list.length} moments` : `${num(list.length)} moments` : 'Where to look'), this.moments(list));
      else if (q.type !== 'transcribe') kids.push(h('p', { class: 'hint' }, find || d.value === 'didnt_happen' ? 'It doesn’t happen in this footage.' : d.value === 'no' || d.value === 'cant_tell' || d.value === 0 ? 'There’s nothing to point at, as nothing in the footage shows it.' : 'No times were recorded for this answer.'));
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
    return h('section', { class: `takes ${q.sense}` }, h('h2', {}, 'What it takes'), h('dl', {}, ['verification', 'understanding', 'reasoning', 'haystack', 'devices', 'asked_with', 'asked_as', 'format', 'type', 'category', 'needs', 'steps'].map(row)));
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
    const { q, d } = this, own = q.own && q.verification !== db.byId.get(q.own)?.verification && db.byId.get(q.own), who = { person: 'Human', model: 'AI' }, said = { right: 'right', wrong: 'wrong', unclear: 'couldn’t confirm', bad: 'poor question', differs: 'disagreed', undecided: 'couldn’t say' };
    return h('section', { class: `standing ${q.verification}` }, h('p', {}, h('b', {}, label('verification', q.verification)), ` Version ${q.v}, ${d.log.at(-1)?.date || ''}. `,
      h('button', { type: 'button', onclick: () => { const x = this.box.querySelector('.past'); x.open = true; this.box.querySelector('#past').scrollIntoView({ behavior: 'smooth' }); } }, `History (${plural(d.log.length, 'change')}, ${plural(d.reviews?.length || 0, 'check')})`)),
      d.checks ? h('table', {}, h('tr', {}, ['Checked by', '', 'Version', 'Verdict'].map(x => h('th', {}, x))), d.checks.map(c => h('tr', { class: c.current ? '' : 'old' }, h('td', {}, who[c.kind]), h('td', {}, h('a', { href: '#past', onclick: e => { e.preventDefault(); const x = this.box.querySelector('.who'); x.open = true; x.scrollIntoView({ behavior: 'smooth' }); } }, c.by)), h('td', {}, c.version ? `v${c.version}${c.current ? '' : ', out of date'}` : 'draft, out of date'), h('td', {}, said[c.verdict] + (c.part ? ' (part)' : ''))))) : h('p', {}, own ? `No person or AI has checked it over these ${hours(q.h)}.` : 'No person or AI has checked it.'),
      own && h('p', {}, 'The check was done over the smaller set of footage it was written from: ', h('a', { href: this.address({ q: own.id }) }, `${hours(own.h)}, ${label('verification', own.verification)}`), '.'), this.issues());
  }

  // Possible problems, for a later checker to settle. On your own machine they're saved straight away; on the web they go to GitHub.
  issues() {
    const { q, d } = this, who = k => ({ person: 'human', model: 'AI', program: 'automatic check' })[k], all = d.issues || [], open = all.filter(x => !x.outcome);
    const text = h('textarea', { rows: 3, placeholder: 'What might be wrong?', 'aria-label': 'What might be wrong?' }), said = h('p', { role: 'status' });
    const send = async () => {
      if (!text.value.trim()) return text.focus();
      if (db.index.public) return window.open(`https://github.com/cribbinsb/MERQA-bench/issues/new?title=${encodeURIComponent(`${q.id}, version ${q.v}`)}&body=${encodeURIComponent(text.value.trim() + '\n\n' + location.href)}`, '_blank', 'noopener');
      try {
        const r = await (await fetch('issue', { method: 'POST', body: JSON.stringify({ question: q.id, note: text.value }) })).json();
        if (r.error) throw new Error(r.error);
        d.issues = r.issues; q.verification = r.status; const old = this.box.querySelector('.standing'); old.replaceWith(this.standing());
      } catch (e) { said.textContent = `It wasn’t saved: ${e.message}`; }
    };
    return h('div', { class: 'issues' },
      open.length ? h('details', {}, h('summary', {}, `${plural(open.length, 'possible issue')} to check`), h('p', { class: 'hint' }, 'These can give away the answer.'), h('ul', {}, open.map(x => h('li', {}, x.note, h('small', {}, `${x.by} (${who(x.kind)}), ${x.date}, about version ${x.version}`))))) : '',
      h('details', {}, h('summary', {}, 'Log a possible issue'), text, h('button', { type: 'button', class: 'save', onclick: send }, db.index.public ? 'Continue on GitHub' : 'Save'), said));
  }

  // Where the question came from, every change to it, and who has checked it.
  past() {
    const { q, d } = this, f = d.from, verdict = { right: 'Right', wrong: 'Wrong', unclear: 'Couldn’t confirm it', bad: 'A poor question', differs: 'A blind check disagreed', undecided: 'Couldn’t say' }, saw = { footage: 'saw the footage', frames: 'saw still frames', transcript: 'read the transcript', 'text only': 'saw only the text', labels: 'looked at the labels, not the footage' };
    const used = [...new Set([...(d.reviews || []), ...(d.issues || []).flatMap(x => [x, x.settled || {}])].map(x => x.verifier))].map(i => d.verifiers[i]).filter(Boolean);
    const old = (k, v) => v == null ? 'none' : ['cant_tell', 'didnt_happen'].includes(v) ? said(v) : typeof v === 'string' || typeof v === 'number' ? String(v) : k === 'options' ? Object.entries(v).map(([l, t]) => `${l}: ${t}`).join('; ') : null;
    const rows = [['From', f.url ? h('a', { href: f.url, target: '_blank', rel: 'noopener' }, f.name) : f.name], ['ID there', f.id], ['Question by', f.wrote], ['Answer by', f.answers], ['What we changed', f.changed], ['Writer’s check', f.checked], ['Terms', f.terms]].filter(r => r[1]);
    return [h('h2', {}, 'Where it came from'), h('dl', {}, rows.flatMap(([a, b]) => [h('dt', {}, a), h('dd', {}, b)])),
      h('h2', { id: 'past' }, 'Verification and history'), h('p', {}, h('b', {}, label('verification', q.verification)), h('small', {}, AXES.verification.values[q.verification][1])),
      used.length ? h('details', { class: 'who' }, h('summary', {}, `How ${plural(used.length, 'verifier')} checked it`), h('ul', { class: 'log' }, used.map(v => h('li', {}, v.name, h('small', {}, `${{ person: 'A person', model: 'An AI model', program: 'An automatic check' }[v.kind]}, ${saw[v.saw]}${v.agent ? `, run in ${v.agent}` : ''}${v.settings ? `, ${v.settings}` : ''}. ID ${v.id}`), h('p', {}, v.method), v.limits && h('p', {}, `Limits: ${v.limits}`), v.agree > 1 && h('p', {}, `${v.agree} separate runs must find a question right before it passes.`), v.no_prompt && h('p', {}, `No prompt on record: ${v.no_prompt}`), v.prompt && h('p', {}, h('a', { href: `https://github.com/cribbinsb/MERQA-bench/blob/main/data/prompts/${v.prompt}.md`, target: '_blank', rel: 'noopener' }, 'Its exact prompt')))))) : '',
      h('details', { class: 'past' }, h('summary', {}, `${d.reviews ? plural(d.reviews.length, 'review') + ' and ' : ''}${plural(d.log.length, 'change')}`), h('p', { class: 'hint' }, 'These can give away the answer.'),
      d.reviews ? h('h3', {}, 'Reviews') : '', d.reviews ? h('ul', { class: 'log' }, [...d.reviews].reverse().map(r => h('li', {}, `${verdict[r.verdict]}${r.part ? ', for part of it' : ''}`, h('small', {}, `${r.date}, ${r.version ? `version ${r.version}` : 'an unpublished draft'}. ${r.by} (${{ person: 'a person', model: 'an AI model' }[r.kind]}) ${saw[r.saw]}.`), r.note && h('p', {}, r.note)))) : '',
      d.issues?.some(x => x.outcome) ? [h('h3', {}, 'Settled issues'), h('ul', { class: 'log' }, d.issues.filter(x => x.outcome).map(x => h('li', {}, `${x.outcome === 'confirmed' ? 'A real problem' : 'Not a problem'}: ${x.note}`, h('small', {}, `Raised by ${x.by}, ${x.date}, version ${x.version}. Settled by ${x.settled.by} (${x.settled.kind === 'person' ? 'a person' : 'an AI model'}), ${x.settled.date}, version ${x.settled.version}`), h('p', {}, x.settled.note))))] : '', h('h3', {}, 'Changes'), h('ul', { class: 'log' }, [...d.log].reverse().map(x => h('li', {}, `Version ${x.version}: ${x.why}`, h('small', {}, `${x.date}, ${x.change} by ${x.by}`), Object.entries(x.was || {}).map(([k, v]) => h('p', {}, old(k, v) === null ? `The ${k} changed` : `The ${k} was: ${old(k, v)}`))))))];
  }
}
