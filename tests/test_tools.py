import json
import subprocess
import threading
import urllib.error
import urllib.request
import zipfile

import pytest

from merqa import cli, convert, explore, fetch
from merqa.history import append
from merqa.baselines import run
from merqa.data import Dataset, write_json
from test_score import random_dataset


def saved(tmp_path):
    ds = random_dataset(120)
    write_json(tmp_path / "s/clips.json", list(ds.clips.values()))
    write_json(tmp_path / "q/questions.json", list(ds.questions.values()))
    write_json(tmp_path / "q/answers.json", list(ds.answers.values()))
    return ds, ["--questions", str(tmp_path / "q"), "--sources", str(tmp_path / "s")]


def test_export_hides_answers_and_taxonomy(tmp_path):
    _, args = saved(tmp_path)
    cli.main(["export", *args, "--out", str(tmp_path / "e")])
    q = json.loads((tmp_path / "e/questions.json").read_text())
    assert len(q) == 120 and not {"taxonomy", "category", "nest", "value", "events"} & set().union(*q)


def test_fetch_from_zip_and_plain(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "SCHEMES", ("file",))
    (tmp_path / "a.bin").write_bytes(b"hello")
    with zipfile.ZipFile(tmp_path / "z.zip", "w") as z:
        z.writestr("in.bin", b"world!")
    ds = random_dataset(5)
    ds.clips["a"]["video"].update(file="x/a.bin", url=(tmp_path / "a.bin").as_uri(), bytes=5)
    ds.clips["b"]["video"].update(file="x/b.bin", url=(tmp_path / "z.zip").as_uri(), member="in.bin", bytes=6)
    assert fetch.fetch(ds, tmp_path / "m") == []
    assert (tmp_path / "m/x/b.bin").read_bytes() == b"world!"
    ds.clips["a"]["video"]["bytes"] = 9
    assert fetch.fetch(ds, tmp_path / "m") == ["x/a.bin"]


def test_convert_keeps_times_and_never_enlarges(tmp_path):
    import shutil
    import subprocess
    import pytest
    from merqa import convert
    if not shutil.which("ffmpeg") or "libsvtav1" not in subprocess.run(["ffmpeg", "-v", "error", "-encoders"], capture_output=True, text=True).stdout:
        pytest.skip("needs ffmpeg with SVT-AV1")
    for name, size, fps, want, rate in (("big.avi", "1920x1080", 60, (1280, 720), 30), ("tall.mkv", "720x1500", 25, (614, 1280), 25), ("small.mp4", "320x240", 30, (320, 240), 30)):
        src, dst = tmp_path / name, tmp_path / "out" / f"{name}.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=size={size}:rate={fps}:duration=2", "-c:v", "mpeg4", str(src)], check=True)
        convert.one(src, dst)
        got = convert.look(dst)
        assert got["size"] == want and abs(got["fps"] - rate) < 0.6 and abs(got["seconds"] - 2) < 0.1


def test_places_and_serial_numbers_are_left_out(tmp_path):
    import shutil
    import pytest
    from merqa import join
    from merqa.data import Dataset
    if not shutil.which("ffmpeg") or "libsvtav1" not in subprocess.run(["ffmpeg", "-v", "error", "-encoders"], capture_output=True, text=True).stdout:
        pytest.skip("needs ffmpeg with SVT-AV1")
    src = tmp_path / "a.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30:duration=2", "-c:v", "libx264", "-crf", "51", "-metadata", "location=+12.3456+065.4321/", "-metadata", "comment=SN=SECRET", str(src)], check=True)
    tags = lambda f: subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags", "-of", "json", str(f)], capture_output=True, text=True, check=True).stdout
    assert "12.3456" in tags(src) and "SECRET" in tags(src)
    convert.one(src, tmp_path / "out/a.mp4")
    convert.strip(src, tmp_path / "copy.mp4")
    join.join(Dataset({"a": {"id": "a", "dataset": "d", "video": {"file": "a.mp4"}, "part": {"start": 0, "end": 2}}}), tmp_path, tmp_path / "joined")
    for f in ("out/a.mp4", "copy.mp4", "joined/a.mp4"):
        assert "location" not in tags(tmp_path / f) and b"SECRET" not in (tmp_path / f).read_bytes() and convert.look(tmp_path / f)["seconds"] == 2


