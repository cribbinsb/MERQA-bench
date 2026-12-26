import json
import subprocess

import pytest

from merqa import cli, review
from merqa.data import Dataset, read_json, write_json
from merqa.history import ORIGIN, History, append, content, digest, shrunk


def build(n=3, **change):
    clips = {"c": {"id": "c", "part": {"start": 0, "end": 100}}}
    qs = {f"t-{i}": {"id": f"t-{i}", "type": "yes_no", "category": "cctv", "question": f"Q{i}?", "rule": "r", "scope": [{"collection": "all"}], "use": ["video"]} for i in range(n)}
    ans = {i: {"id": i, "value": "yes", "events": [], "provenance": {"source": "t", "origin": "t"}} for i in qs}
    for k, v in change.items():
        ans[k.replace("_", "-")].update(v)
    return Dataset(clips, {"all": ["c"]}, qs, ans)


@pytest.fixture
def h(tmp_path):
    write_json(tmp_path / "origins.json", {"t": dict.fromkeys(ORIGIN, "x")})
    x = History(tmp_path)
    x.record(build(), "me", "first", "2026-01-01")
    return x


def who(h, name="m", kind="model", **more):
    return h.add_verifier(kind, name, "labels" if kind == "program" else "footage", "watched it", "the prompt" if kind == "model" else None, **more)


def test_versions_follow_changes(h):
    one, two = build(), build(t_0={"value": "no"})
    assert h.problems(one) == [] and h.pending(two)[0][:2] == ("t-0", "changed")
    assert "run merqa record" in h.problems(two)[0][1]
    h.record(two, "me", "it was wrong", "2026-01-02")
    fresh = History(h.data)
    assert fresh.problems(two) == [] and [fresh.version(f"t-{i}") for i in range(3)] == [2, 1, 1]
    assert fresh.log["t-0"][-1]["was"] == {"value": "yes"}
    assert digest(fresh.at("t-0", 1)) == fresh.log["t-0"][0]["content"] == digest(content(one, one.questions["t-0"], one.answers["t-0"]))
    assert fresh.version("t-0", "2026-01-01") == 1


def test_a_change_to_a_collection_counts(h):
    ds = build()
    ds.collections["all"] = [{"clip": "c", "start": 0, "end": 50}]
    assert {x[1] for x in h.pending(ds)} == {"changed"}


def test_retired_and_restored(h):
    h.record(build(2), "me", "poor", "2026-01-02")
    assert h.retired("t-2") and h.version("t-2") == 1 and h.problems(build(2)) == []
    h.record(build(), "me", "fine after all", "2026-01-03")
    assert h.version("t-2") == 2 and not h.retired("t-2") and h.problems(build()) == []


def test_old_versions_are_kept_and_cannot_change(h):
    git = lambda *x: subprocess.run(["git", "-C", str(h.data), "-c", "user.name=x", "-c", "user.email=x@example.org", *x], check=True, capture_output=True)
    git("init"), git("add", "."), git("commit", "-m", "x")
    new = build(t_0={"value": "no"})
    h.record(new, "me", "wrong")
    assert h.at("t-0", 1)["value"] == "yes" and h.at("t-0", 2)["value"] == "no" and shrunk(h.data) == [] and History(h.data).problems(new) == []
    f = h.data / "records/t.jsonl"
    whole = f.read_text()
    f.write_text(whole.replace('"yes"', '"no"', 1))
    assert shrunk(h.data) == ["records/t.jsonl"] and "version 1 isn't on record" in str(History(h.data).problems(new))
    f.write_text("\n".join(whole.splitlines()[1:]))
    assert shrunk(h.data) == ["records/t.jsonl"]
    f.unlink()
    assert shrunk(h.data) == ["records/t.jsonl"]


def test_fixes_give_their_own_reason(h):
    append(h.data / "fixes/t.jsonl", [{"question": "t-0", "do": "change", "was": "x", "answer": {"value": "no"}, "who": "ann", "why": "nobody there"}])
    new = build(t_0={"value": "no", "provenance": {"source": "t", "origin": "t", "fixed": "ann"}})
    got = h.record(new, "me", "rebuilt")
    assert [(x["by"], x["why"]) for x in got] == [("ann", "nobody there")]


