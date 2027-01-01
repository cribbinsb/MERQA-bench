"""Dense crowds, from MOT17 and MOT20: how many people there are, and which way they come and go.

The labels follow every person by hand, frame by frame, so even a crowd of a thousand has an exact answer. Nobody can count that many reliably,
so most answers are estimates, marked by how close they are. data/written/mot-more.json has a few that compare places and times. Some are asked again over hundreds of hours of other datasets' footage.
Run it after the other importers, because it uses their clips.

MOT17-02 and MOT17-05 are left out: their footage came from elsewhere, under terms of its own. The test clips have no public labels.
The datasets are folders of pictures. --videos makes them into the videos that merqa convert expects, and needs ffmpeg.

    python -m merqa.build.mot --root . --videos MOT      # once, in the folder with MOT17 and MOT20
    python -m merqa.build.mot --root . --out data
"""
import argparse
import csv
import subprocess
from collections import Counter, defaultdict
from configparser import ConfigParser
from pathlib import Path

from ..data import read_json, write_json
from . import written
from .common import Out
from .hard import OTHERS

PEOPLE, HALF = (1, 2, 7), 0.5  # walking, on a vehicle, and keeping still
SHOWS = (.1, .25, .4)  # how much of a person has to show for them to count. "Can be made out" could fairly mean any of these, so the answer has to hold for all
SURE = 0.15  # by this much
SIDES = {"L": "left", "R": "right", "T": "top", "B": "bottom"}
CLIPS = {"MOT17-04": "cctv", "MOT17-09": "cctv", "MOT17-10": "general", "MOT17-11": "general", "MOT17-13": "general",
         "MOT20-01": "cctv", "MOT20-02": "cctv", "MOT20-03": "cctv", "MOT20-05": "cctv"}
# How a question over the mix says which recording it means. MOT20-01 and MOT20-02 show the same hall, so those are only asked about together.
WHERE = {"MOT20-05": "One recording looks down on a night-time crowd standing and walking around a small lit-up plinth on open paving.",
         "MOT20-03": "One recording looks down at night on a paved area with a zebra crossing at the top left and a tall pale tower in the middle.",
         "MOT17-04": "One recording looks down at night on a paved shopping street with a white car parked beside red traffic cones."}
AGAIN = {"MOT20-05": ("people", "most", "leave-T", "way-out", "cross-BT"), "MOT20-03": ("people", "most", "leave-T", "change"), "MOT17-04": ("most",)}
HALL = "Two recordings look down the same station hall, with yellow ticket machines on the left and train times on screens at the far end."
WHO = "Count everyone who can be made out, including people who are standing still, sitting or partly hidden. Leave out reflections and pictures of people."
GUESS = "Give your best estimate, as a whole number."
ONCE = "Count each person once. Someone who leaves the picture and comes back may be counted again."
SPAN = "Count people who come into the picture during the footage, not those who are in it at the start."
clock = lambda t: f"{int(t) // 60}:{int(t) % 60:02}"


class Crowd:
    """One recording's people: {number: [(frame, side of the picture they're touching, how much of them shows)]}."""

    def __init__(self, folder):
        ini = ConfigParser()
        ini.read(folder / "seqinfo.ini")
        s = ini["Sequence"]
        self.fps, self.frames, w, h = float(s["frameRate"]), int(s["seqLength"]), int(s["imWidth"]), int(s["imHeight"])
        self.long, self.people = round(self.frames / self.fps, 2), defaultdict(list)
        for f, i, x, y, bw, bh, _, kind, shows in csv.reader(open(folder / "gt/gt.txt")):
            x, y, bw, bh = map(float, (x, y, bw, bh))
            if int(kind) in PEOPLE:
                touching = "".join(k for k, on in (("L", x <= .01 * w), ("R", x + bw >= .99 * w), ("T", y <= .01 * h), ("B", y + bh >= .99 * h)) if on)
                self.people[int(i)].append((int(f), touching, float(shows)))
        for v in self.people.values():
            v.sort()

    def seen(self, shows, s=0, e=None):
        """Who can be made out for half a second between two times."""
        a, b = s * self.fps, (e or self.long) * self.fps
        need = HALF * self.fps
        return {i for i, v in self.people.items() if sum(x[2] >= shows and a < x[0] <= b for x in v) >= need}

    def view(self, shows):
        """How many can be made out in each frame."""
        n = Counter(f for v in self.people.values() for f, _, y in v if y >= shows)
        return [n[f] for f in range(1, self.frames + 1)]

    def edge(self, side, last):
        """(at least, at most) this many come in by a side of the picture, or leave by it. Some do it at a corner."""
        got = self.ends(last)
        return sum(v == side for v in got.values()), sum(side in v for v in got.values())

    def ends(self, last):
        who, out = self.seen(.25), {}
        for i in who:
            f, touching, _ = self.people[i][-1 if last else 0]
            if touching and (f < self.frames - 1 if last else f > 2):
                out[i] = touching
        return out


