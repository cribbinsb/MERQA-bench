"""Person matching: somebody's check-in photo is given, and the question is when, where or whether they appear.

MEVID has photos of MEVA's actors, taken on each day of filming. All of them signed consent forms for this. We cover the number card that each
of them holds, and use no names and none of MEVID's numbers. data/written/mevid.json has the questions, and the times at which a person was found
by watching. The photos are frames of one short film of our own, so they go through the same picture support as any other question.

Each answer's provenance says, for each appearance, what the match rests on, how many days apart the photo and the footage are, and how tall the person
and their face are in the 1280-pixel copies. Visits on which somebody is only seen from behind, or that we couldn't settle, are optional. Run it after meva, whose footage is searched.

    python -m merqa.build.mevid --out data
"""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from ..data import read_json, write_json
from ..picture import hide
from .common import Out

FILM = {"id": "mevid-photos", "dataset": "mevid", "category": "cctv", "group": "mevid-photos", "camera": "photos",
        "video": {"file": "MEVID/photos.mp4", "url": "https://huggingface.co/datasets/MERQA-bench/footage/resolve/main/MEVID/photos.mp4",
                  "page": "https://github.com/Kitware/MEVID", "bytes": 31675626, "sha256": "fe3616d91ed1dab60124da6fd6c2f9428c8209f879e054d29ac3d4bc6f5ff94b", "licence": "CC-BY-4.0"}, "has_audio": False}
WHO = "The actor in the picture agreed to be filmed and photographed. The picture was taken indoors at another time, perhaps on another day, and the grey patch covers a card. They may be dressed differently in the footage, so go by the face, hair and build as well as the clothes."
SEEN = "Somebody is in view while enough of them shows to tell who it is."
BEHIND = "A visit on which they're only ever seen from behind counts neither way."
VISITS = "Ignore breaks of under 15 seconds. Each recording and each camera counts separately."
MAYBE = "They may never appear."
ONCE = "Raise one alert each time, as soon as the footage played so far shows it. It may never happen."
ASK = {
    "first": ("find_first", "Find the first time the person in the picture is in view in these recordings.", f"{WHO} {SEEN} {BEHIND} {MAYBE}", ["find", "compare", "order"]),
    "last": ("find_last", "Find the last time the person in the picture is in view in these recordings.", f"{WHO} {SEEN} {BEHIND} {VISITS} {MAYBE}", ["find", "compare", "order"]),
    "all": ("find_all", "Find every time the person in the picture is in view in these recordings.", f"{WHO} {SEEN} {BEHIND} {VISITS} {MAYBE}", ["find", "compare"]),
    "here": ("yes_no", "Is the person in the picture in any of these recordings?", f"{WHO} {SEEN}", ["find", "compare"]),
    "days": ("choose_all", "On which of these days is the person in the picture in these recordings?", f"{WHO} {SEEN} Days are local time.", ["find", "compare"]),
    "door": ("choice", "Which of the people in the picture is in view in this part of the recording?", WHO.replace("The actor in the picture", "The actors in the picture").replace("The picture was", "The pictures were").replace("the grey patch covers a card", "the grey patches cover cards"), ["find", "compare"]),
    "again_here": ("yes_no", None, f"{SEEN} They may be dressed differently. Everybody filmed is an actor who agreed to it. Times are local.", ["find", "compare"]),
    "again_first": ("find_first", None, f"{SEEN} {BEHIND} They may be dressed differently. Only later days count. Everybody filmed is an actor who agreed to it. Times are local.", ["find", "compare", "order"]),
}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    written = read_json(Path("data/written/mevid.json"))
    film = {**FILM, "part": {"start": 0, "end": float(written["seconds"])}}
    out, made = Out("mevid", [*read_json(Path(a.out, "sources/meva/clips.json")), film], a.out), Counter()
    for w in written["questions"]:
        kind, scope = w["kind"], w["scope"]
        if len(scope) > 1:  # questions that search the same recordings share a list of them
            name = "mevid-look-" + hashlib.sha1(json.dumps(scope).encode()).hexdigest()[:8]
            out.ds.collections[name], scope = scope, [{"collection": name}]
        else:
            scope = [{"clip": scope[0], **{k: w[k] for k in ("start", "end") if k in w}}]
        if kind == "watch":
            one = w["people"] == 1
            who = WHO if one else ASK["door"][2]
            ask = ("alert", f"Tell me when {'the person' if one else 'anybody'} in the picture comes into view.", f"{who} {SEEN} {BEHIND} {VISITS}{'' if one else ' While one of them is in view, anybody else from the picture who arrives needs no new alert.'} {ONCE}", ["find"])
        else:
            ask = ASK[kind]
        q = {"type": ask[0], "category": "cctv", "question": w.get("ask") or ask[1], "rule": ask[2], "scope": scope, "use": ["video"],
             "taxonomy": {"needs": ["image"], "combine": kind == "days" or kind.startswith("again"), "steps": ask[3]}}
        ans = {"events": [[dict(zip(("clip", "start", "end"), v)) for v in e] for e in w["events"]],
               "provenance": {"route": "generated", "complete": "watched", "origin": "mevid", **{k: w[k] for k in ("match", "days_apart", "person_px", "face_px")}}}
        if w.get("ignore"):
            ans["ignore"] = [dict(zip(("clip", "start", "end"), v)) for v in w["ignore"]]
        if kind == "days":
            q["options"] = {"ABCDE"[n]: f"{d} March" for n, d in enumerate(w["days"])}
            ans["value"] = ["ABCDE"[w["days"].index(d)] for d in w["value"]]
        elif kind == "door":
            q["options"] = {**{x: f"Person {x}" for x in "ABCD"}, "E": "None of them"}
        if "time" in w:
            source = {"clip": film["id"], "time": w["time"], "box": w["box"]}
            q["picture"], ans["picture_from"] = hide(source), source
        if "value" in w and "value" not in ans:
            ans["value"] = w["value"]
        q["id"] = hashlib.sha1(json.dumps([q["question"], w["scope"], w.get("time")]).encode()).hexdigest()[:10]
        made[kind] += out.add(q, ans)
    out.save()
    write_json(out.out / "sources/mevid/clips.json", [film])  # the rest of the footage belongs to meva
    print(dict(made))


if __name__ == "__main__":
    main()
