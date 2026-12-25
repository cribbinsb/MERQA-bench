"""Where the cameras are for RoundaboutHD, WILDTRACK, CHAD, MultiSensor-Home and Toulouse Campus: data/sources/<source>/cameras.json.

RoundaboutHD and WILDTRACK come from the camera calibration in each dataset. The others are read by eye off the publisher's picture of where
the cameras are, so they're rough. meva_cameras.py does MEVA.

    python -m merqa.build.layouts --roundabout RoundaboutHD --wildtrack WILDTRACK --out data
"""
import argparse
import math
import re
from pathlib import Path

from ..data import read_json, write_json

BASIC = "heading is where the camera points, in degrees clockwise from "
CHAD = {
    "about": BASIC + "the top of the publisher's overhead picture, which may not be north. The shops are along the top edge. Headings are read off the picture, so they're rough.",
    "source": "The overhead picture published with CHAD",
    "areas": {"car park": "the parking bays and the tarmac between them", "patio": "the cafe's outdoor tables behind a hedge, to the right of the middle of the shops", "shop front": "the pavement along the shops, to the left of the patio"},
    "cameras": [
        {"camera": "camera 1", "at": "above the shops, in the middle", "indoors": False, "sees": ["car park", "patio"], "heading": 180},
        {"camera": "camera 2", "at": "on the grass at the bottom right", "indoors": False, "sees": ["car park", "patio"], "heading": 335},
        {"camera": "camera 3", "at": "on the grass at the bottom left", "indoors": False, "sees": ["car park", "patio"], "heading": 45},
        {"camera": "camera 4", "at": "beside the shops at the top left", "indoors": False, "sees": ["shop front", "car park", "patio"], "heading": 100}]}
HOMES = {
    "about": BASIC + "the top of the publisher's floor plan of that home, which may not be north. Headings are to the nearest 45 degrees. The two homes are different places.",
    "source": "The floor plans published with MultiSensor-Home",
    "areas": {"home 1 living room": "the sofa, low table and television in home 1", "home 1 dining area": "the dining table in home 1, open to the living room",
              "home 2 entrance": "the door into home 2, and the floor beside it", "home 2 sofa area": "the sofa, low table and television in home 2",
              "home 2 kitchen": "the counter and sink in home 2", "home 2 dining area": "the dining table in home 2, by the windows"},
    "cameras": [{"camera": f"home {h} camera {n}", "at": at, "indoors": True, "sees": [f"home {h} {s}" for s in sees], "heading": d} for h, n, at, sees, d in [
        (1, 1, "living room, top right corner by the balcony", ["living room"], 225), (1, 2, "living room, top left corner by the balcony", ["living room"], 135),
        (1, 3, "living room, bottom left corner behind the television", ["living room"], 45), (1, 4, "dining area, top left corner", ["dining area", "living room"], 135),
        (1, 5, "dining area, by the kitchen door", ["dining area", "living room"], 45), (2, 1, "near the entrance, at the bottom left", ["entrance"], 315),
        (2, 2, "bottom right corner by the windows", ["dining area", "kitchen", "sofa area", "entrance"], 315), (2, 3, "top right corner by the windows", ["kitchen", "dining area"], 180),
        (2, 4, "top left corner beside the television", ["sofa area", "kitchen"], 135), (2, 5, "behind the sofa, on the left", ["sofa area", "kitchen"], 45)]]}
FRONT = "main building front"
TOULOUSE = {
    "about": "x and y are metres right and up from the main building's entrance path, on the publisher's map. " + BASIC + "the top of that map, which may not be north. "
             "All of it is read off the map by eye, taking a parking bay as 2.5 metres wide. Cameras around the main building are placed to within a few metres, and the others to within about 30.",
    "source": "The camera maps on the Toulouse Campus Surveillance Dataset's web page",
    "areas": {FRONT: "the main building's entrance, the path from it, two blue parking bays, and the road past them", "main road": "the road past the front of the main building, seen from one end, with the front in the distance",
              "walkway": "a paved walkway lined with posts, south-west of the main building on the map", "west road": "the road and green to the left of the main building on the map",
              "west road north": "the bend and crossing at the top end of the west road", "west car park": "a car park below the west road", "south road": "a side road running up towards the main building from the bottom of the map",
              "south walkway": "a paved path beside a low building, at the bottom left of the map"},
    "cameras": [{"camera": f"C{n}", "at": "main building" if inside else "in front of the main building" if s == FRONT else "elsewhere on the campus", "indoors": False, "sees": [s], "x": x, "y": y, "heading": h}
                for n, x, y, h, s, inside in [
        (1, -32, -2, 60, FRONT, 1), (2, 3, -7, 0, FRONT, 1), (3, 14, 27, 195, FRONT, 0), (4, 9, 28, 195, FRONT, 0), (6, 46, 2, 270, "main road", 0), (7, -13, 28, 155, FRONT, 0),
        (8, -65, -48, 125, "walkway", 0), (9, -141, -1, 0, "west road", 0), (10, -142, 115, 180, "west road north", 0), (11, -118, -74, 195, "west car park", 0), (12, 39, -127, 0, "south road", 0),
        (13, -65, -121, 90, "south walkway", 0), (14, -74, 9, 90, "main road", 0), (15, 11, -7, 340, FRONT, 1), (17, -44, 26, 105, FRONT, 0), (18, 7, -8, 350, FRONT, 1), (21, -3, -7, 10, FRONT, 1),
        (22, -6, -4, 30, FRONT, 1), (23, -7, 28, 175, FRONT, 0), (24, -25, -4, 55, FRONT, 1), (25, 20, 2, 295, FRONT, 0)]]}


