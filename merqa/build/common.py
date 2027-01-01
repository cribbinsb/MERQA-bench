"""Helpers shared by the importers."""
import random
import re
import subprocess
from datetime import timezone
from pathlib import Path

from ..check import LETTERS, check_dataset
from ..data import Dataset, digest, read_json, write_json
from ..fixes import Fixes
from ..hide import salt
from ..taxonomy import MOMENTS


def probe(path):
    """(duration in seconds, has audio) of a media file."""
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type:format=duration", "-of", "default=nk=1:nw=1", str(path)],
                         capture_output=True, text=True, check=True).stdout.split()
    return float(out[-1]), "audio" in out


def rng_for(name):
    """Random choices that come out the same on every build. Set MERQA_SALT for held-out questions, or this code would give the answers away."""
    return random.Random(name + salt() if isinstance(name, str) else name)


def utc(t):
    """A time with a time zone, written the one way clips store it."""
    return t.astimezone(timezone.utc).isoformat(timespec="milliseconds" if t.microsecond else "seconds").replace("+00:00", "Z")


def existing(out, source):
    """Ids from the last build. Importers choose these first, so a fix doesn't swap unrelated questions."""
    f = Path(out, f"candidates/{source}/questions.json")
    old = {q["id"] for q in read_json(f)} if f.exists() else set()
    f = f.with_name("attention.json")
    return old | ({x["id"] for x in read_json(f)} if f.exists() else set()) | {x["question"] for x in Fixes(out, source).all if "question" in x}


def last_options(out, source):
    """The last build's options, by question. Wrong answers are drawn to balance the whole set, so drawing them again would change them."""
    f = Path(out, f"candidates/{source}/questions.json")
    if not f.exists():
        return {}
    g = f.with_name("answers.json")
    drawn = {a["id"]: a["provenance"].get("drawn") for a in read_json(g)} if g.exists() else {}
    return {q["id"]: drawn.get(q["id"]) or q["options"] for q in read_json(f) if "options" in q}


def save(ds, source, out, fixes):
    """Apply question fixes, write the questions and answers, and say what changed."""
    todo, folder = fixes.apply(ds), Path(out, "candidates", source)
    for a in ds.answers.values():
        a["provenance"].setdefault("origin", source)  # its entry in data/origins.json
    old = {}
    if (folder / "questions.json").exists():
        a = {x["id"]: x for x in read_json(folder / "answers.json")}
        old = {q["id"]: digest([q, a[q["id"]]]) for q in read_json(folder / "questions.json")}
    new = {i: digest([q, ds.answers[i]]) for i, q in ds.questions.items()}
    write_json(folder / "questions.json", list(ds.questions.values()))
    write_json(folder / "answers.json", list(ds.answers.values()))
    write_json(folder / "attention.json", todo)
    print(f"{source}: {len(new)} questions. Since the last build: {len(new.keys() - old.keys())} new, {len(old.keys() - new.keys())} gone, "
          f"{sum(old[i] != new[i] for i in old.keys() & new.keys())} changed. {len(fixes.all)} fixes, {len(todo)} need another look")
    for x in todo[:10]:
        print(f"  {x['id']}: {x['problem']}")


SETTLE = "If the footage can't settle it, the answer is \"can't tell\"."  # on every question that has an answer, so that it isn't a clue. Something is always said where a transcript is asked for
INTO = "Times such as 5:38 are minutes and seconds from the start of the clip."
INTO_SOURCES = ("bddx", "cuts", "juelich", "l2d", "mot", "pie", "roundabout", "stanford", "streetscene", "toulouse")  # elsewhere, a time like that may be read off a clock in the picture


def settle(q):
    if q["type"] not in (*MOMENTS, "transcribe") and SETTLE not in (q.get("rule") or ""):
        q["rule"] = f"{q.get('rule') or ''} {SETTLE}".strip()


