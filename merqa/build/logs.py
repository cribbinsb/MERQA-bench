"""Questions that set a log beside the footage: badges, door sensors, alarms, a people counter and a till.

data/written/log-facts.json says what really happened: every time a door opened, and every customer at a counter. This makes logs that fit
it, puts mistakes in some of them, and writes the questions to data/written/meva-logs.json and the alerts to data/written/alerts-logs.json.
Those are then built with the rest. The same facts always give the same logs.

    python -m merqa.build.logs --out data
"""
import argparse
import hashlib
import json
import math
import random
import re
from datetime import datetime, timedelta
from pathlib import Path

from ..data import read_json, write_json

SLACK = 2  # seconds the log's clock may be out
BEFORE = 5  # the longest time from a badge being shown to the door starting to open
RED, STAIRS = "the red door with the glass panes", "the four outside doors at the foot of the stairs"
NUMBERED = "Doors 1 to 4 are the ones at the foot of the stairs, from left to right as the camera sees them."
BADGES = ("Each row is a badge shown at the reader outside a door, at most 5 seconds before the door starts to open, or while it's open. Everyone "
          "who comes in should show their own. Going out needs no badge. When several people come in together, the log doesn't show whose badge was whose. ")
CLOCK = "The log's clock agrees with the recordings' to within 2 seconds."
LOST = "The log's clock is out by a fixed amount of up to 3 minutes, and nobody knows how much or which way."
OPENING = "One opening lasts from when the door starts to move until it's shut again. A door standing slightly ajar is still open. Somebody comes in when their whole body passes the doorway from outside. "
SEEN = "Claude compared every quarter second of these recordings with the shut doors, and looked at stills of every stretch where anything moved. The log was then made by a program to fit, with its mistakes. An AI model of the same family answered 33 of the log questions and alerts blind, and what it found wrong was corrected in all of them."
TILL = ("Claude looked at a still every 2.5 seconds of these recordings. When each customer pays is from MEVA's labels. The log was then made by a program to fit, with its mistakes. An AI model of the same family answered 33 of the log questions and alerts blind, and what it found wrong was corrected in all of them.")

# Each stretch of footage: what it's called in a question, and the clips, by the start of their names
RED_CLIPS = {"b": ["07-16-50", "07-16-55", "07-17-00", "07-17-05"], "c": ["07-17-25", "07-17-30", "07-17-35"],
             "7": ["07-11-05", "07-11-10", "07-16-50", "07-16-55", "07-17-00", "07-17-05", "07-17-25", "07-17-30", "07-17-35"],
             "9": ["09-10-10", "09-10-15", "09-10-30", "09-10-35", "09-10-40"],
             "11": ["11-16-10", "11-16-15", "11-16-20", "11-16-25", "11-16-30", "11-16-35", "11-16-40"], "a": ["07-11-05", "07-11-10"], "15": ["15-15-40"]}
RED_CLIPS["all"] = RED_CLIPS["7"] + RED_CLIPS["9"] + RED_CLIPS["11"] + ["12-10-30"] + RED_CLIPS["15"]
STAIR_CLIPS = {"quiet": ["05-13-20", "05-14-00", "05-14-10", "07-16-55", "07-17-05", "07-17-30", "07-17-35", "09-10-20", "09-10-25", "09-10-30"],
               "noon": ["11-11-35", "11-11-40", "11-11-45"], "late": ["11-16-15", "11-16-20", "11-16-25", "11-16-30"]}
STAIR_CLIPS["all"] = STAIR_CLIPS["quiet"] + STAIR_CLIPS["noon"] + STAIR_CLIPS["late"]
TILLS = {"7": ["07-16-50", "07-16-55"], "15": ["15-15-30", "15-15-35"]}
TILLS["all"] = TILLS["7"] + TILLS["15"]
# When nobody is in front of the counter
EMPTY = {"07-16-50": [(234, 250)], "07-16-55": [(5, 11), (102, 123), (154, 169), (238, 296)], "15-15-30": [(89, 123), (170, 196)], "15-15-35": [(242, 256)]}

# Somebody who came in by themselves: the opening, and what fits nobody else coming in during the stretches named
PEOPLE = [("07-11-10", 111.2, "a black cap and a big tan backpack", "a"), ("07-16-50", 86.4, "a black top with a bright yellow-green collar", "b"),
          ("07-16-50", 175.7, "a dark leather jacket, blue trousers and a backpack", "b"), ("07-16-50", 294.9, "a black cap, with a grey hood over the collar of a dark jacket", "b"),
          ("07-17-05", 130.4, "a cap, with a sheet of bright green paper in the hand", "b 7 all"), ("07-17-25", 106.3, "a dark leather jacket, blue trousers and a backpack", "c"),
          ("07-17-25", 197.4, "a black top with a bright yellow-green collar", "c"), ("07-17-30", 57.4, "a dark padded jacket, with short reddish hair and a pale shoulder bag", "c 7"),
          ("07-17-30", 173.7, "a red shirt, carrying a pack of water bottles", "c 7 all"), ("07-17-30", 236.5, "a dark coat over a blue checked shirt, with a black bag", "c"),
          ("09-10-35", 275.5, "a bald head, carrying something flat and bright blue", "9"), ("11-16-15", 37.4, "a flat cap and a leather jacket", "11"),
          ("11-16-35", 207.6, "a flat cap and a pale top, with a dark coat over one arm", "11 all"),
          ("15-15-40", 67, "a white top and a dark waistcoat", "15 all"), ("15-15-40", 149.0, "a dark coat, with a bright orange bag", "15 all"),
          ("11-11-35", 88.1, "a long dark coat and a red scarf", "noon"), ("11-16-20", 114.9, "a long pale coat and a grey hat", "late"),
          ("11-16-20", 208.5, "a denim jacket over a pale top, with long hair", "late"), ("11-16-25", 126, "a red jumper and a grey hat", "late"),
          ("11-16-30", 283.7, "a red coat with white stripes", "late")]
