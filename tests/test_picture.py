"""Questions that come with a picture."""
import json
import shutil
import subprocess

import pytest

from merqa import cli, evidence, explore, fetch, picture, verify
from merqa.check import check_dataset, check_order
from merqa.data import Dataset, read_json, write_json
from merqa.fixes import made
from merqa.history import ORIGIN, History, content
from merqa.report import render
from merqa.score import score_all
from merqa.taxonomy import PROFILES, place, supported

BOX = [0.4, 0.4, 0.6, 0.6]


def dataset(root):
    """One 20 s clip that starts 5 s into its file. The picture's frame is red, and everything else is blue."""
    (root / "media").mkdir()
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=blue:s=640x640:r=10:d=30", "-vf", "drawbox=c=red:t=fill:enable='between(t,6.5,7.5)'", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(root / "media/f.mp4")], check=True)
    clip = {"id": "secret-clip", "dataset": "t", "category": "body_worn", "group": "g", "camera": "c", "video": {"file": "f.mp4", "licence": "CC0"}, "part": {"start": 5, "end": 25}, "has_audio": False}
    q = {"id": "t-1", "type": "find_all", "category": "body_worn", "question": "Find every time the thing outlined in the picture is moved.", "rule": "The picture is from just before the footage to search.", "scope": [{"clip": "secret-clip", "start": 8, "end": 20}],
         "use": ["video"], "taxonomy": {"needs": ["motion"], "combine": False, "steps": ["find"]}, "picture": {"clip": "secret-clip", "time": 2, "box": BOX}}
    a = {"id": "t-1", "group": "g", "events": [[{"clip": "secret-clip", "start": 12, "end": 13}]], "checking": "extended", "provenance": {"source": "t", "origin": "t", "route": "generated", "complete": "source", "label": "pan"}}
    return Dataset({"secret-clip": clip}, {}, {"t-1": q}, {"t-1": a})


def save(ds, root):
    write_json(root / "data/sources/clips.json", list(ds.clips.values()))
    write_json(root / "data/candidates/t/questions.json", list(ds.questions.values()))
    write_json(root / "data/candidates/t/answers.json", list(ds.answers.values()))
    write_json(root / "data/origins.json", {"t": dict.fromkeys(ORIGIN, "x")})
    return ["--questions", str(root / "data/candidates"), "--sources", str(root / "data/sources")]