def test_review_status(h):
    say = lambda verdict, by="m", kind="model", version=1, **k: h.add_review({"question": "t-0", "version": version, "verifier": who(h, by, kind), "verdict": verdict, "note": "n", **k})
    assert h.status("t-0") == "unreviewed"
    say("right", part=True)
    assert h.status("t-0") == "unreviewed"
    say("wrong", part=True)
    say("right", part=True)  # another moment, so the doubt stays
    assert h.status("t-0") == "doubted"
    say("right")
    assert h.status("t-0") == "passed_model"
    say("right", "ann", "person")
    assert h.status("t-0") == "passed"
    say("bad", "bob", "person")
    assert h.status("t-0") == "doubted"
    h.record(build(t_0={"value": "no"}), "me", "x")
    assert h.status("t-0") == "outdated"
    for bad in ({"version": 3}, {"verdict": "ok"}, {"note": "", "verdict": "wrong"}, {"question": "t-9"}, {"verifier": "nobody"}, {"verifier": who(h, "p", "program")}):
        with pytest.raises(ValueError):
            h.add_review({"question": "t-0", "version": 1, "verifier": who(h), "verdict": "right", **bad})


def test_verdicts_file_is_all_or_nothing(tmp_path, h, capsys):
    ds = build()
    write_json(tmp_path / "candidates/t/questions.json", list(ds.questions.values()))
    write_json(tmp_path / "candidates/t/answers.json", list(ds.answers.values()))
    write_json(tmp_path / "sources/t/clips.json", list(ds.clips.values()))
    write_json(tmp_path / "sources/t/collections.json", ds.collections)
    args = ["--questions", str(tmp_path / "candidates"), "--sources", str(tmp_path / "sources")]
    f, go = tmp_path / "v.jsonl", lambda: cli.main(["reviewed", str(tmp_path / "v.jsonl"), *args, "--verifier", who(h)])
    f.write_text("\n".join(json.dumps(x) for x in ({"id": "t-0", "verdict": "right"}, {"id": "t-1", "verdict": "wrong"})))
    with pytest.raises(SystemExit):
        go()
    assert not (tmp_path / "reviews").exists()
    f.write_text("\n".join(json.dumps(x) for x in ({"id": "t-0", "verdict": "right"}, {"id": "t-1", "verdict": "wrong", "note": "n"})))
    assert go() == 0 and len(read_json(tmp_path / "reviews/t.jsonl")) == 2
    assert cli.main(["issue", *args, "t-2", "vague", "--who", "bob"]) == 0
    f.write_text(json.dumps({"id": "t-2", "verdict": "right", "issues": {History(tmp_path).issues("t-2")[0]["issue"]: {"outcome": "dismissed", "note": "clear enough"}}}))
    assert go() == 0 and History(tmp_path).status("t-2") == "passed_model" and cli.main(["issues", *args]) == 0
    assert cli.main(["history", *args]) == cli.main(["history", *args, "t-1"]) == 0
    assert "1 doubted" in capsys.readouterr().out


def test_review_page_decisions():
    view = [{"clip": "c", "start": 1, "end": 2}]
    e = {"part": "event", "labelled": True, "views": view}
    a = {"part": "answer", "views": view}
    assert review.verdict(a, {"verdict": "B"}, "B") == {"verdict": "right", "note": ""}
    assert review.verdict(a, {"verdict": "A"}, "B")["verdict"] == "wrong" and review.verdict(a, {"verdict": "drop"}, "B")["verdict"] == "bad"
    assert review.verdict(e, {"verdict": "right"}, None)["part"] and review.verdict({**e, "labelled": False}, {"verdict": "right"}, None)["verdict"] == "wrong"
    assert review.verdict(e, {"verdict": "add"}, None) is None


def test_verification_is_part_of_the_taxonomy(h):
    from merqa.taxonomy import place
    ds = build()
    for q in ds.questions.values():
        q["taxonomy"] = {"needs": ["image"], "combine": False, "steps": ["find"]}
    ds.clips["c"].update(category="cctv", dataset="d")
    h.add_review({"question": "t-1", "version": 1, "verifier": who(h, "p"), "verdict": "unclear", "note": "n"})
    h.add_review({"question": "t-2", "version": 1, "verifier": who(h, "p", "person"), "verdict": "right"})
    h.mark(ds)
    assert [place(ds, ds.questions[f"t-{i}"])["verification"] for i in range(3)] == ["unreviewed", "doubted", "passed"]
    got = place(ds, ds.questions["t-2"])
    assert got["version"] == 1 and [(c["kind"], c["by"], c["version"], c["current"]) for c in got["checks"]] == [("person", "p", 1, True)]
    h.record(build(t_2={"value": "no"}), "me", "x")
    assert h.verified("t-2")["status"] == "outdated" and h.verified("t-2")["version"] == 2 and [(c["version"], c["current"]) for c in h.verified("t-2")["checks"]] == [(1, False)]


