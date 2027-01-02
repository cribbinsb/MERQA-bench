"""Make a website for looking through the questions and playing the footage they ask about.

The result is plain files, so any web host will do. Footage is played from a folder on this machine, or from wherever --media-url says.
It shows the answers, so it refuses questions that are meant to stay private.
"""
import hashlib
import json
import re
import shutil
import subprocess
import threading
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from . import hide, join, picture
from .data import Dataset, read_json
from .history import History
from .taxonomy import OWN_TRACK, answer_kind, needs, place

WEB = Path(__file__).parent / "web"
RESULTS = Path(__file__).parents[1] / "results"
OPEN = {"candidates", "development"}
NAMES = {
    "agentvid": "AgentVidBench", "alerts": "Standing alerts", "agh": "AGH parking", "astoria": "Astoria webcam", "bddx": "BDD-X", "camera_health": "Camera faults", "caucafall": "CAUCAFall", "chad": "CHAD", "chicago": "Chicago body-worn", "choose": "What happened when", "chirla": "CHIRLA", "comind": "CoMind", "commons_sharealike": "Streets and building sites", "commons_views": "Trains, roads and front doors", "commons_walks": "City walks and drives", "cuts": "Cut short", "egolife": "EgoLife", "factory": "Factory safety", "gmdcsa": "GMDCSA-24 falls", "hard": "Hard conversations", "haystack": "Mixed haystacks",
    "edinburgh_ceilidh": "Edinburgh ceilidh", "edinburgh_office": "Edinburgh offices", "hdepic": "HD-EPIC", "holoassist": "HoloAssist", "juelich": "Queues and crowds from above", "kabr": "KABR", "l2d": "L2D", "mevid": "MEVID", "meva": "MEVA", "meva_uav": "MEVA drones", "mf2": "MF2 films", "minerva": "MINERVA", "mnnit": "MNNIT shop table", "mot": "MOT17 and MOT20",
    "multisensor_home": "MultiSensor-Home", "notsofar": "NOTSOFAR-1", "okutama": "Okutama-Action", "otw": "Out the Window", "pie": "PIE", "police": "Police videos", "policefile": "Police records", "reva": "ReVA", "roundabout": "RoundaboutHD", "stanford": "Stanford Drone",
    "starss23": "STARSS23", "fire_alarms": "Fire alarms", "mixed_sounds": "Synthetic alarms and gunshots", "room_fires": "Test-room fires", "trauma_room": "Trauma room", "wildfires": "Wildfire cameras", "streetscene": "Street Scene", "toulouse": "Toulouse Campus", "transcribe": "Transcription", "wildtrack": "WILDTRACK",
}
SHOWN_WITH = {"camera_health": "meva"}  # clips shown among those they were made from, so that the page doesn't point out the ones we changed
SAFETY = {"factory", "caucafall", "gmdcsa", "sites-safety", "edinburgh_office-safety", "wildfires", "room_fires", "trauma_room", "fire_alarms", "mixed_sounds", "choose-commons_sharealike"}  # origins of the questions about safety. Their choose- and alerts- ones count too
# On a public site these show the question and a link to the publisher, but no footage: their terms for the video are unclear, or it's distressing.
WITHHELD = {"agentvid", "agh", "chad", "chicago", "wildtrack"}
# These have no still, and don't load until the viewer has read this and chosen to watch.
WARN = {"police": "Real police body-camera footage. It includes shootings, injured people, people being held down and handcuffed, and people in distress."}
RECORDS = "https://huggingface.co/datasets/MERQA-bench/police-records/resolve/main/"  # the police records are kept apart from the other footage
PIECE = 50  # questions in one file, so that opening one doesn't fetch its whole source
YOUTUBE = {"minerva", "police"}  # on a public site, played by YouTube itself
OUR_FILE_NAMES = {"wildtrack": "The video of {camera}. We use two minutes of it"}  # our copies don't have the publisher's names
NOT_IN_BROWSERS = {"kabr"}  # the originals' encoding; the converted copies are fine
KINDS = {".js": "text/javascript", ".css": "text/css", ".html": "text/html; charset=utf-8", ".json": "application/json", ".jpg": "image/jpeg", ".woff2": "font/woff2", ".mp4": "video/mp4", ".wav": "audio/wav", ".svg": "image/svg+xml"}


def short(name):
    return hashlib.sha256(name.encode()).hexdigest()[:12]


