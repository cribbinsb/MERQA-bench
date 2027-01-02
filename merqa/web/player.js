// One or more recordings played together, with a timeline. Times are seconds from the start of the first clip.
import { canvas, clock, css, db, h, tip, utc, utcDay, utcTime } from './data.js';

const src = v => { const i = v.indexOf(':'); return db.index.media[v.slice(0, i)] + v.slice(i + 1).split('/').map(encodeURIComponent).join('/'); };
// How far ahead of the first clip another one started, in seconds. Null if nobody knows.
export function ahead(a, b) {
  if (a.utc && b.utc) return (Date.parse(a.utc) - Date.parse(b.utc)) / 1000;
  return a.sync && a.sync === b.sync ? 0 : null;
}

// Turns quiet recordings up. Some are 30 dB below the rest, and can't be followed at full volume.
let room;
// Three rising notes, by the same way out as the recordings: if they can't be heard, it's the computer's sound, not the footage.
async function notes(done) {
  room ??= new AudioContext(); await room.resume();
  [440, 554, 659].forEach((f, i) => { const o = room.createOscillator(), g = room.createGain(), t = room.currentTime + .1 + i * .35; o.frequency.value = f; g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(.35, t + .03); g.gain.setValueAtTime(.35, t + .27); g.gain.linearRampToValueAtTime(0, t + .32); o.connect(g); g.connect(room.destination); o.start(t); o.stop(t + .33); });
  setTimeout(done, 1300);
}
function level(m, show) {
  const tap = room.createMediaElementSource(m), hear = room.createAnalyser(), up = room.createGain(), cap = room.createDynamicsCompressor(), b = new Float32Array(hear.fftSize = 8192);
  cap.threshold.value = -12; cap.ratio.value = 20; cap.knee.value = 6; cap.attack.value = .002; cap.release.value = .2;
  tap.connect(hear); hear.connect(up); up.connect(cap); cap.connect(room.destination);
  let top = .01;  // the loudest it has been lately
  const beat = setInterval(() => {
    if (m.paused || m.seeking) { show(0); return; }
    hear.getFloatTimeDomainData(b); let sum = 0; for (const x of b) sum += x * x;
    const now = Math.sqrt(sum / b.length); top = Math.max(now, top * .99, .001);
    up.gain.setTargetAtTime(Math.min(60, Math.max(1, .12 / top)), room.currentTime, now >= top ? .05 : .6);
    show(now < 1e-4 ? 0 : Math.min(1, Math.max(.05, 1 + Math.log10(now * up.gain.value * 4) / 1.5)));
  }, 100);
  return () => { clearInterval(beat); for (const n of [tap, hear, up, cap]) n.disconnect(); };
}

const agreed = new Set();  // warnings already accepted, until the page is reloaded