def test_audit_finds_one_event_counted_twice(h):
    from merqa import audit
    at = lambda *x: [[{"clip": "c", "start": s, "end": e}] for s, e in x]
    ds = build(t_0={"events": at((0, 10), (18, 30))}, t_1={"events": at((0, 10), (50, 60))})
    for q in ds.questions.values():
        q["type"] = "count"
    for a in ds.answers.values():
        a["provenance"]["label"] = "person_interacts_with_laptop"
    found = audit.run(ds, h)
    assert [x[1] for x in found] == ["t-0"]
    h.add_issue("t-0", found[0][2], audit.verifier(h, found[0][0]))
    assert audit.run(ds, h) == []
    h.raised.clear()
    ds.questions["t-0"]["rule"] = "Spells less than 5 seconds apart are one."
    assert audit.run(ds, h) == []


def test_issues_block_passing_until_settled(h):
    right = lambda: h.add_review({"question": "t-0", "version": h.version("t-0"), "verifier": h.person("ann"), "verdict": "right"})
    one, two = h.add_issue("t-0", "two people fit", who(h, "check", "program")), h.add_issue("t-0", "vague", h.person("bob"))
    assert h.status("t-0") == "flagged" and h.verified("t-0")["issues"] == 2
    right()
    assert h.status("t-0") == "flagged"
    with pytest.raises(ValueError):
        h.settle(one["issue"], "dismissed", "n", who(h, "check", "program"))
    h.settle(one["issue"], "dismissed", "only one does", h.person("ann"))
    with pytest.raises(ValueError):
        h.settle(one["issue"], "confirmed", "n", h.person("ann"))
    h.settle(two["issue"], "confirmed", "it is", h.person("ann"))
    assert h.status("t-0") == "doubted" and h.problems(build()) == []
    h.record(build(t_0={"value": "no"}), "me", "reworded")
    fresh = History(h.data)
    assert fresh.status("t-0") == "outdated" and [x["outcome"] for x in fresh.issues("t-0")] == ["dismissed", "confirmed"]
    with pytest.raises(ValueError):
        h.add_issue("t-0", " ", h.person("bob"))


def test_verifiers_cannot_be_changed_unnoticed(h):
    a, b = who(h), h.add_verifier("model", "m", "footage", "watched it", "another prompt")
    assert a != b and who(h) == a and len(read_json(h.data / "verifiers.jsonl")) == 2 and h.problems(build()) == []
    with pytest.raises(ValueError):
        h.add_verifier("model", "m", "footage", "watched it")  # no prompt, and no reason why
    f = h.data / "verifiers.jsonl"
    f.write_text(f.read_text().replace("watched it", "searched it all", 1))
    (h.data / f"prompts/{h.verifiers[b]['prompt']}.md").write_text("nicer prompt")
    assert [x[0] for x in History(h.data).problems(build())] == [a, b]


def test_runs_must_agree_and_a_person_overrules_a_model(h):
    v = who(h, agree=2)
    runs = [h.add_run({"verifier": v, "n": n}) for n in (1, 2)]
    say = lambda n, verdict, i="t-0": h.add_review({"question": i, "version": 1, "verifier": v, "run": runs[n], "verdict": verdict, "note": "n"})
    say(0, "right")
    assert h.status("t-0") == "unreviewed"
    say(0, "right")
    assert h.status("t-0") == "unreviewed"
    say(1, "right")
    assert h.status("t-0") == "passed_model"
    say(0, "right", "t-1"), say(1, "undecided", "t-1")
    assert h.status("t-1") == "unreviewed"
    say(1, "wrong", "t-1")
    assert h.status("t-1") == "doubted"
    h.add_review({"question": "t-1", "version": 1, "verifier": h.person("ann"), "verdict": "right"})
    assert h.status("t-1") == "passed" and h.problems(build()) == []
    f = h.data / f"runs/{runs[0]}.json"
    f.write_text(f.read_text().replace("1", "3", 1))
    assert "bad run" in str(History(h.data).problems(build()))
