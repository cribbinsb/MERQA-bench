"""Questions written or converted by hand, one file per source in data/written/<source>.json.

    {"clips": [{"id", "file", "category", ...}],
     "sets": {"name": [clip ids]},
     "questions": [{"id", "clip", "type", "q", "at": [[start, end], ...], ...}]}

"clips" can also be {"files": "folder/*.mp4", "id": "source-", "drop": "video", ...}, which adds every file that matches.
A clip can also have "seconds", if its file is cut short and gives the wrong length.
A clip can also have "start_utc" with "timezone", "clock" and "sync_error", and a "warning" if it's distressing.
Its "url" can have {} where the path goes, without the first folder.
"at" lists moments on one clip. For find_one, more than one means any of them is right. When several cameras show the
same moment, "views" does the same with [[clip, start, end], ...] for each moment.
"in" names the set to search. "wide": true searches all of the source's clips, and otherwise it's just the one clip.
"ignore" lists unclear moments, as [clip, start, end], which count neither way when finding.
"origin" names the entry in data/origins.json, if it isn't the source's own. "checked" says how the writer checked the answer.
Or "scope" lists the footage to search, as [clip] or [clip, start, end].
"loudness" says how loud an added sound is over the background, in decibels, for the synthetic recordings.
For a count, "evidence": "any" means that the moments only say where to look, and aren't the things counted.
"label" is the question's id in the set it was made from, and "split" the part of that set it was in.
For choice, "options" has the right answer first; it's shuffled here.

data/written/<source>-asked.json has more questions, made from our own earlier test sets, for a source that already has some.

data/written/<source>-more.json has still more, with "sets" of its own. A source built by a program needs no first file.

data/written/<source>-logs.json has questions that come with a log. merqa.build.logs writes it, so change that and not the file.

data/written/<source>-not.json has searches with a "not", a "without" or an "except" in them. Something nearly fits each of them.

data/written/<source>-sequences.json has multi-part questions, whose parts are asked one after another:

    {"sequences": [{"id", "scope", ..., "parts": [{"type", "q", "at", "in_words", ...}, {"type", "q", "builds_on": [1], ...}]}]}

A part is written like any other question. Whatever the sequence itself gives, such as "scope" and "origin", is the same for all its parts.
"builds_on" lists the earlier parts that it relies on. "in_words" says what the moment to find shows, for a checker who's given a later part.
"label" is the id of the scenario it was made from, and "turn" the part's number there, if it's different here.

    python -m merqa.build.written police --media media --out data
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..data import read_json
from .common import LETTERS, Out, probe, rng_for

RULES = {"find_one": "The part where what's described can be seen or heard.",
         "yes_no": "Answer from this footage only.", "count": "Give a whole number."}


def clips(d, source, media):
    spec = d["clips"]
    if isinstance(spec, dict):
        keep = {k: v for k, v in spec.items() if k not in ("files", "drop")}
        spec = [{**keep, "id": spec["id"] + f.stem.removeprefix(spec.get("drop", "")), "file": str(f.relative_to(media)),
                 "url": spec["url"].format("/".join(f.relative_to(media).parts[1:])) if spec.get("url") else None} for f in sorted(Path(media).glob(spec["files"]))]
    with ThreadPoolExecutor(12) as pool:
        info = list(pool.map(probe, [Path(media, c["file"]) for c in spec]))
    out = []
    for c, (secs, audio) in zip(spec, info):
        video = {"file": c["file"], "url": c.get("url"), "member": c.get("member"), "page": c.get("page"), "bytes": Path(media, c["file"]).stat().st_size, "sha256": c.get("sha256"), "licence": c["licence"]}
        out.append({"id": c["id"], "dataset": source, "category": c["category"], "group": c.get("group", c["id"]), "camera": c.get("camera"),
                    "video": {k: v for k, v in video.items() if v is not None or k in ("url", "page")},
                    "part": {"start": 0, "end": c.get("seconds") or round(secs, 2)}, "start_utc": None, **{k: c[k] for k in ("start_utc", "timezone", "clock", "sync_error", "warning") if k in c}, "has_audio": audio})
    return out


def parts(source, s):
    """The parts of one sequence, as questions."""
    same = {k: v for k, v in s.items() if k not in ("id", "parts", "label")}
    return [{**same, **{k: v for k, v in p.items() if k not in ("turn", "builds_on")}, "id": f"seq-{s['id']}-{n}", **({"label": f"{s['label']}-T{p.get('turn', n)}"} if s.get("label") and "label" not in p else {}),
             "sequence": {"id": f"{source}-seq-{s['id']}", "part": n, "of": len(s["parts"]), **({"builds_on": p["builds_on"]} if p.get("builds_on") else {})}} for n, p in enumerate(s["parts"], 1)]


def read(out, source):
    """A source's hand-written file, with the questions from its second file at the end, and then its sequences."""
    d = read_json(f) if (f := Path(out, f"written/{source}.json")).exists() else {"questions": []}
    if (more := Path(out, f"written/{source}-asked.json")).exists():
        d["questions"] = d["questions"] + read_json(more)["questions"]
    for end in ("more", "logs", "not"):
        if (more := more.with_name(f"{source}-{end}.json")).exists():
            x = read_json(more)
            d["questions"], d["sets"] = d["questions"] + x["questions"], {**d.get("sets", {}), **x.get("sets", {})}
    if (more := more.with_name(f"{source}-sequences.json")).exists():
        d["questions"] = d["questions"] + [p for s in read_json(more)["sequences"] for p in parts(source, s)]
    return d


