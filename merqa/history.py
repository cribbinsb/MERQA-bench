"""Each question's version, changelog, origin and reviews.

data/history/<source>.jsonl has a line for every change to a question or its answer, and is only ever added to:
    {"question": "...", "version": 2, "date": "2026-12-25", "change": "changed", "by": "...", "why": "...", "content": "<fingerprint>", "was": {"value": "A"}}
    change is added, changed, retired, or restored. "was" holds the old value of every part that changed, so any version can be worked out.

data/reviews/<source>.jsonl has a line for every time somebody checked a question after it was written, and is only ever added to:
    {"question": "...", "version": 1, "date": "...", "by": "...", "kind": "person", "saw": "footage", "verdict": "right", "note": "..."}
    kind is person, model or program. A program can raise a doubt but not pass a question. verdict is right, wrong, unclear, or bad (a poor question, whatever the answer).
    "part": true means that only some of it was checked, so "right" isn't enough to pass. Version 0 is a draft from before the first published version.

data/origins.json says where each group of questions came from, who wrote them and what we changed. An answer's provenance.origin names its entry.
"""
import json
import subprocess
import tempfile
from collections import defaultdict
from datetime import date
from pathlib import Path

from .data import Dataset, digest, read_json
from .fixes import Fixes

ASKED = ("type", "category", "question", "rule", "options", "scope", "use", "now", "time_limit", "merge_gap", "taxonomy")
ANSWER = ("value", "events", "ignore", "evidence")
CHANGES, VERDICTS, KINDS = ("added", "changed", "retired", "restored"), ("right", "wrong", "unclear", "bad"), ("person", "model", "program")
SAW = ("footage", "frames", "transcript", "text only", "labels")
ORIGIN = ("name", "wrote", "answers", "changed", "terms")


def content(ds, q, a):
    """Everything about a question that a version covers. "footage" changes if a named collection does."""
    out = {k: q[k] for k in ASKED if q.get(k) is not None} | {k: a[k] for k in ANSWER if a.get(k) not in (None, [])}
    if any("collection" in e for e in q["scope"]):
        out["footage"] = digest(ds.scope(q))
    return out


def append(file, rows):
    if rows:
        Path(file).parent.mkdir(parents=True, exist_ok=True)
        with open(file, "a") as f:
            f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)


def review_problem(r):
    for k in ("question", "date", "by"):
        if not str(r.get(k) or "").strip():
            return f"missing {k}"
    if not isinstance(r.get("version"), int) or r["version"] < 0:
        return "bad version"
    for k, ok in (("kind", KINDS), ("verdict", VERDICTS), ("saw", SAW)):
        if r.get(k) not in ok:
            return f"{k} must be one of {', '.join(ok)}"
    if r["verdict"] != "right" and not str(r.get("note") or "").strip():
        return "needs a note saying what's wrong"