def test_packed_pieces_start_when_the_plan_says(tmp_path):
    import shutil
    import subprocess
    import pytest
    from merqa import convert, pack
    if not shutil.which("ffmpeg") or "libsvtav1" not in subprocess.run(["ffmpeg", "-v", "error", "-encoders"], capture_output=True, text=True).stdout:
        pytest.skip("needs ffmpeg with SVT-AV1")
    # Three plain grey pieces with sound longer than the picture, and half a second missing before the last one.
    pieces, at = [], [0, 2, 4.5]
    for i, shade in enumerate(("0x202020", "0x808080", "0xe0e0e0")):
        f = tmp_path / f"{i}.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color={shade}:size=320x240:rate=20:duration=2", "-f", "lavfi", "-i", "sine=duration=2.1", "-c:a", "aac", str(f)], check=True)
        pieces.append({"file": f.name, "bytes": f.stat().st_size, "at": at[i], "seconds": 2})
    dst = tmp_path / "out/x.mp4"
    pack.one({"fps": 20, "seconds": 6.5, "sound": True, "pieces": pieces}, tmp_path, dst, threads=2)
    assert abs(convert.look(dst)["seconds"] - 6.5) < 0.06
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(dst), "-vf", "scale=1:1,format=gray", "-fps_mode", "passthrough", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    jumps = [i / 20 for i in range(1, len(raw)) if abs(raw[i] - raw[i - 1]) > 40]
    assert len(raw) == 130 and jumps == [2, 4.5]


def test_key_frames_go_where_clips_and_scopes_start(tmp_path):
    import shutil
    import subprocess
    import pytest
    from merqa import convert
    from merqa.data import Dataset
    if not shutil.which("ffmpeg") or "libsvtav1" not in subprocess.run(["ffmpeg", "-v", "error", "-encoders"], capture_output=True, text=True).stdout:
        pytest.skip("needs ffmpeg with SVT-AV1")
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=20:duration=8", "-c:v", "mpeg4", str(tmp_path / "x.mp4")], check=True)
    ds = Dataset({"late": {"id": "late", "video": {"file": "x.mp4"}, "part": {"start": 4, "end": 8}}}, {}, {"a": {"scope": [{"clip": "late"}]}, "b": {"scope": [{"clip": "late", "start": 1.51, "end": 3}]}})
    assert convert.starts(ds) == {"x.mp4": [4, 5.51]}
    convert.one(tmp_path / "x.mp4", tmp_path / "std/x.mp4", keys=(4, 5.51))
    got = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts_time,flags", "-of", "csv=p=0", str(tmp_path / "std/x.mp4")], capture_output=True, text=True, check=True).stdout.split()
    assert {4, 5.55} <= {round(float(x.split(",")[0]), 2) for x in got if "K" in x}


def test_joined_clips_come_back_whatever_their_clocks(tmp_path):
    import shutil
    import subprocess
    import pytest
    from merqa import join
    from merqa.data import Dataset
    if not shutil.which("ffmpeg") or "libx264" not in subprocess.run(["ffmpeg", "-v", "error", "-encoders"], capture_output=True, text=True).stdout:
        pytest.skip("needs ffmpeg with x264")
    clips = {}
    for n, (rate, ticks) in enumerate((("30", 15360), ("30", 30000), ("30", 11488))):
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=black:size=320x240:rate={rate}:duration={n + 2},format=gray,geq=lum={50 * n + 40},format=yuv420p", "-c:v", "libx264", "-bf", "0",
                        "-video_track_timescale", str(ticks), str(tmp_path / f"{n}.mp4")], check=True)
        clips[str(n)] = {"id": str(n), "dataset": "d", "camera": "c", "video": {"file": f"{n}.mp4"}, "part": {"start": 0, "end": n + 2}}
    out = tmp_path / "out"
    assert join.join(Dataset(clips), tmp_path, out) == []
    ds = join.place(Dataset(clips), out)
    assert {c["video"]["file"] for c in ds.clips.values()} == {"packed/d/d-001.mp4"}
    for n in range(3):
        c = ds.clips[str(n)]  # read to a little short of the end, as the next frame is in the gap between clips
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(c["part"]["start"]), "-i", str(out / c["video"]["file"]), "-t", str(n + 1.99), "-vf", "scale=1:1,format=gray", "-fps_mode", "passthrough", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
        assert abs(len(raw) - 30 * (n + 2)) <= 1 and max(raw) - min(raw) <= 2 and abs(raw[0] * 219 / 255 + 16 - (50 * n + 40)) <= 2


