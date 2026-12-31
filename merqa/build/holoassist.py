"""Questions about people doing jobs by hand while an instructor talks them through it, filmed from their own head (HoloAssist).

The labels give each step, each small hand movement, what was said and who said it. Voices are pitch-shifted by the dataset's makers.

    python -m merqa.build.holoassist --root HoloAssist --videos HoloAssist_unpacked --out data
"""
import argparse
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..data import read_json
from . import written
from .common import LETTERS, Out, existing, fair_four, like, probe, rng_for, tally

URL = "https://hl2data.z5.web.core.windows.net/holoassist-data-release/video_pitch_shifted.tar"
# (verb, noun, adjective or None for any): what "the person wearing the camera" does. Steps not listed here are never asked about.
STEPS = {
    ("exchange", "sd_card"): "changes the memory card", ("exchange", "battery"): "changes the battery", ("assemble", "lens"): "attaches the lens",
    ("disassemble", "lens"): "takes the lens off", ("load", "paper_stack"): "loads paper into the printer", ("turn_off", "nintendo_switch"): "turns off the games console",
    ("turn_on", "nintendo_switch"): "turns on the games console", ("make", "coffee"): "makes a coffee", ("turn_on", "dslr"): "turns on the camera", ("turn_off", "dslr"): "turns off the camera",
    ("turn_on", "gopro"): "turns on the action camera", ("turn_off", "gopro"): "turns off the action camera", ("exchange", "game_card"): "changes the game card",
    ("assemble", "lens_cover"): "puts the lens cover on", ("disassemble", "lens_cover"): "takes the lens cover off", ("turn_off", "printer"): "turns off the printer or puts it to sleep",
    ("turn_on", "printer"): "turns on the printer", ("empty", "drip_tray"): "empties the drip tray", ("empty", "capsule_container"): "empties the used capsules",
    ("exchange", "ink_cartridge"): "changes an ink or toner cartridge", ("stand", "nintendo_switch"): "stands the games console up on its kickstand", ("make", "copy"): "makes a copy",
    ("place", "computer_tower"): "sets the computer down on the table", ("open", "front_panel_door"): "opens the front panel door", ("close", "front_panel_door"): "closes the front panel door",
    ("lock", "front_panel_door"): "locks the front panel door", ("load", "coffee_bean"): "adds coffee beans", ("load", "water_container"): "fills the water container",
    ("load", "water"): "fills the water container", ("turn_off", "circuit_breaker"): "turns off a circuit breaker", ("turn_on", "circuit_breaker"): "turns on a circuit breaker",
    ("withdraw", "circuit_breaker"): "takes out a circuit breaker", ("withdraw", "ram"): "takes out a memory stick from the computer", ("insert", "ram"): "puts a memory stick into the computer",
    ("load", "milk"): "adds milk to the coffee", ("withdraw", "graphic_card"): "takes out a graphics card", ("insert", "graphic_card"): "puts in a graphics card",
    ("insert", "shift_arm"): "fits the shift arm to the quad bike", ("withdraw", "shift_arm"): "takes the shift arm off the quad bike", ("withdraw", "belt"): "takes the belt out of the machine",
    ("assemble", "strap"): "fits the strap to the action camera", ("assemble", "handheld_grip"): "fits the hand grip", ("disassemble", "handheld_grip"): "takes the hand grip off",
    ("assemble", "wheel"): "fits a wheel", ("disassemble", "wheel"): "takes a wheel off", ("assemble", "half_frame"): "puts the base frame together", ("disassemble", "half_frame"): "takes the base frame apart",
    ("assemble", "seat"): "fits the seat", ("disassemble", "seat"): "takes the seat off", ("inspect", "computer_tower"): "looks over the computer",
}
SMALL = {"screw", "hex_socket_head", "allen_wrench", "hexagonal_wrench", "hexagon_cap_nut", "hex_nut", "washer", "screwdriver", "bracket", "joy_con_controller", "nintendo_switch", "bolt", "gopro", "battery"}
# What an instructor is asking for, so that no two options ask for the same thing in other words. The first match counts within a group; a line that matches two groups has no clear meaning.
ASKS = {
    "finish": r"\bstop\b|\bover\b|everything (for|from) (this|the) task|(you are|task is) done|that is it|very well done|nice work|close everything|thank you very much\.?$",
    "memory card": r"\bsd\b|sd[_ ]card|microsd", "battery": r"\bbattery\b(?! is)", "ink": r"\bink\b|printer cartridge|(black|gate) (cartridge|one)", "game card": r"\bgame c",
    "off or asleep": r"turn(ed|s)?\b.*\boff\b|power (it|to it) off|\bsleep|turn of the|turn it out", "on": r"turn(s)?( the \w+| it)? on\b(?! the (table|side))",
    "load paper": r"\b(load|add|put)\b.*\bpaper\b", "take paper": r"\b(remove|unload|take out|pick up)\b.*\b(papers?|original)\b", "copy": r"\b(make|to) (a )?(white and black )?copy\b|copy of it",
    "coffee": r"\bcup of (the )?coffee|make the cup", "milk": r"\b(milk|cream)\b", "stir": r"\bstir\b", "drip tray": r"\b(drip|drink) tray", "capsules": r"\bcapsules?\b",
    "lens cover": r"\blens cover|\bcover\b", "lens": r"\blens\b(?! cover)", "mount": r"\b(strap|strip|handheld|ahndheld|handout|grip|tripod|mount|attachment)\b", "screw": r"\b(screw|bolt|tighten)",
}
VAGUE = {"attach", "reattach", "put", "take", "remove", "turn", "change", "detach", "plug", "replace", "reinstall", "place", "press", "open", "close", "insert", "install"}
WHO = "The person means whoever is wearing the camera."
WANT = {"quote": 90, "task": 40, "before": 45, "deep": 70, "says": 60, "next": 60, "first": 30, "drops": 30, "fixed": 25, "asks": 20, "rare": 16, "yes": 25, "no": 25}


