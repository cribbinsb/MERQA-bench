"""Ask other sources' most specific questions again over collections that mix datasets.

Run it after the other importers, because it copies their questions, answers and fixes. Only questions that describe one
thing nobody would find in the added footage are listed. "nest" ties each copy to its original, so a score can be drawn against size.
Ids are hashed, because a source's name would say which part of the haystack to search.

The biggest mix has all the footage that we may share, and its questions are in data/written/haystack.json:

    {"sources": [...], "recordings": 10259, "trim": {clip: [start, end]}, "places": {"name": "A sentence saying where."}, "ask": {original id: {"place", "q"}}}

"trim" leaves out the titles and credits that the originals leave out too. "place" puts a sentence before the question, for one that's only true of
one recording, and "q" words it again. Each answer's provenance then has "left_hours": the footage still to search once that place is
found, or that kind of recording for places ending in "-all". It's with the answers so that systems don't see it. Every part of a multi-part question is listed, and only its first has a place.

    python -m merqa.build.haystack --out data
"""
import argparse
import hashlib
import re
from collections import Counter
from pathlib import Path

from ..data import Dataset, read_json
from .common import Out, rng_for

# Sources in each shared collection. PIE is left out because eight hours of it is 74 GB.
MIXES = {"mix": ("agh", "chad", "chicago", "kabr", "minerva", "otw", "police", "roundabout", "toulouse")}
MIXES["everything"] = MIXES["mix"] + ("meva", "multisensor_home", "starss23")
# Added to MEVA later. The collections stay as they were, so that the questions already asked of them don't change.
LATER = {"meva-2018-03-09-10-40-00-10-45-00-school-G639", "meva-2018-03-09-10-15-00-10-20-00-school-G423"}
PICK = {
    "police": r"(air|hou|cha)-\d+",
    "chicago": r"(?!same-radio|searched-for|in-hand|taser-colour|helicopter-2).*",
    "chad": r"sedan|paddle|paddle-colour|chair|chair-before|chase|curb|minivan|bike-minivan|hair",
    "agh": r"plate-\d|read-[12]|make-\d",
    "otw": r"needle-.*",
    "minerva": r"vcMxTGsmAS4-(0885|4693).*|-hJg2ScKAr4-35e6.*|1QiiEPNv9wM-ddfb.*|QALo9woiXLU-5d2b.*|e1Os-U5XA-E-6074.*|-18ZO2Pda2A-6e05.*|8dSWPmf0hnQ-1602.*"
               r"|iqaM4QNusng-3616.*|-0XB0BWhzNc-(2ed4|6b7a).*|3zrHa2Qh0I0-eb48.*|mv5_b50V9x8-3bc2.*|H5tOnBKITXo-1729.*|Mm1BoOVUT-U-ce07.*|no-O694RwVw-5b55.*|SKnkzv8GFeg-5175.*"
               r"|-3ab4xjUXNQ-(a843|33ae).*|8epJyi9TjZQ-5643.*|J1gKFnNU7XM-aaf8.*|rcBO-3tjtQE-f3ab.*|FadiuRRgvAw-(9c49|0879).*|tBdwetBS1DA-6491.*|j4a2X_frKZM-d1ed.*",
}


def big(out, data, written):
    """Ask the listed questions over all the footage that we may share."""
    clips, qs, answers, cols, made = {}, {}, {}, {}, Counter()
    for s in written["sources"]:
        cols |= read_json(f) if (f := data / f"sources/{s}/collections.json").exists() else {}
        clips |= {c["id"]: c for c in read_json(data / f"sources/{s}/clips.json")}
        qs |= {q["id"]: q for q in read_json(data / f"candidates/{s}/questions.json")}
        answers |= {x["id"]: x for x in read_json(data / f"candidates/{s}/answers.json")}
    if len(clips) != written["recordings"]:  # we looked for lookalikes in these recordings, and new ones would change what every question covers
        raise SystemExit(f"The biggest mix has {written['recordings']} recordings, but its sources now have {len(clips)}. Leave the new ones out, or make a new mix.")
    out.ds.clips |= clips
    trim = written["trim"]
    out.ds.collections["haystack-public"] = [{"clip": c, "start": trim[c][0], "end": trim[c][1]} if c in trim else c for c in sorted(clips)]
    left = {}  # by question, and by multi-part question, because only the first part says where
    hours = lambda ds, scope: round(sum(e - s for _, s, e in ds.scope({"scope": scope})) / 3600, 4)
    code = lambda x: hashlib.sha1(x.encode()).hexdigest()[:10]
    for i, how in written["ask"].items():
        q, ans = qs[i], answers[i]
        said = " ".join(x for x in (written["places"].get(how.get("place")), how.get("q") or q["question"]) if x)
        told = q.get("sequence", q)["id"]
        if place := how.get("place"):
            left[told] = hours(Dataset(clips, cols, {}, {}), [{"collection": place}] if place.endswith("-all") else q["scope"])
        q = {**q, "id": f"public-{code(i)}", "question": said, "scope": [{"collection": "haystack-public"}], "nest": i}
        if q.get("sequence"):
            q["sequence"] = {**q["sequence"], "id": f"haystack-public-{code(q['sequence']['id'])}"}
        made[out.add(q, {**{k: v for k, v in ans.items() if k != "id"}, "provenance": {**ans["provenance"], **({"left_hours": left[told]} if told in left else {})}})] += 1
    return made[True]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    data, made = Path(a.out), Counter()
    clips, qs, answers = {}, {}, {}
    for s in MIXES["everything"]:
        clips[s] = read_json(data / f"sources/{s}/clips.json")
        qs[s] = read_json(data / f"candidates/{s}/questions.json")
        answers |= {x["id"]: x for x in read_json(data / f"candidates/{s}/answers.json")}
    out = Out("haystack", [c for v in clips.values() for c in v if c["id"] not in LATER], a.out)
    for name, sources in MIXES.items():
        out.ds.collections[f"haystack-{name}"] = sorted(c["id"] for s in sources for c in clips[s] if c["id"] not in LATER)
    for s, pattern in PICK.items():
        for q in qs[s]:
            key = q["id"].removeprefix(f"{s}-")
            if q["type"] not in ("find_one", "choice", "read_text") or key.startswith("asked-") or q.get("sequence") or not re.fullmatch(pattern, key):
                continue
            if s == "chicago" and re.fullmatch(r"s\d+", key) and q["type"] != "find_one":
                continue  # the others don't describe their moment closely enough for this much footage
            ans = answers[q["id"]]
            for name in rng_for(q["id"]).choice((("mix",), ("everything",), ("mix", "everything"))):
                made[name] += out.add({**q, "id": f"{name}-{hashlib.sha1(q['id'].encode()).hexdigest()[:10]}", "scope": [{"collection": f"haystack-{name}"}], "nest": q["id"]},
                                      {**{k: v for k, v in ans.items() if k != "id"}, "provenance": dict(ans["provenance"])})
    if (f := data / "written/haystack.json").exists():
        made["public"] = big(out, data, read_json(f))
    out.save()
    # The clips belong to the other sources, so this one lists none of its own.
    (data / "sources/haystack/clips.json").unlink()
    print(dict(made), {n: round(sum(e - b for _, b, e in out.ds.scope({"scope": [{"collection": n}]})) / 3600, 1) for n, v in out.ds.collections.items()}, "hours")


if __name__ == "__main__":
    main()
