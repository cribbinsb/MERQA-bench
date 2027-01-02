"""Each question's versions, changelog, origin and reviews. Everything here only grows: nothing is changed or deleted, and merqa check fails if it is.

data/records/<source>.jsonl holds every version of every question in full, with its answer. A version is never edited. A correction adds a new one:
    {"question": "...", "version": 1, "content": "<fingerprint>", "record": {"question": "...", "options": {...}, "value": "A", ...}}
    Where a question searches a named collection, "footage" is the fingerprint of what was in it, listed in data/records/footage.jsonl.
    The files in data/candidates are only the newest version of each, in the form the tools read.

data/history/<source>.jsonl has a line for every change to a question or its answer, and is only ever added to:
    {"question": "...", "version": 2, "date": "2026-12-25", "change": "changed", "by": "...", "why": "...", "content": "<fingerprint>", "was": {"value": "A"}}
    change is added, changed, retired, or restored. "was" holds the old value of every part that changed, so any version can be worked out.
    Where a collection has made-up dates, "dates" is their fingerprint, listed in data/records/dates.jsonl. "clips" there is the fingerprint of a line of its own.

data/verifiers.jsonl lists everything that checks questions: a person, an AI model with one set of instructions, or a program. Other files name one by its id:
    {"id": "gemini-4-neon-high-1a2b3c4d", "kind": "model", "name": "...", "saw": "footage", "method": "...", "limits": "...", "prompt": "<fingerprint>", "agree": 2, "date": "..."}
    An entry never changes. The id is made from its contents, so a new model, prompt or method is a new verifier. data/prompts/<fingerprint>.md is the exact prompt.
    kind is person, model or program. agree is how many separate runs must find a question right before it passes.

data/runs/<run>.json is one sitting of a verifier: how it did on the traps, whether it counted, and everything it was shown and said.

data/reviews/<source>.jsonl has a line for every check of a question after it was written, and is only ever added to. It holds only what that check found:
    {"question": "...", "version": 1, "date": "...", "verifier": "...", "run": "...", "verdict": "right", "note": "..."}
    verdict is right, wrong, unclear, bad (a poor question, whatever the answer), differs (a blind check disagreed, which raises an issue) or undecided (it couldn't say, which counts neither way).
    "part": true means that only some of it was checked, so "right" isn't enough to pass. Version 0 is a draft from before the first published version.
    "told": true means that the checker knew the answer, and only said whether the footage it saw supports it. It always comes with "part".

data/issues/<source>.jsonl holds possible problems for a later checker to look into, and is only ever added to. Raising one, then settling it:
    {"issue": "1f0c22ab", "question": "...", "version": 1, "date": "...", "verifier": "...", "note": "..."}
    {"issue": "1f0c22ab", "question": "...", "version": 1, "date": "...", "verifier": "...", "outcome": "dismissed", "note": "..."}
    outcome is confirmed or dismissed. A question can't pass while it has an open issue.

data/origins.json says where each group of questions came from, who wrote them and what we changed. An answer's provenance.origin names its entry.
"""
import json
import re
import subprocess
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from .data import Dataset, digest, read_json, write_json
from .fixes import Fixes

ASKED = ("type", "category", "question", "picture", "table", "rule", "options", "scope", "use", "now", "time_limit", "merge_gap", "taxonomy", "sequence", "unit")
ANSWER = ("value", "events", "ignore", "evidence", "picture_from", "in_words", "accept", "reject", "within", "ordered")
CHANGES, VERDICTS, KINDS = ("added", "changed", "retired", "restored"), ("right", "wrong", "unclear", "bad", "differs", "undecided"), ("person", "model", "program")
DOUBT = ("wrong", "unclear", "bad")
OUTCOMES = ("confirmed", "dismissed")
SAW = ("footage", "frames", "transcript", "text only", "labels")
ORIGIN = ("name", "wrote", "answers", "changed", "terms")