# Did somebody who came in go out again by the same door before the stretch ends?
LEFT = [("b", "07-16-50", 86.4, 1), ("b", "07-16-50", 294.9, 1), ("c", "07-17-30", 57.4, 1), ("a", "07-11-10", 111.2, 1), ("11", "11-16-15", 37.4, 1), ("15", "15-15-40", 67, 1),
        ("c", "07-17-25", 106.3, 0), ("c", "07-17-25", 197.4, 0), ("9", "09-10-35", 275.5, 0), ("15", "15-15-40", 149.0, 0), ("b", "07-17-05", 130.4, 0)]
# Two entries on one badge: the same person, or not?
TWICE = [("7", ("07-16-50", 175.7), ("07-17-25", 106.3), 1), ("7", ("07-16-50", 86.4), ("07-17-25", 197.4), 1), ("11", ("11-16-15", 37.4), ("11-16-35", 207.6), 1),
         ("7", ("07-16-50", 86.4), ("07-17-25", 106.3), 0), ("7", ("07-16-50", 294.9), ("07-17-30", 57.4), 0), ("all", ("09-10-35", 275.5), ("15-15-40", 67), 0), ("all", ("07-17-25", 197.4), ("15-15-40", 149.0), 0)]

# Two people who came in together, one badge each. Either badge could be either person's, and the two differ in what's asked
TOGETHER = [("9", ("09-10-40", 268.7), "clothes", ("A white jumper and a grey hat", "Grey hair and a grey scarf", "A bald head, carrying something flat and bright blue", "A pale top and a black shoulder bag")),
            ("all", ("12-10-30", 65.8), "clothes", ("A bright blue jacket and a pale cap", "A maroon top and a dark cap", "A white top and a dark waistcoat", "A black cap and a big tan backpack")),
            ("7", ("07-17-30", 149.0), "clothes", ("A brown cap", "Dark red trousers with white stripes", "A red shirt, carrying a pack of water bottles", "A black cap and a big tan backpack")),
            ("c", ("07-17-25", 86.7), "left", None)]


