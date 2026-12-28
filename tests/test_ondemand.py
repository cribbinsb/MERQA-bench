"""Clips made when a checker asks for them."""
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

from merqa import ondemand, verify
from merqa.data import read_json, write_json
from merqa.history import History
from test_verify import dataset, made, reply  # noqa: F401 (made is a fixture)


def footage(folder, n=24, *more):
    folder.mkdir(exist_ok=True)
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=160x90:r=5:d=100", "-g", "25", "-bf", "0", "-pix_fmt", "yuv420p", *more, str(folder / "0.mp4")], check=True)
    for i in range(1, n):
        (folder / f"{i}.mp4").symlink_to(folder / "0.mp4")


def get(folder, *codes):
    return subprocess.run([sys.executable, str(folder / "get_clip.py"), *codes], capture_output=True, text=True, cwd=folder)


def long(f):
    return {x["codec_type"]: float(x["duration"]) for x in json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration", "-of", "json", str(f)], capture_output=True, text=True).stdout)["streams"]}


@pytest.fixture
def folder(tmp_path):
    ds, h = dataset(), History(tmp_path / "data")
    footage(tmp_path / "media")
    write_json(tmp_path / "data/origins.json", {"t": dict.fromkeys(("a",), "x")})
    verify.prepare(ds, h, tmp_path / "out", tmp_path / "key.json", tmp_path / "media", None, clips=False)
    ondemand.prepare(ds, tmp_path / "out", tmp_path / "list/clips.json", tmp_path / "media", None, blind=[tmp_path / "key.json"])
    return tmp_path


def test_the_list_says_nothing_about_answers_and_the_tool_prints_no_names(folder):
    known, keys = read_json(folder / "list/clips.json"), read_json(folder / "key.json")["packets"]
    assert all(set(x) == {"file", "sound", "start", "end", "sound_offset", "has_sound", "encode", "most"} for x in known.values())
    assert len(known) == sum(len(k["cuts"]) for k in keys.values())
    code = next(iter(known))
    said = get(folder / "out", code, "nothing-a")
    assert said.returncode == 1 and "no clip with that name" in said.stdout and "judge only" in said.stdout
    assert "media" not in said.stdout + said.stderr


def test_a_copied_clip_says_which_seconds_count_and_four_can_ask_at_once(folder):
    known, keys = read_json(folder / "list/clips.json"), read_json(folder / "key.json")["packets"]
    code = next(c for c, x in known.items() if not x["encode"] and x["start"] % 5 > 1)
    with ThreadPoolExecutor(4) as pool:
        said = {r.stdout for r in pool.map(lambda _: get(folder / "out", code), range(4))}
    assert len(said) == 1
    x, line = known[code], said.pop().split("judge only ")[1].split()
    a, b, extra = float(line[0]), float(line[2]), x["start"] % 5  # a key frame every 5 seconds
    assert abs(a - extra) < 0.25 and abs(b - a - (x["end"] - x["start"])) < 0.11
    got = long(folder / f"out/clips/{code}.mp4")
    assert abs(got["video"] - b) < 0.5 and "audio" in got and (folder / f"out/clips/{code}.jpg").exists()
    p, n = code.rsplit("-", 1)
    assert abs(keys[p]["starts"][verify.LETTERS.index(n)] - (x["start"] - extra)) < 0.01


def test_a_packet_gives_the_starting_time_of_the_clip_as_made(folder):
    keys = read_json(folder / "key.json")["packets"]
    rows = [(p, k) for f in (folder / "out").glob("batch-*/packets.json") for p in read_json(f) if "about" in p and not (k := keys[p["packet"]])["trap"]]
    assert rows
    for p, k in rows:
        assert [x["starts_at"] for x in p["about"]] == [verify.clock(s) + " in its recording" for s in k["starts"]]


def test_extra_seconds_that_would_mislead_are_cut_off():
    ds = dataset()
    i = next(i for i, q in ds.questions.items() if verify.spot_ok(q, ds.answers[i]))
    v = ds.answers[i]["events"][0][0]
    k = {"question": i, "trap": True, "cuts": [(v["clip"], v["end"] + 1, v["end"] + 9)]}
    assert ondemand.shows_more(ds, k, 0, v["end"] - 1) and not ondemand.shows_more(ds, k, 0, v["end"] + 0.5)


def test_reused_traps_are_judged_together(made):
    tmp, ds, h = made
    traps = [k for k in read_json(tmp / "key.json")["packets"].values() if k["trap"]][:2]
    verify.prepare(ds, h, tmp / "again", tmp / "again.json", tmp / "media", None, clips=False, traps=traps)
    k = read_json(tmp / "again.json")
    assert sum(x["trap"] for x in k["packets"].values()) == len(traps) and "chosen because" in k["traps_reused"]
