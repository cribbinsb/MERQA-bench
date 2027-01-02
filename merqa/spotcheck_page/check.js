// A random sample of questions, checked one at a time. Every click is saved at once, so the page can be closed at any point.
import { db, h, hours, plural } from './data.js';
import { Player } from './player.js';

const $ = id => document.getElementById(id), side = $('side'), FIND = new Set(['find_all', 'find_one', 'find_first', 'find_last', 'alert']);
db.index = { public: false, media: { s: 'media/s/', o: 'media/o/' } };
let items, clips, said, at = 0, it, piece = 0, seen = [], guess = null, open = false, began = 0, last = 0, busy = false, keys = {}, ready = false;

const parts = h('nav', { class: 'parts', 'aria-label': 'What to watch' });
const player = new Player($('film'), { moved, open: () => {} });
$('film').append(parts);

function moved(id, t) {
  const s = it?.play[piece];
  if (!ready || !s || id !== s.clips[0]) return;
  const on = FIND.has(it.type) && player.marks.some(m => m.clip === id && t >= m.start && t < m.end);
  $('film').classList.toggle('now', on);
  if (player.on && t >= s.start - .5 && t < s.end) seen[piece].add(Math.floor(t));
  const crossed = player.on && last < s.end && t >= s.end && t - last < 1.5;  // and not when somebody chose to look further on
  last = t;
  if (crossed) { if (piece + 1 < it.play.length) go(piece + 1); else player.pause(); }
}

function go(n, play = true) {
  piece = n; const s = it.play[n]; ready = false;
  player.pause(); last = s.start;
  player.load(clips, s.clips, s.start, { scope: [], play });
  ready = true;
  [...parts.children].forEach((b, i) => i === n ? b.setAttribute('aria-current', 'true') : b.removeAttribute('aria-current'));
  near();
}

const words = v => v === 'cant_tell' ? 'Can’t tell from the footage' : v === 'didnt_happen' ? 'It doesn’t happen' : it.options?.[v] ? `${v}: ${it.options[v]}` : v === 'yes' ? 'Yes' : v === 'no' ? 'No' : String(v);
function ours() {
  if (FIND.has(it.type)) return !it.events ? 'It never happens in this footage' : it.whole ? `It happens at ${plural(new Set(it.marks.map(m => m.k)).size, 'place')}, marked in orange` : 'It happens here, while it says “This is the moment”';
  if (it.value == null) return 'No answer';
  if (Array.isArray(it.value)) return it.table ? `Row${it.value.length > 1 ? 's' : ''} ${it.value.join(', ')}` : it.value.length ? it.value.map(words).join(it.options ? '\n' : ', ') : 'None of them';
  return words(it.value) + (it.type === 'duration' && it.value !== 'cant_tell' && it.value !== 'didnt_happen' ? ` ${it.unit}` : it.type === 'estimate' ? ' (about)' : '');
}
// What a check of this question can and can't settle.
function extent() {
  if (it.whole) return 'This is all the footage the question covers.';
  const n = new Set(it.play.map(s => s.moment)).size, all = `The question covers ${hours(it.hours)} of footage, and only the marked part is played.`;
  if (it.type === 'find_all' || it.type === 'alert') return `${all} You’re seeing ${n} of ${plural(it.events, 'marked moment')}. Just judge whether ${n > 1 ? 'each of these is' : 'this is'} right, not whether any are missing.`;
  if (it.type === 'find_first' || it.type === 'find_last') return `${all} Just judge whether it happens here, not whether it’s the ${it.type === 'find_first' ? 'first' : 'last'} time.`;
  if (it.type === 'count') return `${all} You’re seeing ${n} of ${plural(it.events, 'marked moment')}. Say it’s right if nothing here looks wrong.`;
  return all;
}

function button(key, text, run, cls = '') {
  keys[key.toLowerCase()] = run;
  return h('button', { type: 'button', class: cls, onclick: run }, text, h('kbd', {}, key));
}

