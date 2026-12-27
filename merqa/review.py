"""A small local page where a person checks labels against the footage. What they decide is saved as fixes."""
import json
import random
import subprocess
import tempfile
import threading
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import fixes
from .data import digest
from .history import History

PAD = 5
PAGE = """<!DOCTYPE html><meta charset=utf-8><title>Check labels</title><style>
body{font:16px/1.5 system-ui;max-width:1000px;margin:20px auto;padding:0 16px;color:#191919;background:#f9f9f9}video{width:100%;background:#000}
button{font:inherit;padding:8px 18px;margin:8px 8px 0 0}input{font:inherit;padding:6px}#note{width:60%}.t{width:90px}.d{color:#666}</style>
<div class=d id=n></div><h2 id=q></h2><p id=r></p><p id=w></p><div id=tabs></div><video id=v controls autoplay></video><p class=d id=c></p>
<p id=times>Starts <input class=t id=s type=number step=0.1> <button id=ss>Set to now ([)</button> Ends <input class=t id=e type=number step=0.1> <button id=se>Set to now (])</button>
<button id=add>Add this as a missed moment</button></p>
<input id=note placeholder="Note, if anything is odd"><br><span id=b></span><button id=re>Replay (space)</button><p id=m class=d></p>
<script>let it,n=0,busy=false;const $=x=>document.getElementById(x);
async function next(){const r=await(await fetch('/next')).json();$('n').textContent=r.progress;$('m').textContent='';if(!r.item){document.body.textContent='All done. '+r.progress;it=null;return}
it=r.item;$('q').textContent=it.question;$('r').textContent=it.rule;$('w').textContent=it.ask;$('note').value='';$('times').hidden=it.part=='answer';$('add').hidden=it.part!='scope';
$('s').value=it.part=='event'?it.from.toFixed(1):'';$('e').value=it.part=='event'?it.to.toFixed(1):'';$('b').replaceChildren(...it.choices.map(([v,t],i)=>{const b=document.createElement('button');b.textContent=`${t} (${i+1})`;b.onclick=()=>say(v);return b}));
$('tabs').replaceChildren(...(it.shown.length>1?it.shown.map((x,i)=>{const b=document.createElement('button');b.textContent='Clip '+(i+1);b.onclick=()=>show(i);return b}):[]));show(0)}
function show(i){n=i;$('c').textContent=it.shown[i];$('v').src='/clip?k='+it.k+'&n='+i}
async function post(body){if(busy||!it)return;busy=true;try{const r=await(await fetch('/say',{method:'POST',body:JSON.stringify({k:it.k,note:$('note').value,...body})})).json();$('m').textContent=r.error||r.done||'';return !r.error}finally{busy=false}}
const times=()=>({from:parseFloat($('s').value),to:parseFloat($('e').value)});
async function say(v){if(v=='number'){v=prompt('How many?');if(!/^\\d+$/.test(v||''))return}if(await post({verdict:v,...times()}))next()}
$('add').onclick=()=>post({verdict:'add',...times()});const re=()=>{$('v').currentTime=0;$('v').play()};$('re').onclick=re;
const now=x=>$(x).value=$('v').currentTime.toFixed(1);$('ss').onclick=()=>now('s');$('se').onclick=()=>now('e');
onkeydown=e=>{if(e.target.tagName=='INPUT'||!it||e.repeat||e.ctrlKey||e.metaKey||e.altKey)return;const c=it.choices[e.key-1];if(c)say(c[0]);if(e.key=='[')now('s');if(e.key==']')now('e');if(e.key==' '){e.preventDefault();re()}};next()</script>"""
YES_NO = [["right", "Yes"], ["wrong", "No"], ["unclear", "Can't tell from the footage"], ["drop", "Bad question"]]