def test_fetch_from_tar_keeps_a_broken_archive_and_stays_in_its_folder(tmp_path, monkeypatch):
    import tarfile
    import pytest
    monkeypatch.setattr(fetch, "SCHEMES", ("file",))
    (tmp_path / "in.bin").write_bytes(b"world!")
    with tarfile.open(tmp_path / "z.tar", "w") as t:
        t.add(tmp_path / "in.bin", "./d/in.bin")
    ds = random_dataset(5)
    ds.clips["a"]["video"].update(file="x/a.bin", url=(tmp_path / "z.tar").as_uri(), member="d/in.bin", bytes=6)
    ds.clips["b"]["video"].update(file="x/b.bin", url=(tmp_path / "z.tar").as_uri(), member="d/none.bin", bytes=6)
    assert fetch.fetch(ds, tmp_path / "m") == ["x/b.bin"]
    assert (tmp_path / "m/x/a.bin").read_bytes() == b"world!" and len(list((tmp_path / "m/.archives").iterdir())) == 1
    ds.clips["b"]["video"].update(file="../b.bin")
    with pytest.raises(ValueError):
        fetch.fetch(ds, tmp_path / "m")


def test_a_file_with_the_wrong_hash_is_not_accepted_next_time(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "SCHEMES", ("file",))
    (tmp_path / "a.bin").write_bytes(b"hello")
    ds = random_dataset(5)
    for c in ds.clips.values():
        c["video"].update(file="a.bin", url=(tmp_path / "a.bin").as_uri(), md5="0" * 32)
    assert fetch.fetch(ds, tmp_path / "m") == fetch.fetch(ds, tmp_path / "m") == ["a.bin"]


def test_hostile_replies_do_not_stop_scoring(tmp_path, capsys):
    ds, args = saved(tmp_path)
    qid = next(iter(ds.questions))
    (tmp_path / "r.jsonl").write_text("\n".join(['{"id": ["q"]}', "7", '{"id": "%s", "answer": 1%s, "ranges": [{"clip": "a", "start": 1%s, "end": 2}]}' % (qid, "0" * 400, "0" * 400)]) + "\n")
    assert cli.main(["score", str(tmp_path / "r.jsonl"), *args]) == 0


def test_sound_in_its_own_file_keeps_its_place_when_the_video_is_joined(tmp_path):
    ds, _ = saved(tmp_path)
    for n, c in enumerate(ds.clips.values()):
        c.update(video={"file": f"{n}.mp4", "licence": "CC0"}, audio={"file": f"{n}.wav", "licence": "CC0"})
    write_json(tmp_path / "s/clips.json", list(ds.clips.values()))
    start = {i: c["part"]["start"] for i, c in ds.clips.items()}
    write_json(tmp_path / "media/packed.json", {f"{n}.mp4": {"file": "packed/d.mp4", "at": 500} for n in range(len(ds.clips))})
    for n in range(len(ds.clips)):
        (tmp_path / f"media/{n}.wav").write_bytes(b"x")
    (tmp_path / "media/packed").mkdir()
    (tmp_path / "media/packed/d.mp4").write_bytes(b"x")
    (tmp_path / "q").rename(tmp_path / "candidates")
    _, _, clips, _ = explore.build(tmp_path / "candidates", tmp_path / "s", tmp_path / "site", media=tmp_path / "media")
    assert clips and all(c["at"] == start[i] + 500 and c.get("aa", 0) == start[i] and c["a"].endswith(".wav") for i, c in clips.items())
    cli.main(["export", "--questions", str(tmp_path / "candidates"), "--sources", str(tmp_path / "s"), "--media", str(tmp_path / "media"), "--out", str(tmp_path / "x")])
    out = json.loads((tmp_path / "x/clips.json").read_text())
    assert out and all(c["part"]["start"] - c["audio_start"] == 500 for c in out)