def roundabout(root):
    got = [read_json(Path(root, f"imagesc00{n}/geo-mapping/cam0{n}_fitted_cam.json")) for n in range(1, 5)]
    lat, lon = (sum(g[k] for g in got) / 4 for k in ("gps_lat", "gps_lon"))
    return {"about": "x and y are metres east and north of a point midway along the road. height is metres above the ground. " + BASIC + "north. view_angle is how wide the view is, in degrees. The four roundabouts are along one road, and no two cameras overlap.",
            "source": "RoundaboutHD's fitted camera models",
            "areas": {f"roundabout {n}": f"the {w} roundabout" for n, w in enumerate(("westernmost", "second from the west", "third from the west", "easternmost"), 1)},
            "cameras": [{"camera": f"camera {n}", "at": f"roundabout {n}", "indoors": False, "sees": [f"roundabout {n}"], "x": round((g["gps_lon"] - lon) * 111320 * math.cos(math.radians(lat))),
                         "y": round((g["gps_lat"] - lat) * 111320), "height": round(g["elevation_m"]), "heading": round(g["heading_deg"]) % 360,
                         "view_angle": round(2 * math.degrees(math.atan(g["image_width_px"] / 2 / g["focallength_x_px"])))} for n, g in enumerate(got, 1)]}


def rotation(v):
    a = math.sqrt(sum(x * x for x in v))
    x, y, z = (i / a for i in v)
    c, s = math.cos(a), math.sin(a)
    return [[c + x * x * (1 - c), x * y * (1 - c) - z * s, x * z * (1 - c) + y * s], [y * x * (1 - c) + z * s, c + y * y * (1 - c), y * z * (1 - c) - x * s], [z * x * (1 - c) - y * s, z * y * (1 - c) + x * s, c + z * z * (1 - c)]]


def wildtrack(root):
    cams = []
    for n in range(1, 5):  # cameras 5 to 7 aren't in the benchmark
        text = Path(root, f"calibrations/extrinsic/extr_CVLab{n}.xml").read_text()
        r, t = ([float(x) for x in re.search(f"<{k}>(.*?)</{k}>", text, re.S)[1].split()] for k in ("rvec", "tvec"))
        r = rotation(r)
        x, y, z = (-sum(r[i][j] * t[i] for i in range(3)) / 100 for j in range(3))
        focal = float(re.search(r"<data>\s*(\S+)", Path(root, f"calibrations/intrinsic_zero/intr_CVLab{n}.xml").read_text())[1])
        cams.append({"camera": f"camera {n}", "at": "edge of the square", "indoors": False, "sees": ["square"], "x": round(x, 1), "y": round(y, 1), "height": round(z, 1),
                     "heading": round(math.degrees(math.atan2(r[2][0], r[2][1]))) % 360, "view_angle": round(2 * math.degrees(math.atan(960 / focal)))})
    return {"about": "x and y are metres from a point on the square. " + BASIC + "the y direction, which isn't north. height is metres above the ground. view_angle is how wide the view is, in degrees.",
            "source": "WILDTRACK's camera calibration", "areas": {"square": "the open paved square outside the building, which every camera sees from a different side"}, "cameras": cams}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--roundabout", required=True)
    p.add_argument("--wildtrack", required=True)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    for name, v in {"roundabout": roundabout(a.roundabout), "wildtrack": wildtrack(a.wildtrack), "chad": CHAD, "multisensor_home": HOMES, "toulouse": TOULOUSE}.items():
        write_json(Path(a.out, f"sources/{name}/cameras.json"), v)
        print(name, len(v["cameras"]), "cameras")


if __name__ == "__main__":
    main()