def prepare(ds, items):
    """Add what the page shows: a stable key, the question put to the reviewer, and the buttons."""
    for i in items:
        i["k"] = digest([i["part"], i["id"], i["views"]])
        pad = PAD if i["part"] == "event" else 0
        i["shown"] = [f"{v['clip']}, {v['start']:.1f} to {v['end']:.1f} s" for v in i["views"]]
        v = i["views"][0]
        i["base"] = max(0, v["start"] - pad)
        i["from"], i["to"] = v["start"] - i["base"], v["end"] - i["base"]
        if i["part"] == "event":
            i["choices"] = YES_NO
            i["ask"] = f"Does this happen between about {i['from']:.1f} and {i['to']:.1f} seconds in this video? If it does but the times are off, correct them below first."
        elif i["part"] == "scope":
            i["choices"] = [["right", "Nothing missed"], ["wrong", "Something was missed"], ["unclear", "Can't tell from the footage"]]
        else:
            c = [[k, f"{k}: {t}"] for k, t in i["options"].items()] if i.get("options") else [["yes", "Yes"], ["no", "No"]] if i["type"] == "yes_no" else [["number", "Enter a number"]] if i["type"] == "count" else []
            i["choices"] = [*c, ["unclear", "Can't tell from the footage"], ["drop", "Bad question"]]
            i["ask"] = "Answer from the footage."
    return items


def sample(ds, source, events, scopes, seed=0):
    """Random labelled moments, then whole stretches of footage to watch for anything missed."""
    rng, items = random.Random(seed), []
    qs = [q for q in ds.questions.values() if ds.answers[q["id"]].get("provenance", {}).get("source") == source]
    rng.shuffle(qs)
    used = set()
    for q in qs:
        a = ds.answers[q["id"]]
        ev = a.get("events")
        if not ev or not q["type"].startswith("find") or q.get("picture") or len(items) == events:
            continue
        v = rng.choice(rng.choice(ev))
        if (v["clip"], v["start"]) in used:
            continue
        used.add((v["clip"], v["start"]))
        items.append({"part": "event", "id": q["id"], "source": source, "label": a["provenance"].get("label"), "labelled": True,
                      "question": q["question"], "rule": q["rule"], "views": [dict(v)]})
    whole = [q for q in qs if q["type"] == "find_all" and not q.get("picture") and len(ds.scope(q)) == 1]  # the page doesn't show questions' own pictures
    for q in whole[:scopes]:
        (c, s, e), a = ds.scope(q)[0], ds.answers[q["id"]]
        show = lambda xs: "; ".join(f"{v['start'] - s:.0f}–{v['end'] - s:.0f} s" for v in xs) or "none"
        items.append({"part": "scope", "id": q["id"], "source": source, "label": a["provenance"].get("label"), "question": q["question"], "rule": q["rule"],
                      "views": [{"clip": c, "start": s, "end": e}],
                      "ask": f"Watch all of it. Labelled: {show(v for x in a['events'] for v in x)}. Optional: {show(a.get('ignore', []))}. "
                             "If any other is clearly visible, set its times and add it, then choose Something was missed."})
    return prepare(ds, items)


def summary(records):
    """Apply the plan's acceptance rule to a random sample."""
    c = Counter((r["part"], r["verdict"]) for r in records)
    n, m = sum(v for (p, _), v in c.items() if p == "event"), sum(v for (p, _), v in c.items() if p == "scope")
    wrong = c["event", "wrong"] + c["event", "drop"]
    ok = n >= 50 and wrong <= (3 if n >= 100 else 1) and c["event", "unclear"] <= 0.05 * n
    complete = m >= 10 and c["scope", "wrong"] <= 1 and c["scope", "unclear"] <= 1
    return {"events_checked": n, "wrong": wrong, "unclear": c["event", "unclear"], "scopes_checked": m,
            "scopes_with_misses": c["scope", "wrong"], "accepted": ok and complete, "accepted_without_completeness": ok}