def test_joined_clips_with_sound(tmp_path):
    import shutil
    import subprocess
    import pytest
    from merqa import join
    from merqa.data import Dataset
    if not shutil.which("ffmpeg") or "libx264" not in subprocess.run(["ffmpeg", "-v", "error", "-encoders"], capture_output=True, text=True).stdout:
        pytest.skip("needs ffmpeg with x264")
    clips = {}
    for codec in ("aac", "libmp3lame"):
        for n in range(3):
            f = f"{codec}{n}.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=black:size=320x240:rate=30:duration={n + 2},format=gray,geq=lum={50 * n + 40},format=yuv420p", "-f", "lavfi", "-i", f"sine={440 * (n + 1)}:duration={n + 2.1}",
                            "-c:v", "libx264", "-c:a", codec, str(tmp_path / f)], check=True)
            clips[f] = {"id": f, "dataset": codec, "camera": "c", "video": {"file": f}, "part": {"start": 0, "end": n + 2}}
    out = tmp_path / "out"
    assert join.join(Dataset(clips), tmp_path, out) == []
    for f, c in join.place(Dataset(clips), out).clips.items():
        n, s = int(f[-5]), c["part"]["start"]
        assert c["video"]["file"].startswith("packed/")
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(s), "-i", str(out / c["video"]["file"]), "-t", str(n + 1.99), "-vf", "scale=1:1,format=gray", "-fps_mode", "passthrough", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
        assert abs(len(raw) - 30 * (n + 2)) <= 1 and max(raw) - min(raw) <= 2 and abs(raw[0] * 219 / 255 + 16 - (50 * n + 40)) <= 2


def test_export_uses_codes_and_score_turns_them_back(tmp_path, capsys):
    ds, args = saved(tmp_path)
    cli.main(["export", *args, "--out", str(tmp_path / "e")])
    qs, clips = (json.loads((tmp_path / "e" / f"{n}.json").read_text()) for n in ("questions", "clips"))
    assert not {q["id"] for q in qs} & set(ds.questions) and not {c["id"] for c in clips} & set(ds.clips)
    assert {e["clip"] for q in qs for e in q["scope"]} <= {c["id"] for c in clips}
    from merqa.hide import Codes
    codes = Codes(ds)
    assert codes.text(f"Recording {next(iter(ds.clips))} started first") == f"Recording {codes.clips[next(iter(ds.clips))]} started first"
    write_json(tmp_path / "r.jsonl", [{**r, "id": codes.questions[r["id"]], "ranges": [{**x, "clip": codes.clips[x["clip"]]} for x in r["ranges"]]} for r in run("perfect", ds)])
    cli.main(["score", str(tmp_path / "r.jsonl"), *args])
    assert "MERQA 100.0" in capsys.readouterr().out


def test_export_links_hide_where_footage_is_from(tmp_path):
    ds, args = saved(tmp_path)
    args += ["--out", str(tmp_path / "e"), "--links"]
    with pytest.raises(SystemExit, match="--media"):
        cli.main(["export", *args])
    for c in ds.clips.values():
        c["video"]["file"] = f"{c['dataset']}/{c['id']}.mp4"
        f = tmp_path / "media" / c["video"]["file"]
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(c["video"]["file"])
    write_json(tmp_path / "s/clips.json", list(ds.clips.values()))
    for _ in range(2):  # a second export into the same folder replaces the links
        cli.main(["export", *args, "--media", str(tmp_path / "media")])
    clips = json.loads((tmp_path / "e/clips.json").read_text())
    from merqa.hide import Codes
    back = Codes(ds).back
    for c in clips:
        real = ds.clips[back[c["id"]]]["video"]["file"]
        assert (tmp_path / "e" / c["file"]).read_text() == real and c["file"].startswith("footage/f") and ds.clips[back[c["id"]]]["dataset"] not in c["file"]
    assert clips == sorted(clips, key=lambda c: c["id"]) and len(list((tmp_path / "e/footage").iterdir())) == len({c["file"] for c in clips})


