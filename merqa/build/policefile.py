"""Police recordings that California and Florida agencies released, as kept on Wikimedia Commons.

Commons marks them as public domain, because those states can't claim copyright on ordinary records. data/written/policefile-files.json says, for
each file, which agency recorded it, where it was released, its licence tag, its SHA-1 and when that was checked. It links to the exact revision
of the Commons page by number, because many of the titles name somebody.

Some files are cut up. Two are an agency's own video of several recordings, so we split them and leave out title cards, studio pieces and phone calls.
From others we leave out parts where people's names and birth dates are read out, or that show somebody being searched.

In what's left, the names, records and addresses we found are silenced or covered, without changing any times. data/written/policefile-removed.json
says when and where. The redacted files go in --root, and the ones they're made from in its "whole" folder, which shouldn't be shared.

    python -m merqa.build.policefile --root policefile     # downloads the files, checks them and cuts them up
    python -m merqa.build.written policefile --media .

SOME OF THIS IS VIOLENT, and in some of the incidents somebody dies.
"""
import argparse
import hashlib
import json
import re
import subprocess
import time
from pathlib import Path

from ..data import read_json

LIST = Path(__file__).parents[2] / "data/written/policefile-files.json"
REMOVED = Path(__file__).parents[2] / "data/written/policefile-removed.json"
AGENT = "merqa-fetch/1.0"


def address(page):
    """Where a Commons file is now, and its SHA-1."""
    q = f"https://commons.wikimedia.org/w/api.php?action=query&format=json&formatversion=2&prop=imageinfo&iiprop=url|sha1&pageids={page}"
    r = subprocess.run(["curl", "-sSf", "--retry", "6", "-A", AGENT, q], check=True, capture_output=True, text=True).stdout  # waits as long as Commons asks, if it's busy
    i = json.loads(r)["query"]["pages"][0]["imageinfo"][0]
    return i["url"], i["sha1"]


def sha1(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha1").hexdigest()


def fetch(x, to):
    if to.exists() and sha1(to) == x["sha1"]:
        return
    url, now = address(x["page_id"])
    if now != x["sha1"]:
        raise SystemExit(f"Commons has a different version of {to.name} now")
    subprocess.run(["curl", "-sfL", "-C", "-", "--retry", "5", "--retry-delay", "30", "-A", AGENT, "-o", str(to), url], check=True)
    if sha1(to) != x["sha1"]:
        raise SystemExit(f"{to} didn't download properly. Delete it and try again")
    time.sleep(2)  # one at a time, and not too fast: Commons asks for that


def relabel(src, to):
    """Two of the files say their colours are RGB, which their encoding can't hold, so nothing will play them. Say BT.709 instead, in the header of each key frame."""
    if not to.exists():
        to.write_bytes(re.sub(rb"([\x80\x82]\x49\x83\x42)([\xe0-\xef])", lambda m: m[1] + bytes([0x40 | m[2][0] & 15]), src.read_bytes()))
    return to


def cut(src, to, start, end):
    if not to.exists():
        part = to.with_suffix(".part")
        subprocess.run(["nice", "ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", str(start), "-t", str(end - start), "-i", str(src), "-map", "0:v:0", "-map", "0:a:0", "-map_metadata", "-1",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-f", "mp4", str(part)], check=True)
        part.rename(to)


def hide(rule):
    """The ffmpeg filters that silence and cover parts of a recording. Boxes are measured on a picture 1,280 wide."""
    def during(times):
        return "+".join(f"between(t,{s},{e})" for s, e in times)

    def box(b):
        return "x={0}*iw/1280:y={1}*iw/1280:w={2}*iw/1280:h={3}*iw/1280".format(b[0], b[1], b[2] - b[0], b[3] - b[1])
    v = ",".join(f"drawbox={box(x['box'])}:color=black:t=fill:enable='{during(x['times'])}'" for x in rule.get("cover", [])) or "null"
    parts, last = [f"[0:v:0]{v}[v0]"], "v0"
    for i, x in enumerate(rule.get("blur", []), 1):
        b = x["box"]
        parts.append(f"[{last}]split[a{i}][b{i}];[b{i}]crop={b[2] - b[0]}*iw/1280:{b[3] - b[1]}*iw/1280:{b[0]}*iw/1280:{b[1]}*iw/1280,boxblur=16:3:enable='{during(x['times'])}'[c{i}];"
                     f"[a{i}][c{i}]overlay=x={b[0]}*W/1280:y={b[1]}*W/1280:enable='{during(x['times'])}'[v{i}]")
        last = f"v{i}"
    sound = f"volume=0:enable='{during(rule['mute'])}'" if rule.get("mute") else "anull"
    return ";".join([*parts, f"[0:a:0]{sound}[s]"]), f"[{last}]"


def redact(src, to, rule):
    if not to.exists():
        part, (graph, picture) = to.with_suffix(".part"), hide(rule)
        subprocess.run(["nice", "ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(src), "-filter_complex", graph, "-map", picture, "-map", "[s]", "-map_metadata", "-1", "-map_chapters", "-1", "-fps_mode", "passthrough",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-f", "mp4", str(part)], check=True)
        part.rename(to)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--root", required=True, type=Path)
    a = p.parse_args()
    (a.root / "whole").mkdir(parents=True, exist_ok=True)
    removed = read_json(REMOVED)
    for x in read_json(LIST):
        to = a.root / "whole" / x["file"]
        fetch(x, to)
        if x.get("relabel"):
            to = relabel(to, to.with_name("relabelled-" + x["file"]))
        for name, (start, end) in x.get("cuts", {}).items():
            cut(to, a.root / "whole" / name, start, end)
        for name in x.get("cuts") or [x["file"]]:
            final = Path(name).with_suffix(".mp4")
            redact(a.root / "whole" / name, a.root / final, removed[final.stem])


if __name__ == "__main__":
    main()