def root(ds, i):
    """The question this one was first made from."""
    while True:
        up = (ds.answers.get(i) or {}).get("provenance", {}).get("from") or (ds.questions.get(i) or {}).get("nest")
        if not up or up == i:
            return i
        i = up


def publisher(c, origins):
    """Where to get a clip that isn't shown: its dataset, the file's name there, and links to both, as far as they're known."""
    v, d = c.get("video") or c["audio"], c["dataset"]
    page, url, home = v.get("page"), v.get("url"), (origins.get({"egolife": "egolifeqa"}.get(d, d)) or {}).get("url")
    home = home or (page if page and "watch?v=" not in page else None)
    out = {"set": "BWC-VideoText-359" if d == "chicago" else NAMES.get(d, d), "home": home, "file": None if v.get("packed") else (v.get("member") or v["file"].split("/", 1)[-1]).removeprefix("./"),
           "get": url, "from": c["part"]["start"] if not v.get("packed") else None, "inside": bool(v.get("member")), "page": page if page != home else None}
    if d in OUR_FILE_NAMES:
        out["file"] = OUR_FILE_NAMES[d].format(camera=c.get("camera"))
    return {k: x for k, x in out.items() if x}


def where(ds, media, originals, public, published=None):
    """For each clip: how it's played, the file, the part of the file, and a local file to take a still from. published is a folder that
    lists what --media-url has (files.json, and packed.json for joined files), so the joined copies needn't be on this machine."""
    online = published and set(read_json(Path(published, "files.json")))
    raw = {i: dict(c) for i, c in ds.clips.items()}
    if published or media:
        join.place(ds, published or media)
    out = {}
    for i, c in ds.clips.items():
        first, f = raw[i], (c.get("video") or c["audio"])["file"]
        o = (first.get("video") or first["audio"])["file"]
        kind, at, local, sound, local_at = None, first["part"]["start"], None, (first.get("audio") or {}).get("file") if first.get("video") else None, None
        if published:
            f = f if f in online else str(Path(f).with_suffix(".mp4"))
            local = next((x for d, n in ((media, o), (media, str(Path(o).with_suffix(".mp4"))), (originals, o)) if d and (x := Path(d, n)).exists()), None)
            sound = "s:" + sound if sound in online else None
            if f in online:
                kind, at, local_at = "s", c["part"]["start"], first["part"]["start"]
            else:
                sound = None
        elif media and Path(media, f).exists():
            kind, at, local = "s", c["part"]["start"], Path(media, f)
            sound = sound and next((k + ":" + sound for k, d in (("s", media), ("o", originals)) if d and Path(d, sound).exists() and not (public and k == "o")), None)
        elif originals and Path(originals, o).exists():
            f, local = o, Path(originals, o)
            if not public and local.suffix.lower() in (".mp4", ".wav") and c["dataset"] not in NOT_IN_BROWSERS:
                kind, sound = "o", sound and "o:" + sound
            else:
                sound = None
        else:
            sound = None
        page = (first.get("video") or first["audio"]).get("page")
        if public and c["dataset"] in YOUTUBE and "watch?v=" in (page or ""):
            local = None  # its uploader's, so not even a still
            kind, f, at = "y", page.split("watch?v=")[1], first["part"]["start"]
        elif public and ((first.get("video") or {}).get("url") or "").startswith(RECORDS):
            kind, f, at, sound = "r", first["video"]["url"].removeprefix(RECORDS), first["part"]["start"], None
        elif public and c["dataset"] in WITHHELD:
            kind, local = None, None
        if c["dataset"] in WARN or c.get("warning"):
            local = None
        out[i] = {"kind": kind, "file": f if kind else None, "at": at, "local": local, "local_at": at if local_at is None else local_at, "sound": sound if kind else None, "sound_at": first["part"]["start"], "page": page}
    ds.clips = raw
    return out


