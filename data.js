// The questions, what each axis means, and small helpers everything else uses.
export const AXES = {
  verification: { name: 'Verification', about: 'Whether anything has checked it since it was written. Being built from labels, or checked by its writer, doesn’t count', values: {
    passed: ['Verified by a person', 'A person checked the present version and found it right'], passed_model: ['Verified by AI', 'An AI model checked the present version and found it right. No person has'], evidence_person: ['Evidence confirmed by a person', 'A person found it right, but they saw only part of the footage, or had been shown our answer. It isn’t a full check: moments could have been missed'], evidence_model: ['Evidence confirmed by AI', 'An AI model confirmed that moments it claims are real, or was told the answer and found that the footage supports it. It isn’t a full check: moments could have been missed, so a count is “at least”'], flagged: ['Issue logged', 'Somebody, or an automatic check, noted a possible problem. It has to be settled before the question can pass'], doubted: ['In doubt', 'A reviewer found a problem, or couldn’t confirm it'],
    outdated: ['Out of date', 'Only an earlier version or draft was reviewed'], unreviewed: ['Not verified', 'It hasn’t had enough checks to count as verified'] } },
  checked: { name: 'Checked by', about: 'What has checked the present version, whatever it found', many: true, values: { person: ['A person', ''], model: ['AI', 'An AI model'], nothing: ['Nothing yet', ''] } },
  understanding: { name: 'Understanding', about: 'What has to be understood to answer', values: {
    still_image: ['Still image', 'One good frame is enough'], action: ['Action', 'Needs moving pictures: actions, direction, picking up or putting down'], reading: ['Reading', 'Something has to be read, such as a sign or a plate'],
    speech: ['Speech', 'What is said, or who says it'], sound: ['Other sound', 'Any sound that isn’t speech'], sound_and_picture: ['Sound and picture', 'Needs something heard and something seen'] } },
  reasoning: { name: 'Reasoning', about: 'How many steps the answer takes', values: {
    search: ['Search', 'Find one thing'], detail: ['Detail', 'Find it, then describe something about it'], combine_facts: ['Combine facts', 'Count, order or compare several findings'], multi_step: ['Multi-step', 'Follow something across a gap or between cameras, or three or more finds'] } },
  haystack: { name: 'Haystack', about: 'How much footage has to be searched, added up over every camera', values: {
    tiny: ['Tiny', 'Under 5 minutes'], small: ['Small', '5 minutes to 1 hour'], medium: ['Medium', '1 to 10 hours'], large: ['Large', '10 to 100 hours'], huge: ['Huge', '100 hours or more'] } },
  asked_with: { name: 'Asked with', about: 'What the question itself is made of. What has to be understood in the footage is under Understanding and Needs', values: {
    text: ['Text only', 'The question is only words'], text_and_picture: ['Text and a picture', 'A picture is part of the question, such as “the thing outlined in the picture”'], text_and_table: ['Text and a table', 'A table of times is part of the question, such as a door’s badge log'] } },
  asked_as: { name: 'Asked as', about: 'Whether it stands alone or is one part of a conversation', values: {
    single: ['On its own', ''], multi: ['Multi-part', 'One of two or more parts, asked one at a time. A later part can only be understood from the earlier ones. Scored apart from the rest'], hard: ['Hard conversation', 'Three to five linked questions, most needing several cameras. Each is asked over its own footage and over a mix of 21 datasets. Scored as a set of its own'], alert: ['Standing alert', 'The rule comes first, then the footage plays in order, and the system says when it comes true. Scored apart from the rest'], transcribe: ['Transcription', 'Every word said in part of a recording has to be written down. Scored apart from the rest'] } },
  devices: { name: 'Cameras', about: 'How many cameras or recorders, and whether they must be used together', values: {
    single: ['One', 'One camera or recorder'], search_many: ['Search several', 'Several to look through, but any one is enough to answer'], combine: ['Combine several', 'Two or more must be used together'] } },
  format: { name: 'Answer format', about: 'What sort of reply is wanted', values: {
    moments: ['Find moments', 'Say when it happens'], options: ['Pick from options', 'Multiple choice, yes or no, or every option that’s right'], exact: ['Exact answer', 'A number, a few words or a list, with no options given'], separate: ['Separate tracks', 'Standing alerts and transcriptions, which are scored apart'] } },
  type: { name: 'Question type', about: 'The kind of answer asked for', values: {
    find_all: ['Find every time', ''], find_one: ['Find one moment', ''], find_first: ['Find the first', ''], find_last: ['Find the last', ''], count: ['Count', ''], yes_no: ['Yes or no', ''], choice: ['Multiple choice', ''], read_text: ['Read text', ''], duration: ['How long', 'A number, right if it’s within a set margin'], short_answer: ['A few words', 'A place, person or thing, marked against a fixed list of accepted wordings'], list: ['A list', 'Every item, and nothing else'], estimate: ['Estimate', 'About how many. Full marks within 10%, falling to none at 50% out'], choose_all: ['Choose all', 'Several of the options are right'], alert: ['Standing alert', 'A rule given before the footage plays'], transcribe: ['Transcribe', 'Write down every word said, marked by word error rate'] } },
  category: { name: 'Footage', about: 'The kind of camera', values: {
    cctv: ['CCTV and street', ''], indoor: ['Indoor cameras', ''], body_worn: ['Body or head worn', ''], vehicle: ['Vehicle', ''], drone: ['Drone', ''], general: ['General video', ''], film: ['Film', ''], audio_only: ['Sound only', 'Scored apart from the rest'] } },
  topic: { name: 'Topic', about: 'What it’s about', values: {
    safety: ['Safety', 'Fires, smoke and alarms, protective clothing, dangers at work, and people falling'], rest: ['Anything else', ''] } },
  needs: { name: 'Needs', about: 'The smallest set of things that’s enough to answer. A question can need several', many: true, values: {
    image: ['Image', 'Visible in one good still'], motion: ['Motion', 'Needs continuous video, which includes anything one still shows'], text: ['Text', 'Has to be read'], speech: ['Speech', 'What is said, or who says it'], sound: ['Sound', 'Any other sound'] } },
  steps: { name: 'Steps', about: 'The steps that lead to the answer. A question can have several', many: true, values: {
    find: ['Find', ''], describe: ['Describe', ''], count: ['Count', ''], order: ['Order', ''], compare: ['Compare', ''], follow: ['Follow', 'Keep track of the same person or thing across a gap or between cameras'] } },
  answer: { name: 'Kind of answer', about: 'This gives some answers away', values: {
    ordinary: ['Ordinary', ''], cant_tell: ['Can’t tell', 'The footage doesn’t settle it'], nothing: ['Nothing happened', 'What’s asked about never happens in the footage'] } },
  s: { name: 'Source', about: 'The dataset it was built from', values: {} },
  made: { name: 'How it was made', about: '', values: {
    generated: ['Generated', 'By program, from a dataset’s labels'], imported: ['Imported', 'Taken ready-made from a dataset'], converted: ['Reworked', 'Adapted from an earlier question, or from a dataset’s own'], written: ['Written', 'Written for this benchmark'] } },
  play: { name: 'Footage here', about: 'Whether the footage can be played on this page', values: { all: ['All of it', ''], some: ['Some of it', ''], none: ['None yet', ''] } },
};
export const SENSE = { still_image: 'eyes', action: 'eyes', reading: 'eyes', speech: 'ears', sound: 'ears', sound_and_picture: 'both' };
export const SENSES = { eyes: 'Seen', ears: 'Heard', both: 'Seen and heard' };