def words(t):
    return re.findall(r"[a-z']+", t.lower())


def asks(q):
    """Which of ASKS a line is about. None if it could mean two things, or if it asks for something without saying what. Otherwise its own words, since it's about something else."""
    hits = [k for k, x in ASKS.items() if re.search(x, q.lower())]
    if "lens cover" in hits and not re.search(r"\blens\b(?! cover)", re.sub(r"lens cover", "", q.lower())):
        hits = [k for k in hits if k != "lens"]
    if len(hits) == 1:
        return hits[0]
    return None if hits or VAGUE & set(words(q)) else " ".join(words(q))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True)
    p.add_argument("--videos", required=True)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    root, recs = Path(a.videos), {}
    raw, number, sessions = sorted(read_json(Path(a.root, "data-annotation-trainval-v1_1.json")), key=lambda r: r["video_name"]), {}, Counter()
    for r in raw:
        s = r["video_name"].split("-")[0].lower()
        sessions[s] += 1
        number[r["video_name"]] = sessions[s]
    raw = [r for r in raw if (root / r["video_name"] / "Export_py/Video_pitchshift.mp4").exists()]
    files = [root / r["video_name"] / "Export_py/Video_pitchshift.mp4" for r in raw]
    with ThreadPoolExecutor(12) as pool:
        info = list(pool.map(probe, files))
    clips, tasks = [], defaultdict(list)
    for r, f, (secs, audio) in zip(raw, files, info):
        s = r["video_name"].split("-")[0].lower()
        c = f"holo-{s}-{number[r['video_name']]:02}"  # the full name says which job it is
        clips.append({"id": c, "dataset": "holoassist", "category": "body_worn", "group": f"holo-{s}", "camera": f"headset {s}",
                      "video": {"file": f"{root.name}/{f.relative_to(root)}", "url": URL, "member": str(f.relative_to(root)), "bytes": f.stat().st_size, "licence": "CDLA-Permissive-2.0"},
                      "part": {"start": 0, "end": round(secs, 2)}, "start_utc": None, "has_audio": audio})
        recs[c] = {"task": r["taskType"], "steps": [], "said": [], "drops": [], "maybe": [], "wrong": [], "nouns": set()}
        tasks[r["taskType"]].append(c)
        for e in sorted(r["events"], key=lambda e: e["start"]):
            t, x = e["attributes"], (max(0, e["start"]), min(e["end"], secs))
            noun = str(t.get("Noun") or "none")
            if x[1] <= x[0]:
                continue
            if e["label"].startswith("Coarse"):
                recs[c]["steps"].append((*x, STEPS.get((t["Verb"], noun)), noun, str(t.get("Adjective") or "none")))
                recs[c]["nouns"].add(noun)
            elif e["label"].startswith("Fine"):
                ok = t.get("Action Correctness", "")
                recs[c]["nouns"].add(noun)
                if t["Verb"] == "drop":
                    recs[c]["drops" if ok.startswith("Wrong") and noun in SMALL else "maybe"].append(x)
                if "by instructor" in ok:
                    recs[c]["wrong"].append(x)
            elif e["label"] == "Conversation":
                q = t.get("Transcription")
                recs[c]["said"].append((*x, q.strip() if isinstance(q, str) and not str(t.get("Transcription Confidence", "")).startswith("low") else "", t["Conversation Purpose"]))
    out, old = Out("holoassist", clips, a.out), existing(a.out, "holoassist")
    for c, r in recs.items():
        for k in ("drops", "wrong"):
            fixed = out.fixes.label(k, c, [(s, e, True) for s, e in r[k]])
            r[k] = [(s, e) for s, e, ok in fixed if ok]
            r["maybe" if k == "drops" else "unsure"] = r.get("maybe", []) * (k == "drops") + [(s, e) for s, e, ok in fixed if not ok]
    short = {t: t.replace(" machine", "").replace(" ", "-") for t in tasks}
    out.ds.collections["holoassist-all"] = sorted(recs)
    for t, cs in tasks.items():
        out.ds.collections[f"holoassist-{short[t]}"] = sorted(cs)

    # Quotes only one person ever says. Anything close to another quote is out.
    said = [(c, i) for c, r in recs.items() for i, x in enumerate(r["said"]) if x[2]]
    bags, near = {}, defaultdict(set)
    for j in said:
        bags[j] = set(words(recs[j[0]]["said"][j[1]][2]))
        for w in bags[j]:
            near[w].add(j)
    def unique(j):
        b, seen = bags[j], Counter()
        for w in b:
            for k in near[w]:
                seen[k] += 1
        return all(k == j or n < 0.6 * len(b) for k, n in seen.items())
    good = []
    for j in said:
        s, e, q, why = recs[j[0]]["said"][j[1]]
        if why.startswith("instructor") and 10 <= len(words(q)) <= 28 and len(bags[j]) >= 8 and 1.5 <= e - s <= 25 and re.fullmatch(r"[A-Z][\w ,.'?!-]+[.?!]", q) and unique(j):
            good.append(j)
    print(len(good), "quotes nobody else says")
    good = set(good)

    view = lambda c, s, e: [{"clip": c, "start": round(s, 2), "end": round(min(max(e, s + 0.6), out.ds.duration(c)), 2)}]
    prov, made, used, spread = {"route": "generated", "complete": "source"}, Counter(), Counter(), Counter()

    def ask(kind, key, type, text, needs, steps, ans, rule="", scope=None, c=None, **q):
        ok = out.add({"id": key, "type": type, "category": "body_worn", "question": text, "rule": rule, "scope": scope or [{"clip": c}], "use": ["video", "audio"],
                      "taxonomy": {"needs": needs, "combine": False, "steps": steps}, **q}, {**ans, "provenance": {**prov, **ans.get("provenance", {})}, **({"group": out.ds.clips[c]["group"]} if c else {})})
        made[kind] += ok
        used[c] += ok
        return ok

    def jobs(kind, items, key, most=2):
        for j in sorted(items, key=lambda j: (f"holoassist-{key(j)}" not in old, rng_for(f"{kind} {key(j)}").random())):
            c = j if isinstance(j, str) else j[0]
            if made[kind] < WANT[kind] and used[c] < most and spread[kind, recs[c]["task"]] < max(3, WANT[kind] // 6):
                before = made[kind]
                yield j, rng_for(f"{kind} {key(j)} choices")
                spread[kind, recs[c]["task"]] += made[kind] - before

    everywhere = [{"collection": "holoassist-all"}]
    qkey = lambda j: f"{j[0][5:]}-{j[1]}"
    letters = lambda o: dict(zip(LETTERS, o))
    # What had just been done when something was said. The quote mustn't name the thing.
    def step_before(j):
        c, i = j
        r, (s, e, q, why) = recs[c], recs[c]["said"][i]
        done = [x for x in r["steps"] if x[1] <= s + 0.5]
        if not done:
            return None
        x = max(done, key=lambda x: x[1])
        busy = [y for y in r["steps"] if y[0] < s - 0.5 and y[1] > s + 0.5]
        if busy or not x[2] or s - x[1] > 8 or set(re.split("_", x[3])) & bags[j] or bags[j] & set(words(x[2])) - {"the", "a", "on", "off", "in", "into", "to", "up"}:
            return None
        return x
    share = Counter()
    def keep(o, right):
        for k in o:
            share[k] += 0.75 if k == right else -0.25
    def others(r, x, rng, often, cue=()):
        """Three other steps for the wrong answers, from the same job if possible."""
        # Lean towards steps that have been right more often than their share so far, and give up if this one has been right too often.
        if share[x[2]] > 1:
            return []
        out = like(rng, {k: n * 8 ** share[k] for k, n in often[r["task"]].items()}, 7, (x[2], *cue))
        out += like(rng, Counter(y[2] for c in tasks[r["task"]] for y in recs[c]["steps"] if y[2]), 7 - len(out), (x[2], *cue, *out))
        return out + like(rng, {v: 1 for v in STEPS.values()}, max(0, 3 - len(out)), (x[2], *cue, *out))
    before = {j: step_before(j) for j in sorted(good)}
    often = defaultdict(Counter)  # how often each step is the right answer
    for (c, _), x in before.items():
        if x:
            often[recs[c]["task"]][x[2]] += 1
    taken = set()  # no quote is used at two sizes
    for kind in ("deep", "before"):
        for j, rng in jobs(kind, [j for j in before if before[j]], lambda j: f"{kind}-{qkey(j)}"):
            if j in taken:
                continue
            c, i = j
            x, (s, e, q, _) = before[j], recs[c]["said"][i]
            o = [x[2], *others(recs[c], x, rng, often)]
            if len(o) < 4:
                continue
            rng.shuffle(o)
            taken.add(j)
            if ask(kind, f"{kind}-{qkey(j)}", "choice", f"The instructor says: \"{q}\" What has the person wearing the camera just finished doing?", ["speech", "motion"], ["find", "order", "describe"],
                {"value": LETTERS[o.index(x[2])], "events": [view(c, *x[:2])]}, c=c, scope=everywhere if kind == "deep" else None, options=letters([y[0].upper() + y[1:] for y in o])):
                keep(o, x[2])
    taken = set()
    for kind in ("quote", "task"):
        for j, rng in jobs(kind, sorted(good), lambda j: f"{kind}-{qkey(j)}"):
            c, i = j
            s, e, q, _ = recs[c]["said"][i]
            if j not in taken:
                taken.add(j)
                ask(kind, f"{kind}-{qkey(j)}", "find_one", f"Find the moment when an instructor says: \"{q}\"", ["speech"], ["find"], {"events": [view(c, s, e)]},
                    "Give the time the words are spoken. Small differences in wording don't matter.", c=c, scope=everywhere if kind == "quote" else [{"collection": f"holoassist-{short[recs[c]['task']]}"}])
    # What is said straight after a step.
    def after(j):
        c, i = j
        r, x = recs[c], recs[c]["steps"][i]
        if not x[2] or sum(y[2] == x[2] for y in r["steps"]) != 1:
            return None
        nxt = [k for k, y in enumerate(r["said"]) if y[0] >= x[1] - 1]
        if not nxt or r["said"][nxt[0]][0] > x[1] + 8 or any(y[0] < x[1] - 1 < y[1] - 0.5 for y in r["said"]):
            return None
        k = nxt[0]
        return k if len(words(r["said"][k][2])) >= 4 and r["said"][k][3].startswith("instructor") else None
    told = {c: [recs[c]["said"][k] for i in range(len(r["steps"])) if (k := after((c, i))) is not None] for c, r in recs.items()}
    for j, rng in jobs("says", [(c, i) for c, r in recs.items() for i in range(len(r["steps"]))], lambda j: f"says-{qkey(j)}"):
        c, i = j
        k, r = after(j), recs[c]
        if k is None:
            continue
        x, right = r["steps"][i], r["said"][k]
        same_job = [q for c2 in tasks[r["task"]] for q in told[c2]]  # these also came straight after a step
        near_it = {asks(y[2]) for y in r["said"] if abs(y[0] - right[0]) < 20}
        meant = defaultdict(set)  # one option for each thing asked for, and none for anything else said around then
        for y in same_job:
            if asks(y[2]) in ASKS and asks(y[2]) not in near_it:
                meant[asks(y[2])].add(y[2])
        if asks(right[2]) and len(meant) >= 3:
            wrong = [rng.choice(sorted(meant[m])) for m in sorted(meant)]
            o = [right[2], *rng.sample(wrong, min(7, len(wrong)))]
            rng.shuffle(o)
            ask("says", f"says-{qkey(j)}", "choice", f"The person wearing the camera {x[2]} in this recording. What does the instructor say straight afterwards?", ["motion", "speech"], ["find", "order", "describe"],
                {"value": LETTERS[o.index(right[2])], "events": [view(c, *right[:2])], "provenance": {"cue_end": round(x[1], 2)}}, c=c, options=letters(o))
    def then(j):
        r = recs[j[0]]
        x, y = r["steps"][j[1]:j[1] + 2]
        return (x, y) if x[2] and y[2] and x[3] != y[3] and sum(z[2] == x[2] for z in r["steps"]) == 1 and x[1] - 1 <= y[0] <= x[1] + 25 else None
    twos = {j: then(j) for j in ((c, i) for c, r in recs.items() for i in range(len(r["steps"]) - 1)) if then(j)}
    often = defaultdict(Counter)
    for (c, _), (x, y) in twos.items():
        often[recs[c]["task"]][y[2]] += 1
    for j, rng in jobs("next", list(twos), lambda j: f"next-{qkey(j)}"):
        c, i = j
        r = recs[c]
        x, y = twos[j]
        if x:
            o = [y[2], *others(r, y, rng, often, (x[2],))]
            if len(o) < 4:
                continue
            rng.shuffle(o)
            if ask("next", f"next-{qkey(j)}", "choice", f"The person wearing the camera {x[2]} once in this recording. Which of these do they do next?", ["motion"], ["find", "order", "describe"],
                {"value": LETTERS[o.index(y[2])], "events": [view(c, *y[:2])], "provenance": {"cue_end": round(x[1], 2)}}, c=c, options=letters([z[0].upper() + z[1:] for z in o])):
                keep(o, y[2])
    balance = Counter()
    for c, rng in jobs("first", list(recs), lambda c: f"first-{c[5:]}"):
        n = Counter(x[2] for x in recs[c]["steps"])
        once = [x for x in recs[c]["steps"] if x[2] and n[x[2]] == 1]
        if len(once) >= 4:
            four = fair_four(rng, once, lambda x: x[2], balance, lambda f: len({x[3] for x in f}) == 4 and sorted(f)[1][0] - min(f)[0] >= 3)
            if four:
                at = sorted(four)
                if ask("first", f"first-{c[5:]}", "choice", "The person wearing the camera does each of these once in this recording. Which do they start first?", ["motion"], ["find"] * 4 + ["order"],
                    {"value": LETTERS[four.index(at[0])], "events": [view(c, *x[:2]) for x in four], "evidence": "all"}, c=c, options=letters([x[2][0].upper() + x[2][1:] for x in four])):
                    tally(balance, four, lambda x: x[2])
    # Accidents and corrections.
    def apart(ev, ignore):
        ev = [view(ev[0], s, e)[0] for s, e in ev[1]]
        return ev, [v for v in (view(ignore[0], s, e)[0] for s, e in ignore[1]) if all(v["end"] <= x["start"] or v["start"] >= x["end"] for x in ev)]
    for c, rng in jobs("drops", [c for c in recs if len(recs[c]["drops"]) >= 2], lambda c: f"drops-{c[5:]}"):
        # Not asked as a count, because one missed label would make the number wrong.
        ev, ign = apart((c, recs[c]["drops"]), (c, recs[c]["maybe"]))
        if all(y["start"] >= x["end"] for x, y in zip(ev, ev[1:])):
            ask("drops", f"drops-{c[5:]}", "find_all", "Find every time the person wearing the camera drops something by accident.", ["motion"], ["find"], {"events": [[v] for v in ev], "ignore": ign, "provenance": {"label": "drops"}},
                "Tools and parts that slip or fall count. Putting something down on purpose doesn't.", c=c)
    for c, rng in jobs("fixed", [c for c in recs if 2 <= len(recs[c]["wrong"]) <= 8], lambda c: f"fixed-{c[5:]}"):
        ev = []
        for s, e in recs[c]["wrong"]:
            if ev and s - ev[-1][1] < 3:
                ev[-1][1] = max(e, ev[-1][1])
            else:
                ev.append([s, e])
        if len(ev) >= 2 and all(e - s >= 1 for s, e in ev):
            ask("fixed", f"fixed-{c[5:]}", "find_all", "Find every time the person wearing the camera does something wrong and the instructor corrects them.", ["motion", "speech"], ["find", "compare"],
                {"events": [view(c, *x) for x in ev], "ignore": [v for s, e in recs[c]["unsure"] if e - s >= 0.5 for v in view(c, s, e)], "provenance": {"label": "wrong"}}, "Give the time of the wrong action, not of the correction.", c=c)
    for c, rng in jobs("asks", list(recs), lambda c: f"asks-{c[5:]}"):
        ev = [x for x in recs[c]["said"] if x[3] == "student-start-conversation_ask questions"]
        rest = [x for x in recs[c]["said"] if x[3].startswith("student") and x not in ev]
        if 2 <= len(ev) <= 8 and all(x[2].endswith("?") and x[1] - x[0] >= 0.5 for x in ev) and not any("?" in x[2] or not x[2] for x in rest) and all(y[0] - x[1] > 0.5 for x, y in zip(ev, ev[1:])):
            ask("asks", f"asks-{c[5:]}", "find_all", "Find every time the person wearing the camera asks the instructor a question.", ["speech"], ["find"], {"events": [view(c, *x[:2]) for x in ev]},
                "Questions the instructor asks don't count.", c=c)
    # Steps that are rare across all the recordings.
    at = defaultdict(list)
    for c, r in recs.items():
        for x in r["steps"]:
            if x[2]:
                at[x[2]].append(view(c, *x[:2]))
    for k in sorted(at, key=lambda k: (f"holoassist-every-{'-'.join(words(k))}" not in old, rng_for(k).random())):
        if made["rare"] < WANT["rare"] and 5 <= len(at[k]) <= 60:
            # Steps with the same object but a verb we don't use may be the same thing in other words, so they're optional.
            nouns, hit = {n for (v, n), t in STEPS.items() if t == k}, {(v[0]["clip"], v[0]["start"], v[0]["end"]) for v in at[k]}
            maybe = [v for c, r in recs.items() for x in r["steps"] if x[3] in nouns and not x[2] and x[1] - x[0] >= 0.6 for v in view(c, *x[:2])]
            maybe = [v for v in maybe if all(v["clip"] != c or v["end"] <= s or v["start"] >= e for c, s, e in hit)]
            ask("rare", f"every-{'-'.join(words(k))}", "find_all", f"Find every time someone wearing the camera {k}.", ["motion"], ["find"], {"events": at[k], "ignore": maybe, "provenance": {"label": k}},
                "Give the whole time each one takes.", scope=everywhere)
    # Ids mustn't give the answer away, so "yes" and "no" share a name.
    usual = {t: {x[3] for c in cs for x in recs[c]["steps"]} for t, cs in tasks.items()}
    for want in ("yes", "no"):
        for j, rng in jobs(want, sorted((c, k) for c in recs for k in STEPS if k[1] in usual[recs[c]["task"]]), lambda j: f"any-{j[0][5:]}-{j[1][1].replace('_', '-')}"):
            c, (v, noun) = j
            hits = [x for x in recs[c]["steps"] if x[2] == STEPS[v, noun]]
            if spread[want, noun] >= 4 or want == "no" and spread["no", noun] >= spread["yes", noun] or (want == "yes") != bool(hits) or want == "no" and noun in recs[c]["nouns"]:
                continue
            spread[want, noun] += ask(want, f"any-{c[5:]}-{noun.replace('_', '-')}", "yes_no", f"Is there a moment in this recording when the person wearing the camera {STEPS[v, noun]}?", ["motion"], ["find"],
                                      {"value": want, "events": [view(c, *x[:2]) for x in hits]}, "Answer from this footage only.", c=c)
    written.add(out, written.read(a.out, "holoassist"))
    print(dict(made))
    out.save()


if __name__ == "__main__":
    main()
