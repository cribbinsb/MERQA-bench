"""Made-up dates for the hard set's mixes, so that nobody can skip the unrelated footage by reading dates.

Most of that footage was published with no date, or one from another year. Here each recording gets one on the days that a
conversation asks about, before the moment it's asked. The footage the answers are in keeps its own dates. The made-up ones hold
only in that mix: clips.json still has the published ones.

Recordings that belong together make a run, which moves as one piece, so they stay in step and keep their order and gaps. The gaps
are the real ones where the times were published. Otherwise they're made up too. A family is all the runs of one device, or of
devices that filmed together. Its runs stay in order and never overlap. A family with more footage than fits on the days asked
about goes on into the days before them.

Outdoor footage goes in daylight, or in the dark if a frame from the middle of it is dark (NIGHT).
"""
import math
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .common import rng_for

MARK = 300  # MEVA's recordings start on five-minute marks, or a few seconds after
LATE = (0,) * 10 + (1,) * 6 + (2, 3, 4, 4, 7, 8, 8)  # about how many seconds after, how often
OUTDOORS = ("astoria", "bddx", "kabr", "l2d", "meva", "mot", "okutama", "otw", "pie", "reva", "roundabout", "toulouse")
AWAKE, LIGHT, DARK = ((6, 23),), ((8, 18),), ((0, 6), (20, 24))  # hours of the day, local time
CLOSE = ("kabr", "multisensor_home")  # so many short pieces that five-minute marks would stretch them out for days
NIGHT = {  # picked by eye from the darkest frames
    "bddx": """
    bddx-00268999-a4b8e39d bddx-00e02d60-54df99d1 bddx-01306b58-a09ba743 bddx-01638325-504ab42d bddx-01638325-eb95ed3a
    bddx-022ba62d-853f4ad1 bddx-029407d6-ca53347d bddx-02ac138c-6bc72d56 bddx-02b7b9ee-a2aba88b bddx-02d338b7-6f55a2d8
    bddx-02d478d1-e6811391 bddx-0373c15f-d7b291b8 bddx-037795d6-d456ac0c bddx-055e339a-1c6cb352 bddx-06c58952-170a4d8f
    bddx-0b2867ef-da37e1d5 bddx-10a99d63-6b137451 bddx-133e8c9b-17142ecd bddx-1371f6a6-eeb284f1 bddx-15e7be3e-64699f10
    bddx-1683a857-4bae22fe bddx-182dc406-c8968ae9 bddx-191538e6-34f45c3b bddx-197b15e4-afbab4dc bddx-1aa6dd36-6a185586
    bddx-1bcf2906-50102fca bddx-245ddac9-2779680f bddx-29b1cb44-eef3a93e
    """.split(),
    "mot": ["mot17-04", "mot17-10", "mot20-03", "mot20-05"],
    "otw": """
    otw-00007 otw-00062 otw-00063 otw-00107 otw-00145 otw-00153 otw-00158 otw-00198 otw-00219 otw-00224 otw-00262 otw-00300 otw-00342
    otw-00360 otw-00377 otw-00416 otw-00544 otw-00574
    """.split()}
BREAK = 20 * 60  # a gap at least this long, with none of a family recording, ends a run
length = lambda c: c["part"]["end"] - c["part"]["start"]
natural = lambda s: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", s)]


def family(c):
    """What can't be in two places at once, and what was filmed on one occasion."""
    s = c["dataset"]
    if s in ("astoria", "chirla", "comind", "egolife", "meva", "okutama", "pie", "roundabout", "toulouse"):
        return s
    if s in ("holoassist", "hdepic", "starss23", "kabr"):
        return f"{s} {c['camera']}"
    return f"{s} {c['camera'][:6]}" if s == "multisensor_home" else c["group"] if s in ("bddx", "reva") else c["id"]


def together(c):
    """Recordings with no published times that make one run: a session of one device, or cameras that started together."""
    return c["group"] if c["dataset"] in ("holoassist", "starss23", "okutama", "kabr") else c.get("sync") or c["id"]


