"""Ask other sources' most specific questions again over collections that mix datasets.

Run it after the other importers, because it copies their questions, answers and fixes. Only questions that describe one
thing nobody would find in the added footage are listed. "nest" ties each copy to its original, so a score can be drawn against size.
Ids are hashed, because a source's name would say which part of the haystack to search.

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
    out.save()
    # The clips belong to the other sources, so this one lists none of its own.
    (data / "sources/haystack/clips.json").unlink()
    print(dict(made), {n: round(sum(out.ds.duration(c) for c in v) / 3600, 1) for n, v in out.ds.collections.items()}, "hours")


if __name__ == "__main__":
    main()