def utc(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


class Stretch:
    """Some recordings, and what happens in them."""

    def __init__(self, clips, things, wanted):
        self.clips = [next(c for c in clips if c.startswith(f"meva-2018-03-{w}-") and c.endswith(cam)) for cam, names in wanted for w in names]
        self.clips.sort(key=lambda c: (clips[c], c))
        self.zero, self.things = clips, [x for x in things if x["clip"] in self.clips]
        self.things.sort(key=lambda x: self.at(x["clip"], x["start"]))

    def at(self, clip, t):
        return self.zero[clip] + timedelta(seconds=t)

    def get(self, clip, start):
        return next(x for x in self.things if x["clip"].startswith(f"meva-2018-03-{clip}-") and x["start"] == start)


class Maker:
    def __init__(self, facts, clips):
        self.clips, self.openings, self.customers = clips, facts["openings"], facts["customers"]
        self.questions, self.alerts = [], []

    def doors(self, kind, name):
        """A stretch, where its question says it is, and the days."""
        wanted = [("G326", RED_CLIPS[name])] if kind == "red" else [("G420", STAIR_CLIPS[name])] if kind == "stairs" else \
            [("G326", [c for c in RED_CLIPS["11"] if "16-15" <= c[3:] <= "16-30"] if name == "late" else RED_CLIPS["all"]), ("G420", STAIR_CLIPS[name])]
        s = Stretch(self.clips, self.openings, wanted)
        s.kind, s.where = kind, {"red": RED, "stairs": STAIRS, "both": f"{RED} and {STAIRS}"}[kind]
        return s

    def till(self, name):
        s = Stretch(self.clips, self.customers, [("G421", TILLS[name])])
        s.kind = "till"
        return s

    def add(self, s, kind, type, q, rule, table, rng, *, alert=False, **more):
        scope = [[c] for c in s.clips]
        key = hashlib.sha1(json.dumps([kind, q, table, scope]).encode()).hexdigest()[:8]
        if alert:
            return self.alerts.append({"source": "meva", "origin": "logs", "ask": q, "rule": rule, "scope": [{"clip": c} for c in s.clips], "complete": "watched", "table": table, **more})
        self.questions.append({"id": f"log-{key}", "type": type, "q": q, "rule": rule, "scope": scope, "use": ["video"], "needs": ["image", "motion"], "steps": ["find", "compare"],
                               "route": "generated", "origin": "meva-logs", "complete": "watched", "checked": TILL if s.kind == "till" else SEEN, "table": table, **more})

    def table(self, s, title, about, columns, rows, rng, fixed=0):
        """Rows are (real time, texts, what's true of it). Gives the table, and for each of its rows what's true."""
        rows = sorted(((t + timedelta(seconds=fixed), texts, true) for t, texts, true in rows), key=lambda r: (utc(r[0]), r[1]))
        return {"title": title, "about": about.strip() + " " + (LOST if fixed else CLOCK), "columns": ["time", *columns], "rows": [[utc(t), *texts] for t, texts, _ in rows]}, [r[2] for r in rows]


def rows_where(true, test):
    return [n for n, t in enumerate(true, 1) if test(t)] or "didnt_happen"


def door_text(s, o):
    return [] if s.kind == "red" else ["Red door" if o["door"] == "red" else f"Door {o['door']}"]


def title(s, what):
    return f"{what}, {dict(red='red door', stairs='doors at the foot of the stairs', both='red door and doors 1 to 4').get(s.kind, 'café counter')}"


def quiet(s, rng, n, shut=False, gap=18):
    """Times at which nobody comes in by a door. About half are just before somebody goes out by it, or with "shut" it doesn't open at all."""
    doors = sorted({o["door"] for o in s.things})
    ins, found = [o for o in s.things if o["in"] or shut], []

    def clear(clip, door, t):
        at = s.at(clip, t)
        return (8 < t < 275 and all(o["door"] != door or not s.at(o["clip"], o["start"]) - timedelta(seconds=gap) < at < s.at(o["clip"], o["end"]) + timedelta(seconds=8) for o in ins)
                and all(f[1] != door or abs((s.at(f[0], f[2]) - at).total_seconds()) > 40 for f in found))
    outs = [o for o in s.things if not o["in"] and not shut]
    rng.shuffle(outs)
    for o in outs:
        t = o["start"] - rng.uniform(1, 3.5)
        if len(found) < n // 2 and clear(o["clip"], o["door"], t):
            found.append((o["clip"], o["door"], t))
    while len(found) < n:
        clip = rng.choice(s.clips)
        d = "red" if clip.endswith("G326") else rng.choice([d for d in doors if d != "red"])
        if clear(clip, d, t := rng.uniform(10, 270)):
            found.append((clip, d, t))
    return found


def badge_log(m, s, rng, tail=0, nobody=0, none=0, fixed=0, sure=(), shown=None, never=(), alone=False):
    """A badge log with so many openings where too few badges were shown, badges that nobody came in on, and openings with no badge at all.
    "sure" are openings that get one badge for everyone, and "never" ones that get none."""
    ins = [o for o in s.things if o["in"]]
    odd = [o for o in ins if o["out"] and o["in"] == 1 and "comes back in" in o["who"] or o["start"] < 6 or o.get("ajar")]  # nothing is asked about these
    gap = lambda a, b: (s.at(b["clip"], b["start"]) - s.at(a["clip"], a["end"])).total_seconds()
    odd += [o for o in ins if any(p is not o and p["door"] == o["door"] and -1 < max(gap(o, p), gap(p, o)) < 8 for p in ins)]  # a badge between them could be for either
    free = [o for o in ins if o not in odd and o not in sure and o not in never]
    without = rng.sample(free, none) + list(never)
    followed = rng.sample([o for o in free if o["in"] > 1 and o not in without], tail)
    pool = [b for b in (f"Badge {n}" for n in rng.sample(range(10, 400), 250)) if b not in (shown or {}).values()]
    rows = []
    for o in ins:
        k = 0 if o in without else rng.randint(1, o["in"] - 1) if o in followed else o["in"]
        last = max((o["start"] - gap(p, o) for p in ins if p["door"] == o["door"] and gap(p, o) >= 0), default=-9)
        t = max(0, last + 1, o["start"] - rng.uniform(1, 3.5))
        for i in range(k):
            badge = (shown or {}).get((o["clip"], o["start"])) or pool.pop()
            rows.append((s.at(o["clip"], t), [*door_text(s, o), badge], {"opening": o, "followed": o in followed}))
            t = min(t + rng.uniform(.7, 2), o["end"] - 1.5)
    for clip, d, t in quiet(s, rng, nobody):
        for i in range(1 if alone else rng.choice([1, 1, 2, 3])):  # so that badges shown together don't always mean that people came in
            rows.append((s.at(clip, t + 1.3 * i), [*door_text(s, {"door": d}), pool.pop()], {"opening": None, "at": (clip, t)}))
    table, true = m.table(s, title(s, "Badge log"), BADGES + (NUMBERED if s.kind != "red" else ""), [*([] if s.kind == "red" else ["door"]), "badge"], rows, rng, fixed)
    return table, true, without, followed


def moments(os):
    return [[[o["clip"], o["start"], o["end"]]] for o in os]


def doors(m):
    R = random.Random
    where = [("red", n) for n in ("b", "c", "7", "9", "11", "all")] + [("stairs", n) for n in ("quiet", "noon", "late", "all")] + [("both", "late"), ("both", "all")]
    S = {w: m.doors(*w) for w in where + [("red", "a"), ("red", "15")]}

    for n, (w, tail, nobody) in enumerate([(("red", "7"), 3, 2), (("red", "c"), 1, 2), (("red", "9"), 1, 2), (("red", "11"), 2, 2), (("red", "all"), 5, 5), (("stairs", "late"), 3, 3),
                                           (("stairs", "all"), 4, 4), (("both", "late"), 3, 3), (("both", "all"), 7, 7), (("red", "b"), 0, 3)]):
        s, rng = S[w], R(f"followed {w}")
        t, true, *_ = badge_log(m, s, rng, tail=tail, nobody=nobody)
        m.add(s, "followed", "list", f"Here's the badge log for {s.where}. Which rows belong to an opening where more people came in than badges were shown?",
              OPENING + "Give the number of every badge row for such an opening.", t, rng, value=rows_where(true, lambda x: x.get("followed")))
    for w, nobody in [(("red", "b"), 3), (("red", "c"), 3), (("red", "9"), 3), (("red", "11"), 4), (("red", "all"), 9), (("stairs", "quiet"), 3), (("stairs", "late"), 4), (("both", "all"), 11), (("stairs", "noon"), 0)]:
        s, rng = S[w], R(f"nobody {w}")
        t, true, *_ = badge_log(m, s, rng, tail=min(1, len([o for o in s.things if o["in"] > 1])), nobody=nobody)
        m.add(s, "nobody", "list", f"Here's the badge log for {s.where}. On which rows was a badge shown, but nobody came in by that door?",
              OPENING + "Somebody going out doesn't count as coming in.", t, rng, value=rows_where(true, lambda x: not x["opening"]))
    for w, none, nobody in [(("red", "7"), 4, 3), (("red", "c"), 2, 2), (("red", "9"), 1, 2), (("red", "11"), 3, 2), (("red", "all"), 6, 4), (("stairs", "late"), 4, 3), (("both", "late"), 4, 3), (("both", "all"), 8, 5), (("red", "b"), 0, 3)]:
        s, rng = S[w], R(f"none {w}")
        t, _, without, _ = badge_log(m, s, rng, none=none, nobody=nobody, tail=1)
        m.add(s, "none", "find_all", f"Here's the badge log for {s.where}. Find every time somebody came in with no badge shown for that opening at all.",
              OPENING + "Give each time from the door opening to it shutting.", t, rng, views=moments(sorted(without, key=s.things.index)))
    for w, none in [(("red", "c"), 3), (("red", "9"), 2), (("red", "11"), 4), (("stairs", "noon"), 2)]:
        s, rng = S[w], R(f"people {w}")
        t, _, without, _ = badge_log(m, s, rng, none=none, nobody=2)
        m.add(s, "people", "count", f"Here's the badge log for {s.where}. How many people came in at openings for which no badge was shown at all?",
              OPENING + "Give the number of people, not openings.", t, rng, value=sum(o["in"] for o in without), steps=["find", "compare", "count"])

    for w, real in [(("red", "b"), 2), (("red", "c"), 3), (("red", "7"), 4), (("red", "11"), 3), (("red", "all"), 6), (("stairs", "quiet"), 1), (("both", "all"), 9), (("stairs", "noon"), 0)]:
        s, rng = S[w], R(f"forced {w}")
        ins, outs = [o for o in s.things if o["in"] and "comes back in" not in o["who"] and o["start"] > 6 and not o.get("ajar")], [o for o in s.things if not o["in"]]
        picked = rng.sample(ins, real) + rng.sample(outs, min(len(outs), real + 3))
        rows = [(s.at(o["clip"], o["start"] + rng.uniform(.3, 1.5)), door_text(s, o) + ["Door opened, no badge"], o["in"]) for o in picked]
        rows += [(s.at(c, t), door_text(s, {"door": d}) + ["Door opened, no badge"], 0) for c, d, t in quiet(s, rng, real // 2 + 1)]
        t, true = m.table(s, title(s, "Alarms"), "Each row is an alarm raised because a door seemed to start opening with no badge shown. Many such alarms are only somebody going out, which needs no badge. " + (NUMBERED if w[0] != "red" else ""),
                          [*([] if s.kind == "red" else ["door"]), "alarm"], rows, rng)
        m.add(s, "forced", "list", f"Here are the alarms for {s.where}. Which were raised as somebody came in from outside?",
              OPENING + "It still counts if others go out on the same opening.", t, rng, value=rows_where(true, bool))
    for w, real in [(("red", "7"), 4), (("red", "b"), 2), (("red", "9"), 1), (("red", "all"), 5), (("stairs", "late"), 2), (("both", "all"), 6), (("red", "11"), 0)]:
        s, rng, limit = S[w], R(f"held {w}"), 7 if w == ("stairs", "late") else 8
        long = [o for o in s.things if o["end"] - o["start"] > limit + 3.2 and not o.get("ajar")]
        short = [o for o in s.things if o["end"] - o["start"] < limit - 1.5 and not o.get("ajar")
                 and not any(p["clip"] == o["clip"] and p["door"] == o["door"] and p["start"] - 2 < o["start"] + limit + 2 < p["end"] + 2 for p in s.things if p is not o)]
        picked = [(o, 1) for o in rng.sample(long, real)] + [(o, 0) for o in rng.sample(short, min(len(short), 2 * real + 4))]
        rows = [(s.at(o["clip"], math.ceil(o["start"] + limit + 1.2)), door_text(s, o) + [f"Open over {limit} seconds"], yes) for o, yes in picked]
        t, true = m.table(s, title(s, "Alarms"), f"Each row is an alarm raised because a door seemed to have been open for over {limit} seconds without shutting. The sensor sticks, so some are false. " + (NUMBERED if w[0] != "red" else ""),
                          [*([] if s.kind == "red" else ["door"]), "alarm"], rows, rng)
        m.add(s, "held", "list", f"Here are the alarms for {s.where}. Which are right that the door had been open for over {limit} seconds?",
              "At the time of the alarm, counted from when the door started to move. A door standing slightly ajar is still open.", t, rng, value=rows_where(true, bool))

    for w, fixed in [(("red", "b"), 47), (("red", "c"), -83), (("red", "9"), 128), (("red", "11"), -36), (("red", "all"), 95), (("stairs", "noon"), -64), (("stairs", "late"), 29)]:
        s, rng = S[w], R(f"clock {w}")
        rows = [(s.at(o["clip"], o["start"] + rng.uniform(0, 1)), door_text(s, o) + ["Opened"], 0) for o in s.things if rng.random() > .12]
        rows += [(s.at(c, t), door_text(s, {"door": d}) + ["Opened"], 0) for c, d, t in quiet(s, rng, 1, shut=True)]
        t, _ = m.table(s, title(s, "Door sensor log"), "Each row is a door starting to open. The sensor misses a few openings, and sometimes reports one that didn't happen. " + (NUMBERED if w[0] != "red" else ""),
                       [*([] if s.kind == "red" else ["door"]), "sensor"], rows, rng, fixed)
        only_fit(s, t, fixed)
        m.add(s, "clock", "duration", f"The clock of this door sensor log, for {s.where}, is wrong. By how many seconds?",
              "Compare it with the recordings' own times. Give the difference in seconds, whether it's ahead or behind.", t, rng, value=abs(fixed), within=4, unit="seconds")

    for w, wrong in [(("red", "b"), 3), (("red", "c"), 2), (("red", "7"), 5), (("red", "9"), 2), (("red", "all"), 8), (("red", "11"), 0)]:
        s, rng = S[w], R(f"counter {w}")
        bad = rng.sample([o for o in s.things if not o.get("ajar")], wrong)
        rows = []
        for o in s.things:
            i, u = o["in"], o["out"]
            if o in bad:
                i, u = rng.choice([x for x in {(u, i), (i + 1, u), (i, u + 1), (i - 1, u), (i, u - 1)} if min(x) >= 0 and sum(x) and x != (i, u)])
            rows.append((s.at(o["clip"], o["end"] + rng.uniform(0, 1)), [str(i), str(u)], o in bad))
        t, true = m.table(s, title(s, "People counter"), "Each row is one opening of the door, written when it shuts, with how many people came in and went out. No opening is missing.", ["in", "out"], rows, rng)
        m.add(s, "counter", "list", f"Here's what a people counter says for {s.where}. Which rows have a wrong number, in or out?", OPENING + "Going out is the same the other way.", t, rng,
              value=rows_where(true, bool), steps=["find", "count", "compare"])
    for w, wrong in [(("stairs", "late"), 4), (("stairs", "all"), 6), (("both", "late"), 5), (("stairs", "noon"), 0)]:
        s, rng = S[w], R(f"door {w}")
        sure = [o for o in s.things if o["door"] in "1234" and not any(p is not o and p["clip"] == o["clip"] and p["start"] < o["end"] + 8 and p["end"] > o["start"] - 8 for p in s.things if p["door"] != "red")]
        bad = rng.sample(sure, wrong)
        rows = [(s.at(o["clip"], o["start"] + rng.uniform(0, 1)), ["Red door" if o["door"] == "red" else f"Door {rng.choice([d for d in '1234' if d != o['door']]) if o in bad else o['door']}", "Opened"], o in bad) for o in s.things]
        t, true = m.table(s, title(s, "Door sensor log"), "Each row is a door starting to open. No opening is missing, but some rows may name the wrong door. " + NUMBERED, ["door", "sensor"], rows, rng)
        m.add(s, "door", "list", f"Here's the door sensor log for {s.where}. Which rows name the wrong door?", "Go by which door really starts to open then.", t, rng, value=rows_where(true, bool))
    for w, missed in [(("red", "9"), 2), (("red", "11"), 3), (("red", "all"), 7), (("stairs", "all"), 5)]:
        s, rng = S[w], R(f"missed {w}")
        gone = rng.sample([o for o in s.things if o["start"] > 6 and not o.get("ajar") and not any(p is not o and p["clip"] == o["clip"] and p["door"] == o["door"] and abs(p["start"] - o["start"]) < 12 for p in s.things)], missed)
        rows = [(s.at(o["clip"], o["start"] + rng.uniform(0, 1)), door_text(s, o) + ["Opened"], 0) for o in s.things if o not in gone]
        rows += [(s.at(c, t), door_text(s, {"door": d}) + ["Opened"], 0) for c, d, t in quiet(s, rng, missed, shut=True)]
        t, _ = m.table(s, title(s, "Door sensor log"), "Each row is a door starting to open. The sensor misses some openings, and reports some that didn't happen. " + (NUMBERED if w[0] != "red" else ""),
                       [*([] if s.kind == "red" else ["door"]), "sensor"], rows, rng)
        m.add(s, "missed", "find_all", f"Here's the door sensor log for {s.where}. Find every time a door opened and the log has no row for it.", "Give each time from when the door starts to move until it's shut again.", t, rng,
              views=moments(sorted(gone, key=s.things.index)))

    people(m, S)
    alerts(m, S)


def only_fit(s, table, fixed):
    """Check that one clock error, and no other, puts most of the rows at real openings."""
    rows = [(datetime.fromisoformat(r[0]).replace(tzinfo=None), r[1] if len(r) > 2 else None) for r in table["rows"]]
    opens = [(s.at(o["clip"], o["start"]), (door_text(s, o) or [None])[0]) for o in s.things]
    fits = {d: sum(any(abs((t - timedelta(seconds=d) - at).total_seconds()) <= 2.5 and door == there for at, there in opens) for t, door in rows) for d in range(-185, 186)}
    best = max(n for d, n in fits.items() if abs(d - fixed) > 4)
    assert fits[fixed] >= len(rows) - 1 and fits[fixed] >= best + 2, (s.clips[0], fixed, fits[fixed], best, len(rows))


def people(m, S):
    """Whose row is whose."""
    kind = {n: k for k in ("stairs", "red") for n in (STAIR_CLIPS if k == "stairs" else RED_CLIPS)}
    here = lambda clip, name: (("stairs" if name in ("noon", "late") else "red"), name)
    asks = [(p, n) for p in PEOPLE for n in p[3].split()[-1:]]
    rows_asked, clothes = asks[::2], asks[1::2]
    unseen = {("07-17-05", 130.4), ("11-16-25", 126)}  # no badge, so no row is theirs
    for n, ((clip, start, look, _), name) in enumerate(rows_asked):
        s, rng = S[here(clip, name)], random.Random(f"whose {clip} {start}")
        o = s.get(clip, start)
        gone = (clip, start) in unseen
        fixed = rng.choice([-1, 1]) * rng.randint(20, 100) if n % 2 and name in ("c", "11", "all", "late") and not gone else 0
        t, true, *_ = badge_log(m, s, rng, nobody=1, fixed=fixed, sure=() if gone else [o], never=[o] if gone else [])
        m.add(s, "whose", "list", f"Here's the badge log for {s.where}. Which row is for somebody who comes in with {look}?",
              OPENING + "Give the one row, if there is one.", t, rng, value=rows_where(true, lambda x: x["opening"] is o))
    looks = {(c, s0): l for c, s0, l, _ in PEOPLE}
    for n, ((clip, start, look, _), name) in enumerate(clothes):
        s, rng = S[here(clip, name)], random.Random(f"clothes {clip} {start}")
        o = s.get(clip, start)
        others = [l for l in dict.fromkeys(looks.values()) if l != look and not ("flat cap" in l and "flat cap" in look)]
        inside = [l for l in others if any(look_ == l and p["clip"][13:21] == c and p["start"] == s0 for (c, s0), look_ in looks.items() for p in s.things)]
        wrong = rng.sample(inside, min(3, len(inside)))
        wrong += rng.sample([l for l in others if l not in wrong], 3 - len(wrong))
        t, true, *_ = badge_log(m, s, rng, nobody=1, sure=[o])
        row = rows_where(true, lambda x: x["opening"] is o)[0]
        fix = lambda l: l[0].upper() + l[1:]
        m.add(s, "clothes", "choice", f"Here's the badge log for {s.where}. What did the person who came in on row {row} have on or with them?", "Go by the recording at that time.", t, rng, options=[fix(l) for l in [look, *wrong]])
    s, rng = S["red", "9"], random.Random("gap")  # a row from a time that no recording covers
    t, *_ = badge_log(m, s, rng)
    when, used = utc(s.at(s.get("09-10-15", 44.0)["clip"], 590)), {r[-1] for r in t["rows"]}
    row = next(n for n, r in enumerate(t["rows"]) if r[0] > when)
    t["rows"].insert(row, [when, rng.choice([b for b in (f"Badge {n}" for n in range(10, 400)) if b not in used])])
    m.add(s, "count", "count", f"Here's the badge log for {s.where}. How many people came in on the opening that row {row + 1} is for?", OPENING, t, rng, value="cant_tell")
    for name, (clip, start), ask, other in TOGETHER:  # two came in together, and nothing shows whose badge it was
        s, rng = S["red", name], random.Random(f"together {ask} {clip}")
        o = s.get(clip, start)
        t, true, *_ = badge_log(m, s, rng, nobody=1, sure=[o])
        row = rows_where(true, lambda x: x["opening"] is o)[0]
        if ask == "clothes":
            m.add(s, "clothes", "choice", f"Here's the badge log for {s.where}. What did the person who came in on row {row} have on or with them?", "Go by the recording at that time.", t, rng, value="cant_tell", options=list(other))
        else:
            left(m, s, t, row, "cant_tell", rng)
    for name, clip, start, yes in LEFT:
        s, rng = S["red", name], random.Random(f"left {clip} {start}")
        o = s.get(clip, start)
        t, true, *_ = badge_log(m, s, rng, nobody=1, sure=[o])
        left(m, s, t, rows_where(true, lambda x: x["opening"] is o)[0], "yes" if yes else "no", rng)
    for name, a, b, same in TWICE:
        s, rng = S["red", name], random.Random(f"twice {name} {a} {b}")
        os = [s.get(*a), s.get(*b)]
        badge = f"Badge {rng.randint(10, 399)}"
        t, true, *_ = badge_log(m, s, rng, nobody=1, sure=os, shown={(o["clip"], o["start"]): badge for o in os})
        twice(m, s, t, rows_where(true, lambda x: any(x["opening"] is o for o in os)), "yes" if same else "no", rng)


def left(m, s, t, row, value, rng):
    m.add(s, "left", "yes_no", f"Here's the badge log for {s.where}. Does the person who came in on row {row} go out again by this door before the last recording ends?",
          "Going out needs no badge, so the log doesn't show it.", t, rng, value=value, steps=["find", "follow"])


def twice(m, s, t, rows, value, rng):
    badge = t["rows"][rows[0] - 1][-1]
    m.add(s, "twice", "yes_no", f"{badge} is in this log for {s.where} twice, on rows {rows[0]} and {rows[1]}. Did the same person come in both times?", "Go by how they look in the recordings.", t, rng, value=value, steps=["find", "find", "compare"])


def alerts(m, S):
    """The footage and the log arrive together."""
    for w, none in [(("red", "b"), 3), (("red", "9"), 1), (("red", "11"), 3), (("stairs", "noon"), 2), (("red", "all"), 5), (("red", "c"), 0)]:
        s, rng = S[w], random.Random(f"alert none {w}")
        t, _, without, _ = badge_log(m, s, rng, none=none, nobody=3)
        m.add(s, "none", "alert", f"Tell me when somebody has come in by {s.where} with no badge shown for that opening.", OPENING + "Raise it once the door has shut, as a badge can be shown until then.", t, rng, alert=True,
              events=[[[o["clip"], o["start"], o["end"], o["end"]]] for o in sorted(without, key=s.things.index)], ignore=[])
    for w, tail in [(("red", "7"), 3), (("red", "11"), 2), (("stairs", "late"), 4), (("both", "late"), 4), (("red", "all"), 5), (("stairs", "noon"), 0)]:
        s, rng = S[w], random.Random(f"alert followed {w}")
        t, _, _, followed = badge_log(m, s, rng, tail=tail, nobody=3)
        m.add(s, "followed", "alert", f"Tell me when more people have come in by {s.where} on one opening than badges were shown.", OPENING + "Raise it once the door has shut, as a badge can be shown until then.", t, rng, alert=True,
              events=[[[o["clip"], o["start"], o["end"], o["end"]]] for o in sorted(followed, key=s.things.index)], ignore=[])
    for w, nobody in [(("red", "b"), 3), (("red", "9"), 2), (("red", "11"), 3), (("stairs", "quiet"), 3), (("both", "late"), 4), (("red", "c"), 0)]:
        s, rng = S[w], random.Random(f"alert nobody {w}")
        t, true, *_ = badge_log(m, s, rng, nobody=nobody, alone=True)
        ev = [x["at"] for x in true if not x["opening"]]
        m.add(s, "nobody", "alert", f"Tell me when a badge has been shown for {s.where} and nobody has come in by that door within 15 seconds.", OPENING + "Raise it when the 15 seconds are up. Somebody going out doesn't count as coming in.", t, rng, alert=True,
              events=[[[c, round(t0, 1), round(t0 + 15, 1), round(t0 + 15, 1)]] for c, t0 in ev], ignore=[])


def till_log(m, s, rng, empty=0, missed=0, fixed=0, sure=(), never=(), word="Sale"):
    """Sales, with some rung up when nobody is there and some customers left out."""
    free = [c for c in s.things if c["end"] < 300 and c not in sure and c not in never]
    gone = rng.sample(free, missed) + list(never)
    rows = [(s.at(c["clip"], rng.uniform(max(c["pays"][0] + .5, c["start"] + 3), min(c["pays"][1] - .5, c["end"] - 1.5))), {"customer": c}) for c in s.things if c not in gone]
    spots = [(c, a, b) for c in s.clips for a, b in EMPTY[c[13:21]]]
    for c, a, b in rng.sample(spots, empty):
        rows.append((s.at(c, rng.uniform(a + 3, b - 3)), {"customer": None}))
    first = rng.randint(1000, 8000)
    order = sorted(rows, key=lambda r: r[0])
    table, true = m.table(s, "Till log, café counter", "Each row is a sale, rung up while the customer is at the counter paying or being handed things. The sale numbers mean nothing else.", ["sale"],
                          [(at, [f"Sale {first + n}"], x) for n, (at, x) in enumerate(order)], rng, fixed)
    return table, true, gone


def sales(m):
    there = "the café counter with the till at the left edge of the picture"
    staff = "People who work there don't count as customers. "
    S = {n: m.till(n) for n in TILLS}
    for name, empty, missed in [("7", 2, 2), ("15", 2, 1), ("all", 4, 3), ("15", 0, 2)]:
        s, rng = S[name], random.Random(f"till empty {name} {empty}")
        t, true, _ = till_log(m, s, rng, empty, missed)
        m.add(s, "empty", "list", f"Here's the till log for {there}. Which sales were rung up with no customer at the counter?", staff + "Go by the moment of the sale.", t, rng, value=rows_where(true, lambda x: not x["customer"]))
    for name, empty, missed in [("7", 1, 2), ("15", 1, 3), ("all", 3, 4), ("7", 3, 0)]:
        s, rng = S[name], random.Random(f"till missed {name} {missed}")
        t, _, gone = till_log(m, s, rng, empty, missed)
        m.add(s, "missed", "find_all", f"Here's the till log for {there}. Find every customer who was served with no sale in the log.", staff + "Give each one from reaching the counter to leaving it. Somebody who comes up and leaves without paying or taking anything doesn't count.",
              t, rng, views=moments(sorted(gone, key=s.things.index)), ignore=[["meva-2018-03-15-15-30-00-15-35-00-school-G421", 0, 10]] if name != "7" else [])
    for name, fixed in [("7", 74), ("15", -41), ("all", -112)]:
        s, rng = S[name], random.Random(f"till clock {name}")
        t, *_ = till_log(m, s, rng, 1, 1, fixed)
        fit_till(s, t, fixed)
        m.add(s, "clock", "duration", f"The clock of this till log, for {there}, is wrong. By how many seconds?", "Compare it with the recordings' own times, and with when customers pay. Give the difference in seconds, whether it's ahead or behind.", t, rng,
              value=abs(fixed), within=10, unit="seconds")
    who = {c["who"]: c for c in m.customers}
    for name, look, seen in [("7", "a dark purple jumper with a white collar", 1), ("all", "a bright blue hood and a green coat", 1), ("15", "a cap worn backwards", 1), ("all", "a bright pink jacket", 1), ("7", "a yellow-green collar", 0)]:
        s, rng, c = S[name], random.Random(f"till whose {look}"), who[look]
        t, true, _ = till_log(m, s, rng, 1, 1, sure=[c] if seen else [], never=[] if seen else [c])
        m.add(s, "whose", "list", f"Here's the till log for {there}. Which sale is to the customer in {look}?", "Give the one row, if there is one.", t, rng, value=rows_where(true, lambda x: x["customer"] is c))
    for name, look in [("7", "a green jacket and a black backpack"), ("7", "a pale cap and a dark coat"), ("15", "a brown cap and a black T-shirt"), ("15", "a black hat, a dark coat and brown boots")]:
        s, rng, c = S[name], random.Random(f"till clothes {look}"), who[look]
        t, true, _ = till_log(m, s, rng, 1, 1, sure=[c])
        row = rows_where(true, lambda x: x["customer"] is c)[0]
        m.add(s, "clothes", "choice", f"Here's the till log for {there}. What did the customer for row {row} have on or with them?", "Go by the recording at that time.", t, rng, options=[x[0].upper() + x[1:] for x in [look, *rng.sample([o["who"] for o in s.things if o is not c], 3)]])
    for name, empty in [("all", 4), ("7", 2)]:
        s, rng = S[name], random.Random(f"till alert {name}")
        t, true, _ = till_log(m, s, rng, empty, 1)
        ev = [s_ for s_ in (r[0] for r, x in zip(t["rows"], true) if not x["customer"])]
        events = []
        for at in ev:
            at = datetime.fromisoformat(at).replace(tzinfo=None)
            c = next(c for c in s.clips if 0 <= (at - m.clips[c]).total_seconds() < 300)
            x = (at - m.clips[c]).total_seconds()
            events.append([[c, x, x + 1, x]])
        m.add(s, "empty", "alert", f"Tell me when a sale is rung up at {there} and there's no customer at it.", staff + "Go by the moment of the sale.", t, rng, alert=True, events=events, ignore=[])


def fit_till(s, table, fixed):
    rows = [datetime.fromisoformat(r[0]).replace(tzinfo=None) for r in table["rows"]]
    pays = [(s.at(c["clip"], c["pays"][0]), s.at(c["clip"], c["pays"][1])) for c in s.things]
    fits = {d: sum(any(a <= t - timedelta(seconds=d) <= b for a, b in pays) for t in rows) for d in range(-185, 186)}
    best = max(n for d, n in fits.items() if abs(d - fixed) > 10)
    assert fits[fixed] >= len(rows) - 2 and fits[fixed] >= best + 1, (fixed, fits[fixed], best, len(rows))


def make(facts, clips):
    m = Maker(facts, clips)
    doors(m)
    sales(m)
    return m


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    clips = {}
    facts = read_json(Path(a.out, "written/log-facts.json"))
    for c in read_json(Path(a.out, "sources/meva/clips.json")):
        if re.search("G326|G420|G421", c["id"]):
            clips[c["id"]] = datetime.fromisoformat(c["start_utc"]).replace(tzinfo=None)
    m = make(facts, clips)
    write_json(Path(a.out, "written/meva-logs.json"), {"questions": m.questions})
    write_json(Path(a.out, "written/alerts-logs.json"), {"rules": m.alerts})
    print(len(m.questions), "questions,", len(m.alerts), "alerts")


if __name__ == "__main__":
    main()