def runs(clips):
    """{family: [(run, {clip: seconds into the run})]}, in order. This is the same for every mix."""
    families, out = defaultdict(list), {}
    for c in clips:
        families[family(c)].append(c)
    for f, cs in families.items():
        found = []
        if all(c.get("start_utc") for c in cs):
            end = None
            for c in sorted(cs, key=lambda c: (c["start_utc"], c["id"])):
                t = datetime.fromisoformat(c["start_utc"]).timestamp()
                if end is None or t - end > BREAK:
                    found.append((c["id"], {}))
                    zero = end = t
                found[-1][1][c["id"]] = round(t - zero)  # whole seconds, like MEVA's own
                end = max(end, t + length(c))
        else:
            groups = defaultdict(list)
            for c in sorted(cs, key=lambda c: natural(c["id"])):
                groups[together(c)].append(c)
            for g, v in groups.items():
                rng, at, free = rng_for(f"gaps {g}"), {}, defaultdict(int)  # when each camera is next free
                for c in v:
                    at[c["id"]] = free[c["camera"]]
                    t = free[c["camera"]] + length(c) + rng.uniform(5, 60)
                    free[c["camera"]] = math.ceil(t) if c["dataset"] in CLOSE else -(-t // MARK) * MARK + rng.choice(LATE)
                found.append((v[0]["id"], at))  # not the group, which two devices can share
        out[f] = found
    return out


def windows(day, zone, hours):
    """The parts of a day, in local time, that a run may be in, as seconds."""
    at = lambda h: (datetime(day.year, day.month, day.day, tzinfo=zone) + timedelta(hours=h)).timestamp()
    return [(at(a), at(b)) for a, b in hours]


def dates(clips, days, now, zone=None, mark=MARK, late=LATE):
    """When every run starts in one mix: {run: start_utc}. days are the ones asked about, and now is the moment it's asked.

    With a time zone, runs start on marks, like the footage that has real dates: every so many seconds, or a little late."""
    known, tz, out = {c["id"]: c for c in clips}, ZoneInfo(zone) if zone else timezone.utc, {}
    days = [datetime.fromisoformat(d) for d in days]
    for f, order in runs(clips).items():
        c = known[next(iter(order[0][1]))]
        hours = AWAKE if c["dataset"] not in OUTDOORS else DARK if c["id"] in NIGHT.get(c["dataset"], ()) else LIGHT
        rng, long = rng_for(f"dates {days[0]:%m-%d} {now} {f}"), {r: max(s + length(known[i]) for i, s in at.items()) for r, at in order}
        room = sorted((a, min(b, now)) for d in days for a, b in windows(d, tz, hours) if a < now)
        slack, left = sum(b - a for a, b in room) - sum(long.values()), len(order)
        before = days[0]
        while sum(b - a for a, b in room) < 3 * sum(long.values()) + 86400 or max(b - a for a, b in room) < max(long.values()):
            before -= timedelta(days=1)
            room = windows(before, tz, hours) + room
        end = room[-1][1]
        for r, _ in reversed(order):
            gap = max(0, slack) * min(1, rng.random() * 2 / (left + 1)) if left > 1 else max(0, slack) * rng.random()
            slack, left = slack - gap, left - 1
            while room and (end - room[-1][0]) < gap:  # step back over the windows it skips
                gap -= end - room[-1][0]
                room.pop()
                end = room[-1][1]
            end -= gap
            while end - long[r] < room[-1][0]:
                slack -= end - room[-1][0]
                room.pop()
                end = room[-1][1]
            t = end - long[r]
            if zone and c["dataset"] not in CLOSE:
                on = t // mark * mark
                t = min(t, on + rng.choice(late)) if on >= room[-1][0] else t
                t = float(int(t)) if t >= room[-1][0] + 1 else t
            elif not zone:
                t = float(int(t)) if rng.random() < 0.6 else int(t * 20) / 20  # EgoLife's times go by frames, 20 a second, and most are whole seconds
            else:
                t = float(int(t))
            out[r] = datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            end = t
    return out
