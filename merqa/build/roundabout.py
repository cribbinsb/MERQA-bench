"""Vehicles passing four roundabouts along one road, filmed by four synchronised cameras.

RoundaboutHD labels every vehicle on every camera, says which ones are the same, and lists colour, make and kind.

    python -m merqa.build.roundabout --root bath_1574/RoundaboutHD --out data
"""
import argparse
import hashlib
import re
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from ..data import read_json
from ..picture import hide
from . import written
from .common import LETTERS, Out, existing, like, probe, rng_for

FPS, CAMS = 15, (1, 2, 3, 4)
PAGE = "https://researchdata.bath.ac.uk/1574/"
KINDS = {"SUV and Offroaders": "SUV", "Small Passenger Vehicles": "car", "Pick Up": "pickup truck", "Commercial Van": "van",
         "Heavy Duty Trucks": "lorry", "People Carriers and MPV": "minivan"}
COLOURS = {"white": "white", "red": "red", "yellow": "yellow", "orange": "orange", "teal": "teal", "green": "green", "dark green": "green",
           "blue": "blue", "dark blue": "blue", "black": "black", "brown": "brown", "golden": "gold", "gold": "gold", "dark red": "red", "silver": "silver", "grey": "grey"}
# Colours someone could fairly mix up on a dull day. These aren't counted as wrong.
LIKE = {"white": {"silver", "gold"}, "red": {"orange", "brown"}, "blue": {"black", "teal", "grey"}, "teal": {"blue", "green"}, "yellow": {"gold", "orange"}, "orange": {"red", "yellow", "gold"},
        "green": {"black", "teal"}, "black": {"grey", "blue", "green", "brown", "red"}, "grey": {"silver", "black", "blue"}, "silver": {"grey", "white", "gold"}, "gold": {"brown", "silver"}, "brown": {"gold", "red", "black"}}
# Kinds that look alike, for the same reason.
NEAR = {"car": {"SUV", "minivan"}, "SUV": {"car", "minivan"}, "minivan": {"car", "SUV", "van"}, "pickup truck": {"lorry"}, "van": {"minivan", "lorry"}, "lorry": {"van", "pickup truck"}}
PLURAL = {"pickup truck": "pickup trucks", "van": "vans", "lorry": "lorries"}
RULE = "Count vehicles on the road, including any waiting to enter the roundabout, from when each can first be made out to when it leaves the picture. Ignore parked vehicles."
LORRY = " A lorry is a heavy truck; pickup trucks and vans are separate kinds."
PICTURE_RULE = ("The picture is from another camera on the same road, during the same ten minutes. A number plate in it may be blurred. Only this very vehicle counts, not another that's like it, and it may never appear. "
                "Each time runs from when it can first be made out to when it leaves the picture.")
WANT = {"kind": 40, "later": 40, "next": 25, "first": 20, "count": 16, "colour": 25}