function show() {
  keys = {};
  const q = it, asking = q.first && !open, hidden = !open && !FIND.has(q.type);
  const kids = [q.earlier.length ? h('div', { class: 'earlier' }, h('div', { class: 'soft' }, 'Asked just before this:'), q.earlier.map(e => h('div', {}, e.question, ' ', h('b', {}, e.answer)))) : '',
    h('p', { class: 'soft', style: { 'user-select': 'all' } }, `Question ${at + 1} · ${q.id}`), h('h1', {}, q.question), q.picture && h('img', { class: 'shot', src: q.picture, alt: 'The picture that comes with the question' }), q.rule && h('p', { class: 'rule' }, q.rule), q.table && table()];
  if (asking) {
    kids.push(h('p', {}, h('b', {}, 'What’s your answer?'), ' You’ll see ours only if it’s different.'), h('div', { class: 'say' + (q.type === 'choice' ? ' long' : '') },
      (q.type === 'choice' ? Object.entries(q.options).map(([k, t]) => [k, `${k}: ${t}`, k]) : [['Y', 'Yes', 'yes'], ['N', 'No', 'no']]).map(([k, t, v]) => button(k, t, () => answer(v))),
      button('3', 'Can’t tell from this', () => answer('cant_tell')), q.type === 'choice' && button('0', 'It doesn’t happen', () => answer('didnt_happen')), button('4', 'Bad question', () => save('bad')), button('5', 'Skip', () => save('skip'))));
  } else if (hidden) {
    kids.push(q.type === 'choose_all' && h('ul', {}, Object.entries(q.options).map(([k, t]) => h('li', {}, `${k}: ${t}`))), h('div', { class: 'say long' }, button('Enter', 'Show our answer', () => { open = true; show(); }, 'main')), h('div', { class: 'say' }, button('4', 'Bad question', () => save('bad')), button('5', 'Skip', () => save('skip'))));
  } else {
    if (guess != null) kids.push(h('p', { class: 'bad' }, `You said: ${words(guess)}`));
    kids.push(h('div', { class: 'ours' }, h('small', {}, 'Our answer'), h('b', { style: { 'white-space': 'pre-line' } }, ours())),
      h('div', { class: 'say' }, button('1', guess != null ? 'Ours is right' : 'Right', () => save('right'), 'right'), button('2', guess != null ? 'Ours is wrong' : 'Wrong', () => save('wrong'), 'wrong'), button('3', 'Can’t tell from this', () => save('unclear')), button('4', 'Bad question', () => save('bad')), button('5', 'Skip', () => save('skip'))));
  }
  kids.push(h('input', { id: 'note', placeholder: 'Note, if you like', value: $('note')?.value || '', 'aria-label': 'Note' }), h('p', { class: 'soft' }, extent()),
    h('div', { class: 'foot' }, button('R', 'Replay', () => go(piece)), at > 0 && button('B', 'Back one', () => start(at - 1)), at < items.length - 1 && said[it.id] && button('F', 'Forward one', () => start(at + 1))), h('p', { class: 'bad', id: 'trouble' }));
  side.replaceChildren(...kids.filter(Boolean));
  // In orange: for a "find" question, the moments to judge. For the others, just what to watch: marks on the answer itself can be far longer, or somewhere else.
  const shown = FIND.has(q.type);
  player.mark(shown ? ['find_first', 'find_last'].includes(q.type) ? q.marks.filter(m => q.play.some(p => p.moment === m.k)) : q.marks : q.play.map((p, i) => ({ clip: p.clips[0], start: p.start, end: p.end, k: i + 1 }))); near();
}