export class Player {
  constructor(box, { moved, open }) {
    this.moved = moved; this.openClip = open; this.views = []; this.marks = []; this.rate = 1; this.t = 0;
    this.screens = h('div', { class: 'screens' });
    this.play_ = h('button', { type: 'button', class: 'play', 'aria-label': 'Play', onclick: () => this.toggle() });
    this.time = h('div', { class: 'time' }); this.where = h('div', { class: 'where' });
    this.sound = h('button', { type: 'button', onclick: () => { this.muted = !this.muted; this.loud(); } }, 'Sound');
    this.meter = h('span', { class: 'meter', title: 'How loud the recording is now' }, this.bar = h('i'));
    this.tryOut = h('button', { type: 'button', title: 'Plays three notes, whatever the recording', onclick: () => { this.pause(); this.tryOut.textContent = 'Playing 3 notes'; notes(() => this.tryOut.textContent = 'Test sound'); } }, 'Test sound');
    this.speed = h('select', { 'aria-label': 'Speed', onchange: e => { this.rate = +e.target.value; this.media.forEach(m => m.playbackRate = this.rate); } }, [.25, .5, 1, 2, 4, 8].map(r => h('option', { value: r, selected: r === 1 }, `${r}×`)));
    this.jumps = h('span', { class: 'jumps' }, h('button', { type: 'button', onclick: () => this.next(-1) }, 'Previous moment'), h('button', { type: 'button', onclick: () => this.next(1) }, 'Next moment'));
    this.whole = h('div', { class: 'track whole' }); this.close = h('div', { class: 'track close' });
    this.box = h('section', { class: 'player', 'aria-label': 'Footage' }, this.screens, h('div', { class: 'deck' },
      this.closeRow = h('div', { class: 'row' }, h('span', {}, 'Close up'), this.close), h('div', { class: 'row' }, h('span', {}, 'Whole clip'), this.whole),
      h('div', { class: 'buttons' }, this.play_, h('button', { type: 'button', onclick: () => this.seek(this.t - 5) }, '−5 s'), h('button', { type: 'button', onclick: () => this.seek(this.t + 5) }, '+5 s'), this.time, this.jumps, h('span', { class: 'grow' }), this.speed, this.sound, this.meter, this.tryOut,
        h('button', { type: 'button', onclick: () => document.fullscreenElement ? document.exitFullscreen() : this.box.requestFullscreen?.() }, 'Full screen')), this.where));
    box.append(this.box); this.media = [];
    for (const [el, close] of [[this.whole, false], [this.close, true]]) {
      const at = e => { const r = el.getBoundingClientRect(), [a, b] = this.window(close); return a + Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)) * (b - a); };
      el.addEventListener('pointerdown', e => { el.setPointerCapture(e.pointerId); this.hold = this.window(true); this.seek(at(e)); });
      el.addEventListener('pointermove', e => { if (el.hasPointerCapture(e.pointerId)) this.seek(at(e)); if (this.clip) tip(e, h('small', {}, this.stamp(at(e)))); });
      el.addEventListener('pointerup', () => { this.hold = null; this.draw(); }); el.addEventListener('pointercancel', () => { this.hold = null; });
      el.addEventListener('pointerleave', () => tip());
    }
  }

  stamp(t) { const d = utc(this.clip, t); return clock(t) + (d && !this.clip.nominal ? `  (${utcTime(d)} UTC)` : ''); }

  // ids: the first is the main one. t: where to start.
  load(clips, ids, t, { scope, still, play = false } = {}) {
    this.again = () => { this.stop(); this.load(clips, ids, this.t, { scope, still, play: true }); };
    const same = ids.join() === this.views.map(v => v.id).join();
    this.scope = scope || []; this.t = Math.max(0, t);
    if (same && this.media.length) { this.seek(t); if (play) this.start(); return; }
    this.stop(); this.id = ids[0]; this.clip = clips[ids[0]];
    this.views = ids.map(id => ({ id, clip: clips[id], shift: id === ids[0] ? 0 : ahead(this.clip, clips[id]) ?? 0 })); this.media = [];
    this.screens.dataset.n = ids.length;
    this.screens.replaceChildren(...this.views.map((v, i) => this.screen(v, i, still)));
    this.box.classList.toggle('dead', !this.media.length);
    this.sound.disabled = !this.views.some(v => v.clip.snd); this.muted = false; this.loud(); this.closeRow.hidden = this.clip.len < 180;
    this.seek(t); if (play) this.start();
  }

  // Which dataset and file a clip is, so that people can get it themselves.
  source(s) {
    const link = (href, text) => href ? h('a', { href, target: '_blank', rel: 'noopener' }, text) : text;
    return h('dl', {}, [['Dataset', s.set && link(s.home, s.set)], ['File', s.file && (s.from ? `${s.file}, from ${clock(s.from)}` : s.file)], ['Download', s.get && link(s.get, s.inside ? 'The archive it’s in' : 'This file')], ['Original', s.page && link(s.page, 'Where the video was first published')]].filter(r => r[1]).flatMap(([a, b]) => [h('dt', {}, a), h('dd', {}, b)]));
  }

  screen(v, i, still) {
    const c = v.clip, name = h('span', { class: 'cam' }, c.cam ? String(c.cam) : 'Camera ' + (i + 1));
    if (!c.k) return h('div', { class: 'screen off' }, h('div', { class: 'note' }, h('b', {}, db.index.public ? 'This footage isn’t shown here' : 'This footage can’t be played yet'), !db.index.public && h('p', {}, 'It’s still waiting to be converted to AV1.'), this.source(c.src || {})));
    if (c.warn && !agreed.has(c.warn)) return h('div', { class: 'screen off' }, h('div', { class: 'note warn' }, h('b', {}, 'This footage may be distressing'), h('p', {}, c.warn), h('button', { type: 'button', onclick: () => { agreed.add(c.warn); this.again(); } }, 'Show the footage')));
    if (c.k === 'y') {
      const f = h('iframe', { allow: 'autoplay; fullscreen; encrypted-media', allowfullscreen: true, title: 'YouTube video' }); v.frame = f;
      return h('div', { class: 'screen' }, f, h('a', { class: 'cam', href: `${c.page}&t=${Math.floor(this.t)}s`, target: '_blank', rel: 'noopener' }, 'Open on YouTube'));
    }
    const m = h(c.aud ? 'audio' : 'video', { crossorigin: 'anonymous', src: src(c.k + ':' + c.f), preload: 'auto', playsinline: '' }); m.view = v; v.m = m; this.media.push(m);
    const box = h('div', { class: 'screen' + (c.aud ? ' heard' : '') }, m);
    if (c.aud) box.append(still ? h('div', { class: 'wave', style: { '--wave': `url("${new URL(`stills/${still}.jpg`, document.baseURI)}")` } }, v.head = h('i')) : h('div', { class: 'note' }, 'Sound only'));
    if (this.views.length > 1 || c.cam) box.append(name);
    if (c.k === 'o') box.append(h('span', { class: 'orig', title: 'There’s no AV1 copy of this one yet' }, 'Original file'));
    if (c.a) { const a = new Audio(); a.crossOrigin = 'anonymous'; a.src = src(c.a); a.preload = 'auto'; a.view = v; a.side = true; this.media.push(a); }
    m.addEventListener('error', () => { if (m.src && this.media.includes(m)) box.append(h('div', { class: 'note' }, h('b', {}, 'This footage didn’t play'), h('p', {}, 'The file may be missing, or your browser may not play AV1. Safari only does on newer Apple devices.'))); });
    m.addEventListener('loadeddata', () => box.classList.add('ready')); m.addEventListener('waiting', () => box.classList.add('wait')); for (const k of ['playing', 'seeked', 'canplay']) m.addEventListener(k, () => box.classList.remove('wait'));
    if (i) box.addEventListener('dblclick', () => this.openClip(v.id, this.t + v.shift));
    return box;
  }

  loud() { this.media.forEach((m, i) => { m.muted = this.muted || (m.side ? m.view !== this.views[0] : i > 0); }); this.sound.setAttribute('aria-pressed', String(!this.muted && !this.sound.disabled)); this.sound.textContent = this.sound.disabled ? 'No sound in this recording' : this.muted ? 'Sound off' : 'Sound'; this.meter.hidden = this.sound.disabled; if (this.on) this.lift(); }
  // Only once somebody has pressed play: before that, a browser keeps the sound back.
  lift() { room ??= new AudioContext(); room.resume(); for (const m of this.media) if (!m.muted && !m.level && (m.side || m.view.clip.snd)) m.level = level(m, v => this.bar.style.width = `${v * 100}%`); }
  spot(m) { return ((m.side ? m.view.clip.aa : m.view.clip.at) || 0) + this.t + m.view.shift; }
  inside(m) { const t = this.t + m.view.shift; return t >= 0 && t < m.view.clip.len; }

  seek(t) {
    if (!this.clip) return;
    this.t = Math.min(this.clip.len, Math.max(0, t));
    for (const m of this.media) { const go = () => { m.currentTime = Math.max(0, this.spot(m)); }; if (m.readyState) go(); else m.addEventListener('loadedmetadata', go, { once: true }); }
    for (const v of this.views) if (v.frame) { clearTimeout(v.wait); v.wait = setTimeout(() => { v.frame.src = `https://www.youtube-nocookie.com/embed/${encodeURIComponent(v.clip.f)}?start=${Math.floor(v.clip.at + this.t)}&rel=0`; }, 250); }
    this.show();
  }
  get lead() { return this.media[0]; }
  toggle() { this.on ? this.pause() : this.start(); }
  start() {
    if (!this.lead) return;
    if (this.t >= this.clip.len - .1) this.seek(0);
    this.on = true; this.lift(); this.box.classList.add('on'); this.play_.setAttribute('aria-label', 'Pause');
    for (const m of this.media) { m.playbackRate = this.rate; if (this.inside(m)) m.play().catch(e => { if (m === this.lead && e.name === 'NotAllowedError') this.pause(); }); }
    cancelAnimationFrame(this.raf); this.tick();
  }
  pause() { this.on = false; this.box.classList.remove('on'); this.play_.setAttribute('aria-label', 'Play'); this.media.forEach(m => m.pause()); cancelAnimationFrame(this.raf); }
  stop() { this.pause(); for (const m of this.media.splice(0)) { m.level?.(); m.pause(); m.removeAttribute('src'); m.load(); } this.screens.replaceChildren(); this.views = []; }

  tick() {
    if (!this.on) return;
    if (!this.lead.seeking && this.lead.readyState > 1) {
      this.t = this.lead.currentTime - this.clip.at;
      if (this.t >= this.clip.len || this.lead.ended) { this.t = Math.min(this.t, this.clip.len); this.pause(); }
      else for (const m of this.media.slice(1)) {  // keep the others within a third of a second
        const inside = this.inside(m);
        if (!inside) { if (!m.paused) m.pause(); continue; }
        if (Math.abs(m.currentTime - this.spot(m)) > .3 && !m.seeking) m.currentTime = this.spot(m);
        if (m.paused) m.play().catch(() => {});
      }
    }
    this.show(); if (this.on) this.raf = requestAnimationFrame(() => this.tick());
  }

  next(way) {
    const mine = this.marks.filter(m => m.clip === this.id && !m.ignore).sort((a, b) => a.start - b.start), m = way > 0 ? mine.find(m => m.start > this.t + 1) : mine.findLast(m => m.start < this.t - 3);
    if (m) this.seek(m.start);
  }
  mark(marks) { this.marks = marks; this.jumps.hidden = !marks.some(m => !m.ignore); this.draw(); }

  show() {
    const d = utc(this.clip, this.t), inside = !this.scope.length || this.scope.some(s => this.t >= s.start - .05 && this.t <= s.end + .05);
    this.time.replaceChildren(h('b', {}, clock(this.t, true)), ` / ${clock(this.clip.len)}`);
    const text = [this.id, d ? this.clip.nominal ? `${utcTime(d)}, day ${d.getUTCDate()} (the date is made up)` : `${utcTime(d)} UTC, ${utcDay(d)}` : '', inside ? '' : 'Outside the footage this question covers'].filter(Boolean).join(' · ');
    if (this.where.textContent !== text) { this.where.textContent = text; this.where.classList.toggle('out', !inside); }
    for (const v of this.views) if (v.head) v.head.style.left = 100 * this.t / v.clip.len + '%';
    this.draw(); this.moved?.(this.id, this.t);
  }

  window(close) {
    if (!close) return [0, this.clip?.len || 1];
    if (this.hold) return this.hold;
    const span = Math.min(90, this.clip.len), a = Math.min(Math.max(0, this.t - span / 2), this.clip.len - span); return [a, a + span];
  }

  draw() {
    if (!this.clip || !this.whole.clientWidth) return;
    for (const [box, close, height] of [[this.close, true, 40], [this.whole, false, 30]]) {
      if (close && this.closeRow.hidden) continue;
      const { g, w } = canvas(box, height), [a, b] = this.window(close), x = t => (t - a) / (b - a) * w, base = height - 12;
      g.fillStyle = '#2b3037'; g.fillRect(0, 0, w, base);
      g.fillStyle = '#4a525d'; for (const s of this.scope.length ? this.scope : [{ start: 0, end: this.clip.len }]) g.fillRect(x(s.start), 0, Math.max(1, x(s.end) - x(s.start)), base);
      for (const m of this.marks) if (m.clip === this.id) {
        if (!m.ignore) { g.fillStyle = css('--needle'); const x0 = x(m.start), x1 = Math.max(x0 + 3, x(m.end)); g.fillRect(x0, 0, x1 - x0, base); }
        else { g.fillStyle = '#8b939e'; g.fillRect(x(m.start), base - 5, Math.max(2, x(m.end) - x(m.start)), 5); }
      }
      const step = [1, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600].find(s => (b - a) / s * 70 < w) || 7200;
      g.fillStyle = '#a4acb7'; g.font = '500 11px "Barlow Semi Condensed", sans-serif';
      for (let t = Math.ceil(a / step) * step; t < b; t += step) { g.fillRect(x(t), base, 1, 3); if (x(t) < w - 30) g.fillText(clock(t), x(t) + 3, height - 1); }
      const p = x(this.t); g.fillStyle = '#15181b'; g.fillRect(p - 2.5, 0, 5, base); g.fillStyle = '#fff'; g.fillRect(p - 1, 0, 2, base + 2);
    }
  }
}