# Vehicles shown in a picture from one camera and looked for on others: camera, vehicle, frame, question type, cameras to search, and the number plate (or driver) to blur.
# Each was picked by eye, after looking at every vehicle of the same kind and a similar colour on all four cameras, because nothing else there looks the same.
# Everything a detector finds that has no label was looked at too, so the ones with no other sighting really don't have one.
PICTURED = [
    (4, 283, 7023, "choice", "123", (0.33, 0.905, 0.35, 0.943)), (3, 195, 3332, "choice", "124"), (2, 124, 2578, "choice", "134", (0.253, 0.886, 0.277, 0.925)),
    (1, 291, 4908, "find_all", "234", (0.337, 0.386, 0.348, 0.4)), (1, 384, 6604, "find_first", "234", (0.118, 0.908, 0.152, 0.954)),
    (4, 285, 7107, "find_all", "123", (0.409, 0.535, 0.422, 0.554)), (4, 145, 3383, "find_all", "123", (0.42, 0.517, 0.428, 0.541)), (3, 377, 6788, "count", "124"),
    (4, 272, 6845, "find_first", "123", (0.439, 0.532, 0.453, 0.553)), (2, 338, 7602, "find_first", "134", (0.2, 0.922, 0.225, 0.961)), (2, 91, 2074, "find_first", "134"),
    (2, 357, 7902, "count", "134"), (4, 359, 8748, "find_all", "123"), (4, 185, 5178, "yes_no", "23"), (1, 236, 4177, "choice", "234"), (2, 163, 3646, "count", "134"),
    (2, 136, 3063, "find_first", "134", (0.489, 0.532, 0.509, 0.566)), (4, 57, 1243, "yes_no", "123", (0.607, 0.575, 0.621, 0.604)), (4, 330, 8340, "count", "12"),
    (1, 123, 1914, "find_all", "234", (0.425, 0.326, 0.436, 0.345)), (1, 194, 3199, "yes_no", "234", (0.429, 0.324, 0.441, 0.342)),
    (4, 166, 4283, "count", "123", (0.389, 0.903, 0.417, 0.952)), (1, 444, 7537, "find_first", "234", (0.423, 0.486, 0.438, 0.512)),
    (2, 375, 8274, "find_all", "134", (0.532, 0.582, 0.55, 0.611)), (4, 89, 2522, "choice", "123"), (4, 313, 7980, "find_all", "123", (0.079, 0.904, 0.1, 0.937)),
    (4, 84, 2214, "find_all", "12", (0.345, 0.943, 0.368, 0.978)), (4, 191, 5286, "yes_no", "123"), (2, 231, 4765, "choice", "134", (0.187, 0.934, 0.217, 0.991)),
    (1, 223, 4178, "find_first", "234"), (2, 254, 5462, "count", "134"), (2, 141, 3102, "find_first", "134", (0.211, 0.875, 0.237, 0.919)),
    (3, 128, 2048, "find_all", "124", (0.294, 0.89, 0.322, 0.94)), (2, 204, 4288, "find_all", "134"), (1, 15, 344, "yes_no", "234"),
    (3, 29, 569, "find_all", "124", (0.036, 0.379, 0.049, 0.411)), (1, 152, 2520, "count", "234"), (4, 119, 2920, "choice", "123"), (2, 360, 8121, "yes_no", "134"),
    (4, 65, 1565, "find_all", "123"), (4, 56, 1422, "count", "123"), (3, 328, 5922, "choice", "124", (0.285, 0.895, 0.307, 0.931)),
    (3, 494, 8760, "yes_no", "124", (0.576, 0.558, 0.599, 0.591)), (4, 25, 416, "find_all", "123"), (3, 515, 8937, "count", "124", (0.584, 0.584, 0.6, 0.613)),
    (1, 55, 624, "yes_no", "2"),
]


def clock(t):
    return f"{int(t) // 60}:{int(t) % 60:02}"


def sheets(path):
    """Each camera's {vehicle number: (colour, make, model, kind, notes)}."""
    ns, z = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}", zipfile.ZipFile(path)
    words = ["".join(t.text or "" for t in s.iter(ns + "t")) for s in ET.fromstring(z.read("xl/sharedStrings.xml"))]
    for cam in CAMS:
        out = {}
        for r in ET.fromstring(z.read(f"xl/worksheets/sheet{cam}.xml")).iter(ns + "row"):
            row = {}
            for c in r:
                v = c.find(ns + "v")
                if v is not None:
                    row[re.match(r"[A-Z]+", c.get("r"))[0]] = (words[int(v.text)] if c.get("t") == "s" else v.text).strip()
            if row.get("A", "").isdigit():
                rest = [row.get(k) for k in "EFG" if row.get(k)]
                kind = next((KINDS[x] for x in rest if x in KINDS), None)
                out[int(row["A"])] = (row.get("B", "").lower(), row.get("C", ""), row.get("D", ""), kind, " ".join(x for x in rest if x not in KINDS))
        yield cam, out


