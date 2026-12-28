"""Keep names from giving clues.

Our ids say which dataset a clip came from, and sometimes which clip holds the answer. So merqa export replaces them with codes,
and merqa score turns the codes back. For held-out questions, set MERQA_SALT to a secret, so nobody can work the codes out.
"""
import hashlib
import os
import re
from collections import defaultdict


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
        if isinstance(out.get("ranges"), list):
            out["ranges"] = [{**r, "clip": self.back.get(r["clip"], r["clip"])} if isinstance(r, dict) and isinstance(r.get("clip"), str) else r for r in out["ranges"]]
        return out


BEST = ("passed", "passed_model", "evidence_model", "doubted", "flagged", "outdated", "unreviewed")  # checked first, and a known problem isn't hidden behind an unchecked copy


def one_each(ds, checked=False):
    """Drop all but one of the questions made from the same original, because one would give away the other. Sequences are left alone.

    The pick is fixed, so later checks don't change which questions a run asks. With checked, the copy whose check went best comes first.
    """
    rank = (lambda i: BEST.index(ds.verification[i]["status"])) if checked else lambda i: 0
    families = defaultdict(list)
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
    for ids in families.values():
        for i in sorted(ids, key=lambda i: (rank(i), code("pick", i)))[1:]:
            del ds.questions[i]
            ds.answers.pop(i, None)
    return ds
