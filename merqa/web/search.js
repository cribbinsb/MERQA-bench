// Searching the questions: whole words and their other forms, then what kind of question it is.
const plain = s => s.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase().replace(/[’‘]/g, "'").replace(/'s\b/g, '').replace(/'/g, '');
const split = s => plain(s).match(/[\p{L}\p{N}]+/gu) || [];
const SMALL = new Set('a an and at in is of on or the to was with'.split(' ')), ALONE = new Set(['evening', 'during', 'something', 'nothing', 'anything', 'everything']);
const KINDS = { cctv: 'cctv', indoor: 'indoor', body_worn: 'body worn bodycam', vehicle: 'vehicle dashcam', drone: 'drone aerial', film: 'film movie', audio_only: 'audio only', hard: 'hard conversation', multi: 'multi-part', alert: 'standing alert', transcribe: 'transcription transcribe', speech: 'speech', sound: 'sound', sound_and_picture: 'sound', mnnit: 'shoplifting shop',
  cant_tell: 'cant tell', nothing: 'nothing', safety: 'safety', moments: 'moments', options: 'options multiple choice', exact: 'exact' };

// A word and what it could be a form of: sitting, sit; reversing, reverse; buses, bus.
const known = new Map();
function forms(w) {
  let f = known.get(w); if (f) return f;
  f = new Set([w]);
  const add = b => { if (b.length > 2 && /[aeiouy]/.test(b)) f.add(b); };
  if (w.length > 3 && !ALONE.has(w)) {
    if (/ie[sd]$/.test(w)) add(w.slice(0, -3) + 'y');
    else if (/(x|z|ch|sh|s)es$/.test(w)) { add(w.slice(0, -2)); add(w.slice(0, -1)); }
    else if (/[^su]s$/.test(w)) add(w.slice(0, -1));
    const b = w.length > 4 && /ing$/.test(w) ? w.slice(0, -3) : w.length > 4 && /[^e]ed$/.test(w) ? w.slice(0, -2) : '';
    if (b && /[aeiouy]/.test(b)) { add(b); add(b + 'e'); if (/([bdgklmnprt])\1$/.test(b)) add(b.slice(0, -1)); }
  }
  known.set(w, f); return f;
}
const meets = (a, b) => { for (const x of a) if (b.has(x)) return true; return false; };

function read(text) {
  const words = split(text), all = new Set(), joined = (plain(text).match(/[\p{L}\p{N}]+(?:-[\p{L}\p{N}]+)+/gu) || []).map(x => x.replaceAll('-', '')); // u-turn is also uturn
  for (const w of [...words, ...joined]) for (const f of forms(w)) all.add(f);
  return { words: new Set([...words, ...joined]), all, line: ` ${words.join(' ')} ` };
}

let docs, vocabulary;
function index(questions, label) {
  docs ??= new Map(); vocabulary ??= new Set();
  if (docs.size === questions.length) return;
  for (const q of questions) {
    if (docs.has(q.id)) continue; // the repeats come later, if they're asked for
    const d = { text: read(q.q), kind: read([label('s', q.s), q.s, KINDS[q.s], KINDS[q.category], KINDS[q.asked_as], KINDS[q.understanding], KINDS[q.answer], KINDS[q.topic], KINDS[q.format], { text_and_picture: 'picture', text_and_table: 'table log rows' }[q.asked_with]].filter(Boolean).join(' ').replaceAll('_', ' ')) };
    docs.set(q.id, d); for (const t of [d.text, d.kind]) for (const w of t.words) vocabulary.add(w);
  }
}

// What was typed, as words that must be there, phrases in quotes, and words with a minus that mustn't be.
function parse(typed) {
  const want = [], not = []; let m;
  const re = /(^|\s)(-?)(?:"([^"]+)"?|(\S+))/g;
  while (m = re.exec(typed)) {
    const words = split(m[3] ?? m[4]); if (!words.length) continue;
    const t = { raw: plain(m[3] ?? m[4]), words, phrase: words.length > 1 && ` ${words.join(' ')} `, joined: m[3] ? '' : words.length > 1 ? words.join('') : '' };
    if (!t.phrase) {
      t.forms = new Set(forms(words[0]));
      let any = false; for (const w of vocabulary) if (meets(t.forms, forms(w))) { any = true; break; }
      if (!any) for (const w of vocabulary) if (w.startsWith(words[0])) t.forms.add(w); // not a word we have, so perhaps the start of one
    }
    (m[2] ? not : want).push(t);
  }
  const big = want.filter(t => t.phrase || !SMALL.has(t.words[0]));
  return { want: big.length ? big : want, not, line: ` ${want.flatMap(t => t.words).join(' ')} `, several: want.flatMap(t => t.words).length > 1 };
}
const holds = (d, t) => t.phrase ? d.line.includes(t.phrase) || !!t.joined && d.all.has(t.joined) : meets(t.forms, d.all);

// The questions that match, each with how well: 5 the words in that order, 4 the same words, 3 another form of them, 2 across its conversation, 1 by its source or kind.
export function search(typed, questions, label, together) {
  index(questions, label);
  const p = parse(typed), score = new Map(), heard = new Map();
  if (!p.want.length && !p.not.length) return null;
  for (const q of questions) {
    const d = docs.get(q.id), id = p.want.length === 1 && p.want[0].raw.includes('-') && q.id.toLowerCase().startsWith(p.want[0].raw);
    if (p.not.some(t => holds(d.text, t) || holds(d.kind, t))) continue;
    let s = 0;
    if (p.want.every(t => holds(d.text, t))) s = p.several && d.text.line.includes(p.line) ? 5 : p.want.every(t => t.phrase || d.text.words.has(t.words[0])) ? 4 : 3;
    else if (id || p.want.every(t => holds(d.text, t) || holds(d.kind, t))) s = 1;
    else if (q.seq && p.want.some(t => holds(d.text, t))) {
      let whole = heard.get(q.seq.id);
      if (whole === undefined) heard.set(q.seq.id, whole = p.want.every(t => together(q).some(x => holds(docs.get(x.id).text, t) || holds(docs.get(x.id).kind, t))));
      if (whole) s = 2;
    }
    if (s) score.set(q.id, s);
  }
  return { score, hit: w => { const f = forms(split(w).join('')); return p.want.some(t => t.phrase ? t.words.includes(split(w)[0]) || t.joined && f.has(t.joined) : meets(t.forms, f)); } };
}
// The text with the words that matched marked.
export const marked = (text, found, h) => found ? text.split(/([\p{L}\p{N}]+(?:['’][\p{L}]+)?)/u).map((x, i) => i % 2 && found.hit(x) ? h('mark', {}, x) : x) : text;