def close(*n):
    """The middle one of three ways to count, if they're all near enough to it."""
    lo, mid, hi = sorted(n)
    return round(mid) if mid and hi - mid <= SURE * mid and mid - lo <= SURE * mid else None


def movies(root, out):
    for name in CLIPS:
        d = root / name[:5] / "train" / name
        ini = ConfigParser()
        ini.read(d / "seqinfo.ini")
        out.mkdir(parents=True, exist_ok=True)
        if (out / f"{name}.mp4").exists():
            continue
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-framerate", ini["Sequence"]["frameRate"], "-i", str(d / "img1/%06d.jpg"), "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
                        "-c:v", "libx264", "-preset", "medium", "-crf", "12", "-pix_fmt", "yuv420p", "-f", "mp4", str(out / f"{name}.part")], check=True)
        (out / f"{name}.part").rename(out / f"{name}.mp4")


def questions(name, c):
    """(key, type, question, rule, steps, answer) for one recording. A key that comes up again over the mix is in AGAIN."""
    out, fixed = [], CLIPS[name] == "cctv"
    views = [c.view(x) for x in SHOWS]
    at = lambda t: close(*(v[min(c.frames, round(t * c.fps) + 1) - 1] for v in views))
    mean = lambda v, s, e: sum(v[int(s * c.fps):int(e * c.fps)]) / (int(e * c.fps) - int(s * c.fps))
    guess = lambda key, text, rule, steps, n, scope=None: n and n >= 20 and out.append((key, "estimate", text, f"{rule} {GUESS}", steps, {"value": n}, scope))
    guess("people", "About how many different people are seen?", f"{WHO} {ONCE}", ["find", "follow", "count"], close(*(len(c.seen(x)) for x in SHOWS)))
    if c.long > 90:
        for s in (10, 50):
            guess(f"people-{s}", "About how many different people are seen?", f"{WHO} {ONCE}", ["find", "follow", "count"], close(*(len(c.seen(x, s, s + 30)) for x in SHOWS)), (s, s + 30))
    guess("most", "About how many people are in view at once when it's busiest?", WHO, ["find", "count", "compare"], close(*map(max, views)))
    for t in ((25, 65) if c.long > 90 else (10,)) if fixed else ():
        guess(f"at-{t}", f"About how many people are in view at {clock(t)}?", WHO, ["find", "count"], at(t))
    if not fixed:
        return out
    first, last = [mean(v, 0, 2) for v in views], [mean(v, c.long - 2, c.long) for v in views]
    if min(last) > max(first):
        guess("change", "About how many more people are in view at the end than at the start?", WHO, ["count", "count", "compare"], close(*(b - a for a, b in zip(first, last))))
    if abs(last[1] / first[1] - 1) > .25:
        out.append(("grows", "yes_no", "Are more people in view at the end than at the start?", WHO, ["count", "count", "compare"], {"value": "yes" if last[1] > first[1] else "no"}, None))
    for gone, key, way, text in ((False, "arrive", "way-in", "come into the picture from"), (True, "leave", "way-out", "leave the picture by")):
        n = {k: c.edge(k, gone) for k in SIDES}
        for k, (lo, hi) in n.items():
            guess(f"{key}-{k}", f"About how many people {text} the {SIDES[k]}?", f"{ONCE}{'' if gone else ' ' + SPAN} Go by the edge of the picture that they cross.", ["find", "follow", "count"], close(lo, (lo + hi) / 2, hi))
        top = max(n, key=lambda k: n[k][0])
        if n[top][0] >= max(20, 1.3 * max(v[1] for k, v in n.items() if k != top)):
            out.append((way, "choice", f"Which side do most people {text}?", f"Go by the edge of the picture that they cross.{'' if gone else ' ' + SPAN}", ["find", "follow", "compare"],
                        {"value": "ABCD"[list(SIDES).index(top)], "options": {a: f"The {s}" for a, s in zip("ABCD", SIDES.values())}}, None))
    came, went = c.ends(False), c.ends(True)
    for a in SIDES:
        for b in SIDES:
            both = [(came[i], went[i]) for i in came.keys() & went.keys()]
            lo, hi = sum(x == a and y == b for x, y in both), sum(a in x and b in y for x, y in both)
            if a != b:
                guess(f"cross-{a}{b}", f"About how many people come in from the {SIDES[a]} of the picture and later leave by the {SIDES[b]}?", f"{SPAN} Go by the edges of the picture that they cross.", ["find", "follow", "follow", "count"], close(lo, (lo + hi) / 2, hi))
    if c.long > 90:
        q = int(c.long // 4)
        load = [sorted(mean(v, k * q, k * q + q) for k in range(4))[-2:] for v in views]
        best = {max(range(4), key=lambda k: mean(v, k * q, k * q + q)) for v in views}
        if len(best) == 1 and all(b >= 1.12 * a for a, b in load):
            out.append(("busiest", "choice", "During which part are the most people in view, on average?", WHO, ["count", "compare"],
                        {"value": "ABCD"[best.pop()], "options": {x: f"From {clock(k * q)} to {clock(k * q + q)}" for k, x in enumerate("ABCD")}}, None))
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True, type=Path)
    p.add_argument("--videos", type=Path)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    if a.videos:
        return movies(a.root, a.videos)
    crowds = {n: Crowd(a.root / n[:5] / "train" / n) for n in CLIPS}
    cid = lambda n: n.lower()
    clips = [{"id": cid(n), "dataset": "mot", "category": CLIPS[n], "group": {"MOT20-01": "mot20-hall", "MOT20-02": "mot20-hall", "MOT20-03": "mot20-square", "MOT20-05": "mot20-square"}.get(n, cid(n)), "camera": n,
              "video": {"file": f"MOT/{n}.mp4", "page": f"https://motchallenge.net/data/{n[:5]}/", "licence": "CC BY-NC-SA 3.0"},
              "part": {"start": 0, "end": c.long}, "start_utc": None, "has_audio": False} for n, c in crowds.items()]
    more = [x for s in OTHERS if s != "mot" for x in read_json(Path(a.out) / f"sources/{s}/clips.json")]
    out = Out("mot", clips + more, a.out)
    out.ds.collections["mot-mix"] = sorted(c["id"] for c in clips + more)
    made, prov = Counter(), {"route": "generated", "complete": "source"}

    def add(key, kind, text, rule, steps, ans, scope, group, category, **extra):
        q = {"id": key, "type": kind, "category": category, "question": text, "rule": rule, "scope": scope, "use": ["video"],
             "taxonomy": {"needs": ["image", "motion"] if "follow" in steps else ["image"], "combine": False, "steps": steps}, **extra}
        ans = dict(ans)
        if "options" in ans:
            q["options"] = ans.pop("options")
        made[kind, "mix" if "collection" in scope[0] else "own"] += out.add(q, {**ans, "group": group, "provenance": dict(prov)})

    group = {c["camera"]: c["group"] for c in clips}
    mix = [{"collection": "mot-mix"}]
    for n, c in crowds.items():
        for key, kind, text, rule, steps, ans, span in questions(n, c):
            name = f"{cid(n).removeprefix('mot')}-{key}"
            add(name, kind, text, rule, steps, ans, [{"clip": cid(n), **({"start": span[0], "end": span[1]} if span else {})}], group[n], CLIPS[n])
            if key in AGAIN.get(n, ()):
                add(f"mix-{name}", kind, f"{WHERE[n]} In that recording, {text[0].lower()}{text[1:]}", rule, ["find", *steps], ans, mix, group[n], CLIPS[n], nest=f"mot-{name}")
    # The hall, over both of its recordings
    hall = close(*(max(max(crowds[n].view(x)) for n in ("MOT20-01", "MOT20-02")) for x in SHOWS))
    if hall:
        add("mix-hall-most", "estimate", f"{HALL} About how many people are in view at once when it's busiest, in either of them?", f"{WHO} {GUESS}", ["find", "find", "count", "compare"], {"value": hall}, mix, "mot20-hall", "cctv")
    written.add(out, written.read(a.out, "mot"))
    out.save()
    write_json(Path(a.out, "sources/mot/clips.json"), clips)  # the others belong to their own sources
    print(dict(made), f"mix: {sum(out.ds.duration(c) for c in out.ds.collections['mot-mix']) / 3600:.0f} hours")
    for q in out.ds.questions.values():
        v = out.ds.answers[q["id"]]["value"]
        print(f"  {q['id']}: {q['question']} -> {q['options'][v] if 'options' in q else v}")


if __name__ == "__main__":
    main()
