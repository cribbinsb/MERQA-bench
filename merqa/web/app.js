// The browsing page: filters, charts and cards. The address holds everything chosen, so any view can be shared.
import { AXES, db, h, has, hours, label, num, plural, repeats, start, together } from './data.js';
import { Field, legend, table } from './field.js';
import { Detail } from './detail.js';
import { search, marked } from './search.js';

const $ = id => document.getElementById(id), LANES = ['understanding', 'reasoning', 'devices', 'asked_with', 'asked_as', 'format', 'type', 'category', 's', 'made', 'verification'];
const OPEN = new Set(['verification', 'understanding', 'reasoning', 'haystack', 'format']); // the filters that start open, where there's room
const CLEAR = () => ({ view: 'field', lanes: 'understanding', rows: 'understanding', cols: 'reasoning', text: '', repeats: false, sort: 'mix', picked: {}, q: null });
let S = CLEAR(), pool = [], list = [], cards = [], field, shown = 0, detail, scrolled = 0, found = null, charted = false;
const store = (k, v) => { try { if (v === undefined) return localStorage[k]; localStorage[k] = v; } catch { return undefined; } };

function read() {
  const p = new URLSearchParams(location.hash.slice(1)); S = CLEAR();
  for (const k of ['view', 'lanes', 'rows', 'cols', 'text', 'sort', 'q']) if (p.get(k)) S[k] = p.get(k);
  if (!LANES.includes(S.lanes)) S.lanes = 'understanding';
  for (const k of ['rows', 'cols']) if (!AXES[S[k]]) S[k] = CLEAR()[k];
  S.repeats = p.has('repeats');
  for (const a in AXES) if (p.get('in.' + a)) S.picked[a] = new Set(p.get('in.' + a).split(','));
}
export function address(over = {}) {
  const s = { ...S, ...over }, d = CLEAR(), p = new URLSearchParams();
  for (const k of ['view', 'lanes', 'rows', 'cols', 'text', 'sort', 'q']) if (s[k] && s[k] !== d[k]) p.set(k, s[k]);
  if (s.repeats) p.set('repeats', '1');
  for (const a in s.picked) if (s.picked[a].size) p.set('in.' + a, [...s.picked[a]].join(','));
  return '#' + p.toString().replaceAll('%2C', ',');
}
const go = (over, quiet) => { const a = address(over); if (quiet) { history.replaceState(null, '', a); render(); } else if (a !== (location.hash || '#')) location.hash = a; };

function toggle(axis, v) {
  const set = new Set(S.picked[axis]); set.has(v) ? set.delete(v) : set.add(v);
  go({ picked: { ...S.picked, [axis]: set } });
}
const passes = (q, skip) => (!found || found.score.has(q.id)) && Object.entries(S.picked).every(([a, set]) => a === skip || !set.size || [...set].some(v => has(q, a, v)));

function filter() {
  found = S.text ? search(S.text, db.questions, label, together) : null;
  pool = db.questions.filter(q => S.repeats || q.main); list = pool.filter(q => passes(q));
  const rank = new Map(); for (const q of found ? list : []) { const k = q.seq?.id || q.id; rank.set(k, Math.max(rank.get(k) || 0, found.score.get(q.id))); }
  const best = q => rank.get(q.seq?.id || q.id);
  const by = { mix: (a, b) => (found ? best(b) - best(a) || (a.play === 'none') - (b.play === 'none') : 0) || a.mix - b.mix, small: (a, b) => a.h - b.h || a.mix - b.mix, big: (a, b) => b.h - a.h || a.mix - b.mix, new: (a, b) => b.added - a.added || a.mix - b.mix, source: (a, b) => label('s', a.s).localeCompare(label('s', b.s)) || a.mix - b.mix };
  const order = by[S.sort] || by.mix;
  list.sort((a, b) => order(a, b) || (a.seq && b.seq ? a.seq.part - b.seq.part : 0));
  const seen = new Set(); cards = list.filter(q => !q.seq || !seen.has(q.seq.id) && seen.add(q.seq.id)); // one card for a whole sequence
}