def decide(ds, i, r, who):
    """The fix that a decision calls for, or None. Also applies it to ds, so later fixes build on it."""
    q, a = ds.questions.get(i["id"]), ds.answers.get(i["id"])
    note = {"who": who, "why": r.get("note") or "", "seen": "footage"}
    whole = lambda do, **k: {"question": i["id"], "do": do, "was": a["provenance"]["made"], **k, **note}
    v = r["verdict"]
    def drop():
        del ds.questions[i["id"]]  # so nothing said later about its other moments brings it back
        return whole("drop")
    if q is None and (v == "drop" or i["part"] == "answer" or not i.get("label")):
        return None
    if v == "drop":
        return drop()
    if i["part"] == "answer":
        if v == "unclear":
            return drop()
        value = int(v) if q["type"] == "count" else v
        if str(value) == str(a["value"]):
            return whole("keep") if not a["provenance"].get("fixed") else None
        a.update(value=value, events=[])
        # The old evidence belonged to the old answer. A "no" or a count also claims nothing was missed.
        a["provenance"]["fixed"] = who
        return whole("change", answer={"value": value, "events": []})
    view, clip = i["views"][0], i["views"][0]["clip"]
    old, to = (view["start"], view["end"]), None
    if v in ("right", "add"):
        try:
            to = [round(i["base"] + float(r[k]), 2) for k in ("from", "to")]
        except (KeyError, TypeError, ValueError):
            to = list(old) if v == "right" else None
        if not to or not 0 <= to[0] < to[1] <= ds.duration(clip) + 0.1 or to[1] - to[0] < 0.5:
            raise ValueError("The start and end times don't make sense. Moments must last at least half a second.")
    if i["part"] == "scope" and v != "add":
        return None
    if v == "add" or (v == "right" and not i["labelled"]):
        do, at = "add", to
    elif v == "right":
        if max(abs(to[0] - old[0]), abs(to[1] - old[1])) <= 0.5:
            return None
        do, at = "move", old
    elif not i["labelled"]:
        return None
    else:
        do, at = {"wrong": "remove", "unclear": "optional"}[v], old
    if i.get("label"):
        return {"label": i["label"], "clip": clip, "do": do, "start": at[0], "end": at[1], **({"to": to} if do == "move" else {}), **note}
    new = fixes.edit(q, a, do, clip, *at, to=to)
    if new is None:
        return drop()
    a.update(new)
    a["provenance"]["fixed"] = who
    return whole("change", answer={k: a[k] for k in ("events", "ignore", "value") if k in a})


def verdict(i, r, value):
    """The line a decision adds to a question's reviews, or None for a missed moment that was added, which comes with a verdict of its own."""
    v, note = r["verdict"], r.get("note") or ""
    if v == "add":
        return None
    if v == "drop":
        return {"verdict": "bad", "note": note or "Marked as a bad question"}
    if i["part"] == "answer":
        got = v if v == "unclear" else "right" if str(v) == str(value) else "wrong"
        return {"verdict": got, "note": note or {"right": "", "wrong": f"The reviewer answered {v}"}.get(got, "Can't tell from the footage")}
    if i["part"] == "event" and not i["labelled"]:
        v = {"right": "wrong", "wrong": "right"}.get(v, v)  # it asked about a moment that isn't in the answer
    at = f"{i['views'][0]['clip']}, {i['views'][0]['start']:.1f} to {i['views'][0]['end']:.1f} s"
    return {"verdict": v, "part": True, "note": note or ("" if v == "right" else f"{at}: " + {"wrong": "the answer is wrong here", "unclear": "can't tell from the footage"}[v])}


def replay(ds, data, sources):
    """Apply question fixes saved since the last rebuild, so new ones build on them."""
    for s in sources:
        newest = {f["question"]: f for f in fixes.Fixes(data, s).all if "question" in f}
        for qid, f in newest.items():
            a = ds.answers.get(qid)
            if qid not in ds.questions or f["was"] != a["provenance"].get("made"):
                continue
            if f["do"] == "drop":
                del ds.questions[qid]
            elif f["do"] == "change":
                ds.questions[qid].update(f.get("fields", {}))
                a.update(f.get("answer", {}))
                a["provenance"]["fixed"] = f["who"]


