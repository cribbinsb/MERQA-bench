"""Load and save datasets: clips, collections, questions and answers."""
import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path


def read_json(path):
    path = Path(path)
    if path.suffix == ".jsonl":
        with open(path) as f:
            return [json.loads(line) for line in f if line.strip()]
    with open(path) as f:
        return json.load(f)


def write_json(path, value):
    """Lists are written one record per line, so changes are easy to review."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        if path.suffix == ".jsonl":
            f.writelines(json.dumps(v, ensure_ascii=False) + "\n" for v in value)
        elif isinstance(value, list):
            f.write("[\n" + ",\n".join(json.dumps(v, ensure_ascii=False) for v in value) + "\n]\n")
        else:
            json.dump(value, f, ensure_ascii=False, indent=1)
            f.write("\n")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


ASKED = ("id", "type", "question", "picture", "table", "rule", "options", "use", "now", "time_limit", "merge_gap")


def unpack(file):
    """A dates.json, with when each recording starts worked out: {collection: {"timezone", "runs", "clips", "within", "starts"}}.

    The file has when each run of recordings starts in each collection, and once for them all, how many seconds into its run each one does ("within").
    A collection with footage of a source that's in no other has a "within" of its own for that, so that adding one leaves the others' fingerprints alone.
    """
    late = lambda t, s: (datetime.fromisoformat(t) + timedelta(seconds=s)).isoformat().replace("+00:00", "Z")
    shared, out = file["within"], {}
    same = digest(shared)
    for n, v in file["collections"].items():
        own = v.get("within")
        within = {**shared, **own} if own else shared
        out[n] = {**v, "clips": digest([same, own]) if own else same, "within": within, "starts": {c: late(t, s) for r, t in v["runs"].items() for c, s in within[r].items()}}
    return out


def by_id(records):
    out = {}
    for r in records:
        if r["id"] in out:
            raise ValueError(f"duplicate id: {r['id']}")
        out[r["id"]] = r
    return out


@dataclass
class Dataset:
    clips: dict = field(default_factory=dict)
    collections: dict = field(default_factory=dict)  # name -> list of scope entries
    questions: dict = field(default_factory=dict)
    answers: dict = field(default_factory=dict)
    layouts: dict = field(default_factory=dict)  # dataset -> where its cameras are, for the few that have it

    verification: dict = field(default_factory=dict)  # question id -> its status, version and who checked which version; see History.verified
    dates: dict = field(default_factory=dict)  # collection -> when its recordings are said to start, for the mixes with made-up dates; see docs/format.md
    known: dict = field(default_factory=dict, repr=False, compare=False)  # collections already worked out by scope()

    @classmethod
    def load(cls, questions_dir, sources_dir, answers=True):
        """Load every clips*.json and collections*.json, and one tier's questions and answers."""
        q, s = Path(questions_dir), Path(sources_dir)
        clips = [c for p in sorted(s.rglob("clips*.json*")) for c in read_json(p)]
        cols = {}
        for p in sorted(s.rglob("collections*.json")):
            for name, entries in read_json(p).items():
                if name in cols:
                    raise ValueError(f"duplicate collection: {name}")
                cols[name] = entries
        ans = [a for p in sorted(q.rglob("answers*.json*")) for a in read_json(p)] if answers else []
        qs = [x for p in sorted(q.rglob("questions*.json*")) for x in read_json(p)]
        dates = {n: v for p in sorted(s.rglob("dates.json")) for n, v in unpack(read_json(p)).items()}
        return cls(by_id(clips), cols, by_id(qs), by_id(ans), {p.parent.name: read_json(p) for p in sorted(s.rglob("cameras.json"))}, dates=dates)

    def scope(self, question):
        """The question's scope as a list of (clip, start, end), with collections expanded."""
        out = []
        for e in question["scope"]:
            if "collection" not in e:
                out += self.spans([e])
                continue
            entries, old = self.collections[e["collection"]], self.known.get(e["collection"])
            if not old or old[0] is not entries or old[1] != len(entries):  # the big ones have 10,000 recordings, and every check asks for them
                old = self.known[e["collection"]] = entries, len(entries), self.spans(entries)
            out += old[2]
        return out

    def dated(self, question):
        """The made-up dates that go with what a question searches. Empty for nearly all of them."""
        return {e["collection"]: self.dates[e["collection"]] for e in question["scope"] if e.get("collection") in self.dates}

    def told(self, name):
        """What a system is told about when each recording in such a mix starts, all written alike: {clip: the fields}."""
        d = self.dates[name]
        when = lambda c: datetime.fromisoformat(d["starts"].get(c) or self.clips[c]["start_utc"])
        return {c: {"start_utc": when(c).isoformat(timespec="milliseconds").replace("+00:00", "Z"), "timezone": d["timezone"], "clock": "nominal"} for c, _, _ in self.scope({"scope": [{"collection": name}]})}

    def spans(self, entries):
        return [(x, 0.0, float(self.duration(x))) if isinstance(x, str) else (x["clip"], float(x.get("start", 0)), float(x.get("end", self.duration(x["clip"])))) for x in entries]

    def picture(self, question):
        """Where the question's picture is cut from: {"clip", "time", "box"}, and any "blur". None if it has none, or it's kept with an answer that isn't loaded."""
        p = question.get("picture")
        return self.answers.get(question["id"], {}).get("picture_from") if p and "hidden" in p else p

    def duration(self, clip):
        part = self.clips[clip]["part"]
        return part["end"] - part["start"]

    def before(self, question):
        """The earlier parts, in order, of the sequence that a question is a part of. Empty for any other question."""
        s = question.get("sequence")
        return sorted((q for q in self.questions.values() if (q.get("sequence") or {}).get("id") == s["id"] and q["sequence"]["part"] < s["part"]), key=lambda q: q["sequence"]["part"]) if s else []

    def asked(self, question):
        """Fingerprint of everything a system is told, with a sequence's earlier parts. If it changes, old replies no longer apply."""
        own = [{k: question[k] for k in ASKED if question.get(k) is not None}, self.scope(question), *([self.stamp(question)] if self.dated(question) else [])]
        return digest([*own, question["sequence"]["part"], [self.asked(q) for q in self.before(question)]] if question.get("sequence") else own)

    def stamp(self, question):
        """Fingerprint of the made-up dates that go with a question."""
        return digest({n: {k: v[k] for k in ("timezone", "runs", "clips")} for n, v in self.dated(question).items()})

    def labels(self):
        """Fingerprint of the questions and answers together. Scores compare only when it matches."""
        keep, more = ("events", "ignore", "value", "evidence"), ("accept", "reject", "within", "ordered")
        return digest(sorted([i, self.asked(q), q["category"], q["taxonomy"], {k: self.answers[i].get(k) for k in keep} | {k: self.answers[i][k] for k in more if k in self.answers[i]}] for i, q in self.questions.items()))

    def clock(self, clip):
        """Wall-clock time of the clip's first second, as a number, or None."""
        t = self.clips[clip].get("start_utc")
        return datetime.fromisoformat(t).timestamp() if t else None
