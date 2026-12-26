"""Questions about people cooking at home over several days, filmed from their own glasses (HD-EPIC).

The labels give every small action in the cook's own words, when each ingredient was weighed and added, and the sounds.
The narrations come as a pickle, which can run code when opened. So turn it into JSON first, with a loader that only allows pandas and numpy.

    python -m merqa.build.hdepic --root HD-EPIC --narrations narrations.json --out data
"""
import argparse
import csv
import hashlib
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..data import read_json
from .common import LETTERS, Out, existing, ladder, probe, rng_for

URL = "https://data.bris.ac.uk/datasets/3cqb5b81wk2dc2379fx1mrxh47/"
WANT = {"weigh": 70, "add": 60, "addall": 40, "next": 90, "order": 40, "beep": 25}
VAGUE = {"Coffee", "Nespresso", "Cereal", "Squash", "Cappuccino", "Drip Coffee"}  # made on several days, or too little to go on
# Unusual moments, picked by hand from the narrations and then searched for in all 59,454 of them, so every repeat found is listed. Any of the listed times is right.
MOMENTS = [
    ('watches a magpie in the garden through the window', "P02-20240210-122334-202", "P02-20240210-122334-203", "P02-20240210-122334-206", "P02-20240210-122334-217"),
    ("drops a coffee cup by accident, and it doesn't break", "P03-20240216-084005-325"),
    ('flattens a cardboard tray by treading on it', "P03-20240216-090759-172"),
    ('changes the kitchen scales from ounces to grams', "P05-20240427-143353-14"),
    ('silences the alarm on their phone', "P05-20240423-180529-328", "P05-20240425-173353-114", "P05-20240427-150402-39"),
    ('dabs a cooked pizza with kitchen roll to soak up water', "P03-20240217-192543-1016", "P03-20240217-192543-1032", "P03-20240217-192543-1051", "P03-20240217-192543-1146", "P03-20240217-192543-1166"),
    ('presses the button on a smoke alarm to quieten it', "P03-20240217-192543-1157"),
    ('flicks through a recipe book for jams and preserves', "P02-20240211-111219-21"),
    ('waters a potted plant under the running tap', "P06-20240510-115307-187", "P06-20240511-122221-9"),
    ('folds an apron in mid-air', "P03-20240217-091657-377"),
    ('squeezes a baguette to see how firm it is', "P08-20240613-123547-189"),
    ('takes the cinnamon stick out of a curry with a wooden spoon', "P05-20240423-180529-311"),
    ('picks up bacon that they knocked out of the pan by accident', "P05-20240425-171455-383"),
    ('rejects a leaf of spring greens because of its brown spots', "P03-20240217-131219-438", "P03-20240217-131219-441"),
    ('bends down to eye level to see how much wine is in a glass jug', "P07-20240529-194518-41"),
    ('screws the two halves of a pen back together', "P07-20240531-201703-141"),
    ('mashes frozen banana with a fork', "P07-20240530-102543-185", "P07-20240530-102543-191"),
    ('bends down to look at cookies baking in the oven', "P07-20240530-102543-628"),
    ('holds baking paper up against a tray to see if there is enough of it', "P07-20240530-102543-449"),
    ('takes a piece of fly paper out of a plant pot', "P07-20240531-101357-312"),
    ('feels inside an espresso machine for a blockage', "P07-20240531-101357-651"),
    ('pulls a strand off a pile of candy floss on a stick', "P01-20240202-171220-191"),
    ('switches on a candy floss machine', "P01-20240202-171220-99", "P01-20240202-171220-173"),
    ('reads the expiry date on a can by tilting it to the light', "P01-20240203-093333-28", "P01-20240203-093333-29"),
    ('waves a hand to clear the steam coming out of an oven', "P01-20240203-152956-4", "P01-20240204-160230-5", "P01-20240204-160230-10"),
    ('blows on a teaspoon of soup before tasting it', "P01-20240203-135502-753"),
    ('turns a meat pie upside down to see if its base is cooked', "P01-20240203-161757-120"),
    ('folds a small stepladder flat', "P01-20240203-184214-81"),
    ('writes the word "biscuits" on a notepad', "P01-20240204-121042-359"),
    ("throws a towel into a washing machine that's hidden behind a cupboard door", "P01-20240204-121042-581"),
    ('counts the cheese straws in a plastic box', "P02-20240211-141313-178"),
    ('crimps the edge of puff pastry so that no cheese gets out', "P02-20240211-115653-191", "P02-20240211-115653-196"),
    ('puts an apple turnover in the fridge', "P02-20240210-100308-119"),
    ('tries to lift a large mixing bowl off a saucepan and finds it stuck', "P02-20240211-115653-7"),
    ('clears a blockage from the drain of a sink', "P02-20240211-111822-1037", "P09-20240622-154652-369", "P09-20240624-165332-310"),
    ('pulls one new sponge out of a bag of sponges', "P02-20240210-122334-108"),
    ('unsticks mushrooms from foil with a spatula', "P02-20240211-182630-472"),
    ('adds apple cider vinegar to a pan of food', "P02-20240209-184316-996"),
    ("pours laundry conditioner into a washing machine's tray", "P03-20240217-152152-44"),
    ('plugs a charger into the back of a vacuum cleaner', "P03-20240218-094452-9"),
    ('stretches apart a string of dough joining two pieces', "P03-20240216-205923-317"),
    ('squeezes a teabag over the sink', "P03-20240218-144430-41"),
    ("finds a tablet already in the dishwasher's tablet tray, left from the last wash", "P03-20240218-202148-183"),
    ('lifts up tea towels in a cupboard to get at the placemats under them', "P03-20240218-140054-84"),
    ('lays a tablecloth on the table', "P03-20240218-094452-407", "P03-20240218-094452-412"),
    ('puts a butterfly-shaped chopstick holder on the table', "P03-20240218-140054-237", "P03-20240218-140054-240"),
    ('digs through a basket of napkins to find a pen', "P04-20240413-142619-283"),
    ('knocks packages onto the floor while pulling out a large ladle', "P04-20240414-173337-74"),
    ('fluffs up cooked rice with a spatula', "P04-20240415-184003-386", "P04-20240415-184003-431"),
    ('closes a drawer with their knee', "P05-20240425-171455-112"),
    ('moves a dog bowl out of the way with their foot', "P05-20240423-170021-324"),
    ('puts a bunch of bananas back on the table', "P05-20240426-085333-142"),
    ('picks up the honey and the Marmite at the same time, one in each hand', "P05-20240424-085204-40"),
    ("adds another thirty seconds to the microwave's timer", "P05-20240426-085333-183", "P05-20240426-091011-12"),
    ('cancels the time left on a microwave', "P05-20240424-085204-36", "P05-20240425-083515-53", "P05-20240426-091011-10"),
    ('takes the whistle off the lid of a pressure cooker', "P06-20240510-121619-168"),
    ("wipes their phone's screen on their T-shirt", "P08-20240614-125650-75", "P08-20240618-163547-74"),
    ("finds that the kettle isn't plugged in, and plugs it in", "P08-20240617-184909-162", "P08-20240617-184909-163"),
    ('brushes teriyaki sauce onto salmon skewers', "P08-20240614-184945-217", "P08-20240614-184945-218", "P08-20240614-184945-220", "P08-20240614-184945-332", "P08-20240614-184945-333"),
    ('moves salmon skewers along on a baking tray to fit in a fourth', "P08-20240614-184945-43"),
    ('digs through chilli peppers to choose one', "P08-20240618-163547-521"),
    ("unties the cord around a chocolate machine's cables", "P09-20240623-153748-84", "P09-20240623-153748-85"),
    ('steps back to switch off the kitchen light', "P09-20240621-093545-1009", "P09-20240621-093545-1010"),
    ('looks through a cupboard and a drawer for a funnel', "P09-20240621-153208-330", "P09-20240621-153208-332", "P09-20240621-153208-333"),
    ('strains the flowers out of a hibiscus drink with a slotted spoon', "P09-20240621-153208-301", "P09-20240621-153208-305"),
    ('mashes a clump of peri-peri seasoning with a tablespoon', "P09-20240624-160737-450"),
]
KEY = lambda t: hashlib.sha1(t.encode()).hexdigest()[:10]  # so that an id doesn't say which recording has the answer


