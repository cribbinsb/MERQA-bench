"""Makes the footage for the camera fault questions: real recordings, with faults that we put in.

data/written/camera_health-faults.json says what goes wrong, on which camera and when, in local time. "plan" turns that into one recipe per file,
in data/written/camera_health-files.json, and "make" makes one file from its recipe. The recipe is exact, so the kind, camera, start and end of
every fault are known.

A group is an hour of MEVA's cameras. Files without a fault are made in just the same way, nearly as many as have one, and under the same kind
of name, so that the making itself gives nothing away. Everything else in a group is MEVA's own footage, as it is.

"views" cuts a camera's picture down to [width, x, y] of the original, which leaves room to turn it. It has that view in all of its group's files.
"in" and "out" are the seconds a fault takes to come and go. One without an "end" stays.

Needs ffmpeg, numpy and OpenCV, which nothing else here does.

    python merqa/build/camera_health_footage.py plan DATA_FOLDER STANDARD_FOOTAGE
    python merqa/build/camera_health_footage.py make RECIPE.json ORIGINALS_FOLDER OUT_FILE
"""
import hashlib
import json
import random
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

FPS = 30


def strength(f, t):
    """How far a fault has come in, 0 to 1."""
    if not f["start"] <= t < f["end"]:
        return 0.0
    a = min(1, (t - f["start"]) / f["in"]) if f.get("in") else 1
    b = min(1, (f["end"] - t) / f["out"]) if f.get("out") else 1
    x = min(a, b)
    return x * x * (3 - 2 * x)