def added(folder):
    """When each question was added, in seconds: its commit if there's one, because the history itself has only the day."""
    out = {}
    for f in sorted(Path(folder).glob("*.jsonl")):
        lines = f.read_text().splitlines()
        r = subprocess.run(["git", "blame", "--line-porcelain", f.name], cwd=f.parent, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        at = [int(x.split()[1]) for x in r.stdout.split("\n") if x.startswith("committer-time ")] if not r.returncode else []
        for n, x in enumerate(map(json.loads, lines)):
            if x["version"] == 1 and x["change"] == "added":
                out[x["question"]] = at[n] if len(at) == len(lines) else int(datetime.fromisoformat(x["date"]).replace(tzinfo=timezone.utc).timestamp())
    return out


def chosen(ds, past):
    """The copy of each question that's shown first: the one over the most footage, which is what a normal run asks. Where the footage was also stopped early, it's the one whose check went best."""
    past.mark(ds)
    short = {root(ds, i) for i, a in ds.answers.items() if a.get("provenance", {}).get("source") == "cuts"}
    usual = hide.one_each(Dataset(ds.clips, ds.collections, dict(ds.questions), dict(ds.answers))).questions
    family = {i: root(ds, i) for i in ds.questions}
    return {i for i in usual if family[i] not in short} | {i for i in hide.one_each(ds, checked=True).questions if family[i] in short}


def welcome(rows):
    """The counts on the front page, worked out from the questions so that they're always right."""
    main, n = [r for r in rows if r["main"]], lambda x: f"{x:,}"
    of, groups = Counter(r["asked_as"] for r in main), {k: len({r["seq"]["id"] for r in main if r["asked_as"] == k}) for k in ("multi", "hard")}
    kinds = [(of["single"], "Standalone questions", ""), (of["multi"], "Parts of multi-part questions", f"{n(groups['multi'])} in all"), (of["hard"], "Parts of hard conversations", f"{n(groups['hard'])} in all"), (of["transcribe"], "Transcriptions", ""), (of["alert"], "Standing alerts", "")]
    kinds = "".join(f"<div><dt>{what}{f' <small>{note}</small>' if note else ''}</dt><dd>{n(k)}</dd></div>" for k, what, note in kinds if k)
    again = f"<p>Another {n(len(rows) - len(main))} ask the same things over other footage.</p>" if len(rows) > len(main) else ""
    return {"count": n(len(main)), "kinds": kinds, "again": again,
            "most": f"{int(max((r['h'] for r in main), default=0)):,}", "model": n(sum("model" in r["checked"] for r in main)), "person": n(sum("person" in r["checked"] for r in main)) if any("person" in r["checked"] for r in main) else "none"}


def columns(rows):
    """The same rows with each field's name given once, which makes a much smaller file."""
    return {k: [r.get(k) for r in rows] for k in dict.fromkeys(k for r in rows for k in r if k != "main")}


def build(questions, sources, out, media=None, originals=None, url=None, published=None):
    parts = set(Path(questions).resolve().parts)
    if not parts & OPEN:
        raise SystemExit(f"This site shows the answers, so it only takes questions from a folder called {' or '.join(sorted(OPEN))}")
    ds, one = Dataset.load(questions, sources), Dataset.load(questions, sources)
    main = chosen(one, History(Path(sources).parent))
    labels, files, public = ds.labels(), where(ds, media, originals, bool(url), published), bool(url)
    past, family = History(Path(sources).parent), defaultdict(list)
    for i in ds.questions:
        family[root(ds, i)].append(i)
    past.mark(ds)
    when = added(Path(sources).parent / "history")
    rows, details, stills, shots, used, cols = [], defaultdict(dict), {}, {}, set(), set()
    for p in sorted(Path(questions).rglob("questions.json")):
        source = p.parent.name
        for q in json.loads(p.read_text()):
            i, a, at = q["id"], ds.answers[q["id"]], place(ds, q)
            scope = ds.scope(q)
            clips = sorted({c for c, _, _ in scope})
            used.update(clips)
            cols |= {e["collection"] for e in q["scope"] if "collection" in e}
            pick = min(clips, key=lambda c: (files[c]["local"] is None, short(i + c)))
            if files[pick]["local"]:
                stills[pick] = files[pick]
            rows.append({"id": i, "s": source, "q": q["question"], "type": q["type"], "category": q["category"], **{k: at[k] for k in ("devices", "understanding", "reasoning", "haystack", "asked_with", "verification")},
                         "h": round(at["hours"], 5), "n": at["n_devices"], "c": len(clips), "similar": round(at["similar_hours"], 5), **({"left": at["left_hours"]} if at["left_hours"] < at["hours"] else {}), "format": at["format"], "answer": answer_kind(q, a), "needs": needs(q), "steps": sorted(set(q["taxonomy"]["steps"])), "made": a["provenance"].get("route"), "topic": "safety" if {o := a["provenance"].get("origin") or "", o.removeprefix("choose-").removeprefix("alerts-")} & SAFETY else "rest",
                         "main": i in main, "asked_as": q.get("level") or "multi" if q.get("sequence") else q["type"] if q["type"] in OWN_TRACK else "single", **({"seq": q["sequence"]} if q.get("sequence") else {}), "play": round(sum(files[c]["kind"] is not None for c in clips) / len(clips), 3), "still": short(pick) if files[pick]["local"] else None,
                         "v": past.version(i), "added": when.get(i, 0), "checked": sorted({c["kind"] for c in at["checks"] if c["current"]}) or ["nothing"]})
            d = {k: q[k] for k in ("options", "rule", "scope", "now", "unit", "table") if q.get(k) is not None} | {k: a[k] for k in ("events", "ignore", "value", "evidence", "accept", "reject", "within", "ordered") if a.get(k) not in (None, [])}
            d |= {"steps": q["taxonomy"]["steps"], "complete": a["provenance"].get("complete")}
            d |= {"from": {k: v for k, v in (("key", a["provenance"].get("origin")), ("id", a["provenance"].get("source_label")), ("checked", a["provenance"].get("checked"))) if v},
                  "log": [{k: {j: v for j, v in x[k].items() if j != "picture_from"} if k == "was" else x[k] for k in ("version", "date", "change", "by", "why", "was") if k in x} for x in past.log.get(i, [])]}
            if x := ds.picture(q):
                f, secret = files[x["clip"]], "hidden" in q["picture"]
                d["picture"] = {} if secret else {"clip": x["clip"], "time": x["time"]}
                if not secret:
                    used.add(x["clip"])
                if f["local"]:
                    d["picture"]["file"] = f"pictures/{short(i)}.jpg"
                    shots[short(i)] = (f["local"], f["local_at"] + x["time"], x, secret)
            if past.issues(i):
                d["issues"] = past.issues(i)
            if past.reviews.get(i):
                d["checks"] = at["checks"]
                d["reviews"] = [{k: v for k, v in r.items() if k != "question" and v} | {"version": r["version"]} for r in past.reviews[i]]
            if len(kin := family[root(ds, i)]) > 1:
                d["kin"] = [{"id": k} for k in kin if k != i]
            d["scope"] = [{**e, "file": short(e["collection"])} if "collection" in e else e for e in d["scope"]]
            d["sets"] = sorted({SHOWN_WITH.get(ds.clips[c]["dataset"], ds.clips[c]["dataset"]) for c in [*clips, *([d["picture"]["clip"]] if d.get("picture", {}).get("clip") else [])]})
            if q.get("nest"):  # a check belongs to the amount of footage it was done over
                rows[-1]["own"] = {"id": q["nest"]}
            details[source][i] = d
    # A page has the repeats only when they're asked for, so what it says about them goes with the questions that mention them.
    known = {r["id"]: r for r in rows}
    for r in rows:
        if "own" in r:
            o = known.get(r.pop("own")["id"])
            if o and o["verification"] != r["verification"]:
                r["own"] = {k: o[k] for k in ("id", "h", "verification")}
        for k in details[r["s"]][r["id"]].get("kin", []):
            o = known[k["id"]]
            k |= {"h": o["h"], "s": o["s"], **({"q": o["q"]} if o["q"] != r["q"] else {})}
    clips = {}
    for c in sorted(used):
        x, f = ds.clips[c], files[c]
        v = {"d": SHOWN_WITH.get(x["dataset"], x["dataset"]), "cam": x.get("camera"), "utc": x.get("start_utc"), "len": round(x["part"]["end"] - x["part"]["start"], 3), "g": x["group"], "lic": (x.get("video") or x["audio"]).get("licence"),
             "sync": x.get("sync"), "nominal": x.get("clock") == "nominal", "aud": not x.get("video"), "snd": x.get("has_audio"), "k": f["kind"], "f": f["file"], "at": f["at"], "a": f["sound"], "aa": f["sound"] and f["sound_at"], "page": f["page"], "src": None if f["kind"] else publisher(x, past.origins), "warn": x.get("warning") or WARN.get(x["dataset"])}
        clips[c] = {k: y for k, y in v.items() if y}
    out = Path(out)
    (out / "data").mkdir(parents=True, exist_ok=True)
    if public:  # stills from an earlier local version may show footage we can't share
        for f in (out / "stills").glob("*.jpg"):
            if f.name not in {short(c) + ".jpg" for c in stills}:
                f.unlink()
        for f in (out / "pictures").glob("*.jpg"):
            if f.stem not in shots:
                f.unlink()
    shutil.copytree(WEB, out, dirs_exist_ok=True)
    for f in RESULTS.glob("*/report.html"):  # the intro links to these
        (out / "results").mkdir(exist_ok=True)
        shutil.copy(f, out / "results" / f"{f.parent.name}.html")

    stamp, saved = hashlib.sha256(), set()

    def save(name, value):
        text, f = json.dumps(value, ensure_ascii=False, separators=(",", ":")), out / "data" / name
        stamp.update(text.encode())
        f.parent.mkdir(exist_ok=True)
        f.write_text(text)
        saved.add(f)
    at = {}
    for s, d in details.items():
        for n, i in enumerate(d):
            at[i] = f"{s}-{n // PIECE}"
        for n in range(0, len(d), PIECE):
            save(f"questions/{s}-{n // PIECE}.json", dict(list(d.items())[n:n + PIECE]))
    for r in rows:
        r["file"] = at[r["id"]]
    page, front = (WEB / "index.html").read_text(), welcome(rows)
    tiles = {i: known[i]["still"] for i in re.findall('data-still="([^"]+)"', page) if i in known}
    listed, repeats = (columns([r for r in rows if r["main"] is x]) for x in (True, False))
    for s in sorted({v["d"] for v in clips.values()}):
        save(f"clips/{s}.json", {c: v for c, v in clips.items() if v["d"] == s})
    for c in cols:
        save(f"scopes/{short(c)}.json", ds.collections[c])
    save("origins.json", past.origins)
    save("verifiers.json", past.verifiers)
    save("repeats.json", repeats)
    save("index.json", {"labels": labels, "stamp": stamp.hexdigest()[:12], "names": NAMES, "public": public, "media": {"s": url.rstrip("/") + "/" if url else "media/s/", "o": "media/o/", "r": RECORDS}, "tiles": tiles, "questions": listed})
    for f in (out / "data").rglob("*.json"):  # from an earlier build
        if f not in saved:
            f.unlink()
    for k, v in front.items():
        page = page.replace("{{" + k + "}}", v)
    (out / "index.html").write_text(page)
    ready = sum(f["kind"] is not None for c, f in files.items() if c in used)
    print(f"{len(rows)} questions, {len(used)} clips, {ready} of them ready to play, written to {out}")
    return {(k, f) for x in files.values() for k, f in [(x["kind"], x["file"]), tuple((x["sound"] or ":").split(":", 1))] if k in ("s", "o")}, stills, clips, shots


def pictures(stills, clips, shots, out, jobs=4):
    """A small still for each question's card, a waveform for sound with no picture, and the pictures that are part of questions. Ones already made are kept, except the last, which can change with their question."""
    box = Path(out, "stills")
    box.mkdir(parents=True, exist_ok=True)
    todo = [(c, f) for c, f in sorted(stills.items()) if not (box / f"{short(c)}.jpg").exists()]
    bad = []

    def run(x):
        c, f = x
        dst = box / f"{short(c)}.jpg"
        tmp = box / f"{short(c)}.part.jpg"
        if clips[c].get("aud"):
            how = ["-i", str(f["local"]), "-filter_complex", "aformat=channel_layouts=mono,showwavespic=s=1200x240:colors=white:scale=sqrt", "-frames:v", "1"]
        else:
            how = ["-ss", str(f["local_at"] + 0.35 * clips[c]["len"]), "-i", str(f["local"]), "-frames:v", "1", "-an", "-vf", "scale=400:-2"]
        r = subprocess.run(["nice", "-n", "19", "ffmpeg", "-v", "error", "-nostdin", "-y", "-threads", "2", *how, "-pix_fmt", "yuvj420p", "-q:v", "6", str(tmp)], capture_output=True, text=True)
        if r.returncode or not tmp.exists():
            bad.append(c)
        else:
            tmp.replace(dst)
    with ThreadPoolExecutor(jobs) as pool:
        for n, _ in enumerate(pool.map(run, todo), 1):
            if n % 200 == 0:
                print(f"{n} of {len(todo)} pictures", flush=True)
        list(pool.map(lambda x: picture.cut(*x[1][:3], Path(out, "pictures", f"{x[0]}.jpg"), x[1][3]), sorted(shots.items())))
    print(f"{len(shots)} questions' own pictures made")
    print(f"{len(todo) - len(bad)} pictures made, {len(bad)} failed" + (f", such as {bad[0]}" if bad else ""), flush=True)


def serve(out, allowed, media, originals, port=8770, data=None, who="Local reviewer", more=None):
    """A small local server. Python's own can't send part of a file, which players need for jumping about.
    more(path, posted) can answer requests of its own: it returns something to send as JSON, or None to leave the request to the rest."""
    out, roots, lock = Path(out).resolve(), {"s": media, "o": originals}, threading.Lock()

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def fail(self, code):
            self.send_response(code)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def find(self):
            path = unquote(urlparse(self.path).path).lstrip("/") or "index.html"
            if path.startswith("media/"):
                _, kind, name = (path.split("/", 2) + ["", ""])[:3]
                return Path(roots[kind], name) if (kind, name) in allowed and roots.get(kind) else None
            p = (out / path).resolve()
            return p if p.is_relative_to(out) and p.is_file() else None

        def ours(self):
            """Refuse other websites, whether they point a name at us or send a request from their own page."""
            here = {f"{h}:{port}" for h in ("127.0.0.1", "localhost")}
            return self.headers.get("Host") in here and (self.headers.get("Origin") or "http://" + self.headers["Host"]).removeprefix("http://") in here

        def say(self, value, code=200):
            body = json.dumps(value, ensure_ascii=False).encode()
            self.send_response(code)
            for k, v in (("Content-Type", "application/json"), ("Content-Length", str(len(body))), ("Cache-Control", "no-store")):
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            """Log an issue from the page. The history is read afresh each time, because other tools add to it."""
            size = int(self.headers.get("Content-Length") or 0)
            if more and self.ours() and self.headers.get("Origin") and size <= 20000:
                try:
                    with lock:
                        said = more(urlparse(self.path).path, json.loads(self.rfile.read(size)))
                except (ValueError, KeyError, TypeError) as e:
                    return self.say({"error": str(e)}, 400)
                return self.fail(404) if said is None else self.say(said)
            if not self.ours() or not self.headers.get("Origin") or urlparse(self.path).path != "/issue" or not data or size > 20000:
                self.close_connection = True
                return self.fail(403)
            try:
                r = json.loads(self.rfile.read(size))
                with lock:
                    past = History(data)
                    past.add_issue(r["question"], r["note"], past.person(who))
                self.say({"issues": past.issues(r["question"]), "status": past.status(r["question"])})
            except (ValueError, KeyError, TypeError) as e:
                self.say({"error": str(e)}, 400)

        def do_HEAD(self):
            self.do_GET(False)

        def do_GET(self, body=True):
            if not self.ours():
                return self.fail(403)
            u = urlparse(self.path)
            if more and (said := more(u.path, None)) is not None:
                return self.say(said)
            if u.path == "/issues" and data:
                past, i = History(data), unquote(u.query)
                return self.say({"issues": past.issues(i), "status": past.status(i)})
            p = self.find()
            if not p or not p.is_file():
                return self.fail(404)
            size, a, r = p.stat().st_size, 0, self.headers.get("Range", "")
            b, code = size - 1, 200
            if r.startswith("bytes=") and "," not in r:
                x, _, y = r[6:].partition("-")
                try:
                    a, b = (int(x), min(int(y or b), b)) if x else (max(0, size - int(y)), b)
                except ValueError:
                    return self.fail(400)
                if a > b:
                    return self.fail(416)
                code = 206
            self.send_response(code)
            self.send_header("Content-Type", KINDS.get(p.suffix.lower(), "application/octet-stream"))
            self.send_header("Content-Length", str(b - a + 1))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "no-cache" if p.suffix in (".html", ".js", ".css", ".json") else "max-age=3600")
            if code == 206:
                self.send_header("Content-Range", f"bytes {a}-{b}/{size}")
            self.end_headers()
            if not body:
                return
            try:
                with open(p, "rb") as f:
                    f.seek(a)
                    left = b - a + 1
                    while left and (chunk := f.read(min(left, 1 << 18))):
                        self.wfile.write(chunk)
                        left -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):  # the player jumped somewhere else
                self.close_connection = True

    server = ThreadingHTTPServer(("127.0.0.1", port), H)
    server.daemon_threads = True
    print(f"Open http://127.0.0.1:{port}. Press Ctrl+C to stop.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
