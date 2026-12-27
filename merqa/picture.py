"""Pictures that are part of a question, such as "Find the last time the thing outlined in the picture is moved".

A question's picture names a clip, a time in it, and a box as shares of the frame's width and height, so it fits any copy of the footage:
    {"clip": "...", "time": 85.5, "box": [0.41, 0.52, 0.55, 0.7]}
What a system or a person is shown is that part of the frame, with some room around it and the box outlined.

If the clip isn't in the question's scope at all, or something is blurred, nobody may be told where the picture is from, or they could look up the original.
Then the question only has a fingerprint, {"hidden": "..."}, and the rest is in the answer as "picture_from". "blur" lists more boxes to hide, such as faces
and number plates. These pictures are cut close, so that the place doesn't give the camera away and nobody else is shown.
"""
import math
import subprocess
from pathlib import Path

from .data import digest

ROOM, SMALLEST = 0.75, 0.3  # room on each side, as a share of the box's longer side; the least of the frame's width or height to show
CLOSE = 0.06, 0.02  # the same, for a picture that hides where it's from


def hide(source):
    """The question's side of a picture whose source is kept with the answer."""
    return {"hidden": digest(source)}


def problem(ds, q, scope):
    """What's wrong with a question's picture, or None."""
    p, hidden = q["picture"], isinstance(q["picture"], dict) and "hidden" in q["picture"]
    if hidden:
        if q["id"] not in ds.answers:
            return None
        p = ds.picture(q)
        if p is None or q["picture"] != hide(p):
            return "picture is hidden, so the answer needs the picture_from that its fingerprint was made from"
    if not isinstance(p, dict) or set(p) - {"blur"} != {"clip", "time", "box"}:
        return "picture needs clip, time and box, can have blur, and nothing else"
    if p["clip"] not in ds.clips or not ds.clips[p["clip"]].get("video"):
        return "picture must come from a clip with video"
    if not 0 <= p["time"] <= ds.duration(p["clip"]):
        return "picture is outside its clip"
    if not _is_box(p["box"]):
        return "picture's box must be left, top, right and bottom, as shares of the frame"
    if "blur" in p and not (isinstance(p["blur"], list) and p["blur"] and all(map(_is_box, p["blur"]))):
        return "picture's blur must be a list of boxes, each like its box"
    if not hidden and ("blur" in p or p["clip"] not in {c for c, _, _ in scope}):
        return "picture is blurred, or from a clip that isn't searched, so where it's from must be hidden"
    if any(c == p["clip"] and s <= p["time"] <= e for c, s, e in scope):
        return "picture must be from outside the footage to search, or it could give the answer away"


def _is_box(b):
    return isinstance(b, list) and len(b) == 4 and 0 <= b[0] < b[2] <= 1 and 0 <= b[1] < b[3] <= 1


def cut(video, at, p, out, close=False):
    """Write the picture p as a JPEG. at is the time in the file, which isn't always the time in the clip. close is for one that hides where it's from."""
    room, smallest = CLOSE if close else (ROOM, SMALLEST)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    left, top, right, bottom = p["box"]
    w, h = map(int, subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(video)], capture_output=True, text=True, check=True).stdout.strip().strip(",").split(",")[:2])
    side = max((right - left) * w, (bottom - top) * h)
    pad = side * room
    x0, x1 = _wide(left * w - pad, right * w + pad, smallest * w, w)
    y0, y1 = _wide(top * h - pad, bottom * h + pad, smallest * h, h)
    line = max(2, round(max(x1 - x0, y1 - y0) / 200))
    frame = f"drawbox=x={left * w - line:.0f}:y={top * h - line:.0f}:w={(right - left) * w + 2 * line:.0f}:h={(bottom - top) * h + 2 * line:.0f}:color=yellow:t={line}"
    hide = ""
    for n, (a, b, c, d) in enumerate(p.get("blur", [])):  # shrunk to a few colours and back, so what was there can't be recovered
        x, y = int(a * w), int(b * h)
        bw, bh = max(2, math.ceil(c * w) - x), max(2, math.ceil(d * h) - y)
        x, y = min(x, w - bw), min(y, h - bh)
        hide += f"split[a{n}][b{n}];[b{n}]crop={bw}:{bh}:{x}:{y}:exact=1,scale=4:4:flags=area,scale={bw}:{bh}:flags=bilinear[c{n}];[a{n}][c{n}]overlay={x}:{y}:format=rgb,"
    hide = hide and "format=rgb24," + hide
    r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-threads", "2", "-ss", f"{at:.3f}", "-i", str(video), "-frames:v", "1", "-an",
                        "-vf", f"{hide}{frame},crop={x1 - x0}:{y1 - y0}:{x0}:{y0},scale='min(800,iw)':-2", "-map_metadata", "-1", "-pix_fmt", "yuvj420p", "-q:v", "3", str(out)], capture_output=True, text=True)
    if r.returncode or not out.exists():
        raise ValueError(f"no picture from {video} at {at}: {r.stderr[-200:]}")


def _wide(a, b, least, most):
    """a to b, at least so wide, kept inside 0 to most."""
    more = max(0, least - (b - a)) / 2
    return max(0, round(a - more)), min(most, round(b + more))