def test_a_camera_keeps_only_what_a_question_calls_it_and_what_gives_nothing_away():
    from merqa.data import Dataset
    from merqa.hide import Codes
    clips = {c: {"id": c, "dataset": d, "part": {"start": 0, "end": 1}} for c, d in (("a", "meva"), ("b", "other"))}
    camera = Codes(Dataset(clips, {}, {"q": {"question": "What is on G299?", "scope": [{"clip": "a", "start": 0, "end": 1}]}}, {})).camera
    assert camera("meva", "G299") == "G299" and camera("meva", None) is None and camera("other", "home 1 camera 3") == "home 1 camera 3"
    assert "G299" not in camera("other", "G299") and "r0027" not in camera("other", "headset r0027") and camera("other", "headset r0027").startswith("headset ")
    assert "agentvid" not in camera("agentvid", "agentvid-37")
    assert camera("meva", "MOT17-04") != camera("other", "MOT17-04")


def test_only_one_of_a_family_is_asked():
    from merqa.data import Dataset
    from merqa.hide import one_each
    ds = Dataset({}, {}, {"a": {}, "b": {"nest": "a"}, "c": {}, "d": {}}, {"a": {}, "b": {}, "c": {"provenance": {"from": "b"}}, "d": {}})
    assert len(one_each(ds).questions) == 2 and "d" in ds.questions


def test_a_normal_run_asks_the_copy_over_the_most_footage():
    from merqa.data import Dataset
    from merqa.hide import one_each
    clips = {c: {"id": c, "part": {"start": 0, "end": n}} for c, n in (("short", 10), ("long", 1000))}
    scopes = {"a": ["short"], "b": ["long"], "c": ["short"], "d": ["short", "long"]}
    ds = lambda: Dataset(clips, {}, {i: {"scope": [{"clip": c} for c in s], **({} if i == "a" else {"nest": "a"})} for i, s in scopes.items()}, {i: {} for i in scopes})
    assert list(one_each(ds()).questions) == ["d"]
    # Stopped early, and now it can't be answered. The longer ones mustn't always win.
    kept = set()
    for n in range(20):
        x = Dataset(clips, {}, {f"o{n}": {"scope": [{"clip": "short"}]}, f"cut{n}": {"scope": [{"clip": "short", "start": 0, "end": 5}]}}, {f"o{n}": {}, f"cut{n}": {"provenance": {"from": f"o{n}"}}})
        kept |= {i.rstrip("0123456789") for i in one_each(x).questions}
    assert kept == {"o", "cut"}


def test_the_copy_that_passed_is_the_one_used_for_verified():
    from merqa.data import Dataset
    from merqa.hide import one_each
    def family(**status):
        ds = Dataset({}, {}, {"a": {}, **{i: {"nest": "a"} for i in "bcde"}}, {i: {} for i in "abcde"})
        ds.verification = {i: {"status": status.get(i, "unreviewed")} for i in "abcde"}
        return ds
    usual, = one_each(family()).questions
    for i in "abcde":
        assert list(one_each(family(**{i: "passed_model"}), checked=True).questions) == [i]
        assert list(one_each(family(**{i: "passed_model"})).questions) == [usual], "a check mustn't change what's normally asked"
    assert list(one_each(family(**dict.fromkeys("abcde", "passed_model")), checked=True).questions) == [usual]
    assert list(one_each(family(b="flagged", c="outdated"), checked=True).questions) == ["b"], "a known problem mustn't be hidden"