export const db = { questions: [], byId: new Map(), sequences: new Map(), index: null, whole: false };
// A browser may keep an old copy of one file and get another fresh, which wouldn't fit together. So the list is always asked for again, and the rest by the build they belong to.
const get = async path => { const r = await (db.index ? fetch(`${path}?v=${db.index.stamp}`) : fetch(path, { cache: 'no-cache' })); if (!r.ok) throw new Error(`${path}: ${r.status}`); return r.json(); };
const once = {};
const load = path => once[path] ??= get(path).catch(e => { delete once[path]; throw e; });

export async function start() {
  const d = db.index = await load('data/index.json');
  add(d.questions, true); delete d.questions;
}

// The same questions over other amounts of footage. They're fetched only when somebody asks for them, or opens a link to one.
export const repeats = () => db.whole ? null : load('data/repeats.json').then(list => { if (!db.whole) { db.whole = true; add(list, false); } });

// Each field comes as one list, over every question, with null where a question hasn't got it.
const rows = cols => cols.id.map((_, i) => { const q = {}; for (const k in cols) if (cols[k][i] !== null) q[k] = cols[k][i]; return q; });

function add(cols, main) {
  const list = cols.id ? rows(cols) : [], d = db.index, from = db.questions.length, all = db.questions = [...db.questions, ...list];
  AXES.s.values = Object.fromEntries([...new Set(all.map(q => q.s))].sort((a, b) => (d.names[a] || a).localeCompare(d.names[b] || b)).map(s => [s, [d.names[s] || s, s === 'haystack' ? 'Questions from other sources, asked again over 67, 236 or 713 hours of mixed footage. Many of the 713-hour ones first say where to look, and each page says how much that leaves to search' : s === 'cuts' ? 'Questions whose footage was stopped early, so some can’t be answered' : s === 'alerts' ? 'Rules made from other sources’ questions' : s === 'choose' ? 'What happened in a stretch of time, picked from a list' : s === 'hard' ? 'Written for this benchmark about MEVA and EgoLife, and asked again over a mix of 21 datasets' : '']]));
  list.forEach((q, i) => {
    q.main = main;
    q.play = q.play === 1 ? 'all' : q.play ? 'some' : 'none';
    q.sense = SENSE[q.understanding];
    q.mix = (Math.imul(from + i + 1, 2654435761) >>> 0);
    db.byId.set(q.id, q);
    if (q.seq) db.sequences.set(q.seq.id, [...(db.sequences.get(q.seq.id) || []), q]);
  });
  for (const parts of db.sequences.values()) {
    parts.sort((a, b) => a.seq.part - b.seq.part);
    for (const q of parts) q.mix = parts[0].mix; // so that they stay together when sorted
  }
}

