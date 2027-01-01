"""Transcription: write down every word said in a stated part of a recording. Marked by word error rate; see docs/scoring.md.

The words are NOTSOFAR-1's. Two professionals transcribed most meetings separately, from a microphone worn by each speaker, and a third settled what they
disagreed on. Its paper says that none of them saw a machine's version in the development and evaluation sets, so the training set isn't used. The
meetings were recorded by several devices at once, and over a third of the questions use one other than the notsofar source does. Those recordings are clips
of this source.

HoloAssist isn't used. People typed its transcripts too, but they leave out repeats and have mistakes: a speech model disagreed with 23% of the words
there, and with 7% in these meetings' clear parts.

Every part starts and ends where nobody is talking, and has no words marked as unclear. Run it after notsofar.
A speech model was run over every part. Those where it disagreed most were looked into, and none had a wrong reference.

    python -m merqa.build.transcribe --notsofar NOTSOFAR1 --out data
"""
import argparse
import hashlib
import re
from collections import Counter
from itertools import groupby
from pathlib import Path

from ..data import read_json, write_json
from ..transcript import normalise
from .common import Out, probe, rng_for
from .notsofar import URL

UNCLEAR = re.compile(r"<UNKNOWN|<ISSUE|<FL/|#ignore")
DEVICES = ("plaza", "rockfall", "plaza", "meetup", "plaza", "studio", "plaza", "panacast")  # taken in turn. The plaza clips are the notsofar source's
GAP = 0.4  # seconds with nobody talking, at each end
WANT = {  # kind: [(shortest, longest, how many)], in seconds
    "long": [(180, 900, 12)],  # these three first, as few parts suit them
    "one": [(40, 90, 3), (20, 40, 12), (10, 20, 16)],
    "turns": [(30, 75, 6), (12, 30, 14)],
    "first": [(15, 40, 10), (40, 90, 8)],
    "light": [(15, 40, 10), (40, 120, 12)],
    "heavy": [(15, 40, 10), (40, 120, 12)],
}
ASK = {
    "all": "Write down every word said from {} to {}, in the order that it's said.",
    "first": "Who speaks first from {} to {}? Write down every word that person says in that time, and nothing that anybody else says.",
    "speakers": "Write down every word said from {} to {}, and keep each speaker's words apart.",
}
RULE = "Times are minutes and seconds from the start of the clip. Write the words as they're said, including any that are repeated, and write numbers as words. Leave out fillers such as \"um\" and \"uh\", and words that are broken off. Capitals, punctuation and British or American spelling don't matter."
LINES = "Start a new line each time the speaker changes, with a name for the speaker and a colon, such as \"A: Good morning\". Any names will do, but always use the same one for the same person. If people talk at once, give each of them a line."


def clock(t):
    return f"{int(t // 60)}:{t % 60:04.1f}"


def tidy(text):
    return re.sub(r"\s+([,.?!'])", r"\1", " ".join(re.sub(r"<[^>]*>", " ", text).split()))


def stretches(talk, end, shortest, longest):
    """Every (start, end, utterances) that begins and ends in a gap, with nothing unclear in it."""
    cuts, last = [], 0
    for n, u in enumerate(talk):
        if u["start"] - last >= GAP:
            cuts.append((min((last + u["start"]) / 2, last + 1) if n else max(0, u["start"] - 1), max((last + u["start"]) / 2, u["start"] - 1), n))  # where a part before it ends, and where one from here starts
        last = max(last, u["end"])
    if end - last >= GAP:
        cuts.append((min((last + end) / 2, last + 1), end, len(talk)))
    for i, (_, s, a) in enumerate(cuts):
        for e, _, b in cuts[i + 1:]:
            if e - s > longest or any(u["unclear"] for u in talk[a:b]):
                break
            if e - s >= shortest:
                yield round(s, 1), round(e, 1), talk[a:b]


