"""Questions about camera faults, such as a covered lens or a frozen picture, in MEVA footage that we put the faults into.

camera_health_footage.py makes the footage. This works out each answer from the same recipes, so no time is written down twice:

    data/written/camera_health-faults.json   what goes wrong, on which camera and when
    data/written/camera_health-files.json    the recipe, size and checksum of each file made
    data/written/camera_health.json          the questions and the alert rules

A question names its group of cameras, and maybe some of the cameras ("cameras") and a part of the time ("from", "to"). "faults" lists the ones
it's about, as "G341 move", with a number after it if that camera has the same fault more than once. "part" says which part of a fault to find:
"start", "end" or all of it. The answer to a duration is worked out from its fault, and so is the count of "faulty_at", a time of day.
"missed" marks a question about what a faulty camera didn't show.

MEVA's own faults are listed under "real", as a list of [MEVA clip, start, end]. A reworded question keeps its old "id".

An alert can have "limit", the seconds a fault has to last before the rule is met, or "after", the same for single faults.

    python -m merqa.build.camera_health --out data
"""
import argparse
import hashlib
from datetime import datetime, timedelta
from pathlib import Path

from ..data import read_json, write_json
from .alerts import ONCE
from .camera_health_footage import sheet
from .common import LETTERS, Out, rng_for

FOLDER, PAGE = "CameraHealth/videos", "https://mevadata.org/"
OURS = "https://huggingface.co/datasets/MERQA-bench/footage/resolve/main"
STEPS = {"find_all": ["find"], "find_one": ["find"], "find_first": ["find", "order"], "find_last": ["find", "order"], "count": ["find", "count"], "yes_no": ["find"], "duration": ["find", "order"], "short_answer": ["find", "describe"],
         "list": ["find", "find", "describe"], "choice": ["find", "describe"], "choose_all": ["find", "find", "describe"], "read_text": ["find"], "alert": ["find"]}


