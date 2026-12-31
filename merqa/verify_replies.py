"""Check that replies are complete and in the right form. It can't tell whether they're right.

    python3 check_replies.py replies/run1
"""
import json
import sys
from pathlib import Path



def bad_change(p, c):
    """What's wrong with a repair, or None."""
    kind, long = p["type"], {x["clip"]: x["seconds"] for x in p.get("about", ()) if "seconds" in x}
    if any(x in c and not (isinstance(c[x], str) and c[x].strip()) for x in ("question", "rule")):
        return "question and rule must be the whole new text"
    if "options" in c:
        o = c["options"]
        if kind not in ("choice", "choose_all"):
            return "only a choice or choose_all question has options"
        if not isinstance(o, dict) or list(o) != list(p["options"]) or not all(isinstance(v, str) and v.strip() for v in o.values()):
            return "options must have all of them, with the same letters in the same order"
        if len({v.strip().casefold() for v in o.values()}) < len(o):
            return "two options are the same"
    if "answer" in c:
        if kind == "count":
            return "leave out answer, because a count is worked out from moments"
        if kind.startswith("find"):
            return "leave out answer, because the answer is the moments"
        if kind == "choice" and c["answer"] not in p["options"] or kind == "yes_no" and c["answer"] not in ("yes", "no") or not str(c["answer"] or "").strip():
            return "answer must be the letter of an option, yes or no, or the exact text"
    if "moments" in c:
        m = c["moments"]
        number = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)
        if not isinstance(m, list) or not m or any(not isinstance(x, dict) or type(x.get("event")) is not int or x["event"] < 1 or x.get("clip") not in p["clips"] or not number(x.get("start")) or not number(x.get("end")) or not 0 <= x["start"] < x["end"] for x in m):
            return "each moment needs an event number, one of this packet's clips, and start and end in seconds"
        if any(x["end"] - x["start"] < 0.499 or x["end"] > long.get(x["clip"], x["end"]) + 1 for x in m):
            return "a moment is shorter than half a second, or ends after its clip does"
        new = {x["event"] for x in m if x["event"] < 1001} - {x["event"] for x in p.get("marked", ())}
        if new:
            return f"event {min(new)} isn't in marked, so number it from 1001"
    if all(c[x] == p.get(x) for x in c):
        return "it changes nothing"


here, run = Path(__file__).parent, Path(sys.argv[1])
bad, done, waiting, unready = [], 0, [], []
jobs = [x.split() for x in (here / "todo.txt").read_text().splitlines()] if (here / "todo.txt").exists() else []
mine = {x[0] for x in jobs if x[1:] == [run.name]}  # not every batch needs every run
f = run / "self-test.json"
try:
    if {"model", "beeps", "square_turns_round_at", "text"} - set(json.loads(f.read_text())):
        bad.append("self-test.json needs model, beeps, square_turns_round_at and text")
except (OSError, ValueError) as e:
    bad.append(f"self-test.json: {e}")
for b in sorted(here.glob("batch-*")):
    if mine and b.name not in mine:
        continue
    f = run / f"{b.name}.json"
    if not f.exists():
        (waiting if (b / "packets.json").exists() else unready).append(b.name)
        continue
    try:
        rows = {r["packet"]: r for r in json.loads(f.read_text())}
    except (ValueError, KeyError, TypeError) as e:
        bad.append(f"{f.name}: not a list of replies ({e})")
        continue
    packets = {p["packet"]: p for p in json.loads((b / "packets.json").read_text())}
    bad += [f"{f.name}: unknown packet {p}" for p in rows.keys() - packets.keys()]
    for i, p in packets.items():
        r = rows.get(i)
        if not r:
            bad.append(f"{f.name}: no reply for {i}")
        elif len(str(r.get("seen") or "").split()) < 5:
            bad.append(f"{f.name}, {i}: seen must describe what's in the clips, or for a read packet, what the answer would need")
        elif p["kind"] not in ("repair", "read") and (not isinstance(r.get("not_seen"), list) or set(r["not_seen"]) - set(p["clips"])):
            bad.append(f"{f.name}, {i}: not_seen must list the clips that you didn't see as video, or be [] if you saw them all")
        elif p["kind"] == "told" and r.get("verdict") not in ("supported", "contradicted", "cant_tell"):
            bad.append(f"{f.name}, {i}: verdict must be supported, contradicted or cant_tell")
        elif p["kind"] == "repair":
            c = r.get("change") or {}
            if r.get("outcome") not in ("fine", "fix", "drop", "unclear") or not r.get("why"):
                bad.append(f"{f.name}, {i}: needs why, and an outcome of fine, fix, drop or unclear")
            elif not isinstance(c, dict) or (r["outcome"] == "fix") != bool(c) or set(c) - {"question", "rule", "options", "answer", "moments"}:
                bad.append(f"{f.name}, {i}: a fix, and only a fix, needs change, with question, rule, options, answer or moments")
            elif c and (why := bad_change(p, c)):
                bad.append(f"{f.name}, {i}: {why}")
            else:
                done += 1
        elif p["kind"] in ("spot", "each") and (not isinstance(r.get("clips"), dict) or set(r["clips"]) != set(p["clips"]) or set(r["clips"].values()) - {"yes", "no", "unclear"}):
            bad.append(f"{f.name}, {i}: clips needs yes, no or unclear for each of {', '.join(p['clips'])}")
        elif p["kind"] in ("answer", "whole") and p["type"] == "count" and str(r.get("answer")) not in ("not_shown", "unclear") and not str(r.get("answer")).isdigit():
            bad.append(f"{f.name}, {i}: the answer must be a whole number")
        elif p["kind"] in ("answer", "whole") and p["type"] == "choose_all" and str(r.get("answer")) not in ("not_shown", "unclear"):
            if not isinstance(r.get("answer"), list) or not r["answer"] or set(map(str, r["answer"])) - set(p["options"]):
                bad.append(f"{f.name}, {i}: the answer must be a list of the letters of every option that's true")
            else:
                done += 1
        elif p["kind"] in ("answer", "whole") and p["type"] != "count" and str(r.get("answer")) not in ("not_shown", "unclear") and (not r.get("answer") or p["type"] == "choice" and r["answer"] not in p["options"] or p["type"] == "yes_no" and r["answer"] not in ("yes", "no")):
            bad.append(f"{f.name}, {i}: bad answer {r.get('answer')}")
        else:
            done += 1
print("\n".join(bad[:40]) or "No problems")
print(f"{done} good replies, {len(bad)} problems, {len(waiting) + len(unready)} batches to do")
if waiting:
    print("Next: " + ", ".join(waiting[:8]))
if unready:
    print(f"Not ready yet, clips still being made: {len(unready)}, from {unready[0]}")
if not (bad or waiting or unready):
    print("This run is finished")
sys.exit(bool(bad or waiting or unready))
