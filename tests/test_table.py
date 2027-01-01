"""Questions that come with a table, such as a door's badge log."""
import csv
import json

import pytest

from merqa import cli, table
from merqa.check import check_answer, check_question
from merqa.data import write_json
from merqa.taxonomy import place, supported
from test_score import data, make, one

LOG = {"title": "Badge log", "about": "One row for each badge read.", "columns": ["time", "badge"],
       "rows": [["2026-01-01T10:00:05Z", "Badge 4"], ["2026-01-01T10:01:00Z", "Badge 9"], ["2026-01-01T10:02:00Z", "Badge 4"], ["2026-01-01T10:03:00Z", "Badge 2"]]}


@pytest.mark.parametrize("said,want", [([1, 3], 1), (["3", "row 1"], 1), ("Rows 1 and 3", 1), ([1], 2 / 3), (3, 2 / 3), ([1, 2, 3, 4], 2 / 3), ([2], 0), ("didnt_happen", 0), (["Badge 4"], None), ([], None)])
def test_row_numbers_are_marked_by_f1(said, want):
    r = one({"answer": said}, type="list", value=[1, 3], table=LOG)
    assert (r["score"] if r["valid"] else None) == (want if want is None else pytest.approx(want))


def test_bad_tables_and_rows_are_refused():
    q, a = make(type="list", value=[1, 3], table=LOG)
    ds = data((q, a))
    assert not check_question(ds, q) and not check_answer(ds, q, a)
    for v in ([], [3, 1], [0], [5], ["1"]):
        assert check_answer(ds, q, {**a, "value": v}), v
    assert check_answer(ds, q, {**a, "provenance": {}})  # somebody must vouch that no row was missed
    for bad in ({"rows": LOG["rows"][::-1]}, {"rows": [["2026-01-01T10:00:05", "Badge 4"]]}, {"rows": [["2026-01-01T10:00:05Z"]]}, {"columns": ["badge", "time"]}, {"wrong": [2]}):
        assert table.problem({**LOG, **bad}), bad


def test_export_gives_the_table_as_a_file(tmp_path):
    q, a = make(type="list", value=[1, 3], table=LOG)
    ds = data((q, a))
    write_json(tmp_path / "s/x/clips.json", list(ds.clips.values()))
    write_json(tmp_path / "q/x/questions.json", [q])
    write_json(tmp_path / "q/x/answers.json", [a])
    cli.main(["export", "--questions", str(tmp_path / "q"), "--sources", str(tmp_path / "s"), "--out", str(tmp_path / "e")])
    got = json.loads((tmp_path / "e/questions.json").read_text())[0]
    rows = list(csv.reader((tmp_path / "e" / got["table"]["file"]).open()))
    assert rows[0] == ["row", "time", "badge"] and rows[3] == ["3", *LOG["rows"][2]] and got["table"]["n_rows"] == 4
    assert place(ds, q)["asked_with"] == "text_and_table" and not supported({"tables": False}, q, place(ds, q))


def test_our_made_up_logs_are_built_from_what_happened(tmp_path):
    """The files must be what the program makes from log-facts.json, or an answer could be out of step with its log."""
    from merqa.build import logs
    from merqa.data import read_json
    clips = {c["id"]: logs.datetime.fromisoformat(c["start_utc"]).replace(tzinfo=None) for c in read_json("data/sources/meva/clips.json") if c["camera"] in ("G326", "G420", "G421")}
    m = logs.make(read_json("data/written/log-facts.json"), clips)
    assert json.loads(json.dumps(m.questions)) == read_json("data/written/meva-logs.json")["questions"]
    assert json.loads(json.dumps(m.alerts)) == read_json("data/written/alerts-logs.json")["rules"]
