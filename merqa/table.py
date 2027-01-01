"""Tables that come with a question, such as a door's badge log or a till's sales.

    "table": {"title": "Badge log, red door", "about": "What a row is, and how far its clock may be out.",
              "columns": ["time", "badge"], "rows": [["2018-03-09T15:10:14Z", "Badge 4"], ...]}

Rows are numbered from 1, in order. A question that asks for rows is a list whose answer is their numbers, and is marked by F1.
"""
import csv
import re
from datetime import datetime
from pathlib import Path

KEYS = {"title", "about", "columns", "rows"}
MOST = 2000  # rows


def problem(t):
    """What's wrong with a table, or None."""
    if not isinstance(t, dict) or set(t) != KEYS or not all(isinstance(t[k], str) and t[k].strip() for k in ("title", "about")):
        return "a table needs a title, about, columns and rows, and nothing else"
    cols, rows = t["columns"], t["rows"]
    if not cols or cols[0] != "time" or len(set(cols)) < len(cols) or "row" in cols:
        return "a table's first column must be time, and no two may have the same name. Row numbers are added when it's given out"
    if not 1 <= len(rows) <= MOST or any(len(r) != len(cols) or not all(isinstance(x, str) for x in r) for r in rows):
        return f"a table needs 1 to {MOST} rows, each with a text for every column"
    if not all(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?Z", r[0]) for r in rows):
        return "a table's times must be in UTC and end in Z"
    when = [datetime.fromisoformat(r[0]) for r in rows]
    return "a table's rows must be in time order" if when != sorted(when) else None


def numbered(t):
    """Its rows as a reader gets them, with the number first."""
    return [["row", *t["columns"]], *([str(n), *r] for n, r in enumerate(t["rows"], 1))]


def save(t, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        csv.writer(f, lineterminator="\n").writerows(numbered(t))


def told(t):
    """What someone answering or checking is given in place of a file."""
    return {"title": t["title"], "about": t["about"], "rows": numbered(t)}


def asks_rows(q):
    return q["type"] == "list" and bool(q.get("table"))


def picked(reply):
    """The row numbers in a reply such as [3, "12"], "3, 12" or 3, or None if it isn't one."""
    if isinstance(reply, str):
        reply = re.sub(r"\brows?\b|\band\b|[,;]", " ", reply.lower()).split()
    elif isinstance(reply, int):
        reply = [reply]
    if not isinstance(reply, list) or not reply or any(isinstance(x, bool) for x in reply):
        return None
    got = [re.fullmatch(r"(?:row\s*)?(\d{1,6})", str(x).strip().lower()) for x in reply]
    return sorted({int(m[1]) for m in got}) if all(got) else None
