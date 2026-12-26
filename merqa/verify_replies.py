"""Check that replies are complete and in the right form. It can't tell whether they're right.

    python3 check_replies.py replies/run1
"""
import json
import sys
from pathlib import Path

here, run = Path(__file__).parent, Path(sys.argv[1])
bad, done, waiting, unready = [], 0, [], []
f = run / "self-test.json"
try:
    if {"model", "beeps", "square_turns_round_at", "text"} - set(json.loads(f.read_text())):
        bad.append("self-test.json needs model, beeps, square_turns_round_at and text")
except (OSError, ValueError) as e:
    bad.append(f"self-test.json: {e}")
for b in sorted(here.glob("batch-*")):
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
        elif p["kind"] == "repair":
            c = r.get("change") or {}
            m = c.get("moments") or []
            if r.get("outcome") not in ("fine", "fix", "drop", "unclear") or not r.get("why"):
                bad.append(f"{f.name}, {i}: needs why, and an outcome of fine, fix, drop or unclear")
            elif (r["outcome"] == "fix") != bool(c) or set(c) - {"question", "rule", "options", "answer", "moments"}:
                bad.append(f"{f.name}, {i}: a fix, and only a fix, needs change, with question, rule, options, answer or moments")
            elif "moments" in c and (not m or any(not isinstance(x.get("event"), int) or x.get("clip") not in p["clips"] or not isinstance(x.get("start"), (int, float)) or not isinstance(x.get("end"), (int, float)) or not 0 <= x["start"] < x["end"] for x in m)):
                bad.append(f"{f.name}, {i}: each moment needs an event number, one of this packet's clips, and start and end in seconds")
            else:
                done += 1
        elif p["kind"] in ("spot", "each") and (not isinstance(r.get("clips"), dict) or set(r["clips"]) != set(p["clips"]) or set(r["clips"].values()) - {"yes", "no", "unclear"}):
            bad.append(f"{f.name}, {i}: clips needs yes, no or unclear for each of {', '.join(p['clips'])}")
        elif p["kind"] in ("answer", "whole") and p["type"] == "count" and str(r.get("answer")) not in ("not_shown", "unclear") and not str(r.get("answer")).isdigit():
            bad.append(f"{f.name}, {i}: the answer must be a whole number")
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