def test_explorer_site(tmp_path):
    ds, _ = saved(tmp_path)
    (tmp_path / "q").rename(tmp_path / "candidates")
    for n, c in enumerate(ds.clips.values()):
        c["video"] = {"file": f"set/{n}.mp4", "licence": "CC0"}
    write_json(tmp_path / "s/clips.json", list(ds.clips.values()))
    first = ds.clips[ds.scope(next(iter(ds.questions.values())))[0][0]]
    f = tmp_path / "media" / first["video"]["file"]
    f.parent.mkdir(parents=True)
    f.write_bytes(bytes(range(200)))
    out = tmp_path / "site"
    allowed, *_ = explore.build(tmp_path / "candidates", tmp_path / "s", out, media=tmp_path / "media")
    index = json.loads((out / "data/index.json").read_text())
    assert len(index["questions"]["id"]) == 120 and (out / "results/text-only-gemma-4-12b.html").exists() and allowed == {("s", first["video"]["file"])}
    threading.Thread(target=explore.serve, args=(out, allowed, tmp_path / "media", None, 8779, tmp_path, "ann"), daemon=True).start()

    def get(path, **headers):
        for _ in range(50):
            try:
                return urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8779/" + path, headers=headers), timeout=5)
            except urllib.error.HTTPError as e:
                return e
            except urllib.error.URLError:
                threading.Event().wait(0.1)
    r = get("media/s/" + first["video"]["file"], Range="bytes=10-19")
    assert r.status == 206 and r.read() == bytes(range(10, 20)) and r.headers["Content-Range"] == "bytes 10-19/200"
    # Issues can be logged from the page, but not from another website's.
    i = next(iter(ds.questions))
    append(tmp_path / "history/t.jsonl", [{"question": i, "version": 1, "date": "2026-01-01", "change": "added", "by": "x", "why": "x", "content": "x"}])

    def post(origin):
        try:
            return urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8779/issue", data=json.dumps({"question": i, "note": "vague"}).encode(), headers=origin), timeout=5)
        except urllib.error.HTTPError as e:
            return e
    assert post({"Origin": "http://elsewhere.example"}).status == post({}).status == 403
    assert json.loads(post({"Origin": "http://127.0.0.1:8779"}).read())["status"] == "flagged"
    assert json.loads(get("issues?" + i).read())["issues"][0]["by"] == "ann"
    assert get("media/s/other.mp4").status == 404 and get("../s/clips.json").status == 404 and get("", Host="elsewhere.example").status == 403


def test_explorer_fetches_only_what_a_question_needs(tmp_path):
    """A page finds everything it shows in the few files that its question names, and nothing is left from an earlier build."""
    ds, _ = saved(tmp_path)
    (tmp_path / "q").rename(tmp_path / "candidates")
    for n, c in enumerate(ds.clips.values()):
        c["video"] = {"file": f"set/{n}.mp4", "licence": "CC0"}
    write_json(tmp_path / "s/clips.json", list(ds.clips.values()))
    f = next(iter(sorted((tmp_path / "candidates").rglob("questions.json"))))
    qs = json.loads(f.read_text())
    write_json(tmp_path / "s/collections.json", {"all/of it": list(ds.clips)})
    qs[0]["scope"] = [{"collection": "all/of it"}]
    key = json.loads(f.with_name("answers.json").read_text())
    first = next(a for a in key if a["id"] == qs[0]["id"])
    write_json(f, [*qs, {**qs[0], "id": "small copy", "scope": [{"clip": next(iter(ds.clips))}], "nest": qs[0]["id"]}])
    write_json(f.with_name("answers.json"), [*key, {**first, "id": "small copy"}])
    data = tmp_path / "site/data"
    data.mkdir(parents=True)
    (data / "clips.json").write_text("{}")
    explore.build(tmp_path / "candidates", tmp_path / "s", tmp_path / "site")
    read = lambda name: json.loads((data / name).read_text())
    listed = read("index.json")["questions"]
    for i, file in zip(listed["id"], listed["file"], strict=True):
        d = read(f"questions/{file}.json")[i]
        clips = {c for s in d["sets"] for c in read(f"clips/{s}.json")}
        scope = [x for e in d["scope"] for x in (read(f"scopes/{e['file']}.json") if "file" in e else [e["clip"]])]
        assert scope and set(scope) <= clips
    # A repeat is in a file of its own, and the page of the question it repeats can still name it.
    again = read("repeats.json")
    assert again["id"] == ["small copy"] and "small copy" not in listed["id"]
    at = listed["id"].index(qs[0]["id"])
    assert read(f"questions/{listed['file'][at]}.json")[qs[0]["id"]]["kin"] == [{"id": "small copy", "h": again["h"][0], "s": again["s"][0]}]
    assert not (data / "clips.json").exists() and "{{" not in (tmp_path / "site/index.html").read_text().split("-->", 1)[1]