class History:
    """The history of every source in a data folder."""

    def __init__(self, data):
        self.data, self.log, self.reviews, self.source = Path(data), defaultdict(list), defaultdict(list), {}
        for f in sorted(self.data.glob("history/*.jsonl")):
            for x in read_json(f):
                self.log[x["question"]].append(x)
                self.source[x["question"]] = f.stem
        for f in sorted(self.data.glob("reviews/*.jsonl")):
            for x in read_json(f):
                self.reviews[x["question"]].append(x)
        f = self.data / "origins.json"
        self.origins = read_json(f) if f.exists() else {}

    def version(self, qid, on=None):
        """The version in force, or the one in force at the end of a given day. 0 if there was none."""
        return max((x["version"] for x in self.log.get(qid, ()) if on is None or x["date"] <= on), default=0)

    def retired(self, qid):
        return bool(self.log.get(qid)) and self.log[qid][-1]["change"] == "retired"

    def status(self, qid):
        """What the reviews of the present version add up to. A reviewer's verdict on the whole question replaces everything they said before it."""
        rows, now, said = self.reviews.get(qid, []), self.version(qid), defaultdict(list)
        for r in rows:
            if r["version"] == now:
                said[r["by"]] = said[r["by"]] + [r] if r.get("part") else [r]
        newest = [r for v in said.values() for r in v]
        if any(r["verdict"] != "right" for r in newest):
            return "doubted"
        whole = {r["kind"] for r in newest if not r.get("part")} - {"program"}
        return "passed" if "person" in whole else "passed_model" if whole else "outdated" if any(r["version"] < now for r in rows) else "unreviewed"

    def mark(self, ds):
        """Put every question's status where the taxonomy finds it."""
        ds.verification = {i: self.status(i) for i in ds.questions}
        return ds

    def rebuild(self, ds, qid, version):
        """The content of an earlier version, worked back from the present one."""
        now = content(ds, ds.questions[qid], ds.answers[qid])
        for x in reversed(self.log[qid]):
            if x["version"] <= version:
                break
            for k, v in x.get("was", {}).items():
                now.pop(k, None) if v is None else now.update({k: v})
        return now

    def pending(self, ds):
        """What has changed since the history was last written, as (question, change, content, version)."""
        sources = {a["provenance"]["source"] for a in ds.answers.values()}
        out = []
        for i, q in ds.questions.items():
            log, now = self.log.get(i), digest(content(ds, q, ds.answers[i]))
            if not log:
                out.append((i, "added", now, 1))
            elif log[-1]["change"] == "retired":
                out.append((i, "restored", now, log[-1]["version"] + 1))
            elif log[-1]["content"] != now:
                out.append((i, "changed", now, log[-1]["version"] + 1))
        return out + [(i, "retired", self.log[i][-1]["content"], self.log[i][-1]["version"]) for i, s in self.source.items() if s in sources and i not in ds.questions and not self.retired(i)]

    def previous(self, questions, sources):
        """The dataset as last committed to git."""
        with tempfile.TemporaryDirectory() as d:
            here = Path(questions).resolve()
            top = Path(subprocess.run(["git", "-C", str(here), "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True).stdout.strip())
            paths = [str(Path(p).resolve().relative_to(top)) for p in (questions, sources)]
            tar = subprocess.run(["git", "-C", str(top), "archive", "HEAD", *paths], capture_output=True, check=True).stdout
            subprocess.run(["tar", "-x", "-C", d], input=tar, check=True)
            return Dataset.load(Path(d, paths[0]), Path(d, paths[1]))

    def record(self, ds, before, by, why, on=None):
        """Add a line for everything that has changed. before is the dataset as it was, which gives the old values."""
        rows, fixed = defaultdict(list), {}
        for s in {a["provenance"]["source"] for a in ds.answers.values()}:
            fixed |= {f["question"]: f for f in Fixes(self.data, s).all if "question" in f}
        for i, change, now, n in self.pending(ds):
            source = self.source.get(i) or ds.answers[i]["provenance"]["source"]
            f = fixed.get(i)
            if not (f and (f["do"] == "drop" and change == "retired" or f["do"] == "change" and i in ds.answers and ds.answers[i]["provenance"].get("fixed"))):
                f = None
            x = {"question": i, "version": n, "date": on or date.today().isoformat(), "change": change, "by": f["who"] if f else by, "why": f and f.get("why") or why, "content": now}
            if change != "added":
                if i not in before.questions and change != "restored":
                    raise ValueError(f"{i} has changed, but the version before it wasn't given")
                old = content(before, before.questions[i], before.answers[i]) if i in before.questions else {}
                if change != "restored" and digest(old) != self.log[i][-1]["content"]:
                    raise ValueError(f"{i}: the version given as the one before isn't the last one in its history")
                new = content(ds, ds.questions[i], ds.answers[i]) if i in ds.questions else {}
                was = {k: old.get(k) for k in [*old, *(k for k in new if k not in old)] if old.get(k) != new.get(k)}
                if old and was:
                    x["was"] = was
            rows[source].append(x)
        for s, v in rows.items():
            append(self.data / f"history/{s}.jsonl", v)
            for x in v:
                self.log[x["question"]].append(x)
                self.source[x["question"]] = s
        return [x for v in rows.values() for x in v]

    def add_review(self, row):
        row = {"question": None, "version": None, "date": date.today().isoformat(), **row}
        bad = review_problem(row) or (None if row["question"] in self.source else "unknown question") or (f"there is no version {row['version']}" if row["version"] > self.version(row["question"]) else None)
        if bad:
            raise ValueError(f"{row['question']}: {bad}")
        append(self.data / f"reviews/{self.source[row['question']]}.jsonl", [row])
        self.reviews[row["question"]].append(row)

    def origin(self, a):
        """Where a question came from, with its id there."""
        p = a["provenance"]
        return {**self.origins.get(p.get("origin"), {}), **({"id": p["source_label"]} if p.get("source_label") else {}), **({"checked": p["checked"]} if p.get("checked") else {})}

    def problems(self, ds):
        """Questions with no history, a history that doesn't match, or no origin, as a list of (id, message)."""
        say = {"added": "has no history", "changed": "has changed since its history was written", "retired": "is gone, but its history doesn't say so", "restored": "is back, but its history says it was retired"}
        out = [(i, f"{say[c]}; run merqa record") for i, c, _, _ in self.pending(ds)]
        for i, log in self.log.items():
            n = 0
            for x in log:
                want = n if x["change"] == "retired" else n + 1
                if x["change"] not in CHANGES or x["version"] != want or (x["change"] == "added") != (x is log[0]) or not x.get("by") or not x.get("why") or not x.get("date"):
                    out.append((i, f"bad line in its history: version {x['version']}, {x['change']}"))
                n = x["version"]
            if [x["date"] for x in log] != sorted(x["date"] for x in log):
                out.append((i, "its history is out of order"))
        for i, a in ds.answers.items():
            key = a["provenance"].get("origin")
            if key not in self.origins:
                out.append((i, f"unknown origin {key}"))
        out += [(k, f"its origin doesn't say {x}") for k, v in self.origins.items() for x in ORIGIN if not v.get(x)]
        for i, rows in self.reviews.items():
            for r in rows:
                bad = review_problem(r) or (None if i in self.log else "unknown question") or ("there is no such version" if r["version"] > self.version(i) else None)
                if bad:
                    out.append((i, f"bad review: {bad}"))
        return out
