"""Repairs: linking clips that were cut before, applying a reply, and refusing a bad one."""
import subprocess
import sys

import pytest

from merqa import fixes, repair, verify
from merqa.build.common import SETTLE
from merqa.data import read_json, write_json
from test_verify import dataset, made, reply  # noqa: F401 (made is a fixture)

SAID = {"model": "m", "beeps": 5, "square_turns_round_at": 4, "text": "K7"}


def test_clips_cut_before_are_linked_to_the_right_packet(made, monkeypatch):
    tmp, ds, h = made
    keys, cuts = read_json(tmp / "key.json")["packets"], []
    for p, k in keys.items():
        for l, x in zip("abcdef", k["cuts"]):
            for e in (".mp4", ".jpg"):
                (tmp / "out" / k["batch"] / f"{p}-{l}{e}").write_text(repr(x) + e)
    monkeypatch.setattr(repair, "cut", lambda src, s, n, out: cuts.append(out))
    runs = [reply(tmp, "run1", spoil="t-4"), reply(tmp, "run2")]
    verify.grade(ds, h, tmp / "key.json", runs, ["one", "two"], "agent 1")
    h.add_issue("t-3", "wrong time", h.person("ann"))
    repair.prepare(ds, h, tmp / "fix", tmp / "fix.json", tmp / "media", None, earlier=[(tmp / "out", tmp / "key.json")])
    new = read_json(tmp / "fix.json")["packets"]
    by = {k["question"]: (p, k) for p, k in new.items()}
    p, k = by["t-4"]  # the very clip that was checked
    assert (tmp / f"fix/batch-001/{p}-a.mp4").read_text() == repr(k["cuts"][0]) + ".mp4" and (tmp / f"fix/batch-001/{p}-a.jpg").exists()
    p, k = by["t-3"]  # its clips are too short to find the right moment in, so it's cut again
    assert [x.name for x in cuts] == [f"{p}-a"] and k["cuts"][0][1:] == [18, 66]


def test_a_second_fix_keeps_the_first(made):
    tmp, ds, h = made
    q, a = ds.questions["t-2"], ds.answers["t-2"]
    a["provenance"]["made"] = fixes.made(q, a)
    fixes.append(fixes.path(h.data, "t"), {"question": "t-2", "do": "change", "was": a["provenance"]["made"], "fields": {"question": "Reworded?"}, "who": "ann", "why": "clearer"})
    q["question"] = "Reworded?"
    h.record(ds, "me", "reworded")
    h.add_issue("t-2", "wrong answer", h.person("ann"))
    repair.prepare(ds, h, tmp / "fix", tmp / "fix.json", tmp / "media", None)
    p = read_json(tmp / "fix/batch-001/packets.json")[0]
    write_json(tmp / "fix/replies/run1/batch-001.json", [{"packet": p["packet"], "outcome": "fix", "seen": "s", "why": "It's B", "change": {"answer": "B"}}])
    write_json(tmp / "fix/replies/run1/self-test.json", SAID)
    go = lambda: repair.finish(ds, h, tmp / "fix.json", tmp / "fix/replies/run1", "m", "agent 1", apply=True)
    assert go() == {"fix": 1}
    new = dataset()
    assert fixes.Fixes(h.data, "t").apply(new) == [] and new.answers["t-2"]["value"] == "B" and new.questions["t-2"]["question"] == "Reworded?"
    assert go() == {"settled before, so ignored": 1}  # so it can be run again when more batches are done


def test_fine_passes_a_question_that_both_runs_got_right(made):
    tmp, ds, h = made
    verify.grade(ds, h, tmp / "key.json", [reply(tmp, "run1", spoil="t-4"), reply(tmp, "run2")], ["one", "two"], "agent 1")
    assert h.status("t-4") == "flagged"
    repair.prepare(ds, h, tmp / "fix", tmp / "fix.json", tmp / "media", None)
    p = read_json(tmp / "fix/batch-001/packets.json")[0]
    write_json(tmp / "fix/replies/run1/batch-001.json", [{"packet": p["packet"], "outcome": "fine", "seen": "s", "why": "Only one fits"}])
    write_json(tmp / "fix/replies/run1/self-test.json", SAID)
    repair.finish(ds, h, tmp / "fix.json", tmp / "fix/replies/run1", "m", "agent 1", apply=True)
    assert h.status("t-4") == "passed_model"