export async function detail(q) {
  const [d, origins, verifiers] = await Promise.all([load(`data/questions/${q.file}.json`), load('data/origins.json'), load('data/verifiers.json')]);
  const x = d[q.id], scope = [], cols = {}; // only the lists of clips this question asks about
  const [sets] = await Promise.all([Promise.all(x.sets.map(s => load(`data/clips/${s}.json`))), ...x.scope.filter(e => e.collection).map(async e => { cols[e.collection] = await load(`data/scopes/${e.file}.json`); })]);
  const clips = Object.assign({}, ...sets);
  for (const c of Object.values(clips)) c.at ??= 0;
  for (const e of x.scope) for (let c of e.collection ? cols[e.collection] : [e]) {
    if (typeof c === 'string') c = { clip: c };
    scope.push({ clip: c.clip, start: c.start ?? 0, end: c.end ?? clips[c.clip].len });
  }
  // On your own machine, issues logged since the site was made are asked for afresh.
  if (!db.index.public) try { const now = await (await fetch('issues?' + encodeURIComponent(q.id), { cache: 'no-store' })).json(); x.issues = now.issues; q.verification = now.status; } catch { /* another server, with no log */ }
  return { ...x, verifiers, scope, clips, from: { ...origins[x.from?.key], ...x.from } };
}

// The other parts asked in the same conversation, in order, or just this question.
export const together = q => q.seq ? db.sequences.get(q.seq.id) : [q];
export const has = (q, axis, v) => AXES[axis].many ? q[axis].includes(v) : q[axis] === v;
export const label = (axis, v) => AXES[axis].values[v]?.[0] ?? v;
export const num = n => n.toLocaleString('en-GB');
export const plural = (n, one, many = one + 's') => `${num(n)} ${n === 1 ? one : many}`;

export function hours(h) {
  if (h < 1 / 60) return `${Math.max(1, Math.round(h * 3600))} sec`;
  if (h < 1) return `${Math.round(h * 60)} min`;
  return `${h < 10 ? +h.toFixed(1) : Math.round(h)} ${h.toFixed(1) === '1.0' ? 'hour' : 'hours'}`;
}
export function clock(t, tenths) {
  t = Math.max(0, tenths ? Math.round(t * 10) / 10 : Math.floor(t + 1e-6));
  const h = Math.floor(t / 3600), m = Math.floor(t / 60) % 60, s = t % 60;
  return `${h ? h + ':' + String(m).padStart(2, '0') : m}:${tenths ? s.toFixed(1).padStart(4, '0') : String(Math.floor(s)).padStart(2, '0')}`;
}
export const utc = (c, t) => c.utc ? new Date(Date.parse(c.utc) + t * 1000) : null;
export const utcTime = d => d.toISOString().slice(11, 19);
export const utcDay = d => d.toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' });

export function h(tag, props, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k === 'style') for (const [a, b] of Object.entries(v)) e.style.setProperty(a, b);
    else if (k in e && k !== 'list' && typeof v !== 'string') e[k] = v;
    else e.setAttribute(k, v === true ? '' : v);
  }
  e.append(...kids.flat(3).filter(x => x != null && x !== false));
  return e;
}
export const css = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

export function canvas(box, height) {
  const c = box.querySelector(':scope > canvas') || box.appendChild(document.createElement('canvas'));
  const w = box.clientWidth, r = Math.min(3, devicePixelRatio || 1);
  if (c.width !== Math.round(w * r) || c.height !== Math.round(height * r)) { c.width = Math.round(w * r); c.height = Math.round(height * r); c.style.height = height + 'px'; }
  const g = c.getContext('2d'); g.setTransform(r, 0, 0, r, 0, 0); g.clearRect(0, 0, w, height);
  return { c, g, w };
}

const tipBox = () => document.getElementById('tip');
export function tip(ev, ...kids) {
  const t = tipBox();
  if (!ev) { t.hidden = true; return; }
  t.replaceChildren(...kids.flat().filter(Boolean)); t.hidden = false;
  const r = t.getBoundingClientRect(), x = ev.clientX + 16, y = ev.clientY + 18;
  t.style.left = Math.max(8, x + r.width > innerWidth - 8 ? ev.clientX - r.width - 12 : x) + 'px';
  t.style.top = Math.max(8, y + r.height > innerHeight - 8 ? ev.clientY - r.height - 12 : y) + 'px';
}