def serve(ds, items, media, out, who, data, port=8765, sampled=True):
    out, cache, lock, by = Path(out), Path(tempfile.mkdtemp()), threading.Lock(), {i["k"]: i for i in items}
    replay(ds, data, {i["source"] for i in items})
    past = History(data)
    done = {}
    if out.exists():
        done = {r["k"]: r for r in map(json.loads, out.read_text().splitlines()) if r["who"] == who and r["verdict"] != "add"}
    hidden = {"why", "labelled", "score"}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, body, kind="application/json", code=200, **h):
            self.send_response(code)
            for k, v in {"Content-Type": kind, "Content-Length": len(body), **{k.replace("_", "-"): v for k, v in h.items()}}.items():
                self.send_header(k, str(v))
            self.end_headers()
            self.wfile.write(body)

        def ours(self):
            """Refuse other websites open in the same browser."""
            here = {f"{h}:{port}" for h in ("127.0.0.1", "localhost")}
            ok = self.headers.get("Host") in here and (self.headers.get("Origin") or "http://" + self.headers["Host"]).removeprefix("http://") in here
            if not ok:
                self.send(b"", code=403)
            return ok

        def do_GET(self):
            if not self.ours():
                return
            u = urlparse(self.path)
            if u.path == "/":
                return self.send(PAGE.encode(), "text/html; charset=utf-8")
            if u.path == "/next":
                left = [i for i in items if i["k"] not in done]
                item = {k: v for k, v in left[0].items() if k not in hidden} if left else None
                return self.send(json.dumps({"item": item, "progress": f"{len(items) - len(left)} of {len(items)} checked"}).encode())
            if u.path == "/clip":
                p = parse_qs(u.query)
                i, n = by.get(p["k"][0]), int(p["n"][0])
                if i and 0 <= n < len(i["views"]):
                    return self.clip(i, n)
            self.send(b"", code=404)

        def clip(self, i, n):
            f, v = cache / f"{i['k']}-{n}.mp4", i["views"][n]
            c = ds.clips[v["clip"]]
            with lock:
                if not f.exists():
                    pad = PAD if i["part"] == "event" else 0
                    s, e = max(0, v["start"] - pad), v["end"] + pad
                    # Recordings with no picture get a plain dark one, so the same player works.
                    blank = [] if c.get("video") else ["-f", "lavfi", "-t", str(e - s), "-i", "color=0x333333:s=640x120:r=5"]
                    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(c["part"]["start"] + s), "-t", str(e - s), "-i", str(Path(media, (c.get("video") or c["audio"])["file"])), *blank,
                                    "-vf", "scale=min(1280\\,iw):-2", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", str(f)], check=True)
            data = f.read_bytes()
            r = self.headers.get("Range")
            if r:
                a, _, b = r.split("=")[1].partition("-")
                a, b = int(a or 0), min(int(b) if b else len(data) - 1, len(data) - 1)
                return self.send(data[a:b + 1], "video/mp4", 206, Content_Range=f"bytes {a}-{b}/{len(data)}", Accept_Ranges="bytes")
            self.send(data, "video/mp4", Accept_Ranges="bytes")

        def do_POST(self):
            if not self.ours():
                return
            r = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            i = by[r["k"]]
            with lock:
                try:
                    if i["k"] in done:
                        raise ValueError("Already answered.")
                    row = verdict(i, r, (ds.answers.get(i["id"]) or {}).get("value"))
                    fix = decide(ds, i, r, who)
                    if fix:
                        fixes.append(fixes.path(data, i["source"]), fix)
                    if row and i["id"] in past.source:
                        past.add_review({"question": i["id"], "version": past.version(i["id"]), "verifier": past.person(who), **row})
                except ValueError as x:
                    return self.send(json.dumps({"error": str(x)}).encode())
                rec = {**{k: i.get(k) for k in ("k", "part", "id", "source", "label", "question", "views", "why", "score")}, **{k: r.get(k) for k in ("verdict", "note", "from", "to")},
                       "who": who, "fix": fix and fix["do"]}
                if r["verdict"] != "add":
                    done[i["k"]] = rec
                out.parent.mkdir(parents=True, exist_ok=True)
                with open(out, "a") as f:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            self.send(json.dumps({"done": "Added" if r["verdict"] == "add" else ""}).encode())

    server = ThreadingHTTPServer(("127.0.0.1", port), H)
    print(f"Open http://127.0.0.1:{port} to check {len(items)} items. Press Ctrl+C to stop.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    now = [r for k, r in done.items() if k in by]
    if sampled:
        print(json.dumps(summary(now), indent=1))
    else:
        for why in ("disputed", "agreed"):
            c = Counter(bool(r["fix"] and r["fix"] != "keep") for r in now if r["why"] == why)
            print(f"{why}: {sum(c.values())} looked at, {c[True]} led to a fix")
    print("Rebuild the source to apply the fixes.")