def load(root):
    """Single-camera vehicles {(cam, id): {...}}, and the same vehicle across cameras {id: {cam: key}}."""
    root, cars, boxes = Path(root), {}, defaultdict(dict)
    info = dict(sheets(root / "Vehicle_statistic.xlsx"))
    for cam in CAMS:
        for line in open(root / f"imagesc00{cam}/SCT/SCT_GT.txt"):
            f, i, x1, y1, x2, y2, *_ = map(float, line.split())
            boxes[cam, int(i)][int(f)] = (x1, y1, x2, y2)
    for (cam, i), b in boxes.items():
        colour, make, model, kind, note = info[cam].get(i, ("", "", "", None, ""))
        size = sorted((y2 - y1) for _, y1, _, y2 in b.values())
        cars[cam, i] = {"cam": cam, "s": (min(b) - 1) / FPS, "e": max(b) / FPS, "colour": COLOURS.get(colour), "dark": colour.startswith("dark"), "make": make, "model": model, "kind": kind, "note": note, "size": size[-1], "boxes": b,
                        "split": "two id" in note or "Same to" in note}
    links = defaultdict(lambda: defaultdict(Counter))
    index = defaultdict(list)
    for (cam, i), b in boxes.items():
        for f, x in b.items():
            index[cam, f].append((i, x))
    for line in open(root / "Multi_CAM_Ground_Turth.txt"):
        cam, i, f, x, y, w, h, *_ = map(float, line.split())
        for off in (0, 1):  # in case one file counts frames from 0 and the other from 1
            for j, (x1, y1, x2, y2) in index[int(cam), int(f) + off]:
                iw, ih = min(x + w, x2) - max(x, x1), min(y + h, y2) - max(y, y1)
                if iw > 0 and ih > 0 and iw * ih > 0.5 * (w * h + (x2 - x1) * (y2 - y1) - iw * ih):
                    links[int(i)][int(cam)][j] += 1
    same = {i: {c: (c, n.most_common(1)[0][0]) for c, n in v.items() if n.most_common(1)[0][1] >= 20} for i, v in links.items()}
    return cars, same


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    cars, same = load(a.root)
    clips, length = [], {}
    for c in CAMS:
        f = Path(a.root, f"imagesc00{c}/video.mp4")
        length[c], audio = probe(f)
        clips.append({"id": f"roundabout-cam{c}", "dataset": "roundabout", "category": "cctv", "group": "roundabout", "camera": f"camera {c}",
                      "video": {"file": f"bath_1574/RoundaboutHD/imagesc00{c}/video.mp4", "page": PAGE, "bytes": f.stat().st_size, "licence": "Not stated for the video"},
                      "part": {"start": 0, "end": round(length[c], 2)}, "start_utc": None, "sync": "roundabout", "has_audio": audio})
    # A linked vehicle must look the same in each camera's list, or the link or the list is wrong.
    whole = {i: v for i, v in same.items() if len(v) > 1 and len({(cars[k]["kind"], cars[k]["colour"]) for k in v.values()}) == 1 and None not in (cars[next(iter(v.values()))][x] for x in ("kind", "colour"))}
    print(f"{len(cars)} vehicle sightings; {len(whole)} of {len(same)} vehicles seen on several cameras are described the same way each time")
    out, old, made = Out("roundabout", clips, a.out), existing(a.out, "roundabout"), Counter()
    cid = lambda c: f"roundabout-cam{c}"
    view = lambda c, s, e: {"clip": cid(c), "start": round(max(0, s), 2), "end": round(min(e, length[c]), 2)}
    all_cams = [{"clip": cid(c)} for c in CAMS]
    tax = lambda steps, combine=False: {"needs": ["image"], "combine": combine, "steps": steps}
    order = lambda jobs: sorted(jobs, key=lambda j: (f"roundabout-{j[0]}" not in old, rng_for(j[0]).random()))

    def split(kind, colour, cams):
        """Clear matches and doubtful ones, with label fixes applied."""
        good, doubt = [], []
        for c in cams:
            rows = []
            for x in cars.values():
                if x["cam"] != c or x["e"] - x["s"] < 1:
                    continue
                k = x["kind"] == kind or x["kind"] is None or x["kind"] in NEAR.get(kind, ())
                h = colour is None or x["colour"] in (colour, None) or x["colour"] in LIKE.get(colour, ())
                if k and h:
                    rows.append((x["s"], x["e"], x["kind"] == kind and colour in (None, x["colour"]) and not x["split"] and not x["dark"] and x["size"] >= 100))
            for s, e, ok in out.fixes.label(f"{colour or 'any'} {kind}", cid(c), rows):
                (good if ok else doubt).append(view(c, s, e))
        # Someone doubtful beside a clear match must not cost anything, but an ignored range can't overlap an event.
        left = []
        for d in doubt:
            parts = [(d["start"], d["end"])]
            for g in good:
                if g["clip"] == d["clip"]:
                    parts = [q for s, e in parts for q in ((s, min(e, g["start"])), (max(s, g["end"]), e)) if q[1] - q[0] > 0.1]
            left += [{"clip": d["clip"], "start": s, "end": e} for s, e in parts]
        return good, left, len(doubt)

    prov = {"route": "generated", "complete": "source"}
    combos = [(k, h) for k in PLURAL for h in (None, "white", "red", "yellow", "orange", "teal", "green", "blue", "black")]
    combos += [(k, h) for k in ("car", "SUV", "minivan") for h in ("red", "yellow", "orange", "teal", "green", "blue")]
    many = lambda k, h: f"{h + ' ' if h else ''}{k}"
    jobs = [(f"kind-{many(k, h).replace(' ', '-')}-{'all' if len(cs) > 1 else f'cam{cs[0]}'}", k, h, cs) for k, h in combos for cs in ((1, 2, 3, 4), (1,), (2,), (3,), (4,))]
    for key, k, h, cs in order(jobs):
        good, doubt, n = split(k, h, cs)
        empty = not good and not doubt and made["none"] < 5
        if empty or made["kind"] < WANT["kind"] and 2 <= len(good) <= 40 and n <= 2 * len(good):
            made["none"] += empty
            made["kind"] += out.add({"id": key, "type": "find_all", "category": "cctv", "question": f"Find every {many(k, h)} that drives past {'on any of the four cameras' if len(cs) > 1 else f'camera {cs[0]}'}.",
                                     "rule": RULE + LORRY * (k == "lorry"), "scope": [{"clip": cid(c)} for c in cs], "use": ["video"], "taxonomy": tax(["find"])},
                                    {"events": [[g] for g in good], "ignore": doubt, "provenance": {**prov, "label": f"{h or 'any'} {k}"}})
    for key, k, h, c, end in order([(f"{end}-{many(k, h).replace(' ', '-')}-cam{c}", k, h, c, end) for k, h in combos for c in CAMS for end in ("first", "last")]):
        good, doubt, _ = split(k, h, (c,))
        if made["first"] < WANT["first"] and len(good) >= 2:
            made["first"] += out.add({"id": key, "type": f"find_{end}", "category": "cctv", "question": f"Find the {end} {many(k, h)} that drives past camera {c}.", "rule": RULE + LORRY * (k == "lorry"),
                                      "scope": [{"clip": cid(c)}], "use": ["video"], "taxonomy": tax(["find", "order"])}, {"events": [[g] for g in good], "ignore": doubt, "provenance": dict(prov)})
    for key, k, h, c, half in order([(f"count-{many(k, h).replace(' ', '-')}-cam{c}-{half}", k, h, c, half) for k, h in combos for c in CAMS for half in (1, 2)]):
        lo, hi = (0, 300) if half == 1 else (300, length[c])
        good, doubt, _ = split(k, h, (c,))
        near = lambda v: v["end"] > lo and v["start"] < hi
        mine = [g for g in good if near(g)]
        if made["count"] < WANT["count"] and (1 <= len(mine) <= 8 or not mine and made["zero"] < 3) and not any(map(near, doubt)) and all(lo <= g["start"] and g["end"] <= hi for g in mine):
            made["zero"] += not mine
            made["count"] += out.add({"id": key, "type": "count", "category": "cctv", "question": f"How many {h + ' ' if h else ''}{PLURAL.get(k, k + 's')} drive past camera {c} in this footage?", "rule": RULE + LORRY * (k == "lorry"),
                                      "scope": [{"clip": cid(c), "start": lo, "end": hi}], "use": ["video"], "taxonomy": tax(["find", "count"])},
                                     {"value": len(mine), "events": [[g] for g in mine], "provenance": dict(prov)})

    def alone(x, t):
        """Nothing that could be mistaken for it is on the same camera around then."""
        for y in cars.values():
            if y is not x and y["cam"] == x["cam"] and y["s"] - 3 <= t <= y["e"] + 3:
                if (y["kind"] in (x["kind"], None) or y["kind"] in NEAR.get(x["kind"], ())) and (y["colour"] in (x["colour"], None) or y["colour"] in LIKE.get(x["colour"], ())):
                    return False
        return x["size"] >= 150 and not x["dark"]  # dark blue, green and red look black on a dull day

    trips = []
    for i, v in whole.items():
        for c, key in v.items():
            x = cars[key]
            t = (x["s"] + x["e"]) / 2
            if 3 <= x["e"] - x["s"] < 60 and alone(x, t):
                trips.append((i, c, x, t))
    used = set()
    for kind in ("later", "next"):
        for key, i, c, x, t in order([(f"{kind}-{i}-cam{c}", i, c, x, t) for i, c, x, t in trips]):
            if made[kind] >= WANT[kind] or i in used:
                continue
            what = f"{x['colour']} {x['kind']}"
            who = f"{'An' if what[0] in 'aeiou' else 'A'} {what} drives past camera {c} at about {clock(t)}."
            seen = sorted((cars[k]["s"], c2) for c2, k in whole[i].items())
            if kind == "later":
                rng = rng_for(key)
                c2 = rng.choice([z for z in sorted(whole[i]) if z != c])
                y = cars[whole[i][c2]]
                ok = y["e"] - y["s"] >= 2 and y["size"] >= 120 and out.add({"id": key, "type": "find_one", "category": "cctv", "question": f"{who} Find when the same {x['kind']} drives past camera {c2}.",
                                                       "rule": "From when it is first visible to when it is last visible.", "scope": [{"clip": cid(c)}, {"clip": cid(c2)}], "use": ["video"], "taxonomy": tax(["find", "follow"], True)},
                                                      {"events": [[view(c2, y["s"], y["e"])]], "provenance": {"route": "generated"}})
            else:
                after = [z for z in seen if z[0] > x["s"]]
                if not after and t > 420:  # it may only have run out of recording
                    continue
                opts = {l: f"Camera {z}" for l, z in zip("ABC", [z for z in CAMS if z != c])} | {"D": "None of them"}
                right = next(l for l, w in opts.items() if w == (f"Camera {after[0][1]}" if after else "None of them"))
                y = cars[whole[i][after[0][1]]] if after else None
                if made["next", c, right] >= 3:  # most cars that pass one camera go on to the same next one
                    continue
                ok = out.add({"id": key, "type": "choice", "category": "cctv", "question": f"{who} Which camera does the same {x['kind']} pass next?", "options": opts, "scope": all_cams, "use": ["video"],
                              "taxonomy": tax(["find", "follow", "order"], True)}, {"value": right, "events": [[view(after[0][1], y["s"], y["e"])]] if after else [], "provenance": {**prov}})
            if ok:
                made[kind] += 1
                if kind == "next":
                    made["next", c, right] += 1
                used.add(i)
    shades = Counter(x["colour"] for x in cars.values() if x["kind"] in PLURAL and x["colour"] and not x["dark"] and x["size"] >= 200)
    shades.update({w: 1 for w in set(COLOURS.values())})  # so that there are always enough
    for key, x in order([(f"colour-cam{c}-{i}", x) for (c, i), x in cars.items() if x["kind"] in PLURAL and x["colour"] and not x["dark"] and x["size"] >= 200 and 3 <= x["e"] - x["s"] < 60 and not x["split"]]):
        t, rng = (x["s"] + x["e"]) / 2, rng_for(key)
        other = [y for y in cars.values() if y is not x and y["cam"] == x["cam"] and y["s"] - 3 <= t <= y["e"] + 3 and (y["kind"] in (x["kind"], None) or y["kind"] in NEAR[x["kind"]])]
        close = lambda p, q: p == q or q in LIKE.get(p, ()) or p in LIKE.get(q, ()) or {p, q} <= {"silver", "grey", "white"} or {p, q} <= {"grey", "black"}
        wrong = []
        for w in like(rng, shades, 99):
            if not any(close(w, z) for z in [x["colour"], *wrong]):
                wrong.append(w)
        if made["colour"] < WANT["colour"] and not other and len(wrong) >= 3 and sum(1 for q in out.ds.questions.values() if "-colour-" in q["id"] and x["colour"].capitalize() == q["options"][out.ds.answers[q["id"]]["value"]]) < 6:
            opts = [x["colour"], *wrong[:3]]
            rng.shuffle(opts)
            made["colour"] += out.add({"id": key, "type": "choice", "category": "cctv", "question": f"What colour is the {x['kind']} that drives past camera {x['cam']} at about {clock(t)}?",
                                       "options": {l: o.capitalize() for l, o in zip(LETTERS, opts)}, "scope": [{"clip": cid(x["cam"])}], "use": ["video"], "taxonomy": tax(["find", "describe"])},
                                      {"value": LETTERS[opts.index(x["colour"])], "events": [[view(x["cam"], x["s"], x["e"])]], "provenance": dict(prov)})
    size = 3840, 2160
    for c, i, f, kind, cams, *blur in PICTURED:
        rest = [int(z) for z in cams]
        seen = sorted((cars[k] for v in same.values() if (c, i) in v.values() for z, k in v.items() if z in rest), key=lambda x: x["s"])
        views = [[view(x["cam"], x["s"], x["e"])] for x in seen]
        box = [round(min(1, max(0, v) / size[n % 2]), 4) for n, v in enumerate(cars[c, i]["boxes"][f])]
        source = {"clip": cid(c), "time": round((f - 1.5) / FPS, 3), "box": box, **({"blur": [list(b) for b in blur]} if blur else {})}
        where, it = "camera " + re.sub(r", (?=\d$)", " or ", ", ".join(cams)), "the vehicle in the picture"
        text, steps, ans = {"find_all": (f"Find every time {it} drives past {where}.", [], {}),
                            "find_first": (f"Find the first time {it} drives past {where}.", ["order"], {}),
                            "count": (f"How many times does {it} drive past {where} in this footage?", ["count"], {"value": len(views)}),
                            "yes_no": (f"Does {it} drive past {where} in this footage?", [], {"value": "yes" if views else "no"}),
                            "choice": (f"Which of these cameras does {it} drive past?", [], {"value": "ABCD"[rest.index(seen[0]["cam"])] if seen else "D"})}[kind]
        q = {"id": f"picture-{hashlib.sha1(f'{c} {i} {kind}'.encode()).hexdigest()[:10]}", "type": kind, "category": "cctv", "question": text, "rule": PICTURE_RULE + " The cameras all started at the same moment." * (kind == "find_first"), "scope": [{"clip": cid(z)} for z in rest],
             "use": ["video"], "taxonomy": tax(["find", "follow", *steps]), "picture": hide(source)}
        if kind == "choice":
            assert len(rest) == 3 and len(seen) <= 1
            q["options"] = dict(zip("ABCD", [f"Camera {z}" for z in rest] + ["None of them"]))
        made["picture"] += out.add(q, {**ans, "events": views, "picture_from": source, "provenance": dict(prov)})
        made["picture, never appears"] += not views
    print(dict(made))
    hand = Path(a.out, "written/roundabout.json")
    if hand.exists():
        written.add(out, read_json(hand))
    out.save()


if __name__ == "__main__":
    main()