function facets() {
  const box = $('facets'), open = Object.fromEntries([...box.querySelectorAll('details')].map(d => [d.dataset.axis, d.open]));
  box.replaceChildren(...Object.entries(AXES).map(([axis, a]) => {
    const rest = pool.filter(q => passes(q, axis)), n = {}, all = {};
    for (const q of rest) for (const v of a.many ? q[axis] : [q[axis]]) n[v] = (n[v] || 0) + 1;
    for (const q of pool) for (const v of a.many ? q[axis] : [q[axis]]) all[v] = (all[v] || 0) + 1;
    const values = Object.keys(a.values).filter(v => all[v]), max = Math.max(...values.map(v => all[v])), set = S.picked[axis];
    if (axis === 'play' && values.length < 2) return '';
    return h('details', { 'data-axis': axis, open: open[axis] ?? (OPEN.has(axis) && innerWidth > 820 || !!set?.size) }, h('summary', { title: a.about || null }, a.name, set?.size ? h('em', {}, set.size) : ''),
      h('div', { class: 'vals' }, values.map(v => h('button', { type: 'button', 'aria-pressed': String(!!set?.has(v)), title: a.values[v][1] || null, onclick: () => toggle(axis, v), 'data-v': v },
        h('span', { class: 'name' }, a.values[v][0]), h('span', { class: 'n' }, num(n[v] || 0)), h('span', { class: 'track' }, h('i', { style: { width: 100 * all[v] / max + '%' } }), h('b', { style: { width: 100 * (n[v] || 0) / max + '%' } }))))));
  }).filter(Boolean));
}

const pickAxis = (name, value, keys, change) => h('label', {}, name, h('select', { onchange: e => change(e.target.value) }, keys.map(k => h('option', { value: k, selected: k === value }, AXES[k].name))));

