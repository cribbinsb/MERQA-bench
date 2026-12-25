"""Where MEVA's cameras are, for data/sources/meva/cameras.json.

Outdoor positions come from MEVA's calibration files. What each camera sees, and the indoor cameras' places, come from its site plan
(phase2-known-facility-site-map.pdf, version 1.3). The two disagree on where G339 and G424 stand. The calibration is used,
because drawing the site's aerial picture through it matches G424's footage.

    python -m merqa.build.meva_cameras --metadata meva-data-repo/metadata --out data
"""
import argparse
import math
from collections import Counter, defaultdict
from pathlib import Path

from ..data import read_json, write_json

AREAS = {
    "bus lot": "tarmac around the bus station, in the south-west of the site",
    "bus shelter": "the covered platform on the south side of the bus station",
    "bus station": "inside the bus station's waiting room",
    "subway stairs": "steps down into the subway, just north of the bus station",
    "subway": "the underground room at the bottom of the subway stairs",
    "road 1": "the main road's southern stretch, between the bus station and the hospital",
    "road 2": "the main road's middle stretch, north-east of the bus station",
    "road 3": "the main road's northern stretch and the roundabout, south-west of the school",
    "parking 1": "the large car park in the middle of the site, east of the main road",
    "parking 2": "the small car park south of the school gym",
    "parking 3": "the parking and road south-east of the school",
    "carport": "the shelter by the admin building, on the east of the site",
    "loading dock": "garage doors and a loading bay facing the east end of the hospital",
    "plaza": "the paved area at the school's main entrance, west of the gym",
    "school north": "the pavement and road along the school's north side",
    "cafe": "the cafe inside the school, by the doors to the plaza",
    "gym": "the gym inside the school",
    "school doors": "the stairs and outside doors in the school's north wing",
    "school hall": "the corridor with lockers in the school",
    "admin hallway": "a stairwell and corridor inside the admin building",
}
# camera: (where it is, indoors, what it sees, note)
CAMERAS = {
    "G299": ("school", True, ["gym"], None), "G330": ("school", True, ["gym"], None),
    "G300": ("school", False, ["school north"], None),
    "G301": ("hospital", False, ["loading dock"], None),
    "G326": ("admin building", True, ["admin hallway"], None), "G329": ("admin building", True, ["admin hallway"], None),
    "G328": ("school", False, ["parking 2", "parking 3", "carport"], None),
    "G331": ("bus station", True, ["bus station"], None),
    "G336": ("school", False, ["road 3", "road 2", "road 1", "parking 1", "bus lot"], None),
    "G339": ("school", False, ["road 1", "road 2", "road 3", "parking 1", "parking 2", "bus lot", "carport"], "Turns between several views, so the heading is only one of them and it sees some of these areas at a time."),
    "G340": ("bus station", False, ["bus lot", "road 2", "parking 1"], None),
    "G341": ("hospital", False, ["bus lot"], None),
    "G419": ("school", True, ["school doors"], None), "G420": ("school", True, ["school doors"], None),
    "G421": ("school", True, ["cafe"], None),
    "G423": ("school", True, ["school hall"], "Moved between two spots in the corridor during the recordings."),
    "G424": ("school", False, ["parking 3", "parking 2", "parking 1", "road 1", "road 2", "bus lot"], None),
    "G436": ("hospital", False, ["road 1", "road 2", "road 3"], None),
    "G474": ("school", False, ["road 3", "road 2"], "Thermal camera beside G336, pointing the same way."),
    "G475": ("bus station", False, ["bus lot", "road 2"], "Thermal camera beside G340, pointing the same way."),
    "G476": ("hospital", False, ["bus lot"], "Thermal camera beside G341, pointing the same way."),
    "G479": ("hospital", False, ["loading dock"], "Thermal camera beside G301, pointing the same way."),
    "G505": ("bus station", False, ["bus shelter", "bus lot"], None), "G506": ("bus station", False, ["bus shelter"], None),
    "G508": ("subway", True, ["subway"], None), "G509": ("subway", False, ["subway stairs"], None),
    "G638": ("school", False, ["plaza"], None),
    "G639": ("school", False, ["school north"], None),
}
OTHER_FRAME = {"G299", "G330"}  # calibrated against the gym, not the site
BESIDE = {"G474": "G336", "G475": "G340", "G476": "G341", "G479": "G301"}
NO_ANGLE = {"G639", "G339"}  # G639 is mounted on its side, and G339 zooms


def pose(path):
    """East, north and height in metres, heading in degrees clockwise from north, and how many degrees wide the view is."""
    rows = [[float(x) for x in line.split()] for line in Path(path).read_text().splitlines() if line.strip()]
    k, r, t = rows[0:3], rows[3:6], rows[6]
    east, north, up = (-sum(r[i][j] * t[i] for i in range(3)) for j in range(3))
    return {"x": round(east), "y": round(north), "height": round(up), "heading": round(math.degrees(math.atan2(r[2][0], r[2][1]))) % 360,
            "view_angle": round(2 * math.degrees(math.atan(k[0][2] / k[0][0])))}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--metadata", required=True)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    meta = Path(a.metadata)
    table = {x[0]: x[2] for x in map(str.split, (meta / "meva-clip-camera-and-time-table.txt").read_text().splitlines()) if len(x) > 3}
    models = defaultdict(Counter)
    for c in read_json(Path(a.out, "sources/meva/clips.json")):
        f = table.get(Path(c["video"]["file"]).name.split(".r13")[0])
        models[c["camera"]][f if f and (meta / "camera-models/krtd" / f).exists() else None] += 1
    if set(models) - set(CAMERAS):
        raise SystemExit(f"No place for {sorted(set(models) - set(CAMERAS))}")
    poses = {}
    for cam, m in models.items():
        found = [f for f, _ in m.most_common() if f]
        if found and cam not in OTHER_FRAME:
            poses[cam] = [pose(meta / "camera-models/krtd" / f) for f in found]
    out = []
    for cam in sorted(models):
        place, indoor, sees, note = CAMERAS[cam]
        got = poses.get(BESIDE.get(cam, cam))
        x = {"camera": cam, "at": place, "indoors": indoor, "sees": sees}
        if got:
            x |= got[0]
            turn = max(abs((g["heading"] - got[0]["heading"] + 180) % 360 - 180) for g in got)
            if turn > 15 and cam not in BESIDE:
                note = f"Was moved or turned during the recordings: its heading was sometimes {', '.join(str(g['heading']) for g in got[1:])}."
        if cam in BESIDE or cam in NO_ANGLE:
            x.pop("view_angle", None)
        out.append(x | ({"note": note} if note else {}))
    write_json(Path(a.out, "sources/meva/cameras.json"), {
        "about": "x and y are metres east and north of a point in the middle of the site. height is metres above the ground there, roughly. heading is where the camera points, in degrees clockwise from north. "
                 "view_angle is how wide the view is, in degrees. sees lists the areas in view, some of them small and far away.",
        "source": "MEVA's camera calibration and site plan, CC BY 4.0", "areas": AREAS, "cameras": out})
    print(len(out), "cameras,", sum("x" in x for x in out), "with positions")


if __name__ == "__main__":
    main()
