"""Keep names from giving clues.

Our ids say which dataset a clip came from, and sometimes which clip holds the answer. So merqa export replaces them with codes,
and merqa score turns the codes back. For held-out questions, set MERQA_SALT to a secret, so nobody can work the codes out.
"""
import hashlib
import os
import re
from collections import Counter, defaultdict
from pathlib import Path


def salt():
    return os.environ.get("MERQA_SALT", "")


def code(kind, name):
    return kind + hashlib.sha256(f"{salt()} {kind} {name}".encode()).hexdigest()[:12]


class Codes:
    def __init__(self, ds):
        self.clips = {c: code("c", c) for c in ds.clips}
        self.questions = {q: code("q", q) for q in ds.questions}
        self.collections = {c: code("s", c) for c in ds.collections}
        self.back = {v: k for d in (self.clips, self.questions) for k, v in d.items()}
        if len(self.back) < len(self.clips) + len(self.questions):
            raise ValueError("two names got the same code")
        self.words = defaultdict(set)  # dataset -> every word in its questions
        for q in ds.questions.values():
            said = set(re.findall(r"\w+", " ".join([q["question"], q.get("rule") or "", *(q.get("options") or {}).values()])))
            for d in {ds.clips[c].get("dataset") for c, _, _ in ds.scope(q)}:
                self.words[d] |= said

    def camera(self, dataset, name):
        """A camera's name, with a code for any part that could show which dataset it's from, such as G299. What a question calls it has to stay."""
        plain = lambda w: re.fullmatch(r"[a-z]+|\d{1,2}", w) and w != dataset.lower() or w in self.words[dataset]
        return name and re.sub(r"\w+(?:-\w+)*", lambda m: m.group() if all(map(plain, re.findall(r"\w+", m.group()))) else code("v", f"{dataset} {m.group()}"), name)

    def scope(self, entries):
        out = []
        for e in entries:
            if isinstance(e, str):
                out.append(self.clips[e])
            elif "collection" in e:
                out.append({"collection": self.collections[e["collection"]]})
            else:
                out.append({**e, "clip": self.clips[e["clip"]]})
        return out

    def text(self, s):
        """Some rules name a clip."""
        return re.sub(r"[\w-]+", lambda m: self.clips.get(m.group(), m.group()), s)

    def restore(self, reply):
        """A reply with our own ids. Ones that already use them are left alone."""
        if not isinstance(reply, dict):
            return reply
        out = dict(reply)
        if isinstance(out.get("id"), str):
            out["id"] = self.back.get(out["id"], out["id"])
        for k in ("ranges", "alerts"):
            if isinstance(out.get(k), list):
                out[k] = [{**r, "clip": self.back.get(r["clip"], r["clip"])} if isinstance(r, dict) and isinstance(r.get("clip"), str) else r for r in out[k]]
        return out


def links(files, media, out):
    """Give each footage file a coded name, as a link in out/footage, because its path says which dataset it's from. Returns {path: coded path, from out}."""
    folder = Path(out, "footage")
    folder.mkdir(parents=True, exist_ok=True)
    for p in folder.iterdir():
        if p.is_symlink():  # left by an earlier export
            p.unlink()
    made = {f: "footage/" + code("f", f) + Path(f).suffix.lower() for f in sorted(files)}
    for f, name in made.items():
        if (real := Path(media, f)).exists():
            Path(out, name).symlink_to(real.resolve())
    return made


BEST = ("passed", "passed_model", "evidence_person", "evidence_model", "doubted", "flagged", "outdated", "unreviewed")  # checked first, and a known problem isn't hidden behind an unchecked copy


def one_each(ds, checked=False):
    """Drop all but one of the questions made from the same original, because one would give away the other. The one over
    the most footage is kept, or with checked, the one whose check went best. Sequences asked only once are left alone.

    Questions whose footage was stopped early are an exception. Many of those can't be answered, and always keeping the most footage would lose them
    all, so among those and their originals the pick is by lot. It's the same every time, and no check changes what a run asks.
    """
    rank = (lambda i: BEST.index(ds.verification[i]["status"])) if checked else lambda i: 0
    families, many, worst = defaultdict(list), defaultdict(dict), Counter()
    for i, q in ds.questions.items():
        if q.get("sequence"):
            if q["sequence"]["part"] == 1:
                many[q.get("nest") or i][q["sequence"]["id"]] = q
            worst[q["sequence"]["id"]] += rank(i)
    lost = {s for v in many.values() if len(v) > 1 for s in v if s != min(v, key=lambda s: (worst[s], -sum(e - b for _, b, e in ds.scope(v[s])), s))}
    for i in [i for i, q in ds.questions.items() if q.get("sequence") and q["sequence"]["id"] in lost]:
        del ds.questions[i]
        ds.answers.pop(i, None)
    for i, q in ds.questions.items():
        if q.get("sequence"):  # it needs all its parts, and it's scored apart
            continue
        root = i
        while True:  # a haystack copy or a cut question can come from one that's nested itself
            up = (ds.answers.get(root) or {}).get("provenance", {}).get("from") or (ds.questions.get(root) or {}).get("nest")
            if not up or up == root:
                break
            root = up
        families[root].append(i)
    size = lambda i: sum(e - b for _, b, e in ds.scope(ds.questions[i])) if ds.questions.get(i, {}).get("scope") else 0
    for ids in families.values():
        if len(ids) == 1:
            continue
        long, lot = {i: size(i) for i in ids}, lambda i: code("pick", i)
        cut = {i for i in ids if (up := (ds.answers.get(i) or {}).get("provenance", {}).get("from")) in long and long[i] < long[up]}
        drawn = min(ids, key=lot)
        usual = drawn if drawn in cut else min(set(ids) - cut, key=lambda i: (-long[i], lot(i)))
        for i in sorted(ids, key=lambda i: (rank(i), i != usual, lot(i)))[1:]:
            del ds.questions[i]
            ds.answers.pop(i, None)
    return ds
