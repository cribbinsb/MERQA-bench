"""Make questions from MEVA's evaluation-level activity labels.

Only clips from the "kitware" folder are used, because its README says every instance of its
37 activities should be labelled there. MEVA also has areas its labellers skipped, so nothing
made here counts as accepted until the sample check in the plan has passed.

    python -m merqa.build.meva --sizes sizes.json --listing s3_listing.txt --out data
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from ..check import check_dataset
from ..data import Dataset, read_json, write_json
from ..fixes import Fixes
from . import written
from .common import LETTERS, Out, existing, fair, last_options, rng_for, save, settle, share_out, utc

FPS, SYNC, MIN_HEIGHT = 30, 1.0, 50
ZONE = "America/Indiana/Indianapolis"  # where MEVA was filmed; its file names are in local time
SMALL = " Very small or distant cases are optional: finding them is neither required nor wrong."
BUCKET = "https://mevadata-public-01.s3.amazonaws.com/"
DOOR = "Pushing or pulling the door counts. A door that closes by itself does not."
SIZE = "The object is at least the size of a coffee cup. Phones, pens, single sheets of paper, money, hats and gloves do not count."
# activity: (find wording, noun wording for counting and ordering, rule, needs)
ACTS = {
    "person_opens_facility_door": ("someone opens a door to a building or room", "a door to a building or room being opened", "Someone moves the door open. Walking through a door that is already open does not count.", "motion"),
    "person_closes_facility_door": ("someone closes a door to a building or room by hand", "a door to a building or room being closed by hand", DOOR, "motion"),
    "person_opens_vehicle_door": ("someone opens a vehicle's door", "a vehicle's door being opened", "Any side door of a car, van, truck or bus. Boots and rear cargo doors do not count.", "motion"),
    "person_closes_vehicle_door": ("someone closes a vehicle's door", "a vehicle's door being closed", "Any side door of a car, van, truck or bus. Boots and rear cargo doors do not count.", "motion"),
    "person_enters_vehicle": ("someone gets into a vehicle", "someone getting into a vehicle", "From the door moving, or the person starting to get in, until they are inside. Getting onto a motorcycle counts.", "motion"),
    "person_exits_vehicle": ("someone gets out of a vehicle", "someone getting out of a vehicle", "From the door moving, or the person starting to get out, until they are out. Getting off a motorcycle counts.", "motion"),
    "person_opens_trunk": ("someone opens a vehicle's boot or rear cargo door", "a vehicle's boot or rear cargo door being opened", "Includes van rear doors and truck beds. Opening it remotely counts.", "motion"),
    "person_closes_trunk": ("someone closes a vehicle's boot or rear cargo door", "a vehicle's boot or rear cargo door being closed", "Includes van rear doors and truck beds.", "motion"),
    "person_loads_vehicle": ("someone loads something into a vehicle", "something being loaded into a vehicle", "An object goes from a person into the vehicle. Several objects loaded by one person without a pause are one event.", "motion"),
    "person_unloads_vehicle": ("someone unloads something from a vehicle", "something being unloaded from a vehicle", "An object goes from the vehicle to a person. Several objects unloaded by one person without a pause are one event.", "motion"),
    "person_talks_on_phone": ("someone holds a phone to the side of their head", "someone holding a phone to the side of their head", "A hand held to the side of the head as if on a call counts, even if the phone can't be seen.", "image"),
    "person_rides_bicycle": ("someone rides a bicycle, scooter or skateboard", "someone riding a bicycle, scooter or skateboard", "Only human-powered ones. Pushing or carrying one does not count.", "image"),
    "vehicle_turns_left": ("a vehicle turns left", "a vehicle turning left", "Left from the driver's point of view. U-turns do not count. Following a road or driveway round a clear bend does.", "motion"),
    "vehicle_turns_right": ("a vehicle turns right", "a vehicle turning right", "Right from the driver's point of view. U-turns do not count. Following a road or driveway round a clear bend does.", "motion"),
    "vehicle_makes_u_turn": ("a vehicle makes a U-turn", "a vehicle making a U-turn", "One continuous turn of about 180 degrees. Going round a traffic island counts.", "motion"),
    "vehicle_reverses": ("a vehicle reverses", "a vehicle reversing", "The vehicle moves backwards.", "motion"),
    "vehicle_picks_up_person": ("a vehicle picks someone up", "a vehicle picking someone up", "The vehicle arrives, someone gets in, and it leaves.", "motion"),
    "vehicle_drops_off_person": ("a vehicle drops someone off", "a vehicle dropping someone off", "The vehicle arrives, someone gets out, and it leaves.", "motion"),
    "person_reads_document": ("someone reads a book, newspaper or other paper document", "someone reading a paper document", "They hold it and look at it for at least 5 seconds. Screens do not count.", "image"),
    "person_interacts_with_laptop": ("someone uses a laptop", "someone using a laptop", "Typing, reading its screen, opening or closing it, for at least 5 seconds.", "image"),
    "person_transfers_object": ("someone hands an object to another person", "an object being handed from one person to another", "Handing something to a person in a vehicle counts.", "motion"),
    "person_picks_up_object": ("someone picks something up", "something being picked up", SIZE, "motion"),
    "person_puts_down_object": ("someone puts something down", "something being put down", SIZE + " Dropping or throwing does not count.", "motion"),
    "person_carries_heavy_object": ("someone carries a large or heavy object", "a large or heavy object being carried", "The object is over half the person's size, or visibly changes how they walk.", "image"),
    "hand_interacts_with_person": ("someone touches another person with a hand, as in a handshake, high five or pat on the back", "someone touching another person with a hand", "Hand-holding and linked arms count. Hugs and fighting do not.", "motion"),
    "person_embraces_person": ("two or more people hug", "people hugging", "An arm around someone's neck, back or waist counts. Fighting does not.", "image"),
    "person_purchases": ("someone buys something", "someone buying something", "From offering payment until they have their goods or change.", "motion"),
    "person_sits_down": ("someone sits down", "someone sitting down", "The movement from standing to seated. Already being seated does not count.", "motion"),
    "person_stands_up": ("someone stands up", "someone standing up", "The movement from sitting or lying to upright.", "motion"),
}
RARE = ("vehicle_makes_u_turn", "person_rides_bicycle", "person_purchases", "person_opens_trunk", "person_closes_trunk",
        "person_loads_vehicle", "person_unloads_vehicle", "vehicle_picks_up_person", "vehicle_drops_off_person",
        "person_reads_document", "person_interacts_with_laptop", "person_closes_facility_door")
PLACES = {"admin": "the administration building", "bus": "the bus station", "hospital": "the hospital", "school": "the school"}
SITE = " \"The hospital\" is the name of a group of cameras. Its building may have another name on its sign."
NUMBER = {"count": 110, "find_all": 270, "find_first": 55, "find_last": 55, "yes_no": 120, "order": 60, "which": 50, "earliest": 30}


def read_labels(sizes):
    """{clip name: [(activity, start, end, large enough)]} in seconds, from the output of meva_sizes."""
    out = {}
    for name, ev in read_json(sizes).items():
        out[name] = [(a, s / FPS, e / FPS, size(a, h) >= MIN_HEIGHT) for a, s, e, h in ev]
    return out


def size(act, heights):
    """Height in pixels of the person or vehicle doing it. Some doors open with nobody visible."""
    vehicle = heights.get("vehicle", 0)
    return vehicle if act.startswith("vehicle") else heights.get("person") or 0.6 * vehicle


def make_clip(name, key, size):
    day, start, end, site, cam = name.split(".")
    t = lambda x: datetime.strptime(f"{day} {x}", "%Y-%m-%d %H-%M-%S").replace(tzinfo=ZoneInfo(ZONE))
    return {
        "id": "meva-" + name.replace(".", "-"), "dataset": "meva", "category": "cctv",
        "group": f"meva-{day}-{start[:2]}", "camera": cam,
        "video": {"file": f"MEVA/videos/{name}.r13.avi", "url": BUCKET + key, "bytes": size, "sha256": None, "licence": "CC-BY-4.0"},
        "part": {"start": 0, "end": (t(end) - t(start)).total_seconds()},
        "start_utc": utc(t(start)), "timezone": ZONE, "clock": "real", "sync_error": SYNC, "has_audio": False,
    }


class Builder:
    def __init__(self, labels, clips, fixes, old=(), options=None):
        self.clips, self.ds = clips, Dataset({c["id"]: c for c in clips.values()})
        self.events = defaultdict(lambda: defaultdict(list))  # activity -> clip id -> [(start, end)]
        for name, ev in labels.items():
            for a, s, e, big in ev:
                c = clips[name]
                s, e = max(0, s), min(e, c["part"]["end"])
                if a in ACTS and e - s >= 0.5:
                    self.events[a][c["id"]].append((s, e, big))
        for a in ACTS:
            for c in self.ds.clips:
                self.events[a][c] = [e for e in fixes.label(a, c, self.events[a].get(c, ())) if e[0] < self.ds.duration(c)]
        self.old, self.options, self.collections, self.seen = set(old), dict(options or {}), {}, set()

    def inside(self, act, ids):
        """Events in these clips. Ones that overlap in time may be one event seen twice, so they are joined.
        Returns the events, the ones too small to require, and the number of labels."""
        raw = sorted((self.ds.clock(c) + s, self.ds.clock(c) + e, c, s, e, big) for c in ids for s, e, big in self.events[act].get(c, ()))
        out, seen, ends = [], [], {}  # site -> (end of its latest event, that event's number)
        for t0, t1, c, s, e, big in raw:
            site = c.split("-")[-2]  # different sites can't be showing the same thing
            last, n = ends.get(site, (None, None))
            v = {"clip": c, "start": round(s, 2), "end": round(e, 2)}
            if last is not None and t0 <= last + SYNC:
                out[n].append(v)
                seen[n] |= big
                ends[site] = max(last, t1), n
            else:
                out.append([v])
                seen.append(big)
                ends[site] = t1, len(out) - 1
        # Events that are small on every camera go in "ignore".
        small = [v for ev, ok in zip(out, seen) if not ok for v in ev]
        return [ev for ev, ok in zip(out, seen) if ok], small, len(raw)

    def once(self, act, ids):
        """Exactly one label, large enough to see."""
        ev, _, raw = self.inside(act, ids)
        return len(ev) == raw == 1

    def add(self, key, kind, text, rule, scope, needs, steps, events=(), value=None, combine=False, options=None, nest=None, ignore=(), label=None):
        ids = self.ids(scope)
        if PLACES["hospital"] in text:
            rule += SITE
        if kind.startswith("find"):
            rule += SMALL
        qid = "meva-" + key
        q = {"id": qid, "type": kind, "category": "cctv", "question": text, "rule": rule, "scope": scope, "use": ["video"],
             "taxonomy": {"needs": needs, "combine": combine, "steps": steps}}
        if options:
            q["options"] = options
        if nest:
            q["nest"] = nest
        a = {"id": qid, "group": self.ds.clips[events[0][0]["clip"] if events else ids[0]]["group"], "events": list(events), "ignore": list(ignore),
             "checking": "extended", "provenance": {"route": "generated", "source": "meva", "complete": "source"}}
        if label:
            a["provenance"]["label"] = label
        if value is not None:
            a["value"] = value
        settle(q)
        one = Dataset(self.ds.clips, self.collections, {qid: q}, {qid: a})
        if (text, str(scope)) in self.seen or qid in self.ds.questions or [x for x in check_dataset(one) if x[0] == qid]:
            return False
        self.seen.add((text, str(scope)))
        self.ds.questions[qid], self.ds.answers[qid] = q, a
        return True

    def ids(self, scope):
        return [x for e in scope for x in (self.collections[e["collection"]] if "collection" in e else [e["clip"]])]

    def scopes(self):
        """Named scopes: (name, phrase, clip ids), from one clip to the whole evaluation set."""
        g = defaultdict(list)
        for name, c in self.clips.items():
            *_, site, cam = name.split(".")
            at = datetime.fromisoformat(c["start_utc"])  # days and hours in questions are UTC, like the clips' times
            day, d, hour = f"{at:%Y-%m-%d}", f"{at:%-d %B}", at.hour
            g[f"clip-{c['id'][5:]}", f"on camera {cam} in this recording"].append(c["id"])
            g[f"cam-{cam}-{day}", f"on camera {cam} on {d}"].append(c["id"])
            g[f"hour-{day}-{hour:02}", f"on any camera between {hour}:00 and {hour + 1}:00 UTC on {d}"].append(c["id"])
            if site in PLACES:
                g[f"site-{site}-{day}", f"on the cameras at {PLACES[site]} on {d}"].append(c["id"])
                g[f"site-{site}", f"on the cameras at {PLACES[site]}, on any day"].append(c["id"])
            g[f"day-{day}", f"on any camera on {d}"].append(c["id"])
            g["all", "on any camera, on any day"].append(c["id"])
        return [(n, p, sorted(ids)) for (n, p), ids in sorted(g.items())]

    def scope(self, name, ids):
        """Long scopes become named collections, so question files stay small."""
        if len(ids) <= 3:
            return [{"clip": c} for c in ids]
        self.collections[f"meva-{name}"] = ids
        return [{"collection": f"meva-{name}"}]

    def build(self):
        scopes, made, per = self.scopes(), Counter(), Counter()
        hours = {n: sum(self.ds.duration(c) for c in ids) / 3600 for n, _, ids in scopes}
        kind_of = lambda n: n.split("-")[0]
        # The same question over growing scopes, for the haystack curve.
        for act in RARE:
            find, _, rule, need = ACTS[act]
            busiest = max((s for s in scopes if kind_of(s[0]) == "clip"), key=lambda s: (f"meva-nest-{act}-{s[0]}" in self.old and bool(self.inside(act, s[2])[0]), len(self.events[act].get(s[2][0], ()))))
            clip = busiest[2][0]
            for n, p, ids in scopes:
                if clip in ids:
                    ev, small, _ = self.inside(act, ids)
                    if ev and len(ev) <= 80:
                        made["find_all"] += self.add(f"nest-{act}-{n}", "find_all", f"Find every time {find} {p}.", rule,
                                                     self.scope(n, ids), [need], ["find"], ev, nest=f"meva-{act}", ignore=small, label=act)
        jobs = [(k, a, s) for k in NUMBER for a in ACTS for s in scopes]
        # Questions from the last build go first, then bigger scopes, which are scarce. Each job has its own random
        # numbers, so fixing one label leaves the others alone.
        tag = {"find_all": "all", "find_first": "first", "find_last": "last", "yes_no": "any"}
        self.old |= {f"{'-'.join(i.split('-')[:3])}-*-{i.split('-', 4)[4]}" for i in self.old if i.startswith("meva-order-")}
        def known(k, a, n):
            return f"meva-{tag.get(k, k)}-{a}-{'*-' if k == 'order' else ''}{n}" in self.old
        turn = {j: rng_for(f"{j[0]} {j[1]} {j[2][0]}").random() for j in ((k, a, (s[0],)) for k, a, s in jobs)}
        jobs.sort(key=lambda j: (not known(j[0], j[1], j[2][0]), {"all": 0, "day": 1, "hour": 1, "site": 1}.get(kind_of(j[2][0]), 2), turn[j[0], j[1], (j[2][0],)]))
        yes, zero = Counter(), Counter()
        def tops(act, ids):
            return Counter(self.ds.clips[e[0]["clip"]]["camera"] for e in self.inside(act, ids)[0]).most_common(2)
        share, busy = Counter(), Counter()  # how often each camera is the right answer to "which"
        for _, act, (n, p, ids) in (j for j in jobs if j[0] == "which"):
            t = tops(act, ids)
            busy[t[0][0] if t and t[0][1] >= 2 and (len(t) == 1 or t[0][1] >= t[1][1] + 2) else None] += 1
        del busy[None]
        for k, act, (n, p, ids) in jobs:
            if made[k] - zero[k] >= NUMBER[k] and zero[k] >= NUMBER[k] // 10 or per[k, n] >= 2 or per[k, act] >= NUMBER[k] // 9 or per[k, kind_of(n)] >= NUMBER[k] * 0.4:
                continue
            rng = rng_for(f"{k} {act} {n} choices")
            find, noun, rule, need = ACTS[act]
            ev, small, raw = self.inside(act, ids)
            if raw and made[k] - zero[k] >= NUMBER[k]:
                continue
            kept = known(k, act, n)  # these were balanced as a set last time, so the running balance below only picks new ones
            many, ok = len({self.ds.clips[c]["camera"] for c in ids}) > 1, False
            S = lambda: self.scope(n, ids)
            if k in ("find_all", "count") and not raw and hours[n] >= 0.08 and zero[k] < NUMBER[k] // 10 and (k == "find_all" or not many):
                find_it = k == "find_all"
                ok = self.add(f"{'all' if find_it else k}-{act}-{n}", k, f"{'Find every time' if find_it else 'Count the separate times that'} {find} {p}.", rule, S(), [need], ["find"] if find_it else ["find", "count"], [], None if find_it else 0, label=act)
                zero[k] += ok
            elif k == "find_all" and (1 <= len(ev) <= 12 or (hours[n] > 10 and len(ev) <= 40 and ev)):
                ok = self.add(f"all-{act}-{n}", k, f"Find every time {find} {p}.", rule, S(), [need], ["find"], ev, ignore=small, label=act)
            elif k in ("find_first", "find_last") and ev:
                w = k[5:]
                ok = self.add(f"{w}-{act}-{n}", k, f"Find the {w} time {find} {p}.", rule, S(), [need], ["find", "order"], ev, ignore=small, label=act)
            elif k == "count" and len(ev) == raw and 1 <= raw <= 9 and not many or k == "count" and many and len(ev) == raw and 2 <= raw <= 9:
                ok = self.add(f"count-{act}-{n}", k, f"Count the separate times that {find} {p}.", rule, S(), [need], ["find", "count"], ev, raw, label=act)
            elif k == "yes_no" and hours[n] >= 0.08:
                v = "yes" if 1 <= len(ev) <= 3 else "no" if not raw else None
                other = {"yes": "no", "no": "yes"}.get(v)
                if v and (kept or yes[v] < NUMBER[k] / 2 and yes[v, act] <= yes[other, act] and yes[v, kind_of(n)] <= yes[other, kind_of(n)] + 1):
                    ok = self.add(f"any-{act}-{n}", k, f"Is there any footage of {noun} {p}?", rule, S(), [need], ["find"], ev, v, label=act)
                    for x in (v, (v, act), (v, kind_of(n))):
                        yes[x] += ok
            elif k == "order" and self.once(act, ids):
                other = [b for b in ACTS if b != act and self.once(b, ids)]
                if other:
                    b = rng.choice(other)
                    e2 = self.inside(b, ids)[0]
                    at = lambda e: self.ds.clock(e[0]["clip"]) + e[0]["start"]
                    if abs(at(ev[0]) - at(e2[0])) > 5:
                        v = "yes" if at(ev[0]) < at(e2[0]) else "no"
                        two = self.ds.clips[ev[0][0]["clip"]]["camera"] != self.ds.clips[e2[0][0]["clip"]]["camera"]
                        ok = self.add(f"order-{act}-{b}-{n}", "yes_no",
                                      f"Each of these happens once {p}: {noun}, and {ACTS[b][1]}. Does the first of these start before the second?",
                                      f"For {noun}: {rule} For {ACTS[b][1]}: {ACTS[b][2]}", S(), sorted({need, ACTS[b][3]}), ["find", "find", "order"], [ev[0], e2[0]], v, two)
                        if ok:
                            self.ds.answers[f"meva-order-{act}-{b}-{n}"]["evidence"] = "all"
            elif k == "which" and many and ev and len(ev) == raw:
                per_cam = Counter(self.ds.clips[e[0]["clip"]]["camera"] for e in ev)
                cams = sorted({self.ds.clips[c]["camera"] for c in ids})
                top = per_cam.most_common(2)
                if len(cams) >= 4 and top[0][1] >= 2 and (len(top) == 1 or top[0][1] >= top[1][1] + 2):
                    opts = [o.removeprefix("Camera ") for o in self.options.get(f"meva-which-{act}-{n}", {}).values()]
                    if top[0][0] not in opts or set(opts) - set(cams):
                        wrong = fair(rng, {c: 0.2 + busy[c] for c in cams}, top[0][0], share)
                        if len(wrong) < 3:
                            continue
                        opts = [top[0][0], *wrong]
                        rng.shuffle(opts)
                    ok = self.add(f"which-{act}-{n}", "choice", f"Looking at the footage {p}, which camera most often shows {noun}?", rule, S(), [need],
                                  ["find", "count", "compare"], [e for e in ev if self.ds.clips[e[0]["clip"]]["camera"] == top[0][0]],
                                  LETTERS[opts.index(top[0][0])], True, dict(zip(LETTERS, (f"Camera {o}" for o in opts))))
                    if ok:
                        share_out(share, opts, top[0][0])
            elif k == "earliest" and self.once(act, ids):
                once = {b: self.inside(b, ids)[0][0] for b in ACTS if self.once(b, ids)}
                at = {b: self.ds.clock(e[0]["clip"]) + e[0]["start"] for b, e in once.items()}
                order = sorted(at, key=at.get)
                if len(order) >= 4:
                    four = rng.sample(order, 4)
                    first = sorted(four, key=at.get)
                    if at[first[1]] - at[first[0]] > 5:
                        two = len({self.ds.clips[once[b][0]["clip"]]["camera"] for b in four}) > 1
                        ok = self.add(f"earliest-{act}-{n}", "choice", f"Each of these happens once {p}. Which starts first?",
                                      " ".join(f"{ACTS[b][1][0].upper()}{ACTS[b][1][1:]}: {ACTS[b][2]}" for b in four), S(), sorted({ACTS[b][3] for b in four}),
                                      ["find"] * 4 + ["order"], [once[b] for b in four], LETTERS[four.index(first[0])], two,
                                      dict(zip(LETTERS, (ACTS[b][1][0].upper() + ACTS[b][1][1:] for b in four))))
                        if ok:
                            self.ds.answers[f"meva-earliest-{act}-{n}"]["evidence"] = "all"
            if ok:
                made[k] += 1
                per[k, n] += 1
                per[k, act] += 1
                per[k, kind_of(n)] += 1
        return made


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sizes", required=True, help="output of merqa.build.meva_sizes")
    p.add_argument("--listing", required=True, help="output of: aws s3 ls --recursive s3://mevadata-public-01/drops-123-r13/")
    p.add_argument("--out", default="data")
    a = p.parse_args()
    keys = {}
    for line in open(a.listing):
        f = line.split()
        if f and f[-1].endswith(".avi"):
            keys[f[-1].split("/")[-1].split(".r13")[0]] = (f[-1], int(f[2]))
    labels = read_labels(a.sizes)
    clips = {n: make_clip(n, *keys[n]) for n in labels}
    fixes = Fixes(a.out, "meva")
    by_hand = {"meva-" + q["id"] for q in written.read(a.out, "meva")["questions"]}  # not ones for the builder to make again
    b = Builder(labels, clips, fixes, existing(a.out, "meva") - by_hand, last_options(a.out, "meva"))
    print(dict(b.build()))
    hand = Path(a.out, "written/meva.json")
    if hand.exists():  # these can use clips without labels, so they join only after the labelled questions are built
        d, by_id = written.read(a.out, "meva"), {"meva-" + n.replace(".", "-"): n for n in keys}
        named = {x["clip"] for x in d["questions"] if "clip" in x} | {i for ids in d.get("sets", {}).values() for i in ids}
        named |= {i for x in d["questions"] for v in x.get("views", []) for i, _, _ in v} | {c for x in d["questions"] for c, *_ in x.get("scope", [])}
        for i in sorted(named - set(b.ds.clips)):
            clips[by_id[i]] = b.ds.clips[i] = make_clip(by_id[i], *keys[by_id[i]])
        extra = Out("meva", [], a.out, fixes)
        extra.ds = b.ds
        written.add(extra, d)
        for r in extra.rejected:
            print("  rejected", *r)
    b.ds.collections.update(b.collections)  # corrected questions are checked against these
    save(b.ds, "meva", a.out, fixes)
    used = {e["collection"] for q in b.ds.questions.values() for e in q["scope"] if "collection" in e}
    out = Path(a.out)
    write_json(out / "sources/meva/clips.json", list(clips.values()))
    write_json(out / "sources/meva/collections.json", {k: v for k, v in sorted({**b.ds.collections, **b.collections}.items()) if k in used})


if __name__ == "__main__":
    main()