def add(out, d):
    """Add a file's questions to a source whose clips are already known."""
    cat, groups = {c: v["category"] for c, v in out.ds.clips.items()}, {}
    if any(x.get("wide") for x in d["questions"]) and len(cat) > 50:
        out.ds.collections.setdefault(f"{out.source}-all", list(cat))  # a builder's own list may be in another order, which older questions rely on
    for name, ids in d.get("sets", {}).items():
        out.ds.collections[f"{out.source}-{name}"] = ids
    for x in d["questions"]:
        views = x.get("views") or [[[x["clip"], s, e]] for s, e in x.get("at", [])]
        first = x.get("clip") or (views[0][0][0] if views else x["scope"][0][0] if "scope" in x else next(iter(cat)) if x.get("wide") else out.ds.collections[f"{out.source}-{x['in']}"][0])
        end = out.ds.duration
        events = [[{"clip": c, "start": s, "end": round(min(e, end(c)), 2)} for c, s, e in v] for v in views]
        if x.get("wide"):
            scope = [{"collection": f"{out.source}-all"}] if len(cat) > 50 else [{"clip": c} for c in cat]
        elif "in" in x:
            scope = [{"collection": f"{out.source}-{x['in']}"}]
        elif "scope" in x:
            scope = [{"clip": c, **({"start": t[0], "end": round(min(t[1], end(c)), 2)} if t else {})} for c, *t in x["scope"]]
        else:
            scope = [{"clip": x["clip"]}]
        q = {"id": x["id"], "type": x["type"], "category": cat[first], "question": x["q"], "rule": x.get("rule") or RULES.get(x["type"], ""),
             "scope": scope, "use": x.get("use", ["video", "audio"]),
             "taxonomy": {"needs": x["needs"], "combine": x.get("combine", False), "steps": x["steps"]}}
        ans = {"events": events, "group": out.ds.clips[first]["group"], "provenance": {"route": x.get("route", "converted"), "complete": x.get("complete"), "origin": x.get("origin", out.source), **{k: x[f] for k, f in (("source_label", "label"), ("split", "split"), ("checked", "checked"), ("loudness", "loudness")) if x.get(f)}}}
        if x.get("table"):
            q["table"] = x["table"]
        if s := x.get("sequence"):
            q["sequence"], ans["group"] = s, groups.setdefault(s["id"], ans["group"])  # they belong together, wherever each one's answer is
            if x.get("in_words"):
                ans["in_words"] = x["in_words"]
        if x.get("ignore"):
            ans["ignore"] = [{"clip": c, "start": s, "end": round(min(e, end(c)), 2)} for c, s, e in x["ignore"]]
        if x["type"] == "choice":
            opts = list(x["options"])
            rng_for(f"options {x['id']}").shuffle(opts)
            q["options"] = dict(zip(LETTERS, opts))
            ans["value"] = x["value"] if "value" in x else LETTERS[opts.index(x["options"][0])]
        elif "value" in x:
            ans["value"] = x["value"]
        if x.get("all"):
            ans["evidence"] = "all"
        if x.get("unit"):
            q["unit"] = x["unit"]
        ans |= {k: x[k] for k in ("within", "accept", "reject", "ordered", "evidence") if k in x}
        out.add(q, ans)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source")
    p.add_argument("--media", required=True)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    d = read(a.out, a.source)
    out = Out(a.source, clips(d, a.source, a.media), a.out)
    add(out, d)
    out.save()


if __name__ == "__main__":
    main()