def test_explorer_lists_the_copy_over_the_most_footage():
    """As a normal run does, whichever copy was checked. Where footage was stopped early, it's the copy that passed."""
    clip = lambda i: {"id": i, "part": {"start": 0, "end": 100}}
    ds = Dataset({i: clip(i) for i in "xyz"})
    for i, scope, more in (("own", "x", {"sequence": {"id": "s1", "part": 1, "of": 1}}), ("mix", "xyz", {"sequence": {"id": "s2", "part": 1, "of": 1}, "nest": "own"}), ("a", "x", {}), ("b", "xy", {"nest": "a"}), ("c", "xyz", {"nest": "a"}), ("d", "xy", {}), ("e", "x", {})):
        ds.questions[i], ds.answers[i] = {"id": i, "scope": [{"clip": c} for c in scope], **more}, {"provenance": {"source": "cuts", "from": "d"} if i == "e" else {}}

    class Past:
        def mark(self, ds):
            ds.verification = {i: {"status": "passed_model" if i in ("own", "b", "d") else "unreviewed"} for i in ds.questions}
    assert explore.chosen(ds, Past()) == {"mix", "c", "d"}


def test_explorer_warns_before_distressing_footage(tmp_path):
    ds, _ = saved(tmp_path)
    (tmp_path / "q").rename(tmp_path / "candidates")
    for n, c in enumerate(ds.clips.values()):
        c["video"], c["dataset"] = {"file": f"set/{n}.mp4", "licence": "CC0"}, "police" if n % 2 else "other"
        (tmp_path / "media/set").mkdir(parents=True, exist_ok=True)
        (tmp_path / "media/set" / f"{n}.mp4").write_bytes(b"x")
    write_json(tmp_path / "s/clips.json", list(ds.clips.values()))
    _, stills, clips, _ = explore.build(tmp_path / "candidates", tmp_path / "s", tmp_path / "site", media=tmp_path / "media", url="https://x.example")
    police = {i for i, c in clips.items() if c["d"] == "police"}
    assert police and all(clips[i]["k"] == "s" and clips[i]["warn"] for i in police) and not police & set(stills)
    assert len(police) < len(clips) and not any("warn" in c for i, c in clips.items() if i not in police)


def test_explorer_keeps_private_things_private(tmp_path):
    saved(tmp_path)
    with pytest.raises(SystemExit):  # not a folder of public questions
        explore.build(tmp_path / "q", tmp_path / "s", tmp_path / "site")


def test_convert_puts_shuffled_pictures_back_in_order(tmp_path):
    """Some files time their pictures in the order they're stored in, not the order they're shown in."""
    good, bad, out = tmp_path / "good.mp4", tmp_path / "bad.mp4", tmp_path / "out.mp4"
    run_ = lambda *a: subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, a)], check=True)
    run_("-f", "lavfi", "-i", "testsrc=s=320x180:r=25:d=3", "-c:v", "libx264", "-bf", "3", "-pix_fmt", "yuv420p", good)
    run_("-i", good, "-c", "copy", "-bsf:v", "setts=pts=N*512:dts=N*512:time_base=1/12800", bad)
    assert not convert.shuffled(good) and convert.shuffled(bad)
    convert.one(bad, out)
    pictures = lambda f: subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-fps_mode", "passthrough", "-vf", "scale=80:45,format=gray", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    a, b = pictures(good), pictures(out)
    assert not convert.shuffled(out) and len(a) == len(b) == 75 * 80 * 45 and sum(abs(x - y) for x, y in zip(a, b)) / len(a) < 3


def test_convert_measures_what_a_file_gets_wrong_or_leaves_out(tmp_path):
    """One file says 120 frames a second but has 30. The other doesn't give its picture's length, and its sound is a second longer."""
    run_ = lambda *a: subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, a)], check=True)
    fast, short = tmp_path / "fast.webm", tmp_path / "short.mkv"
    run_("-f", "lavfi", "-i", "testsrc=s=320x180:r=30:d=3", "-c:v", "libx264", "-pix_fmt", "yuv420p", tmp_path / "a.mkv")
    run_("-i", tmp_path / "a.mkv", "-c", "copy", "-r", "120", "-f", "matroska", fast)
    run_("-f", "lavfi", "-i", "testsrc=s=320x180:r=30:d=3", "-f", "lavfi", "-i", "sine=d=4", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", short)
    for f in (fast, short):
        convert.one(f, tmp_path / "out" / f"{f.stem}.mp4")
        assert len(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts", "-of", "csv=p=0", str(tmp_path / "out" / f"{f.stem}.mp4")], capture_output=True, text=True, check=True).stdout.split()) == 90
