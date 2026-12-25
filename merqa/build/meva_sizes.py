"""Measure how large each labelled MEVA event is in the frame, from its box tracks.

    python -m merqa.build.meva_sizes --repo meva-data-repo --out sizes.json
"""
import argparse
import re
from collections import Counter
from multiprocessing import Pool
from pathlib import Path
from statistics import median

import yaml

from ..data import write_json

GEOM = re.compile(r"'?(g0|id1|ts0)'?: '?([-\d. ]+)")
FOLDER = "annotation/DIVA-phase-2/MEVA/kitware"


def read_activities(path):
    """[(activity, first frame, last frame, actor ids)]. The files come in two styles, both YAML."""
    out, stated = [], Counter()
    for rec in yaml.load(Path(path).read_text(), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)) or []:
        if "meta" in rec:
            m = re.fullmatch(r"(\w+) (\d+) instances", str(rec["meta"]))
            if m:
                stated[m[1]] += int(m[2])
            continue
        act = rec["act"]
        (name,) = act["act2"]
        if name.startswith("empty"):
            continue
        (span,) = act["timespan"]
        s, e = span["tsr0"]
        out.append((name, s, e, [x["id1"] for x in act.get("actors", [])]))
    got = Counter(x[0] for x in out)
    if stated and stated != got:
        raise ValueError(f"{path}: the file says {dict(stated - got)} more and {dict(got - stated)} fewer events than were read")
    return out


def one(path):
    path = Path(path)
    name, acts, want = path.name[: -len(".activities.yml")], read_activities(path), {}
    for n, (_, s, e, ids) in enumerate(acts):
        for i in ids:
            want.setdefault(i, []).append((n, s, e))
    text = (path.parent / f"{name}.types.yml").read_text().replace("'", "")
    kinds = {}
    for line in text.splitlines():
        i, k = re.search(r"id1: (\d+)", line), re.search(r"cset3: \{ ?(\w+):", line)
        if i and k:
            kinds[int(i[1])] = k[1]
    heights = [{} for _ in acts]
    if acts:
        with open(path.parent / f"{name}.geom.yml") as f:
            for line in f:
                f3 = dict(GEOM.findall(line))
                if "g0" in f3 and int(f3["id1"]) in want:
                    i, t, box = int(f3["id1"]), int(f3["ts0"]), f3["g0"].split()
                    for k, s, e in want[i]:
                        if s <= t <= e:
                            heights[k].setdefault(i, []).append(float(box[3]) - float(box[1]))
    out = []
    for (a, s, e, _), h in zip(acts, heights):
        by = {}
        for i, v in h.items():
            by[kinds.get(i, "?")] = max(by.get(kinds.get(i, "?"), 0), round(median(v)))
        out.append([a, s, e, by])
    return name, out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", required=True)
    p.add_argument("--out", required=True)
    a = p.parse_args()
    files = sorted(map(str, Path(a.repo, FOLDER).rglob("*.activities.yml")))
    with Pool(8) as pool:
        write_json(a.out, dict(pool.imap_unordered(one, files, 4)))


if __name__ == "__main__":
    main()