def content(ds, q, a):
    """Everything about a question that a version covers. "footage" changes if a named collection does, and "earlier" if an earlier part of its sequence does."""
    out = {k: q[k] for k in ASKED if q.get(k) is not None} | {k: a[k] for k in ANSWER if a.get(k) not in (None, [])}
    if any("collection" in e for e in q["scope"]):
        out["footage"] = digest(ds.scope(q))
    if ds.dated(q):
        out["dates"] = ds.stamp(q)
    if before := ds.before(q):
        out["earlier"] = digest([content(ds, x, ds.answers[x["id"]]) for x in before])
    return out


def append(file, rows):
    if rows:
        Path(file).parent.mkdir(parents=True, exist_ok=True)
        with open(file, "a") as f:
            f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)


def verifier_problem(v):
    for k in ("id", "name", "method", "date"):
        if not str(v.get(k) or "").strip():
            return f"a verifier needs {k}"
    if v.get("kind") not in KINDS:
        return f"kind must be one of {', '.join(KINDS)}"
    if v.get("saw") not in SAW:
        return f"saw must be one of {', '.join(SAW)}"
    if v["kind"] == "model" and not v.get("prompt") and not v.get("no_prompt"):
        return "a model needs its prompt, or no_prompt saying why there isn't one"
    if not isinstance(v.get("agree", 1), int) or v.get("agree", 1) < 1:
        return "bad agree"
    if v["id"] != verifier_id(v):
        return "its id doesn't match its contents, so it has been changed"


def verifier_id(v):
    return re.sub(r"[^a-z0-9]+", "-", v["name"].lower()).strip("-")[:40] + "-" + digest({k: x for k, x in v.items() if k not in ("id", "date")})[:8]


def run_id(run):
    """A run is named by its contents, so a change to it shows."""
    return f"{run['date']}-{digest(run)[:8]}"


def issue_problem(r, v):
    for k in ("question", "issue", "date", "note"):
        if not str(r.get(k) or "").strip():
            return f"an issue needs {k}"
    if not v:
        return f"unknown verifier {r.get('verifier')}"
    if not isinstance(r.get("version"), int) or r["version"] < 1:
        return "bad version"
    if r.get("outcome") not in (None, *OUTCOMES):
        return f"outcome must be {' or '.join(OUTCOMES)}"
    if r.get("outcome") and v["kind"] == "program":
        return "a program can't settle an issue"


def review_problem(r, v):
    for k in ("question", "date"):
        if not str(r.get(k) or "").strip():
            return f"missing {k}"
    if not v:
        return f"unknown verifier {r.get('verifier')}"
    if v["kind"] == "program":
        return "a program can't review a question, only raise issues"
    if not isinstance(r.get("version"), int) or r["version"] < 0:
        return "bad version"
    if r.get("verdict") not in VERDICTS:
        return f"verdict must be one of {', '.join(VERDICTS)}"
    if r.get("told") and not r.get("part"):
        return "a checker that was told the answer can't pass a question"
    if r["verdict"] not in ("right", "undecided") and not str(r.get("note") or "").strip():
        return "needs a note saying what's wrong"