def colour(f):
    """The average red, green and blue of a corner of a picture, away from the outline."""
    return list(subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-vf", "crop=20:20:0:0,scale=1:1,format=rgb24", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout)


@pytest.mark.parametrize("change, says", [({"time": 8}, "outside the footage"), ({"time": 15}, "outside the footage"), ({"time": 21}, "outside its clip"), ({"clip": "x"}, "clip with video"), ({"box": [0.5, 0.4, 0.4, 0.6]}, "box"), ({"box": [0, 0, 1, 640]}, "box"), ({"answer": 1}, "nothing else"), ({"blur": []}, "blur"), ({"blur": [[0, 0, 2, 1]]}, "blur"), ({"blur": [BOX]}, "must be hidden"), ({"clip": "other", "time": 1}, "must be hidden")])
def test_check_refuses_bad_pictures(tmp_path, change, says):
    ds = dataset(tmp_path)
    assert check_dataset(ds) == []
    ds.clips["other"] = {**ds.clips["secret-clip"], "id": "other"}
    ds.questions["t-1"]["picture"] |= change
    assert any(says in m for _, m in check_dataset(ds))


def test_fingerprint(tmp_path):
    ds = dataset(tmp_path)
    q, a = ds.questions["t-1"], ds.answers["t-1"]
    prints = lambda q: (made(q, a), json.dumps(content(ds, q, a), sort_keys=True))
    plain = {k: v for k, v in q.items() if k != "picture"}
    assert '"picture"' not in prints(plain)[1]  # so questions without one keep the fingerprint they had
    moved = {**q, "picture": {**q["picture"], "time": 3}}
    assert len({prints(x)[0] for x in (q, plain, moved)}) == len({prints(x)[1] for x in (q, plain, moved)}) == 3


def test_profile_for_systems_that_take_no_pictures(tmp_path):
    ds = dataset(tmp_path)
    q = ds.questions["t-1"]
    at = place(ds, q)
    assert supported({}, q, at) and supported(PROFILES["vision-only"], q, at) and not supported({"pictures": False}, q, at)
    del q["picture"]
    assert supported({"pictures": False}, q, at)


def test_asked_with_is_worked_out_and_never_stored(tmp_path):
    ds = dataset(tmp_path)
    q, a = ds.questions["t-1"], ds.answers["t-1"]
    ds.questions["t-2"], ds.answers["t-2"] = {k: v for k, v in q.items() if k != "picture"} | {"id": "t-2"}, {**a, "id": "t-2"}
    assert [place(ds, x)["asked_with"] for x in ds.questions.values()] == ["text_and_picture", "text"]
    assert all("asked_with" not in json.dumps([x, content(ds, x, a)]) for x in ds.questions.values())
    res = score_all(ds, [{"id": "t-1", "ranges": [{"clip": "secret-clip", "start": 12, "end": 13}]}], samples=10)
    assert {k: (v["n"], v["score"]) for k, v in res["axes"]["asked_with"].items()} == {"text": (1, 0), "text_and_picture": (1, 1)}
    assert "What the question is asked with" in render(res) and "text and picture" in render(res)
    save(ds, tmp_path)
    explore.build(tmp_path / "data/candidates", tmp_path / "data/sources", tmp_path / "site", media=tmp_path / "media")
    assert {x["id"]: x["asked_with"] for x in read_json(tmp_path / "site/data/index.json")["questions"]} == {"t-1": "text_and_picture", "t-2": "text"}


def hidden(root):
    """The same, but the picture is from another camera, so nobody may be told where it's from."""
    ds = dataset(root)
    ds.clips["other"] = {**ds.clips["secret-clip"], "id": "other", "camera": "d", "video": {"file": "g.mp4", "licence": "CC0"}}
    shutil.copy(root / "media/f.mp4", root / "media/g.mp4")
    q, a = ds.questions["t-1"], ds.answers["t-1"]
    a["picture_from"] = {"clip": "other", "time": 2, "box": BOX, "blur": [[0.5, 0.5, 0.6, 0.6]]}
    q["picture"] = picture.hide(a["picture_from"])
    return ds, q, a


def test_picture_from_another_recording_of_something_that_never_appears(tmp_path):
    ds, q, a = hidden(tmp_path)
    assert check_dataset(ds) == [] and {"f.mp4", "g.mp4"} == set(fetch.files(ds))
    a["events"] = []
    assert check_dataset(ds) == []
    q["type"], a["value"] = "count", 0
    assert check_dataset(ds) == []
    a["picture_from"] = {**a["picture_from"], "time": 3}
    assert any("fingerprint" in m for _, m in check_dataset(ds))
    del a["picture_from"]
    assert any("fingerprint" in m for _, m in check_dataset(ds))


def test_nobody_is_told_where_a_hidden_picture_is_from(tmp_path):
    ds, q, a = hidden(tmp_path)
    args = save(ds, tmp_path)
    cli.main(["export", *args, "--out", str(tmp_path / "e"), "--media", str(tmp_path / "media")])
    (told,), clips = read_json(tmp_path / "e/questions.json"), read_json(tmp_path / "e/clips.json")
    assert set(told["picture"]) == {"file"} and [c["file"] for c in clips] == ["f.mp4"]
    explore.build(tmp_path / "data/candidates", tmp_path / "data/sources", tmp_path / "local", media=tmp_path / "media")
    h = History(tmp_path / "data")
    h.record(ds, "me", "first")
    a["picture_from"] = {**a["picture_from"], "time": 1.8}
    q["picture"] = picture.hide(a["picture_from"])
    save(ds, tmp_path)
    h.record(ds, "me", "second")
    assert "picture_from" in h.log["t-1"][-1]["was"]
    _, stills, shown, shots = explore.build(tmp_path / "data/candidates", tmp_path / "data/sources", tmp_path / "site", media=tmp_path / "media", url="https://x")
    explore.pictures(stills, shown, shots, tmp_path / "site")
    site = "".join(f.read_text() for f in (tmp_path / "site/data").glob("*.json"))
    assert set(shown) == {"secret-clip"} and "picture_from" not in site and '"other"' not in site and "g.mp4" not in site
    for f in (tmp_path / "e" / told["picture"]["file"], tmp_path / "site" / read_json(tmp_path / "site/data/t.json")["t-1"]["picture"]["file"]):
        w, height = map(int, subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(f)], capture_output=True, text=True, check=True).stdout.split(","))
        assert w < 160 and height < 160 and colour(f)[0] > 200  # cut close
        assert "g.mp4" not in str(f) and b"g.mp4" not in f.read_bytes()