def secs(t):
    h, m, s = t.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True)
    p.add_argument("--narrations", required=True)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    root, labels = Path(a.root), Path(a.root, "annotations")
    files = sorted(root.glob("HD-EPIC/Videos/P*/*.mp4"))
    with ThreadPoolExecutor(12) as pool:
        info = list(pool.map(probe, files))
    md5 = {}
    for f in root.glob("data/md5.txt"):
        md5 = dict(reversed(line.split(None, 1)) for line in f.read_text().splitlines() if line.strip())
        md5 = {k.strip().removeprefix("./"): v for k, v in md5.items()}
    clips, name, day, people = [], {}, Counter(), defaultdict(list)
    for f, (length, audio) in zip(files, info):
        who, date, at = f.stem.split("-")
        day[who] += 1
        c = name[f.stem] = f"hdepic-{who.lower()}-{day[who]:02}"
        people[who].append(c)
        rel = str(f.relative_to(root / "HD-EPIC"))
        clips.append({"id": c, "dataset": "hdepic", "category": "body_worn", "group": f"hdepic-{who.lower()}", "camera": f"glasses {who.lower()}",
                      "video": {"file": f"HD-EPIC/HD-EPIC/{rel}", "url": URL + rel, "md5": md5.get(rel), "bytes": f.stat().st_size, "licence": "CC-BY-NC-4.0"},
                      "part": {"start": 0, "end": round(length, 2)}, "start_utc": f"{date[:4]}-{date[4:6]}-{date[6:]}T{at[:2]}:{at[2:4]}:{at[4:]}Z", "timezone": None, "clock": "nominal", "has_audio": audio})
    out, old = Out("hdepic", clips, a.out), existing(a.out, "hdepic")
    out.ds.collections["hdepic-all"] = sorted(name.values())
    for w, cs in people.items():
        out.ds.collections[f"hdepic-{w.lower()}"] = sorted(cs)
    everyone, home = [{"collection": "hdepic-all"}], lambda c: [{"collection": f"hdepic-{c.split('-')[1]}"}]
    size = out.ds.duration

    def view(c, s, e):
        s = min(s, size(c) - 0.8)
        return {"clip": c, "start": round(max(0, s), 2), "end": round(min(max(e, s + 0.8), size(c)), 2)}

    made, spread = Counter(), Counter()

    def ask(kind, key, type, text, needs, steps, ans, scope, rule="", use=("video",), **q):
        ok = out.add({"id": f"{kind}-{KEY(key)}", "type": type, "category": "body_worn", "question": text, "rule": rule, "scope": scope, "use": list(use),
                      "taxonomy": {"needs": needs, "combine": False, "steps": steps}, **q}, {**ans, "provenance": {"route": "generated", "complete": "source", **ans.get("provenance", {})}})
        made[kind] += ok
        return ok

    def jobs(kind, items, key, part, most):
        for x in sorted(items, key=lambda x: (f"hdepic-{kind}-{KEY(key(x))}" not in old, rng_for(f"{kind} {key(x)}").random())):
            if made[kind] < WANT[kind] and spread[kind, part(x)] < most:
                before = made[kind]
                yield x, rng_for(f"{kind} {key(x)} choices")
                spread[kind, part(x)] += made[kind] - before

    letters = lambda o: dict(zip(LETTERS, o))
    said = {n["unique_narration_id"]: n for n in read_json(a.narrations)}
    by = defaultdict(list)
    for n in said.values():
        by[n["video_id"]].append(n)
    for text, *ids in MOMENTS:
        ids = [i for i in ids if i in said]
        if ids:
            ev = [[view(name[said[i]["video_id"]], said[i]["start_timestamp"], said[i]["end_timestamp"])] for i in ids]
            ask("moment", text, "find_one", f"Find the moment when someone {text}.", ["motion"], ["find"], {"events": ev, "provenance": {"route": "written", "origin": "hdepic-written"}}, everyone, "The someone is whoever is wearing the camera.")
        else:
            print("  no narration for:", text)

    # Ingredients.
    doses, dishes = [], {}
    for rid, r in read_json(labels / "high-level/complete_recipes.json").items():
        dish = re.sub(r"\s+", " ", r["name"]).removesuffix(" Recipe").strip()
        for n, cap in enumerate(r["captures"]):
            one = {}
            for i in cap["ingredients"].values():
                x = {"rid": rid, "dish": dish, "cap": n, "what": i["name"].lower().strip(), "amount": i["amount"], "unit": i["amount_unit"], "times": len(r["captures"])}
                for k in ("weigh", "add"):
                    x[k] = [(name[t["video"]], t["start"], t["end"], t["video"]) for t in i[k] if t["video"] in name and t["end"] > t["start"]]
                one[x["what"]] = x
                doses.append(x)
            dishes[rid, n] = one
    key = lambda x: f"{x['rid']} {x['cap']} {x['what']}"
    clear = lambda x: x["dish"] not in VAGUE and x["times"] == 1
    count = Counter((x["what"], x["rid"][:3]) for x in doses)

    def scale(x):
        """The amount on the scales in grams, if the person says they're weighing. P06's scales show pounds and ounces."""
        try:
            g = float(x["amount"])
        except (TypeError, ValueError):
            return None
        if x["rid"].startswith("P06") or x["unit"] not in ("g", "ml") or g != int(g) or g < 10 or len(x["weigh"]) != 1:
            return None
        c, s, e, v = x["weigh"][0]
        return int(g) if any(re.search(r"\bscales?\b|weigh", n["narration"].lower()) and n["end_timestamp"] > s - 4 and n["start_timestamp"] < e + 4 for n in by[v]) else None

    for x, rng in jobs("weigh", [x for x in doses if scale(x) and clear(x)], key, lambda x: x["rid"][:3], 14):
        g, (c, s, e, _) = scale(x), x["weigh"][0]
        o = [g, *ladder(rng, g)]
        if len(o) == 8 or len(o := [g, *ladder(rng, g, n=6)]) == 6:
            rng.shuffle(o)
            only = count[x["what"], x["rid"][:3]] == 1 and rng.random() < 0.6
            ask("weigh", key(x), "choice", f"The person weighs the {x['what']} for \"{x['dish']}\" on kitchen scales. About how much do they weigh out?", ["image", "text"], ["find", "describe"],
                {"value": LETTERS[o.index(g)], "events": [[view(c, s, e)]], "provenance": {"cue_end": round(s - 4, 2)} if s > 60 and not only else {}}, home(c) if only else [{"clip": c}],
                "The nearest option is right: the scales can differ from it by a few grams. If they weigh more than one lot, give the amount used in the dish.", options=letters([f"{n} g" for n in o]))
    for kind, want in (("add", lambda x: len(x["add"]) == 1), ("addall", lambda x: 2 <= len(x["add"]) <= 6)):
        for x, rng in jobs(kind, [x for x in doses if clear(x) and want(x)], key, lambda x: x["rid"], 2 if kind == "add" else 4):
            ev = [[view(*t[:3])] for t in sorted(x["add"])]
            if any(v["end"] - v["start"] > 90 for v, in ev):  # too loose to say when it goes in
                continue
            big = kind == "add" and rng.random() < 0.6
            ask(kind, key(x), "find_one" if kind == "add" else "find_all", f"Find {'the moment when' if kind == 'add' else 'every time'} the person adds the {x['what']} to the dish \"{x['dish']}\".", ["motion"], ["find"], {"events": ev},
                everyone if big else home(ev[0][0]["clip"]), "Give the time it's added, not when it's fetched, weighed or cut up.")
    # What goes in next, and in what order.
    pairs = []
    for (rid, n), one in dishes.items():
        ev = sorted((t[0], t[1], t[2], x["what"]) for x in one.values() for t in x["add"][:1] if len(x["add"]) == 1)
        pairs += [(rid, n, i, ev) for i in range(len(ev) - 1) if ev[i][0] == ev[i + 1][0] and ev[i + 1][1] >= ev[i][2] + 3]
    for (rid, n, i, ev), rng in jobs("next", pairs, lambda x: f"{x[0]} {x[1]} {x[3][x[2]][3]}", lambda x: x[0], 4):
        x, y = ev[i], ev[i + 1]
        some = [t for w in dishes[rid, n].values() if len(w["add"]) != 1 for t in w["add"] if t[0] == x[0] and x[1] <= t[1] <= y[2]]
        later = sorted({w["what"] for w in dishes[rid, n].values() if w["add"] and w["what"] not in (x[3], y[3])})
        if len(later) >= 3 and not some:
            o = [y[3], *rng.sample(later, min(7, len(later)))]
            rng.shuffle(o)
            ask("next", f"{rid} {n} {x[3]}", "choice", f"In this recording the person adds the {x[3]} to the dish they're making. Which of these goes into the dish next?", ["motion", "image"], ["find", "order", "describe"],
                {"value": LETTERS[o.index(y[3])], "events": [[view(*y[:3])]], "provenance": {"cue_end": round(x[2], 2)}}, [{"clip": x[0]}], options=letters([w[0].upper() + w[1:] for w in o]))
    for (rid, n), rng in jobs("order", [k for k in dishes if k[0]], lambda k: f"{k[0]} {k[1]}", lambda k: k, 1):
        ev = sorted((t[0], t[1], t[2], x["what"]) for x in dishes[rid, n].values() for t in x["add"] if len(x["add"]) == 1)
        far = []
        for t in ev:
            if not far or t[0] != far[-1][0] or t[1] >= far[-1][2] + 3:
                far.append(t)
        if len(far) >= 4 and dishes[rid, n][far[0][3]]["dish"] not in VAGUE:
            four = sorted(rng.sample(far, 4))
            said_as, o = lambda xs: ", then ".join(x[3] for x in xs), [four]
            while len(o) < 8:
                z = rng.sample(four, 4)
                if z not in o:
                    o.append(z)
            rng.shuffle(o)
            ask("order", f"{rid} {n}", "choice", f"In what order do these go into the dish \"{dishes[rid, n][four[0][3]]['dish']}\"?", ["motion", "image"], ["find"] * 4 + ["order"],
                {"value": LETTERS[o.index(four)], "events": [[view(*t[:3])] for t in four], "evidence": "all"}, home(four[0][0]), options=letters([said_as(z)[0].upper() + said_as(z)[1:] for z in o]))
    # Machine beeps, which the sound labels list in full.
    beeps, other = defaultdict(list), defaultdict(list)
    with open(labels / "audio-annotations/HD_EPIC_Sounds.csv", newline="") as f:
        for r in csv.DictReader(f):
            if r["video_id"] in name and r["class"] in ("beep", "click", "background"):
                (beeps if r["class"] == "beep" else other)[name[r["video_id"]]].append((secs(r["start_timestamp"]), secs(r["stop_timestamp"])))
    for c, rng in jobs("beep", list(beeps), lambda c: c, lambda c: c.split("-")[1], 5):
        ev = []
        for s, e in sorted(beeps[c]):
            if ev and s - ev[-1][1] < 3:
                ev[-1][1] = max(e, ev[-1][1])
            else:
                ev.append([s, e])
        if 2 <= len(ev) <= 8:
            ask("beep", c, "find_all", "Find every time a kitchen machine beeps.", ["sound"], ["find"], {"events": [[view(c, s, e)] for s, e in ev]}, [{"clip": c}],
                "Beeps less than 3 seconds apart are one time.", use=("video", "audio"))
    print(dict(made))
    out.save()


if __name__ == "__main__":
    main()