def test_rules_ends_and_no():
    v = lambda s, e: {"clip": "c", "start": s, "end": e}
    k = {"packet": "p", "cuts": [("c", 10, 50)]}
    old = f"Times are from the start of the clip. {SETTLE}"
    fields, _ = repair.changed({"type": "choice", "rule": old}, {"events": []}, k, {"rule": "Times are from the start of the recording. Bends don't count."})
    assert fields["rule"] == f"Times are from the start of the clip. Bends don't count. {SETTLE}"
    a = {"value": "yes", "events": [[v(5, 80)]]}  # it goes on past both ends of the clip
    _, got = repair.changed({"type": "find_one"}, a, k, {"moments": [{"event": 1, "clip": "p-a", "start": 0, "end": 40}]})
    assert got["events"] == [[v(5, 80)]]
    assert repair.changed({"type": "yes_no"}, a, k, {"answer": "no"})[1] == {"value": "no", "events": []}
    with pytest.raises(ValueError):
        repair.changed({"type": "yes_no"}, {**a, "events": [*a["events"], [v(90, 95)]]}, k, {"answer": "no"})


OPTIONS = {"A": "one", "B": "two", "C": "three", "D": "four"}


@pytest.mark.parametrize("kind, change, ok", [
    ("choice", {"answer": "B"}, True), ("choice", {"answer": "A"}, False), ("choice", {"answer": "E"}, False), ("choice", {"options": {**OPTIONS, "D": "five"}}, True),
    ("choice", {"options": {**OPTIONS, "D": "One"}}, False), ("choice", {"options": {"A": "one"}}, False), ("yes_no", {"answer": "no"}, True), ("yes_no", {"answer": "No."}, False),
    ("count", {"answer": 3}, False), ("count", {"moments": [{"event": 1, "clip": "p-a", "start": 1, "end": 3}, {"event": 1001, "clip": "p-a", "start": 5, "end": 6}]}, True),
    ("count", {"moments": [{"event": 2, "clip": "p-a", "start": 1, "end": 3}]}, False), ("find_one", {"moments": [{"event": 1, "clip": "p-a", "start": 1, "end": 30}]}, False),
    ("find_one", {"question": ""}, False), ("choice", {"value": "B"}, False)])
def test_the_form_checker_refuses_what_could_not_be_applied(tmp_path, kind, change, ok):
    p = {"packet": "p", "kind": "repair", "type": kind, "question": "q", "rule": "", **({"options": OPTIONS} if kind == "choice" else {}), "answer": "A", "clips": ["p-a"], "about": [{"clip": "p-a", "seconds": 20}], "marked": [{"event": 1, "clip": "p-a", "start": 2, "end": 4}]}
    write_json(tmp_path / "batch-001/packets.json", [p])
    write_json(tmp_path / "replies/run1/batch-001.json", [{"packet": "p", "outcome": "fix", "seen": "a man walks past the door", "why": "because", "change": change}])
    write_json(tmp_path / "replies/run1/self-test.json", SAID)
    (tmp_path / "check_replies.py").write_text((verify.WHERE / "verify_replies.py").read_text())
    got = subprocess.run([sys.executable, str(tmp_path / "check_replies.py"), str(tmp_path / "replies/run1")], capture_output=True, text=True)
    assert (got.returncode == 0) == ok and "Traceback" not in got.stderr, got.stdout + got.stderr


def test_a_repair_says_how_the_blind_checks_went(made):
    tmp, ds, h = made
    verify.grade(ds, h, tmp / "key.json", [reply(tmp, "run1", spoil="t-4"), reply(tmp, "run2")], ["one", "two"], "agent 1")
    repair.prepare(ds, h, tmp / "fix", tmp / "fix.json", tmp / "media", None, ids={"t-4"})
    p = read_json(tmp / "fix/batch-001/packets.json")[0]
    assert p["checks"] == {"gave_this_answer": 2, "gave_another": 0, "couldnt_say": 0} and len(p["problems"]) == 1


def test_a_run_needs_only_its_own_batches(tmp_path):
    for n in (1, 2):
        write_json(tmp_path / f"batch-00{n}/packets.json", [{"packet": f"p{n}", "kind": "spot", "clips": [f"p{n}-a"]}])
    (tmp_path / "todo.txt").write_text("batch-001 run1\nbatch-001 run2\nbatch-002 run1\n")
    (tmp_path / "check_replies.py").write_text((verify.WHERE / "verify_replies.py").read_text())
    for run in ("run1", "run2"):
        write_json(tmp_path / f"replies/{run}/self-test.json", SAID)
        write_json(tmp_path / f"replies/{run}/batch-001.json", [{"packet": "p1", "clips": {"p1-a": "yes"}, "not_seen": [], "seen": "a man walks past the gate"}])
    said = {run: subprocess.run([sys.executable, tmp_path / "check_replies.py", tmp_path / "replies" / run], capture_output=True, text=True).stdout for run in ("run1", "run2")}
    assert "This run is finished" in said["run2"] and "Next: batch-002" in said["run1"]
