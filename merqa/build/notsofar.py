"""Questions about what's said in NOTSOFAR-1's recorded meetings. There's no picture.

Everything said was transcribed, with a time for each word, so "every time a word is said" is complete. A word
is skipped in a meeting where any mention has no time.

    python -m merqa.build.notsofar --root NOTSOFAR1 --out data
"""
import argparse
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..data import read_json
from . import written
from .common import LETTERS, Out, existing, probe, rng_for

URL = "https://huggingface.co/datasets/microsoft/NOTSOFAR/resolve/main/"
WANT = {"all_one": 60, "all_ten": 40, "all": 30, "count": 30, "yes": 20, "no": 20, "which": 30, "people": 30}
GAP = 3  # seconds; closer mentions are one moment


def related(a, b):
    """Probably forms of the same word, such as ticket and tickets."""
    stem = min(len(a), len(b)) - 1
    return a != b and abs(len(a) - len(b)) <= 3 and a[:stem] == b[:stem]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    root, clips, said, untimed, people = Path(a.root), [], {}, {}, {}
    folders = sorted(f.parent for f in root.glob("benchmark-datasets/*/*/MTG/*/gt_transcription.json"))
    wavs = {}
    for f in folders:
        found = sorted(f.glob("sc_*/ch0.wav"))
        wavs[f] = next((w for w in found if "plaza" in str(w)), found[0])
    with ThreadPoolExecutor(8) as pool:
        lengths = dict(zip(folders, pool.map(lambda f: probe(wavs[f])[0], folders)))
    for f in folders:
        rel, cid = str(wavs[f].relative_to(root)), "notsofar-" + f.name.lower().replace("_", "-")
        clips.append({"id": cid, "dataset": "notsofar", "category": "audio_only", "group": cid, "camera": f.name.replace("MTG_", "meeting "),
                      "audio": {"file": f"NOTSOFAR1/{rel}", "url": URL + rel, "bytes": wavs[f].stat().st_size, "licence": "CC-BY-4.0"},
                      "part": {"start": 0, "end": round(lengths[f], 2)}, "start_utc": None, "has_audio": True})
        said[cid], untimed[cid] = defaultdict(list), set()
        talk = read_json(f / "gt_transcription.json")
        people[cid] = len({u["speaker_id"] for u in talk if u["word_timing"]})
        for u in talk:
            for w, s, e in u["word_timing"]:
                if s < lengths[f]:
                    said[cid][w.lower()].append((s, min(e, lengths[f]), True))
            timed = {w.lower() for w, _, _ in u["word_timing"]}
            untimed[cid] |= set(re.findall(r"[a-z'-]+", u["text"].lower())) - timed
    out = Out("notsofar", clips, a.out)
    unsure = defaultdict(list)  # mentions a person couldn't make out
    for w, c in sorted({(x["label"], x["clip"]) for x in out.fixes.all if x.get("label") and x["clip"] in said}):
        got = out.fixes.label(w, c, said[c].pop(w, ()))
        unsure[w] += [{"clip": c, "start": s, "end": e} for s, e, clear in got if not clear]
        if any(t[2] for t in got):
            said[c][w] = [t for t in got if t[2]]
    ids, old, length = [c["id"] for c in clips], existing(a.out, "notsofar"), {c["id"]: c["part"]["end"] for c in clips}
    df = Counter(w for c in ids for w in said[c])
    good = sorted(w for w in df if re.fullmatch("[a-z]{6,}", w) and df[w] <= 40 and not any(w in untimed[c] for c in ids))
    kin = {w: [x for x in df if related(w, x)] for w in good}
    tens = {f"notsofar-ten-{n + 1}": sorted(ids)[n * 10:n * 10 + 10] for n in range(len(ids) // 10)}
    out.ds.collections.update({"notsofar-all": ids, **tens})

    def moments(w, c):
        got = []
        for s, e, _ in sorted(said[c].get(w, ())):
            s, e = max(0, s - 0.25), min(length[c], e + 0.25)
            if got and s - got[-1]["end"] <= GAP:
                got[-1]["end"] = round(e, 2)
            else:
                got.append({"clip": c, "start": round(s, 2), "end": round(e, 2)})
        return got

    def find(key, w, cs, scope, where):
        ev = [v for c in cs for v in moments(w, c)]
        # Other forms of the word are neither required nor wrong.
        maybe = [v for v in [*(v for x in kin[w] for c in cs for v in moments(x, c)), *(v for v in unsure[w] if v["clip"] in cs)] if not any(v["clip"] == o["clip"] and v["start"] < o["end"] and o["start"] < v["end"] for o in ev)]
        return out.add({"id": key, "type": "find_all", "category": "audio_only", "question": f'Find every time someone says the word "{w}" {where}.',
                        "rule": f"Mentions within {GAP} seconds of each other are one moment. Other forms of the word, such as a plural, are optional.", "scope": scope, "use": ["audio"],
                        "taxonomy": {"needs": ["speech"], "combine": False, "steps": ["find"]}},
                       {"events": [[v] for v in ev], "ignore": maybe, "provenance": {"route": "generated", "complete": "source", "label": w}})

    made, per, used = Counter(), Counter(), Counter()
    has = {w: [c for c in ids if w in said[c]] for w in good}
    jobs = [(k, w, c) for k in ("all_one", "count", "yes", "which") for w in good for c in has[w]]
    jobs += [("no", w, c) for w in good for c in rng_for(f"no {w}").sample(ids, 3) if w not in said[c]]
    jobs += [("all_ten", w, t) for w in good for t in tens] + [("all", w, "all") for w in good] + [("people", "", c) for c in ids]
    turn = {j: rng_for(" ".join(j)).random() for j in jobs}
    # Ids mustn't give the answer away.
    key = lambda j: "-".join(x for x in ({"yes": "said", "no": "said"}.get(j[0], j[0].replace("_", "-")), j[1], "" if j[0] == "which" else j[2].replace("notsofar-", "")) if x)
    for j in sorted(jobs, key=lambda j: (f"notsofar-{key(j)}" not in old, turn[j])):
        k, w, c = j
        if made[k] >= WANT[k] or per[c, k] >= (2 if k == "all_ten" else 1) and c != "all" or w and used[w] >= 1:
            continue
        ok, speech = False, {"needs": ["speech"], "combine": False}
        prov = {"provenance": {"route": "generated", "complete": "source"}}
        near = w and any(x in said.get(c, ()) for x in kin[w])
        base = {"id": key(j), "category": "audio_only", "scope": [{"clip": c}], "use": ["audio"]}
        if k == "all_one" and 2 <= len(moments(w, c)) <= 8:
            ok = find(key(j), w, [c], [{"clip": c}], "in this meeting")
        elif k == "all_ten":
            n = sum(len(moments(w, x)) for x in tens[c])
            if 2 <= n <= 12 and sum(w in said[x] for x in tens[c]) >= 2:
                ok = find(key(j), w, tens[c], [{"collection": c}], "in these ten meetings")
        elif k == "all" and 3 <= df[w] <= 12:
            ok = find(key(j), w, ids, [{"collection": "notsofar-all"}], "in any of the meetings")
        elif k == "count" and not near and 2 <= len(said[c][w]) <= 6:
            ok = out.add({**base, "type": "count", "question": f'How many times is the word "{w}" said in this meeting?', "rule": "Count every mention, even ones close together.",
                          "taxonomy": {**speech, "steps": ["find", "count"]}}, {"value": len(said[c][w]), "events": [], **prov})
        elif k in ("yes", "no") and not near:
            ok = out.add({**base, "type": "yes_no", "question": f'Does anyone say the word "{w}" in this meeting?', "rule": "Only this exact word counts.",
                          "taxonomy": {**speech, "steps": ["find"]}}, {"value": k, "events": [[v] for v in moments(w, c)] if k == "yes" else [], **prov})
        elif k == "which" and not near and df[w] >= 3 and len(said[c][w]) >= 2:
            rng = rng_for(f"which {w} {c}")
            wrong = [x for x in ids if w not in said[x] and not any(y in said[x] for y in kin[w])]
            four = [c, *rng.sample(wrong, min(7, len(wrong)))]
            rng.shuffle(four)
            ok = out.add({**base, "type": "choice", "question": f'In which of these meetings does someone say the word "{w}"?', "scope": [{"clip": x} for x in sorted(four)],
                          "options": {l: x.replace("notsofar-mtg-", "Meeting ") for l, x in zip(LETTERS, four)}, "taxonomy": {**speech, "steps": ["find"]}},
                         {"value": LETTERS[four.index(c)], "events": [[v] for v in moments(w, c)], **prov})
        elif k == "people":
            ok = out.add({**base, "type": "count", "question": "How many different people speak in this meeting?", "rule": "Count everyone who says at least one word.",
                          "taxonomy": {"needs": ["speech"], "combine": False, "steps": ["count"]}}, {"value": people[c], "events": [], **prov})
        if ok:
            made[k] += 1
            per[c, k] += 1
            used[w] += 1 if w else 0
    print(dict(made))
    written.add(out, written.read(a.out, "notsofar"))
    out.save()


if __name__ == "__main__":
    main()