def test_blur_hides_what_was_there(tmp_path):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x640:r=10:d=1", str(tmp_path / "v.mp4")], check=True)
    def detail(p, crop):
        picture.cut(tmp_path / "v.mp4", 0, p, tmp_path / "p.jpg")
        x = subprocess.run(["ffmpeg", "-v", "error", "-i", str(tmp_path / "p.jpg"), "-vf", f"crop={crop},format=gray", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
        w = int(crop.split(":")[0])
        return max(abs(x[i] - x[i + 1]) for i in range(len(x) - 1) if (i + 1) % w)
    p, face, rest = {"box": [0, 0, 1, 1]}, "100:100:270:270", "100:100:40:270"  # nothing is cut away, so places match
    assert detail(p, face) > 60 and detail({**p, "blur": [[0.4, 0.4, 0.6, 0.6]]}, face) < 25 and detail({**p, "blur": [[0.4, 0.4, 0.6, 0.6], [0.9, 0.9, 1, 1]]}, rest) > 60


def test_export_makes_the_picture(tmp_path, capsys):
    args = save(dataset(tmp_path), tmp_path)
    cli.main(["export", *args, "--out", str(tmp_path / "e"), "--media", str(tmp_path / "media")])
    q, = read_json(tmp_path / "e/questions.json")
    assert set(q["picture"]) == {"clip", "time", "box", "file"} and q["picture"]["clip"] == read_json(tmp_path / "e/clips.json")[0]["id"]
    assert "secret" not in "".join(f.read_text() for f in (tmp_path / "e").glob("*.json"))
    r, g, b = colour(tmp_path / "e" / q["picture"]["file"])
    assert r > 200 and b < 60  # 2 s into the clip is 7 s into the file
    capsys.readouterr()
    cli.main(["export", *args, "--out", str(tmp_path / "e2")])
    assert "file" not in read_json(tmp_path / "e2/questions.json")[0]["picture"] and "1 questions have a picture that wasn't made" in capsys.readouterr().out


def test_explorer_shows_the_picture(tmp_path):
    save(dataset(tmp_path), tmp_path)
    _, stills, clips, shots = explore.build(tmp_path / "data/candidates", tmp_path / "data/sources", tmp_path / "site", media=tmp_path / "media")
    explore.pictures(stills, clips, shots, tmp_path / "site")
    p = read_json(tmp_path / "site/data/t.json")["t-1"]["picture"]
    assert p["clip"] in clips and colour(tmp_path / "site" / p["file"])[0] > 200


def test_blind_checks_come_with_the_picture(tmp_path):
    ds = dataset(tmp_path)
    q = ds.questions["t-1"]
    ds.questions["t-2"] = {**q, "id": "t-2", "picture": {**q["picture"], "time": 3}}
    ds.answers["t-2"] = {**ds.answers["t-1"], "id": "t-2"}
    assert evidence.thing(q) != evidence.thing(ds.questions["t-2"])  # the words are the same, but not the thing
    save(ds, tmp_path)
    h = History(tmp_path / "data")
    h.record(ds, "me", "first")
    verify.prepare(ds, h, tmp_path / "out", tmp_path / "key.json", tmp_path / "media", None, wide=True)
    packets = [(f.parent, p) for f in (tmp_path / "out").glob("batch-*/packets.json") for p in read_json(f)]
    assert packets and all((b / p["picture"]).exists() for b, p in packets)
    red = {p["shows"]: colour(b / p["picture"])[0] > 200 for b, p in packets if p["kind"] == "each"}
    assert red == {evidence.thing(ds.questions[i]): i == "t-1" for i in ("t-1", "t-2")}


def test_first_across_cameras_that_started_together(tmp_path):
    ds = dataset(tmp_path)
    ds.clips |= {c: {**ds.clips["secret-clip"], "id": c, "camera": c, "sync": "s"} for c in "ab"}
    events = [[["a", 3, 4]], [["b", 9, 10]]]
    assert check_order(ds, "find_first", events, []) == []
    assert check_order(ds, "find_first", [[["a", 3, 4]], [["b", 3.5, 10]]], [])  # too close to be sure
    for change in ({"sync": None}, {"sync": "other"}, {"part": {"start": 6, "end": 26}}):
        ds.clips["b"] = {**ds.clips["a"], "id": "b", **change}
        assert "started together" in check_order(ds, "find_first", events, [])[0]