function chart() {
  document.querySelectorAll('[data-view]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.view === S.view)));
  const keys = Object.keys(AXES).filter(k => k !== 'play');
  if (S.view === 'table') {
    $('controls').replaceChildren(pickAxis('Rows', S.rows, keys, v => go({ rows: v })), pickAxis('Columns', S.cols, keys, v => go({ cols: v })), h('p', {}, 'Choose a number to see those questions. Where a question can have several values, it’s counted under each.'));
    field = null;
    table($('chart'), S.rows, S.cols, list, (r, c) => go({ picked: { ...S.picked, [S.rows]: new Set([r]), [S.cols]: S.rows === S.cols ? new Set([r]) : new Set([c]) } }));
  } else {
    $('controls').replaceChildren(pickAxis('Rows', S.lanes, LANES, v => go({ lanes: v })), legend(), h('p', {}, 'Each dot is a question. Dots spread sideways where they’re crowded. Choose one to open it, or a heading to filter.'));
    field ??= new Field($('chart'), { open: q => go({ q: q.id }), toggle });
    field.update(S.lanes, pool, new Set(list), S.picked);
  }
}

// A check belongs to the amount of footage it was done over, so a copy over more footage says where its check was.
const checked = q => { const o = q.own; return label('verification', q.verification) + (o ? ` over this much footage. Over ${hours(o.h)}: ${label('verification', o.verification)}` : ''); };
const gauge = q => { const i = Object.keys(AXES.haystack.values).indexOf(q.haystack); return h('span', { class: 'gauge', title: `${label('haystack', q.haystack)} haystack` }, [0, 1, 2, 3, 4].map(k => h('i', { class: k <= i ? 'on' : '' }))); };
function card(q) {
  const parts = q.seq && together(q), hit = new Set(parts && list.filter(x => x.seq?.id === q.seq.id));
  const img = q.still && h('img', { src: `stills/${q.still}.jpg`, alt: '', loading: 'lazy', decoding: 'async', onerror: e => e.target.remove() });
  if (parts) return h('div', { class: `card many ${q.sense}` },
    h('a', { class: 'pic', href: address({ q: parts[0].id }), tabindex: '-1', 'aria-hidden': 'true' }, img, h('span', { class: 'type' }, `${parts.length} parts`), q.play === 'none' && h('span', { class: 'none' }, 'No footage here yet')),
    h('div', { class: 'text' }, h('ol', {}, parts.map(x => h('li', { class: hit.has(x) ? '' : 'miss' }, h('a', { href: address({ q: x.id }) }, marked(x.q, found, h)), h('small', {}, `${label('type', x.type)} · ${checked(x)}`)))),
      h('div', { class: 'meta' }, h('span', { class: 'sense' }, 'Multi-part'), h('span', { class: 'src' }, label('s', q.s)), h('span', { class: 'len' }, gauge(q), hours(q.h)))));
  return h('a', { class: `card ${q.sense}`, href: address({ q: q.id }) },
    h('div', { class: 'pic' + (q.category === 'audio_only' ? ' wave' : '') }, img, h('span', { class: 'type' }, label('type', q.type)), h('span', { class: `seal ${q.verification}` }, `${label('verification', q.verification)} · v${q.v}`), q.play === 'none' && h('span', { class: 'none' }, 'No footage here yet')),
    h('div', { class: 'text' }, h('p', {}, marked(q.q, found, h)), h('div', { class: 'meta' }, h('span', { class: 'sense' }, label('understanding', q.understanding)), h('span', {}, label('reasoning', q.reasoning)), q.asked_with !== 'text' && h('span', {}, label('asked_with', q.asked_with)), h('span', { class: 'src' }, label('s', q.s)), h('span', { class: 'len' }, gauge(q), hours(q.h)))));
}
function more() {
  const next = cards.slice(shown, shown + 48); shown += next.length;
  $('cards').append(...next.map(card)); $('more').hidden = shown >= cards.length;
}

// The page stays as it is while they come, apart from saying so.
function fetchRepeats() {
  const wait = S.q ? $('detail') : $('cards'), say = text => wait.replaceChildren(h('p', { class: 'empty' }, text));
  $('browse').hidden = !!S.q; $('detail').hidden = !S.q; $('repeats').checked = S.repeats;
  detail?.close(); if (!S.q) $('more').hidden = true; say(S.q ? 'Loading the question…' : 'Loading the repeats…');
  repeats().then(render, e => { console.error(e); say('The repeats didn’t load. Reload the page to try again.'); });
}

function render() {
  if (!db.whole && (S.repeats || S.q && !db.byId.has(S.q))) return fetchRepeats();
  filter();
  $('browse').hidden = !!S.q; $('detail').hidden = !S.q;
  resettable();
  if (S.q) {
    const q = db.byId.get(S.q);
    detail ??= new Detail($('detail'), { address, spoil: () => $('spoil').checked });
    detail.show(q, S.q, list); document.title = q ? q.q : 'MERQA-bench explorer'; scrollTo(0, 0); return;
  }
  detail?.close(); document.title = 'MERQA-bench explorer';
  if ($('search').value !== S.text && document.activeElement !== $('search')) $('search').value = S.text;
  $('repeats').checked = S.repeats; $('sort').value = S.sort;
  $('count').replaceChildren(...(list.length === pool.length ? [h('b', {}, num(pool.length)), S.repeats ? ' questions, counting repeats' : ' questions'] : [h('b', {}, num(list.length)), ` of ${num(pool.length)} questions${S.repeats ? ', counting repeats' : ''}`]));
  document.querySelectorAll('#starts a').forEach(a => a.setAttribute('aria-current', String(a.getAttribute('href') === address({ sort: 'mix', view: 'field', lanes: 'understanding', rows: 'understanding', cols: 'reasoning' }))));
  const chips = Object.entries(S.picked).flatMap(([a, set]) => [...set].map(v => h('button', { type: 'button', class: 'chip', 'aria-label': `Remove ${AXES[a].name}: ${label(a, v)}`, onclick: () => toggle(a, v) }, h('span', {}, AXES[a].name), label(a, v), h('i', {}, '×'))));
  if (chips.length || S.text) chips.push(h('button', { type: 'button', class: 'quiet', onclick: () => { $('search').value = ''; go({ picked: {}, text: '' }); } }, 'Clear all'));
  $('chips').replaceChildren(...(chips.length ? chips : [h('span', { class: 'hint' }, 'Choose filters to narrow these down')]));
  // While searching, the results come first and the chart waits to be asked for.
  const tucked = !!found && !charted; $('browse').classList.toggle('searching', !!found); $('browse').classList.toggle('tucked', tucked);
  $('showchart').hidden = !tucked; $('sort').options[0].text = found ? 'Best match' : 'Mixed'; $('matches').hidden = !found;
  if (found) { const own = list.filter(q => found.score.get(q.id) > 1).length, rest = list.length - own; $('matches').textContent = !list.length ? '' : !rest ? `${num(own)} by ${own === 1 ? 'its' : 'their'} wording` : !own ? 'Matched by source or kind, not by wording' : `${num(own)} by wording, then ${num(rest)} by source or kind`; }
  facets(); if (!tucked) chart();
  shown = 0; $('cards').replaceChildren(); more();
  if (!list.length) $('cards').append(h('p', { class: 'empty' }, 'No questions match. Remove a filter, or try fewer words. Put words in quotes to keep them together, or a minus in front to leave one out.'));
}

// Everything goes back to how the page first opens, apart from the light or dark theme.
const resettable = () => { $('reset').disabled = address() === '#' && !$('spoil').checked; };
function reset() {
  charted = false; $('search').value = ''; $('spoil').checked = false; store('spoil', '0'); $('facets').replaceChildren(); scrolled = 0;
  if (address() !== '#') location.hash = '#'; else render();
  scrollTo(0, 0);
}

// Each place to start gets a picture from one of its questions, and how many questions it opens.
function tiles() {
  for (const a of document.querySelectorAll('#starts a')) {
    const p = new URLSearchParams(a.getAttribute('href').slice(1)), want = Object.keys(AXES).filter(x => p.get('in.' + x)).map(x => [x, p.get('in.' + x).split(',')]);
    const n = db.questions.filter(q => (q.main || p.has('repeats')) && want.every(([x, vs]) => vs.some(v => has(q, x, v)))).length, still = db.index.tiles[a.dataset.still];
    if (still) a.prepend(h('img', { src: `stills/${still}.jpg`, alt: '', decoding: 'async', onerror: e => e.target.remove() }));
    a.append(h('em', {}, `${num(n)} question${n === 1 ? '' : 's'}`));
  }
}

function theme(t) { document.documentElement.dataset.theme = t; $('theme').textContent = t === 'dark' ? 'Light' : 'Dark'; $('theme').setAttribute('aria-label', `Use the ${t === 'dark' ? 'light' : 'dark'} theme`); }

async function main() {
  theme(store('theme') || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'));
  $('theme').onclick = () => { const t = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark'; store('theme', t); theme(t); if (S.q) detail?.redraw(); else if (!$('browse').classList.contains('tucked')) chart(); };
  $('spoil').checked = store('spoil') === '1'; $('spoil').onchange = e => { store('spoil', e.target.checked ? '1' : '0'); resettable(); if (S.q) detail.reveal(e.target.checked); };
  const welcome = on => { document.documentElement.toggleAttribute('data-quiet', !on); store('welcome', on ? '1' : '0'); $('about').setAttribute('aria-expanded', String(on)); };
  $('about').setAttribute('aria-expanded', String(store('welcome') !== '0'));
  $('about').onclick = () => { const on = document.documentElement.hasAttribute('data-quiet') || !!S.q; welcome(on); if (on) { if (S.q) go({ q: null }); scrollTo(0, 0); } };
  $('close').onclick = () => { welcome(false); $('about').focus(); };
  $('reset').onclick = reset;
  try { await start(); } catch (e) { $('cards').replaceChildren(h('p', { class: 'empty' }, 'The questions didn’t load. Reload the page to try again.')); console.error(e); return; }
  let wait; $('search').oninput = e => { clearTimeout(wait); wait = setTimeout(() => { const t = e.target.value.trim(); if (!t) charted = false; go({ text: t, q: null }, true); }, 160); };
  // A quiet change doesn't fire hashchange, so read the address here.
  const old = history.replaceState.bind(history); history.replaceState = (...a) => { old(...a); read(); };
  $('repeats').onchange = e => go({ repeats: e.target.checked }); $('sort').onchange = e => go({ sort: e.target.value });
  $('showchart').onclick = () => { charted = true; render(); };
  document.querySelectorAll('[data-view]').forEach(b => b.onclick = () => go({ view: b.dataset.view }));
  let was = null;
  addEventListener('hashchange', () => { const y = scrollY; if (!S.q) scrolled = y; was = S.q; read(); render(); if (was && !S.q) scrollTo(0, scrolled); });
  let size; addEventListener('resize', () => { clearTimeout(size); size = setTimeout(() => S.q ? detail?.redraw() : $('browse').classList.contains('tucked') || chart(), 120); });
  new IntersectionObserver(e => { if (e[0].isIntersecting && list.length && !S.q) more(); }, { rootMargin: '900px' }).observe($('more'));
  tiles(); read(); await document.fonts.load('500 12px "Barlow Semi Condensed"').catch(() => {}); render();
}
main();