class Group:
    def __init__(self, name, spec, clips, made, real):
        self.name, self.spec, self.clips = name, spec, []
        files = {j["src"]: j for j in made if j["group"] == name}
        for c in clips:
            at = c.pop("at")
            if j := files.get(c["id"]):
                c = {**c, "id": f"camera_health-{j['name']}", "dataset": "camera_health",
                     "video": {"file": f"{FOLDER}/{j['name']}.mp4", "url": f"{OURS}/{FOLDER}/{j['name']}.mp4", "page": PAGE, "bytes": j["bytes"], "sha256": j["sha256"], "licence": "CC-BY-4.0"}}
            self.clips.append({**c, "at": at})
        ours = {k: f"camera_health-{j['name']}" for k, j in files.items()}  # some of them went through our program, unchanged
        self.real = {k: [[ours.get(i, i), s, e] for i, s, e in v] for k, v in real.items()}
        self.faults = {}
        for f in spec["faults"]:
            key = f"{f['camera']} {f['kind']}"
            n = sum(k.split(" ")[:2] == key.split(" ") for k in self.faults)
            self.faults[f"{key} {n + 1}" if n else key] = f

    def when(self, text):
        """A time of day, on the day of this group."""
        return datetime.fromisoformat(f"{self.clips[0]['at'].date()}T{text}")

    def last(self, f):
        """A fault without an end stays until the camera's recordings stop."""
        return self.when(f["end"]) if "end" in f else max(c["at"] + timedelta(seconds=c["part"]["end"]) for c in self.clips if c["camera"] == f["camera"])

    def views(self, key, part, scope):
        """Where a fault, or its start or end, can be seen."""
        if key in self.real:
            return [{"clip": i, "start": s, "end": min(e, s + 3) if part == "start" else e} for i, s, e in self.real[key][:1 if part == "start" else None]]
        f = self.faults[key]
        start, end = self.when(f["start"]), self.last(f)
        if part == "start":
            end = start + timedelta(seconds=max(2, f.get("in", 0)))
        elif part == "end":
            start, end = end - timedelta(seconds=max(1, f.get("out", 0))), end + timedelta(seconds=4 if f["kind"] == "move" else 1)
        out = []
        for c in self.clips:
            s, e = (max(0, (start - c["at"]).total_seconds()), min(c["part"]["end"], (end - c["at"]).total_seconds()))
            if c["camera"] in (f["camera"], f.get("with")) and c["id"] in scope and e - s >= 0.5:
                out.append({"clip": c["id"], "start": round(s, 2), "end": round(e, 2)})
        return out

    def seconds(self, key):
        f = self.faults[key]
        return (self.last(f) - self.when(f["start"])).total_seconds(), f.get("in", 0) + f.get("out", 0)

    def faulty(self, t, cameras):
        return {c for f in self.faults.values() for c in (f["camera"], f.get("with")) if c in cameras and self.when(f["start"]) <= self.when(t) < self.last(f)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    data, d = Path(a.out), read_json(Path(a.out, "written/camera_health.json"))
    made = read_json(data / "written/camera_health-files.json")
    groups = {n: Group(n, g, c, made, d["real"].get(n, {})) for n, (g, c) in ((n, (g, [dict(c) for c in c])) for n, (g, c) in sheet(data).items())}
    clips = {c["id"]: {k: v for k, v in c.items() if k != "at"} for g in groups.values() for c in g.clips}
    out, used = Out("camera_health", clips.values(), a.out), set()
    for x in d["questions"]:
        g = groups[x["group"]]
        cams, kind = [c for p in x.get("cameras", ["all"]) for c in d["places"].get(p, [p] if p != "all" else g.spec["cameras"])], x["type"]
        mine = [c for c in g.clips if c["camera"] in cams and x.get("from", "") <= c["at"].strftime("%H:%M") < x.get("to", "99")]
        ids = [c["id"] for c in mine]
        if not ids:
            raise SystemExit(f"{x['q']}: no footage")
        name = f"camera_health-{x['group']}"
        if len(ids) == len(g.clips):
            out.ds.collections[name] = ids
            scope = [{"collection": name}]
        else:
            scope = [{"clip": i} for i in ids]
        events = [v for k in x.get("faults", []) if (v := g.views(k, x.get("part"), set(ids)))]
        if len(events) < len(x.get("faults", [])):
            raise SystemExit(f"{x['q']}: a fault isn't in its footage")
        rule = " ".join([x.get("rule", ""), *(d["rules"][r] for r in x.get("say", []))]).strip()
        ans = {"events": events, "ignore": [], "group": name, "provenance": {"route": "written", "complete": "source", "origin": "alerts-camera_health" if kind == "alert" else "camera_health", **({"checked": x["checked"]} if x.get("checked") else {})}}
        for k in x.get("ignore", []):
            ans["ignore"] += g.views(k, None, set(ids))
        if kind == "alert":
            limit, kept = x.get("limit", 0), []
            for k in x["faults"]:
                v, f, left = sorted(g.views(k, None, set(ids)), key=lambda v: clips[v["clip"]]["start_utc"]), g.faults.get(k, {}), limit
                left += 0 if limit else x.get("after", {}).get(k, 0.13 * f.get("in", 0))  # one that comes on slowly can be seen once it's an eighth of the way
                for w in v:  # the moment the limit is reached, and then the rest of the fault counts neither way
                    if left is not None and left <= w["end"] - w["start"]:
                        kept.append([{**w, "met": round(w["start"] + left, 2)}])
                        left = None
                    elif left is None:
                        ans["ignore"].append(w)
                    else:
                        left -= w["end"] - w["start"]
                if left is not None:
                    raise SystemExit(f"{x['q']}: {k} never lasts that long")
            ans["events"], rule = kept, f"{rule} {ONCE}".strip()
        q = {"id": x.get("id") or hashlib.sha1(f"{x['q']}|{x['group']}|{cams}|{x.get('from')}|{x.get('to')}".encode()).hexdigest()[:10], "type": kind, "category": "cctv", "question": x["q"], "rule": rule, "scope": scope, "use": ["video"],
             "taxonomy": {"needs": x.get("needs", ["motion"]), "combine": x.get("combine", False), "steps": x.get("steps", STEPS[kind])}}
        if kind == "duration" and "value" not in x:
            secs, soft = g.seconds(x["faults"][0])
            unit = "minutes" if secs >= 300 else "seconds"
            by = 60 if unit == "minutes" else 1
            x |= {"value": round(secs / by, 1), "within": round(max(6, 0.05 * secs, 4 + soft) / by, 2), "unit": unit}
        if kind == "duration":
            q["unit"], q["rule"] = x["unit"], f"{rule} Give the time in {x['unit']}.".strip()
        if "faulty_at" in x:
            ans["value"] = len(g.faulty(x["faulty_at"], cams))
            ans["evidence"] = "any"
        elif kind in ("choice", "choose_all"):
            opts = list(x["options"])
            rng_for(f"options {q['id']}").shuffle(opts)
            q["options"] = dict(zip(LETTERS, opts))
            right = x["options"][:x.get("right", 1)]
            ans["value"] = x.get("value") or (LETTERS[opts.index(right[0])] if kind == "choice" else sorted(LETTERS[opts.index(r)] for r in right))
        elif "value" in x:
            ans["value"] = x["value"]
            ans |= {"evidence": x["evidence"]} if "evidence" in x else {}
        if kind in ("short_answer", "list") and x["value"] not in ("cant_tell", "didnt_happen"):
            names = lambda v: x.get("accept") or [f"{v}|{v[1:]}"]
            ans |= {"accept": x.get("accept") or [names(v) for v in x["value"]], "ordered": x.get("ordered", False)} if kind == "list" else {"accept": names(x["value"])}
            if "reject" in x:
                ans["reject"] = x["reject"]
        if "within" in x:
            ans["within"] = x["within"]
        elif kind == "find_one" and x.get("part") and events:
            ans["within"] = 10
        out.add(q, ans)
        used |= {(x["group"], f) for f in x.get("faults", [])}
    out.save()
    f = data / "sources/camera_health/clips.json"  # MEVA's own clips are already in its list
    write_json(f, [c for c in read_json(f) if c["dataset"] == "camera_health"])
    left = [f"{n} {f}" for n, g in groups.items() for f in g.faults if (n, f) not in used]
    print("faults no question is about:", ", ".join(left) or "none")


if __name__ == "__main__":
    main()