class Maker:
    def __init__(self, job, folder=None):
        import cv2
        import numpy as np
        self.cv, self.np, self.job, self.folder = cv2, np, job, folder
        self.w, self.h = job["size"]
        self.faults = [{**f, "rng": np.random.default_rng(f["look"])} for f in job["faults"]]
        self.noise = np.random.default_rng(job["seed"]).normal(0, 1.6, (self.h + 64, self.w + 64)).astype(np.float32)
        self.pick = np.random.default_rng(job["seed"] + 1)
        self.held, self.next = {}, {}

    def field(self, rng, scale, octaves=3):
        """Smooth random blotches, from 0 to 1."""
        np, out = self.np, 0
        for k in range(octaves):
            s = scale / 2 ** k
            g = rng.random((int(self.h / s) + 3, int(self.w / s) + 3)).astype(np.float32)
            out = out + self.cv.resize(g, (self.w, self.h), interpolation=self.cv.INTER_CUBIC) / 2 ** k
        return (out - out.min()) / (out.max() - out.min())

    def spots(self, f):
        """Round spots of many sizes: for each, where it is, how far each point is inside its edge (0 to 1), and when it comes."""
        np, rng, out = self.np, f["rng"], []
        x0, y0, sx, sy = f.get("at", [0.5, 0.5, 0.35, 0.35])
        for _ in range(f["n"]):
            r = float(f["size"] * rng.lognormal(0, 0.45))
            cx, cy, e = self.w * (x0 + sx * rng.normal()), self.h * (y0 + sy * rng.normal()), rng.uniform(0.75, 1.3)
            when, (a, b), (c, d) = float(rng.random()) * 0.7, *((max(0, int(m - 1.4 * r)), max(0, min(n, int(m + 1.4 * r) + 1))) for m, n in ((cy, self.h), (cx, self.w)))
            if a < b and c < d:
                yy, xx = np.mgrid[a:b, c:d].astype(np.float32)
                out.append(((slice(a, b), slice(c, d)), 1 - np.sqrt(((xx - cx) * e) ** 2 + ((yy - cy) / e) ** 2) / r, when))
        return out

    def noisy(self, colour):
        """Eight copies of a still picture with a little noise, as a camera's own picture has."""
        np, out = self.np, []
        for _ in range(8):
            x = colour.astype(np.float32).copy()
            i, j = self.pick.integers(0, 64, 2)
            x[..., 0] += self.noise[i:i + self.h, j:j + self.w]
            out.append(np.clip(x, 0, 255).astype(np.uint8))
        return out

    def mix(self, im, mask, over):
        """Put one picture over another where the mask is."""
        m = mask.astype(self.np.float32)
        return self.cv.blendLinear(over, self.np.ascontiguousarray(im), m, 1 - m)

    def cover(self, f, im, s, t):
        """Something held or hung in front of the lens: out of focus, and sliding in from one side."""
        np, cv = self.np, self.cv
        side, amount, soft = f["side"], f["amount"], f.get("soft", 60)
        size = self.w if side in ("left", "right") else self.h
        if "tex" not in f:
            y0, u, v = f.get("colour", [34, 126, 131])
            tex = np.zeros((self.h, self.w, 3), np.float32)
            tex[..., 0], tex[..., 1], tex[..., 2] = y0 * (0.6 + 0.8 * self.field(f["rng"], 260, 2)), u, v
            f["tex"] = self.noisy(tex)
            edge = cv.resize(f["rng"].random((1, 9)).astype(np.float32) - 0.5, (self.w, 1), interpolation=cv.INTER_CUBIC)[0]
            yy, xx = np.mgrid[0:self.h, 0:self.w]
            along, depth = {"left": (yy, xx), "right": (yy, self.w - 1 - xx), "top": (xx, yy), "bottom": (xx, self.h - 1 - yy)}[side]
            f["depth"] = (depth - edge[along] * size * f.get("ragged", 0.25) * (amount < 1)).astype(np.float32)
        wob = 2.5 * np.sin(t * 0.9) + 1.5 * np.sin(t * 2.3)
        reach = s * (amount * size + (2 * soft if amount >= 1 else 0)) + wob * (s > 0.99)
        return self.mix(im, np.clip((reach - f["depth"]) / soft + 0.5, 0, 1), f["tex"][int(t * FPS) % 8])

    def grown(self, f, s, soft):
        """How much of the picture the spots hide so far. They come one after another, and each grows."""
        np = self.np
        if s >= 1 and "whole" in f:
            return f["whole"]
        m = np.zeros((self.h, self.w), np.float32)
        for at, inside, when in f["spots"]:
            if s > when:
                m[at] = np.maximum(m[at], inside - 1 + min(1, (s - when) / 0.3))
        out = np.clip(m / soft, 0, 1) * f.get("solid", 0.97)
        if s >= 1:
            f["whole"] = out
        return out

    def spray(self, f, im, s, t):
        np = self.np
        if "spots" not in f:
            f["spots"] = self.spots(f)
            tex = np.zeros((self.h, self.w, 3), np.float32) + np.array(f["colour"], np.float32)
            tex[..., 0] += 14 * (self.field(f["rng"], 90) - 0.5)
            f["tex"] = self.noisy(tex)
        return self.mix(im, self.grown(f, s, f.get("soft", 0.25)), f["tex"][int(t * FPS) % 8])

    def water(self, f, im, s, t):
        """Drops on the lens: each blurs, brightens and bends what's behind it."""
        np, cv = self.np, self.cv
        if "spots" not in f:
            f["spots"] = self.spots(f)
            whole = np.zeros((self.h, self.w), np.float32)
            for at, inside, _ in f["spots"]:
                whole[at] = np.maximum(whole[at], inside)
            gy, gx = np.gradient(cv.GaussianBlur(whole, (0, 0), 5))
            yy, xx = np.mgrid[0:self.h, 0:self.w].astype(np.float32)
            f["map"] = cv.convertMaps((xx + gx * 1800).astype(np.float32), (yy + gy * 1800).astype(np.float32), cv.CV_16SC2)
        small = cv.resize(im, (self.w // 4, self.h // 4), interpolation=cv.INTER_AREA)
        behind = cv.resize(cv.GaussianBlur(small, (0, 0), f.get("blur", 3)), (self.w, self.h))
        behind = cv.add(cv.remap(behind, *f["map"], cv.INTER_LINEAR, borderMode=cv.BORDER_REFLECT), (16, 0, 0, 0))
        return self.mix(im, self.grown(f, s, 0.2), behind)

    def blur(self, f, im, s, t):
        g = f["amount"] * s
        if g < 0.3:
            return im
        if g < 4:
            return self.cv.GaussianBlur(im, (0, 0), g)
        small = self.cv.resize(im, (self.w // 2, self.h // 2), interpolation=self.cv.INTER_AREA)
        return self.cv.resize(self.cv.GaussianBlur(small, (0, 0), g / 2), (self.w, self.h))

    def washed(self, f, im, s, t):
        """Far too bright, with the colours nearly gone."""
        np, k, x = self.np, f["amount"] * s, self.np.arange(256, dtype=self.np.float32)
        light, colour = np.clip(x * (1 + 0.9 * k) + 95 * k, 0, 235), 128 + (x - 128) * (1 - 0.55 * k)
        return self.cv.LUT(im, np.stack([light, colour, colour], 1).round().astype(np.uint8).reshape(256, 1, 3))

    def flip(self, f, im, s, t):
        return self.cv.flip(im, {"upside": -1, "mirror": 1}[f["way"]])

    def lost(self, f, im, s, t):
        out = self.np.empty_like(im)
        out[:] = {"black": (16, 128, 128), "blue": (41, 240, 110), "grey": (110, 128, 128)}[f["way"]]
        if f["way"] == "blue":
            self.cv.putText(out, "NO SIGNAL", (self.w // 2 - 190, self.h // 2 + 20), self.cv.FONT_HERSHEY_SIMPLEX, 2.2, (235, 128, 128), 5, self.cv.LINE_AA)
        return out

    def turned(self, t):
        """Where the camera points: x, y in pixels of the original and degrees, from being knocked or turned."""
        np, x = self.np, [0.0, 0.0, 0.0]
        for f in self.faults:
            if f["kind"] != "move" or t < f["start"]:
                continue
            dt = t - f["start"]
            if f.get("in", 0) >= 5:
                s = strength({**f, "end": 1e9}, t)  # a slow turn
            else:
                s = 1 - float(np.exp(-dt * 5) * np.cos(dt * 17))  # a knock: it swings, then settles
            if t >= f["end"]:  # put back by hand, in a few seconds
                u = min(1, (t - f["end"]) / f.get("back", 4))
                s *= 1 - u * u * (3 - 2 * u)
            x = [a + s * b for a, b in zip(x, f["by"])]
        return x

    def aim(self, full, t):
        """Cut this camera's view out of the full picture."""
        np, cv = self.np, self.cv
        w, cx, cy = self.job["view"]
        dx, dy, rot = self.turned(t)
        k, a = w / self.w, np.deg2rad(rot)
        c, s = np.cos(a) * k, np.sin(a) * k
        m = np.array([[c, -s, cx + dx - c * self.w / 2 + s * self.h / 2], [s, c, cy + dy - s * self.w / 2 - c * self.h / 2]], np.float64)
        return cv.warpAffine(full, m, (self.w, self.h), flags=cv.INTER_LANCZOS4 | cv.WARP_INVERSE_MAP, borderMode=cv.BORDER_REPLICATE)

    def stamp(self, im, t):
        """A clock in the corner, as many cameras write."""
        out, stopped = self.job["clock"][:2]
        for f in self.faults:
            if f["kind"] == "clock" and f["start"] <= t < f["end"]:
                out, stopped = f.get("out_by", 0), f.get("stopped")
        at = stopped if stopped is not None else t + out
        text = (datetime.fromisoformat(self.job["local"]) + timedelta(seconds=at)).strftime("%Y-%m-%d %H:%M:%S")
        im = im.copy()
        for colour, thick in (((16, 128, 128), 5), ((235, 128, 128), 2)):
            self.cv.putText(im, text, (24, 44), self.cv.FONT_HERSHEY_SIMPLEX, 0.95, colour, thick, self.cv.LINE_AA)
        return im

    def before(self, still):
        """The picture a freeze began with, when that was in the recording before this one."""
        im = next(read(self.folder / still["file"], self.job["full"] if self.job.get("view") else self.job["size"], bool(self.job.get("view")), still["at"]))
        t = still["at"] - still["earlier"]
        im = self.aim(im, t) if self.job.get("view") else im
        return self.stamp(im, t) if self.job.get("clock") else im

    def frame(self, full, t, other=None):
        """One picture. What happens at the lens comes before the clock is written, and what happens to the signal after it."""
        im = self.aim(full, t) if self.job.get("view") else full
        for f in self.faults:
            s = strength(f, t)
            if s > 0 and f["kind"] in ("cover", "spray", "water", "blur", "washed", "flip"):
                im = getattr(self, f["kind"])(f, im, s, t)
        if self.job.get("clock"):
            im = self.stamp(im, t)
        for i, f in enumerate(self.faults):
            if not f["start"] <= t < f["end"]:
                continue
            if f["kind"] == "swap":
                im = other
            elif f["kind"] == "lost":
                im = self.lost(f, im, 1, t)
            elif f["kind"] == "frozen":
                if i not in self.held:
                    self.held[i] = self.before(f["still"]) if f.get("still") else im
                im = self.held[i]
            elif f["kind"] == "drop":  # a new picture only now and then
                if t >= self.next.get(i, -1):
                    self.held[i], self.next[i] = im, t + float(self.pick.uniform(0.6, 1.4)) * f["every"]
                im = self.held[i]
        return im


def read(path, size, full, start=0):
    """Pictures as height x width x (brightness and two colours)."""
    import numpy as np
    w, h = size
    vf = ("" if full else f"scale={w}:{h}:flags=lanczos,") + "format=yuv444p"
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", "-threads", "3", *(["-ss", str(start)] if start else []), "-i", str(path), "-map", "0:v:0", "-vf", vf, "-fps_mode", "passthrough", "-f", "rawvideo", "-"], stdout=subprocess.PIPE, bufsize=1 << 24)
    while len(b := p.stdout.read(w * h * 3)) == w * h * 3:
        yield np.ascontiguousarray(np.frombuffer(b, np.uint8).reshape(3, h, w).transpose(1, 2, 0))
    if p.wait():
        raise RuntimeError(f"couldn't read {path}")


def make(job, folder, out):
    folder, out = Path(folder), Path(out)
    m = Maker(job, folder)
    out.parent.mkdir(parents=True, exist_ok=True)
    main = read(folder / job["file"], job["full"] if job.get("view") else job["size"], bool(job.get("view")))
    other = read(folder / job["other"], job["size"], False) if job.get("other") else None
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "rawvideo", "-pix_fmt", "yuv444p", "-s", "{}x{}".format(*job["size"]), "-r", str(FPS), "-i", "-", "-vf", "format=yuv420p", "-c:v", "libsvtav1", "-preset", "6", "-crf", "32",
                            "-svtav1-params", "lp=4", "-g", str(5 * FPS), "-map_metadata", "-1", "-video_track_timescale", "90000", "-movflags", "+faststart", "-f", "mp4", str(out) + ".part"], stdin=subprocess.PIPE)
    n = 0
    for im in main:
        second = next(other, None) if other else None
        enc.stdin.write(m.frame(im, n / FPS, im if second is None else second).transpose(2, 0, 1).tobytes())
        n += 1
        if job.get("frames") and n >= job["frames"]:
            break
    enc.stdin.close()
    if enc.wait():
        raise RuntimeError("couldn't write " + out.name)
    short = job.get("pad", 0) - Path(str(out) + ".part").stat().st_size
    if short > 8:  # a black or frozen picture makes a small file, so fill it up with an empty box, which players skip
        with open(str(out) + ".part", "ab") as h:
            h.write(short.to_bytes(4, "big") + b"free" + bytes(short - 8))
    Path(str(out) + ".part").replace(out)
    return n


def sheet(data):
    """Each group's clips, from MEVA's own list, with when they start in local time."""
    clips = json.loads(Path(data, "sources/meva/clips.json").read_text())
    for c in clips:
        c["at"] = datetime.fromisoformat(c["start_utc"]).astimezone(ZoneInfo(c["timezone"])).replace(tzinfo=None)
    out = {}
    for name, g in json.loads(Path(data, "written/camera_health-faults.json").read_text())["groups"].items():
        hours, day = [g["hour"]] if isinstance(g["hour"], str) else g["hour"], lambda c: c["at"].isoformat()
        out[name] = g, sorted((c for c in clips if c["camera"] in g["cameras"] and day(c)[:13] in hours and g.get("from", "") <= day(c)[11:16] <= g.get("to", "99")), key=lambda c: (c["camera"], c["at"]))
    return out


def plan(data, standard):
    """One recipe for every file to make."""
    jobs, look = [], 0
    for name, (g, clips) in sheet(data).items():
        todo = {c["id"]: [] for c in clips if g.get("clock") or c["camera"] in g["views"]}
        bad, other = set(), {}
        for f in g["faults"]:
            look += 1
            for cam, partner in [(f["camera"], f.get("with")), (f.get("with"), f["camera"])]:
                mine, before = [c for c in clips if c["camera"] == cam], None
                for c in mine:
                    rel = lambda t: round((datetime.fromisoformat(f"{c['at'].date()}T{t}") - c["at"]).total_seconds(), 2)
                    start, end = rel(f["start"]), rel(f["end"]) if "end" in f else 1e9
                    if start >= c["part"]["end"] or end + (5 if f["kind"] == "move" else 0) <= 0:
                        continue
                    x = {**{k: v for k, v in f.items() if k not in ("camera", "with")}, "start": start, "end": end, "look": look}
                    if "stopped" in f:
                        x["stopped"] = rel(f["stopped"])
                    if f["kind"] == "frozen" and start < 0:
                        gap = (c["at"] - before["at"]).total_seconds()
                        x["still"] = {"file": Path(before["video"]["file"]).name, "at": round(start + gap, 2), "earlier": gap}
                    if partner:
                        other[c["id"]] = min((d for d in clips if d["camera"] == partner), key=lambda d: abs(d["at"] - c["at"]))
                        if abs(other[c["id"]]["at"] - c["at"]) > timedelta(seconds=30):
                            raise SystemExit(f"{c['id']}: nothing to swap with")
                    todo.setdefault(c["id"], []).append(x)
                    bad.add(c["id"])
                    before = before if f["kind"] == "frozen" and start < 0 else c
        rng, ids = random.Random(f"camera health {name}"), [c["id"] for c in clips if c["id"] not in todo]
        for i in rng.sample(ids, min(len(ids), g.get("healthy", max(0, int(1.7 * len(bad)) - len(todo))))):
            todo[i] = []
        for c in clips:
            if c["id"] not in todo:
                continue
            key, file = f"{name}|{c['id']}", Path(c["video"]["file"])
            note = json.loads(Path(standard, file.with_suffix(".mp4.json")).read_text())
            w, h = (1920, 1072 if note["size"][1] == 714 else 1080) if note["size"][0] == 1280 else (1072, 1920)
            jobs.append({"name": hashlib.sha1(key.encode()).hexdigest()[:12], "group": name, "src": c["id"], "file": file.name, "seed": int(hashlib.sha1(key.encode()).hexdigest()[12:19], 16), "full": [w, h], "size": note["size"], "local": c["at"].isoformat(),
                         **({"view": g["views"][c["camera"]]} if c["camera"] in g["views"] else {}), **({"clock": [0, None]} if g.get("clock") else {}), **({"other": Path(other[c["id"]]["video"]["file"]).name} if c["id"] in other else {}),
                         "pad": int(note["bytes"] * random.Random(key).uniform(0.85, 1.1)) if todo[c["id"]] else 0, "faults": todo[c["id"]]})
    return sorted(jobs, key=lambda j: j["name"])


if __name__ == "__main__":
    if sys.argv[1] == "plan":
        jobs, f = plan(sys.argv[2], sys.argv[3]), Path(sys.argv[2], "written/camera_health-files.json")
        old = {j["name"]: j for j in json.loads(f.read_text())} if f.exists() else {}
        for j in jobs:  # a file whose recipe hasn't changed keeps its size and checksum. Encoding again gives other ones
            if (o := old.get(j["name"])) and all(o.get(k) == v for k, v in j.items()):
                j |= {k: o[k] for k in ("bytes", "sha256") if k in o}
        f.write_text("[\n" + ",\n".join(json.dumps(j) for j in jobs) + "\n]\n")
        print(len(jobs), "files,", sum(bool(j["faults"]) for j in jobs), "with a fault")
    else:
        print(make(json.loads(Path(sys.argv[2]).read_text()), sys.argv[3], sys.argv[4]), "pictures")