// The log or other table that comes with a question, with the rows nearest to what's playing picked out.
function table() {
  const t = it.table, right = open && it.type === 'list' ? [it.value].flat() : [];
  return h('div', { class: 'log' }, h('table', {}, h('caption', { class: 'soft' }, `${t.title}. ${t.about}`), h('tr', {}, h('th', {}, 'Row'), t.columns.map(c => h('th', {}, c))), t.rows.map((r, n) => h('tr', { class: right.includes(n + 1) ? 'hit' : '', 'data-at': Date.parse(r[0]) }, h('th', {}, n + 1), r.map((x, k) => h('td', {}, k ? x : x.slice(0, 19).replace('T', ' ')))))));
}
function near() {
  const box = side.querySelector('.log'), s = it?.play[piece], from = s && Date.parse(clips[s.clips[0]].utc); if (!box || !from) return;
  let first; for (const r of box.querySelectorAll('[data-at]')) { const d = +r.dataset.at, on = d > from + s.start * 1000 - 45e3 && d < from + s.end * 1000 + 45e3; r.classList.toggle('near', on); if (on) first ??= r; }
  if (first) box.scrollTop = first.offsetTop - box.offsetTop - 40;
}

function answer(v) { guess = v; if (v === it.value) return save('right'); if (v === 'cant_tell') return save('unclear'); open = true; show(); }

async function save(verdict) {
  if (busy) return; busy = true;
  const r = { id: it.id, verdict, note: $('note').value.trim(), guess, stretch: piece, seen: seen.map(x => x.size), seconds: Math.round((Date.now() - began) / 1000) };
  try {
    const x = await fetch('say', { method: 'POST', body: JSON.stringify(r) });
    if (!x.ok) throw new Error(x.status);
    said[it.id] = r;
  } catch { $('trouble').textContent = 'That wasn’t saved. Is the program still running? Start it again, then click once more.'; return; } finally { busy = false; }
  const next = items.findIndex((x, n) => n > at && !said[x.id]), any = items.findIndex(x => !said[x.id]);
  next >= 0 ? start(next) : any >= 0 ? start(any) : done();
}

function count() { const n = items.filter(x => said[x.id]).length; $('bar').max = items.length; $('bar').value = n; $('count').textContent = `${n} of ${items.length} done`; return n; }

function start(n) {
  at = n; it = items[n]; open = false; guess = null; seen = it.play.map(() => new Set()); began = Date.now(); $('main').className = ''; count();
  parts.replaceChildren(...(it.play.length > 1 ? it.play.map((s, i) => h('button', { type: 'button', onclick: () => go(i) }, s.about || (s.moment ? `Moment ${i + 1} of ${it.play.length}` : `Part ${i + 1} of ${it.play.length}`))) : []));
  if ($('note')) $('note').value = '';
  show(); go(0); side.scrollIntoView({ block: 'nearest' });
}

function done() { player.stop(); count(); keys = {}; $('main').className = 'start'; side.replaceChildren(h('h1', {}, 'That’s all of them. Thank you!'), h('p', {}, 'Everything is saved. You can close this page.')); }

addEventListener('keydown', e => {
  if (e.ctrlKey || e.metaKey || e.altKey || e.repeat) return;
  if (e.target.id === 'note') { if (e.key === 'Escape') e.target.blur(); return; }
  if (e.key === ' ') { e.preventDefault(); if (it && player.media.length) player.toggle(); return; }
  const run = keys[e.key.toLowerCase()]; if (run) { e.preventDefault(); run(); }
});
addEventListener('resize', () => player.draw());

const d = await (await fetch('sample')).json(); items = d.items; clips = d.clips; said = d.answers;
const n = count(), first = items.findIndex(x => !said[x.id]);
$('main').className = 'start';
if (first < 0) done(); else {
  side.replaceChildren(h('h1', {}, n ? 'Carry on where you left off' : 'Are these answers right?'), h('p', {}, `${items.length} random questions. Each one plays the footage that matters, with sound, then takes a click or two.`),
    h('p', {}, 'Every click is saved, so stop whenever you like and come back later. Even the first 50 are useful.'), h('p', { class: 'soft' }, 'A few clips are real police footage. Those ask before they play. You can use the keys shown on the buttons, and space to pause.'),
    h('div', { class: 'say' }, button('Enter', n ? 'Carry on' : 'Start', () => start(first), 'main')));
}