def kind(part, seconds):
    """Which kind of question a part of a meeting suits, or None."""
    said = [u for u in part if u["words"]]
    who, words = {u["who"] for u in part}, [w for u in said for w in u["words"]]
    if len(words) < max(12, 1.2 * seconds):
        return None
    if len(who) == 1:
        return "one"
    talk = sum(e - s for s, e in words)
    both = sum(max(0, min(a[1], b[1]) - max(a[0], b[0])) for i, x in enumerate(said) for y in said[i + 1:] if x["who"] != y["who"] and y["start"] < x["end"] for a in x["words"] for b in y["words"])
    share, count = both / talk, Counter(u["who"] for u in said)
    if seconds >= 180:
        return "long"
    if len(count) > 1 and share == 0 and all(a["end"] <= b["start"] + 0.05 for a, b in zip(part, part[1:])):
        return "turns"
    first = said[0]["who"]
    if 0.02 < share < 0.15 and sum(u["who"] == first for u in said) > 1 and min(u["start"] for u in said if u["who"] != first) - said[0]["start"] > 1 and sum(len(u["words"]) for u in said if u["who"] == first) >= 12 and part[0]["who"] == first:
        return "first" if int(hashlib.sha1(str(part[0]).encode()).hexdigest(), 16) % 2 else "light"
    return "light" if 0.01 < share < 0.08 else "heavy" if share > 0.15 else None


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--notsofar", required=True)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    root, data, rng = Path(a.notsofar), Path(a.out), rng_for("transcribe")
    theirs = {c["id"]: c for c in read_json(data / "sources/notsofar/clips.json")}
    made, rooms = Counter(), Counter()
    key = lambda c, s, e, k: hashlib.sha1(f"{c}|{s}|{e}|{k}".encode()).hexdigest()[:10]

    # Every recording of every meeting
    meetings = {}
    for f in sorted(f for d in ("dev_set", "eval_set") for f in root.glob(f"benchmark-datasets/{d}/*/MTG/*/gt_transcription.json")):
        c, found = "notsofar-" + f.parent.name.lower().replace("_", "-"), {}
        for w in sorted(f.parent.glob("sc_*/ch0.wav")):
            found.setdefault(w.parent.name.split("_")[1], []).append(w)
        talk = [{"who": u["speaker_id"], "start": u["start_time"], "end": u["end_time"], "text": u["text"], "unclear": bool(UNCLEAR.search(u["text"])),
                 "words": [(s, e) for w, s, e in u["word_timing"] if not w.startswith("<")]} for u in read_json(f)]
        meetings[c] = {"talk": sorted(talk, key=lambda u: (u["start"], u["end"])), "room": read_json(f.with_name("gt_meeting_metadata.json"))["Room"], "wavs": found, "name": f.parent.name.replace("MTG_", "meeting ")}
    pool = {k: [] for k in WANT}
    for c, m in meetings.items():
        for s, e, part in stretches(m["talk"], theirs[c]["part"]["end"], 10, 900):
            if k := kind(part, e - s):
                pool[k].append((c, s, e, part))
    for k in pool:
        rng.shuffle(pool[k])

    out, used, turn = Out("transcribe", theirs.values(), a.out), Counter(), 0

    def add(c, s, e, k, ask, value,):
        i = key(c, s, e, k)
        rule = f"{LINES} {RULE}" if ask == "speakers" else RULE
        return out.add({"id": i, "type": "transcribe", "category": "audio_only", "question": ASK[ask].format(clock(s), clock(e)), "rule": rule, "scope": [{"clip": c, "start": s, "end": e}], "use": ["audio"],
                        "taxonomy": {"needs": ["speech"], "combine": False, "steps": ["describe"]}},
                       {"value": value, "provenance": {"route": "generated", "complete": "source"}})

    def device(m, n):
        """The recording to use, and its clip."""
        name = next(d for d in DEVICES[n % 8:] + DEVICES if d in m["wavs"])
        return name, m["wavs"][name][n // 8 % len(m["wavs"][name])]

    for k, sizes in WANT.items():
        for low, high, n in sizes:
            todo = [x for x in pool[k] if low <= x[2] - x[1] < high]
            if k == "long":
                todo.sort(key=lambda x: x[1] - x[2])
            while n:
                free = [x for x in todo if used[x[0]] < 2]
                if not free:
                    break  # fewer parts suit this than were wanted
                c, s, e, part = min(free, key=lambda x: (used[x[0]], rooms[meetings[x[0]]["room"]] if k != "long" else 0))
                todo.remove((c, s, e, part))
                m = meetings[c]
                name, wav = device(m, turn)
                here = c if name == "plaza" else f"{c}-{wav.parent.name[3:].replace('_', '-')}"
                if here not in out.ds.clips:
                    rel = str(wav.relative_to(root))
                    out.ds.clips[here] = {**theirs[c], "id": here, "camera": f"{m['name']}, {wav.parent.name[3:].replace('_', ' ')}", "audio": {"file": f"NOTSOFAR1/{rel}", "url": URL + rel, "bytes": wav.stat().st_size, "licence": "CC-BY-4.0"},
                                          "part": {"start": 0, "end": round(probe(wav)[0], 2)}}
                said = [u for u in part if normalise(u["text"])]
                if k == "first":
                    said = [u for u in said if u["who"] == said[0]["who"]]
                if k in ("light", "heavy", "long"):
                    names = {w: chr(65 + i) for i, w in enumerate(dict.fromkeys(u["who"] for u in said))}
                    value = [{"speaker": names[w], "text": " ".join(tidy(u["text"]) for u in us)} for w, us in groupby(said, key=lambda u: u["who"])]
                else:
                    value = " ".join(tidy(u["text"]) for u in said)
                if add(here, s, e, k, {"first": "first", "one": "all", "turns": "all"}.get(k, "speakers"), value):
                    n -= 1
                    turn += 1
                    used[c] += 1
                    rooms[m["room"]] += 1
                    made[k] += 1

    out.save()
    f = data / "sources/transcribe/clips.json"
    write_json(f, [c for c in read_json(f) if c["id"] not in theirs])
    print(dict(made), f"{len(rooms)} rooms,", sum(len(normalise(t)) for x in out.ds.answers.values() for t in ([x["value"]] if isinstance(x["value"], str) else [v["text"] for v in x["value"]])), "words")


if __name__ == "__main__":
    main()