class History:
    """The history of every source in a data folder."""

    def __init__(self, data):
        self.data, self.log, self.reviews, self.raised, self.source = Path(data), defaultdict(list), defaultdict(list), defaultdict(list), {}
        self.records, self.footage, self.dates = {}, {}, {}
        for f in sorted(self.data.glob("records/*.jsonl")):
            if f.stem == "footage":
                self.footage = {x["footage"]: x["scope"] for x in read_json(f)}
            elif f.stem == "dates":
                self.dates = {x["dates"]: x["value"] for x in read_json(f)}
            else:
                self.records |= {(x["question"], x["version"]): x for x in read_json(f)}
        for f in sorted(self.data.glob("history/*.jsonl")):
            for x in read_json(f):
                self.log[x["question"]].append(x)
                self.source[x["question"]] = f.stem
        f = self.data / "verifiers.jsonl"
        self.listed = read_json(f) if f.exists() else []
        self.verifiers = {v["id"]: v for v in self.listed}
        for f in sorted(self.data.glob("reviews/*.jsonl")):
            for x in read_json(f):
                self.reviews[x["question"]].append(self.named(x))
        for f in sorted(self.data.glob("issues/*.jsonl")):
            for x in read_json(f):
                self.raised[x["question"]].append(self.named(x))
        # Verdicts that turned out to rest on a faulty check. They stay on record, but count for nothing.
        f = self.data / "voided.jsonl"
        self.voided = {(x["run"], p): x["why"] for x in (read_json(f) if f.exists() else []) for p in x["packets"]}
        f = self.data / "origins.json"
        self.origins = read_json(f) if f.exists() else {}

    def void(self, run, packets, why):
        """Stop some of a run's verdicts from counting, because the check itself was faulty."""
        append(self.data / "voided.jsonl", [{"run": run, "packets": sorted(packets), "why": why, "date": date.today().isoformat()}])
        self.voided |= {(run, p): why for p in packets}

    def named(self, x):
        """A line with its verifier's name, kind and what it saw filled in. Files keep only the verifier's id."""
        v = self.verifiers.get(x.get("verifier"), {})
        return {**x, "by": v.get("name", "unknown"), "kind": v.get("kind"), "saw": v.get("saw")}

    def add_verifier(self, kind, name, saw, method, prompt=None, **more):
        """The id of a verifier, listing it first if it's new. prompt is the full text."""
        v = {"kind": kind, "name": str(name or "").strip(), "saw": saw, "method": method, **{k: x for k, x in more.items() if x not in (None, "", {})}}
        if prompt:
            v["prompt"] = digest(prompt)
        v = {"id": verifier_id(v), **v, "date": date.today().isoformat()}
        if v["id"] in self.verifiers:
            return v["id"]
        bad = verifier_problem(v)
        if bad:
            raise ValueError(bad)
        if prompt:
            f = self.data / f"prompts/{v['prompt']}.md"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(prompt)
        append(self.data / "verifiers.jsonl", [v])
        self.listed.append(v)
        self.verifiers[v["id"]] = v
        return v["id"]

    def add_run(self, run):
        run = {**run, "date": date.today().isoformat()}
        write_json(self.data / f"runs/{run_id(run)}.json", run)
        return run_id(run)

    def person(self, name):
        """The verifier for somebody checking by hand."""
        return self.add_verifier("person", name, "footage", "Watched the footage and judged the question and its answer.")

    def version(self, qid, on=None):
        """The version in force, or the one in force at the end of a given day. 0 if there was none."""
        return max((x["version"] for x in self.log.get(qid, ()) if on is None or x["date"] <= on), default=0)

    def retired(self, qid):
        return bool(self.log.get(qid)) and self.log[qid][-1]["change"] == "retired"

    def standing(self, qid):
        """The reviews of the present version that still count. A checker's verdict on the whole question replaces what they said before it, and a person who finds it right overrules the models before them."""
        now, said = self.version(qid), {}
        for r in self.reviews.get(qid, []):
            if r["version"] != now or (r.get("run"), r.get("packet")) in self.voided:
                continue
            me = r["by"] if r["kind"] == "person" else (r["verifier"], r.get("sitting") or r.get("run"))
            if r.get("sitting") and said.get(me) and said[me][0].get("run") != r.get("run"):
                said[me] = []  # the same replies, marked again
            if r["kind"] == "person" and r["verdict"] == "right" and not r.get("part"):
                said = {k: v for k, v in said.items() if v[0]["kind"] == "person"}
            said[me] = said.get(me, []) + [r] if r.get("part") else [r]
        return [r for v in said.values() for r in v]

    def status(self, qid):
        """What the reviews and issues of the present version add up to."""
        now, rows, issues = self.version(qid), self.standing(qid), self.issues(qid)
        if any(r["verdict"] in DOUBT for r in rows) or any(x.get("outcome") == "confirmed" and x["settled"]["version"] == now for x in issues):
            return "doubted"
        if any(not x.get("outcome") for x in issues):
            return "flagged"
        right = [r for r in rows if r["verdict"] == "right" and not r.get("part")]
        if any(r["kind"] == "person" for r in right):
            return "passed"
        # Runs of one method can be by different models. They add up if the method and its prompt are the same.
        runs = Counter((v["method"], v.get("prompt"), v.get("agree", 1)) for r in right for v in [self.verifiers[r["verifier"]]])
        if any(n >= need for (_, _, need), n in runs.items()):
            return "passed_model"
        if any(r["kind"] == "person" and r["verdict"] == "right" for r in rows):
            return "evidence_person"  # they saw only part of the footage, or knew the answer
        # A one-sided check can only say that the moments claimed are real, not that none are missing.
        if self.confirmed(qid) or self.backed(qid):
            return "evidence_model"
        return "outdated" if not any(r["saw"] != "text only" for r in rows) and any(r["version"] < now for r in self.reviews.get(qid, [])) else "unreviewed"

    def confirmed(self, qid):
        """How many of its claimed moments enough separate runs have found right, in one-sided checks."""
        same = defaultdict(set)
        for r in self.standing(qid):
            v = self.verifiers[r["verifier"]]
            for m in r.get("moments") or ():
                same[v["method"], v.get("prompt"), v.get("agree", 1), m].add(r.get("sitting") or r.get("run"))
        return len({k[3] for k, runs in same.items() if len(runs) >= k[2]})

    def backed(self, qid):
        """Whether enough separate runs of an AI model that was told the answer found that the footage supports it. Somebody who knows the answer is easily led, so this is never a pass."""
        same = defaultdict(set)
        for r in self.standing(qid):
            v = self.verifiers[r["verifier"]]
            if r.get("told") and r["verdict"] == "right" and r["kind"] == "model":
                same[v["method"], v.get("prompt"), v.get("agree", 1)].add(r.get("sitting") or r.get("run"))
        return any(len(runs) >= k[2] for k, runs in same.items())

    def issues(self, qid):
        """Its issues, each with how it was settled, if it has been."""
        out = {}
        for x in self.raised.get(qid, ()):
            if x.get("outcome"):
                out[x["issue"]] |= {"outcome": x["outcome"], "settled": {k: x[k] for k in ("version", "date", "verifier", "by", "kind", "note")}}
            else:
                out[x["issue"]] = {k: v for k, v in x.items() if k != "question"}
        return list(out.values())

    def add_issue(self, qid, note, verifier, on=None, **more):
        """Log a possible problem with the present version."""
        return self._issue({"issue": digest([qid, verifier, note, self.version(qid), len(self.raised.get(qid, ()))])[:8], "question": qid, "version": self.version(qid), "date": on or date.today().isoformat(), "verifier": verifier, **more, "note": str(note or "").strip()})

    def settle(self, issue, outcome, note, verifier, on=None):
        qid = next((q for q, v in self.raised.items() for x in v if x["issue"] == issue), None)
        if not qid:
            raise ValueError(f"no issue {issue}")
        if any(x["issue"] == issue and x.get("outcome") for x in self.issues(qid)):
            raise ValueError(f"issue {issue} is already settled")
        return self._issue({"issue": issue, "question": qid, "version": self.version(qid), "date": on or date.today().isoformat(), "verifier": verifier, "outcome": outcome or "missing", "note": note})

    def _issue(self, x):
        bad = "unknown question" if x["question"] not in self.source else issue_problem(x, self.verifiers.get(x["verifier"]))
        if bad:
            raise ValueError(f"{x['question']}: {bad}")
        append(self.data / f"issues/{self.source[x['question']]}.jsonl", [x])
        self.raised[x["question"]].append(self.named(x))
        return x

    def verified(self, qid):
        """What the verification rests on: the version now, how many issues are open, and each verifier's newest verdict with the version it saw."""
        newest = {(r["verifier"], r.get("run"), bool(r.get("part"))): r for r in self.reviews.get(qid, [])}
        now = self.version(qid)
        return {"status": self.status(qid), "version": now, **({"confirmed": n} if (n := self.confirmed(qid)) else {}), **({"told": True} if self.backed(qid) else {}), "issues": sum(not x.get("outcome") for x in self.issues(qid)),
                "checks": [{k: r[k] for k in ("version", "verifier", "kind", "by", "date", "saw", "verdict")} | {"run": r.get("run"), "part": bool(r.get("part")), "current": r["version"] == now} for r in newest.values()]}

    def mark(self, ds):
        """Put every question's verification where the taxonomy finds it."""
        ds.verification = {i: self.verified(i) for i in ds.questions}
        return ds

    def at(self, qid, version):
        """A version of a question, in full."""
        return self.records[qid, version]["record"]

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

    def record(self, ds, by, why, on=None):
        """Add a new version of everything that has changed. The versions before it stay as they are."""
        rows, kept, seen, dated, fixed = defaultdict(list), defaultdict(list), [], [], {}
        for s in {a["provenance"]["source"] for a in ds.answers.values()}:
            fixed |= {f["question"]: f for f in Fixes(self.data, s).all if "question" in f}
        for i, change, now, n in self.pending(ds):
            source = self.source.get(i) or ds.answers[i]["provenance"]["source"]
            f = fixed.get(i)
            if not (f and (f["do"] == "drop" and change == "retired" or f["do"] == "change" and i in ds.answers and ds.answers[i]["provenance"].get("fixed"))):
                f = None
            x = {"question": i, "version": n, "date": on or date.today().isoformat(), "change": change, "by": f["who"] if f else by, "why": f and f.get("why") or why, "content": now}
            if change != "retired":
                new = content(ds, ds.questions[i], ds.answers[i])
                kept[source].append({"question": i, "version": n, "content": now, "record": new})
                if new.get("footage") and new["footage"] not in self.footage:
                    self.footage[new["footage"]] = ds.scope(ds.questions[i])
                    seen.append({"footage": new["footage"], "scope": self.footage[new["footage"]]})
                if new.get("dates") and new["dates"] not in self.dates:
                    d = ds.dated(ds.questions[i])
                    more = {v["clips"]: v["within"] for v in d.values()} | {new["dates"]: {c: {k: v[k] for k in ("timezone", "runs", "clips")} for c, v in d.items()}}
                    dated += [{"dates": k, "value": v} for k, v in more.items() if k not in self.dates]
                    self.dates |= more
                if n > 1:
                    old = self.at(i, n - 1)
                    was = {k: old.get(k) for k in [*old, *(k for k in new if k not in old)] if old.get(k) != new.get(k)}
                    if was:
                        x["was"] = was
            rows[source].append(x)
        append(self.data / "records/footage.jsonl", seen)
        append(self.data / "records/dates.jsonl", dated)
        for s, v in kept.items():
            append(self.data / f"records/{s}.jsonl", v)
            self.records |= {(x["question"], x["version"]): x for x in v}
        for s, v in rows.items():
            append(self.data / f"history/{s}.jsonl", v)
            for x in v:
                self.log[x["question"]].append(x)
                self.source[x["question"]] = s
        return [x for v in rows.values() for x in v]

    def add_review(self, row):
        row = {"question": None, "version": None, "date": date.today().isoformat(), **row}
        bad = review_problem(row, self.verifiers.get(row.get("verifier"))) or (None if row["question"] in self.source else "unknown question") or (f"there is no version {row['version']}" if row["version"] > self.version(row["question"]) else None)
        if bad:
            raise ValueError(f"{row['question']}: {bad}")
        append(self.data / f"reviews/{self.source[row['question']]}.jsonl", [row])
        self.reviews[row["question"]].append(self.named(row))

    def origin(self, a):
        """Where a question came from, with its id there."""
        p = a["provenance"]
        return {**self.origins.get(p.get("origin"), {}), **({"id": p["source_label"]} if p.get("source_label") else {}), **({"checked": p["checked"]} if p.get("checked") else {})}

    def problems(self, ds):
        """Questions with no history, a history that doesn't match, or no origin, as a list of (id, message)."""
        say = {"added": "has no history", "changed": "has changed since its history was written", "retired": "is gone, but its history doesn't say so", "restored": "is back, but its history says it was retired"}
        out = [(i, f"{say[c]}; run merqa record") for i, c, _, _ in self.pending(ds)]
        sound = {k for k, v in self.footage.items() if digest(v) == k}
        dated = {k for k, v in self.dates.items() if digest(v) == k}
        dated -= {k for k in dated for v in self.dates[k].values() if isinstance(v, dict) and "clips" in v and v["clips"] not in dated}
        for i, log in self.log.items():
            n = 0
            for x in log:
                want = n if x["change"] == "retired" else n + 1
                if x["change"] not in CHANGES or x["version"] != want or (x["change"] == "added") != (x is log[0]) or not x.get("by") or not x.get("why") or not x.get("date"):
                    out.append((i, f"bad line in its history: version {x['version']}, {x['change']}"))
                n = x["version"]
            for x in log:
                kept = self.records.get((i, x["version"]))
                if not kept or kept["content"] != x["content"] or digest(kept["record"]) != x["content"]:
                    out.append((i, f"version {x['version']} isn't on record, or has been changed"))
                elif kept["record"].get("footage") and kept["record"]["footage"] not in sound:
                    out.append((i, f"what version {x['version']} searched isn't on record, or has been changed"))
                elif kept["record"].get("dates") and kept["record"]["dates"] not in dated:
                    out.append((i, f"the dates that went with version {x['version']} aren't on record, or have been changed"))
            if [x["date"] for x in log] != sorted(x["date"] for x in log):
                out.append((i, "its history is out of order"))
        for i, a in ds.answers.items():
            key = a["provenance"].get("origin")
            if key not in self.origins:
                out.append((i, f"unknown origin {key}"))
        out += [(k, f"its origin doesn't say {x}") for k, v in self.origins.items() for x in ORIGIN if not v.get(x)]
        for v in self.listed:
            f = self.data / f"prompts/{v.get('prompt')}.md"
            bad = verifier_problem(v) or ("its prompt is missing or has been changed" if v.get("prompt") and (not f.exists() or digest(f.read_text()) != v["prompt"]) else None)
            if bad:
                out.append((v.get("id"), f"bad verifier: {bad}"))
        for f in sorted(self.data.glob("runs/*.json")):
            run = read_json(f)
            if f.stem != run_id(run) or run.get("verifier") not in self.verifiers:
                out.append((f.stem, "bad run: it has been changed, or its verifier is unknown"))
        for i, rows in self.raised.items():
            seen = set()
            for x in rows:
                bad = issue_problem(x, self.verifiers.get(x.get("verifier"))) or (None if i in self.log else "unknown question") or ("settled before it was raised" if x.get("outcome") and x["issue"] not in seen else None)
                seen.add(x["issue"])
                if bad:
                    out.append((i, f"bad issue: {bad}"))
        for i, rows in self.reviews.items():
            for r in rows:
                bad = review_problem(r, self.verifiers.get(r.get("verifier"))) or (None if i in self.log else "unknown question") or ("there is no such version" if r["version"] > self.version(i) else None) or (f"no record of run {r['run']}" if r.get("run") and not (self.data / f"runs/{r['run']}.json").exists() else None)
                if bad:
                    out.append((i, f"bad review: {bad}"))
        return out


GROWS = ("history", "records", "reviews", "issues", "voided.jsonl", "verifiers.jsonl", "prompts", "runs")


def shrunk(data):
    """Files that have lost or changed something since the last commit. They should only ever be added to."""
    data = Path(data).resolve()
    git = lambda *x: subprocess.run(["git", "-C", str(data), *x], capture_output=True)
    names = git("ls-tree", "-r", "-z", "--name-only", "HEAD", "--", *GROWS)
    if names.returncode:
        return []  # not a git repository, or nothing committed
    names, out = [n for n in names.stdout.decode().split("\0") if n], []
    changed = {n for n in git("diff", "-z", "--name-only", "--relative", "HEAD", "--", *GROWS).stdout.decode().split("\0") if n}
    for n in names:
        if n in changed:
            f, old = data / n, git("show", f"HEAD:./{n}").stdout
            if not f.exists() or not f.read_bytes().startswith(old) or f.suffix != ".jsonl":
                out.append(n)
    return out