def ladder(rng, right, step=1.25, n=8):
    """n - 1 wrong amounts for a right one, evenly spread, with the right one equally likely to come anywhere in order of size."""
    unit = next(u for u in (100, 50, 10, 5, 1) if right % u == 0 and right * (step - 1) >= 1.5 * u or u == 1)  # as round as the right one
    k, out = rng.randrange(n), []
    for i in range(n):
        if i != k:
            x = right * step ** (i - k)
            out.append(int(unit * round((x + (rng.uniform(-0.03, 0.03) * x if unit == 1 else 0)) / unit)))
    return out if len({right, *out}) == n and min(out) > 0 else []


def like(rng, often, n, but=()):
    """n different wrong answers, each as likely to turn up as it is to be the right answer elsewhere, so that common answers don't stand out."""
    left, out = {k: w for k, w in sorted(often.items()) if k not in but and w > 0}, []
    while left and len(out) < n:
        out.append(rng.choices(list(left), list(left.values()))[0])
        del left[out[-1]]
    return out


def fair(rng, often, right, share, n=7, but=()):
    """Like like(), but it also leans towards answers that have been right more often than their share so far.

    Empty if this one has been right too often already. Call share_out with the options once the question is in.
    """
    if share[right] > 1:
        return []
    return like(rng, {k: w * 8 ** share[k] for k, w in often.items()}, n, (right, *but))


def share_out(share, options, right):
    for k in options:
        share[k] += (k == right) - 1 / len(options)


def fair_four(rng, items, name, seen, ok=lambda four: True):
    """Four things for "Which starts first?", chosen so that each thing is right about a quarter of the times it's offered.

    Without this, whatever usually comes first would be a safe guess. seen keeps the balance; pass the result to tally once the question is in.
    """
    tries = [four for four in (rng.sample(items, 4) for _ in range(60)) if ok(four)]
    best = min(tries, key=lambda four: seen[name(min(four))] - sum(seen[name(x)] for x in four) / 4, default=None)
    return best if best and seen[name(min(best))] <= 1 else None


def tally(seen, four, name):
    for x in four:
        seen[name(x)] += 0.75 if x == min(four) else -0.25


class Out:
    """Collects one source's questions, keeping only those the checker accepts."""

    def __init__(self, source, clips, out, fixes=None):
        self.source, self.out, self.rejected = source, Path(out), []
        self.ds, self.fixes = Dataset({c["id"]: c for c in clips}), fixes or Fixes(out, source)

    def add(self, q, a):
        q["id"] = a["id"] = f"{self.source}-{q['id']}"
        a.setdefault("checking", "extended")
        a["provenance"] = {**a.get("provenance", {}), "source": self.source}  # its own copy, as importers share one between questions
        a.setdefault("group", self.ds.clips[self.ds.scope(q)[0][0]]["group"])
        if self.source in INTO_SOURCES and re.search(r"\b\d{1,2}:\d\d\b", " ".join([q["question"], *(q.get("options") or {}).values()])) and INTO not in (q.get("rule") or ""):
            q["rule"] = f"{q.get('rule') or ''} {INTO}".strip()
        settle(q)
        bad = [m for i, m in check_dataset(Dataset(self.ds.clips, self.ds.collections, {q["id"]: q}, {q["id"]: a})) if i == q["id"]]
        if q["id"] in self.ds.questions:
            bad.append("duplicate id")
        if bad:
            self.rejected.append((q["id"], bad[0]))
            return False
        self.ds.questions[q["id"]], self.ds.answers[q["id"]] = q, a
        return True

    def save(self):
        save(self.ds, self.source, self.out, self.fixes)
        used = {c for q in self.ds.questions.values() for c, _, _ in self.ds.scope(q)} | {self.ds.picture(q)["clip"] for q in self.ds.questions.values() if q.get("picture")}
        cols = {e["collection"] for q in self.ds.questions.values() for e in q["scope"] if "collection" in e}
        if cols:
            write_json(self.out / f"sources/{self.source}/collections.json", {k: v for k, v in sorted(self.ds.collections.items()) if k in cols})
        write_json(self.out / f"sources/{self.source}/clips.json", [c for i, c in self.ds.clips.items() if i in used])
        for r in self.rejected[:5]:
            print("  rejected", *r)
