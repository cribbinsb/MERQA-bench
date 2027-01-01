"""Reject bad questions, answers and replies before anything is scored."""
import re
from collections import defaultdict
from datetime import datetime

from . import picture, sequence, table, transcript, words
from .score import CANT_TELL, DIDNT_HAPPEN, clean_reply, length, overlap, tiling_score, views
from .taxonomy import CATEGORIES, LEVELS, MAX_HOURS, MOMENTS, NEEDS, OWN_TRACK, STEPS, TYPES, UNITS, place

LETTERS = "ABCDEFGH"  # a choice question uses the first four to eight
MAX_TILING = 0.3
CLIP_KEYS = {"id", "dataset", "category", "group", "camera", "video", "audio", "microphones", "part",
             "start_utc", "timezone", "clock", "sync_error", "sync", "has_audio", "gaps", "warning"}
QUESTION_KEYS = {"id", "type", "category", "question", "picture", "table", "rule", "merge_gap", "scope", "use", "now", "options",
                 "taxonomy", "time_limit", "nest", "sequence", "unit", "level"}
ANSWER_KEYS = {"id", "group", "events", "ignore", "value", "evidence", "checking", "pair_id", "provenance", "picture_from", "in_words",
               "accept", "reject", "within", "ordered"}
MARKING = {"find_one": {"within"}, "duration": {"within"}, "short_answer": {"accept", "reject"}, "list": {"accept", "reject", "ordered"}}  # what only these types have
NEEDS_COMPLETE = {"find_all", "find_first", "find_last", "count", "estimate", "choose_all", "alert", "transcribe"}  # and questions that ask for rows of a table
COMPLETE = ("source", "watched")  # who says the labels are complete


def check_clip(c):
    e = [f"unknown field {k}" for k in set(c) - CLIP_KEYS]
    for k in ("dataset", "group", "part"):
        if not c.get(k):
            e.append(f"missing {k}")
    if not c.get("video") and not c.get("audio"):
        e.append("needs video or audio")
    if (c.get("category") == "audio_only") != (not c.get("video")):
        e.append("audio_only is for clips with no video, and only those")
    if c.get("category") not in CATEGORIES:
        e.append(f"bad category {c.get('category')}")
    if not isinstance(c.get("has_audio"), bool):
        e.append("has_audio must be true or false")
    if c.get("start_utc") and not c["start_utc"].endswith("Z"):
        e.append("start_utc must be in UTC and end in Z")
    if c.get("start_utc") and c.get("clock") not in ("real", "nominal"):
        e.append("clock must be real, or nominal if the true date or time zone isn't known")
    if c.get("part") and not 0 <= c["part"]["start"] < c["part"]["end"]:
        e.append("part must have start before end")
    if not (c.get("video") or c.get("audio") or {}).get("licence"):
        e.append("missing licence")
    return e


def check_question(ds, q):
    e = [f"unknown field {k}" for k in set(q) - QUESTION_KEYS]
    if q.get("type") not in TYPES:
        return e + [f"bad type {q.get('type')}"]
    if q.get("category") not in CATEGORIES:
        e.append(f"bad category {q.get('category')}")
    if not str(q.get("question", "")).strip():
        e.append("missing question")
    if q["type"] != "choice" and not str(q.get("rule", "")).strip():
        e.append("missing rule")
    t = q.get("taxonomy") or {}
    if not t.get("needs") or set(t["needs"]) - set(NEEDS):
        e.append("bad taxonomy needs")
    if not t.get("steps") or set(t["steps"]) - set(STEPS):
        e.append("bad taxonomy steps")
    if not isinstance(t.get("combine"), bool):
        e.append("taxonomy combine must be true or false")
    if q["type"] in ("choice", "choose_all"):
        o = q.get("options") or {}
        if len(o) < 4 or list(o) != list(LETTERS[:len(o)]):
            e.append(f"{q['type']} needs four to eight options, lettered from A")
        elif len({str(v).strip().casefold() for v in o.values()}) < len(o):
            e.append("options repeat")
    elif q.get("options"):
        e.append("only choice and choose_all questions have options")
    if (q.get("unit") in UNITS) != (q["type"] == "duration") or q.get("unit") and q["unit"] not in q["rule"]:
        e.append("a duration, and nothing else, needs a unit, and its rule must name it")
    if "level" in q and q["level"] not in LEVELS:
        e.append(f"bad level {q['level']}")
    use = q.get("use") or []
    if not use or set(use) - {"video", "audio"}:
        e.append("use must list video, audio or both")
    if not q.get("scope"):
        return e + ["empty scope"]
    try:
        scope = ds.scope(q)
    except KeyError as x:
        return e + [f"unknown clip or collection {x}"]
    parts = defaultdict(list)
    for c, s, t1 in scope:
        if not 0 <= s < t1 <= ds.duration(c) + 0.01:
            e.append(f"scope outside clip {c}")
        parts[c].append((c, s, t1))
    if any(overlap(a, b) for v in parts.values() for i, a in enumerate(v) for b in v[:i]):
        e.append("scope lists the same footage twice")
    if e:
        return e
    if "picture" in q and (bad := picture.problem(ds, q, scope)):
        e.append(bad)
    if q["type"] in OWN_TRACK and (q.get("sequence") or q.get("level")):
        e.append(f"{q['type']} can't be part of a sequence or a level")
    if q["type"] == "transcribe" and len(scope) != 1:
        e.append("a transcription covers one part of one clip")
    if "sequence" in q and (bad := sequence.problem(q["sequence"])):
        e.append(bad)
    if "table" in q and (bad := table.problem(q["table"])):
        e.append(bad)
    if "picture" in q and "video" not in use:
        e.append("has a picture, but video is not in use")
    if sum(map(length, scope)) > MAX_HOURS * 3600:
        e.append(f"scope is over {MAX_HOURS} hours")
    if set(t["needs"]) & {"speech", "sound"}:
        if "audio" not in use:
            e.append("needs sound, but audio is not in use")
        if not any(ds.clips[c]["has_audio"] for c, _, _ in scope):
            e.append("needs sound, but no clip in scope has any")
    if "video" in use and not any(ds.clips[c].get("video") for c, _, _ in scope):
        e.append("video is in use, but no clip in scope has any")
    if set(t["needs"]) & {"image", "motion", "text"} and "video" not in use:
        e.append("needs picture, but video is not in use")
    if t["combine"] and place(ds, q)["n_devices"] < 2:
        e.append("combine needs at least two devices")
    return e


def check_answer(ds, q, a, tiling=True):
    e = [f"unknown field {k}" for k in set(a) - ANSWER_KEYS]
    kind, scope = q["type"], ds.scope(q)
    if "picture_from" in a and "hidden" not in q.get("picture", {}):
        e.append("picture_from is only for a question whose picture hides where it's from")
    if not a.get("group"):
        e.append("missing group")
    if not a.get("checking"):
        e.append("missing checking level")
    try:
        events, ignore = [views(x) for x in a.get("events", [])], views(a.get("ignore", []))
    except (KeyError, TypeError, ValueError):
        return e + ["events must be lists of clip, start and end"]
    inside = defaultdict(list)
    for s in scope:
        inside[s[0]].append(s)
    for ev in events:
        if not ev:
            e.append("empty event")
        for v in ev:
            if length(v) < 0.5:
                e.append(f"event shorter than 0.5 seconds: {v}")
            if not any(s[1] - 0.01 <= v[1] and v[2] <= s[2] + 0.01 for s in inside[v[0]]):
                e.append(f"event outside scope: {v}")
            if any(overlap(v, i) > 0 for i in ignore):
                e.append(f"ignore range overlaps an event: {v}")
    value = a.get("value")
    if kind in MOMENTS:
        if value is not None:
            e.append("find questions and alerts have no value")
        e += check_met(kind, a)
        e += check_marking(kind, a)
        if kind == "find_one" and not events and a.get("provenance", {}).get("complete") not in COMPLETE:
            e.append("find_one needs an event, or complete labels that show it never happens")
    elif value is None:
        e.append("missing value")
    elif kind == "transcribe":
        e += check_marking(kind, a) + check_transcript(value)
    elif value not in (CANT_TELL, DIDNT_HAPPEN):
        e += check_rows(q, a) if table.asks_rows(q) else check_marking(kind, a)
        if kind == "yes_no" and value not in ("yes", "no"):
            e.append("value must be yes, no or cant_tell")
        if kind == "choice" and value not in q["options"]:
            e.append("value must be the letter of an option, or cant_tell")
        if kind == "choose_all" and (not isinstance(value, list) or value != sorted(set(value)) or not set(value) < set(q["options"]) or not value):
            e.append("value must list the letters of some of the options, but not all, in order")
        if kind == "count" and (not isinstance(value, int) or isinstance(value, bool) or value < 0):
            e.append("value must be a whole number")
        if kind == "count" and events and value != len(events) and a.get("evidence") != "any":  # with "any", they only say where to look
            e.append(f"count is {value}, but {len(events)} events are listed")
        if kind == "estimate" and (not isinstance(value, int) or isinstance(value, bool) or value < 20):
            e.append("an estimate needs a whole number of at least 20; use count for fewer")
        if kind == "read_text" and not any(c.isalnum() for c in str(value)):
            e.append("value must be text")
    complete = a.get("provenance", {}).get("complete")
    if (kind in NEEDS_COMPLETE or table.asks_rows(q) or value in ("no", CANT_TELL, DIDNT_HAPPEN)) and complete not in COMPLETE:
        e.append("needs complete labels")
    if kind in ("find_first", "find_last") and events and not e:
        e += check_order(ds, kind, events, ignore)
    if kind == "find_all" and events and tiling and not e:
        t = tiling_score(scope, events, ignore)
        if t > MAX_TILING:
            e.append(f"tiling scores {t:.2f}, over {MAX_TILING}")
    return e


def check_marking(kind, a):
    """What a type marked against a margin or a list of wordings needs. The answer we show must itself be marked right."""
    e = [f"{k} is not for {kind} questions" for k in sorted(set().union(*MARKING.values()) - MARKING.get(kind, set())) if k in a]
    value, text = a.get("value"), lambda x: isinstance(x, list) and x and all(isinstance(s, str) and s.strip() for s in x)
    if kind == "find_one" and "within" in a and (not isinstance(a["within"], (int, float)) or not 0 < a["within"] <= 30):
        e.append("the margin for a moment must be up to 30 seconds")
    if kind == "duration":
        if any(not isinstance(x, (int, float)) or isinstance(x, bool) or x <= 0 for x in (value, a.get("within"))) or a["within"] > value / 2:
            e.append("a duration needs a number, and a margin of at most half of it")
    elif kind in ("short_answer", "list"):
        if not all(map(text, a.get("accept") or [None])) if kind == "list" else not text(a.get("accept")):
            e.append("needs its accepted wordings")
        elif "reject" in a and not text(a["reject"]):
            e.append("rejected wordings must be a list of text")
        elif kind == "short_answer" and not words.matches(value, a["accept"], a.get("reject", ())):
            e.append("its own answer isn't one of the accepted wordings")
        elif kind == "list" and (not text(value) or not isinstance(a.get("ordered"), bool) or not words.list_matches(value, a["accept"], a["ordered"], a.get("reject", ()))):
            e.append("needs a list of items that its own accepted wordings match, and ordered as true or false")
    return e


def check_rows(q, a):
    v = a["value"]
    e = ["row numbers need no accepted wordings or order"] if {"accept", "reject", "ordered"} & set(a) else []
    if not isinstance(v, list) or not v or any(type(x) is not int for x in v) or v != sorted(set(v)) or not 1 <= v[0] <= v[-1] <= len(q["table"]["rows"]):
        e.append("value must list numbers of rows in the table, in order")
    return e


def check_transcript(value):
    """A text, or a list of turns by at least two speakers. Nothing in it may look like one of the dataset's own marks."""
    if isinstance(value, list):
        if not all(isinstance(t, dict) and set(t) == {"speaker", "text"} and all(isinstance(x, str) and x.strip() for x in t.values()) for t in value):
            return ["each turn needs a speaker and a text"]
        if not 2 <= len({t["speaker"] for t in value}) <= 12:
            return ["a transcript by speaker needs two to twelve speakers"]
    elif not isinstance(value, str):
        return ["value must be a text, or a list of turns"]
    if re.search(r"[<>\[\]*]", transcript.text(value)):
        return ["the transcript has marks in it that aren't words"]
    if not transcript.mark(value, "")[1]:
        return ["the transcript has no words"]
    return ["its own answer isn't marked right"] if transcript.mark(value, transcript.text(value))[0] else []


def check_met(kind, a):
    """When a rule was met, on a view of an alert's event. If it isn't given, it was as the event started."""
    vs = [v for ev in a.get("events", []) for v in ev if "met" in v]
    if vs and kind != "alert":
        return ["only alerts say when a rule was met"]
    return ["a rule must be met during its event"] if any(not v["start"] <= v["met"] <= v["end"] for v in vs) else []


def check_order(ds, kind, events, ignore):
    clips = {v[0] for ev in events for v in ev} | {i[0] for i in ignore}
    together = {(ds.clips[c].get("sync"), ds.clips[c]["part"]["start"]) for c in clips}  # cameras that started together need no clock
    if len(clips) > 1 and any(ds.clock(c) is None for c in clips) and (len(together) > 1 or None in {s for s, _ in together}):
        return ["first or last across clips needs wall-clock times, or cameras that started together"]
    zero = {c: ds.clock(c) or 0 if len(clips) > 1 else 0 for c in clips}
    err = max(ds.clips[c].get("sync_error") or 0 for c in clips) if len(clips) > 1 else 0
    at = sorted(min(zero[v[0]] + v[1] for v in ev) for ev in events)
    margin = max(1.0, 2 * err)
    if len(at) > 1 and (at[1] - at[0] if kind == "find_first" else at[-1] - at[-2]) < margin:
        return ["the first or last event is too close to the next to be sure"]
    for i in ignore:
        s = zero[i[0]] + i[1]
        if (s < at[0] + margin if kind == "find_first" else s > at[-1] - margin):
            return ["an unclear moment could change which event is first or last"]
    return []


PRIVATE = re.compile(r"[\w.+-]+@[\w-]+\.\w+|\b\d{3}[-. ]\d{3}[-. ]\d{4}\b|date of birth|home address", re.I)


def check_layout(ds, name, v):
    """A layout has every camera of its dataset once, and only names areas it describes."""
    have, cams = {c.get("camera") for c in ds.clips.values() if c["dataset"] == name}, [c["camera"] for c in v["cameras"]]
    e = [f"camera {c} is listed twice" for c in set(cams) if cams.count(c) > 1] + [f"no camera {c} in the clips" for c in set(cams) - have] + [f"camera {c} is missing" for c in have - set(cams)]
    for c in v["cameras"]:
        e += [f"camera {c['camera']} sees {x}, which isn't described" for x in c.get("sees", []) if x not in v["areas"]]
        if not 0 <= c.get("heading", 0) < 360:
            e.append(f"camera {c['camera']} has a bad heading")
    return e


def check_dates(ds, name):
    """In a mix with made-up dates, every recording has a time, and is over when the question is asked."""
    if name not in ds.collections:
        return ["dates for an unknown collection"]
    now = [datetime.fromisoformat(q["now"]).timestamp() for q in ds.questions.values() if q.get("now") and {"collection": name} in q["scope"]]
    starts, spans = ds.dates[name]["starts"], ds.scope({"scope": [{"collection": name}]})
    e = [f"{c} has no start" for c, _, _ in spans if not starts.get(c) and not ds.clips[c].get("start_utc")]
    return e + [f"{c} is from after the question is asked" for c, _, end in spans if now and starts.get(c) and datetime.fromisoformat(starts[c]).timestamp() + end > min(now) + 0.1]


def check_dataset(ds, tier="development", tiling=True):
    """All problems, as a list of (id, message)."""
    out = [(c["id"], m) for c in ds.clips.values() for m in check_clip(c)]
    out += [(n, m) for n in ds.dates for m in check_dates(ds, n)]
    out += [(f"{n} cameras", m) for n, v in ds.layouts.items() for m in check_layout(ds, n, v)]
    pairs, words = defaultdict(list), {}
    for qid, q in ds.questions.items():
        found = check_question(ds, q)
        a = ds.answers.get(qid)
        if a is None:
            found.append("no answer")
        elif not found:
            found += check_answer(ds, q, a, tiling)
            if a.get("pair_id"):
                pairs[a["pair_id"]].append(qid)
        if PRIVATE.search(q.get("question", "")):
            found.append("may ask for or contain private details")
        key = (q["question"], str(q["scope"]), str(q.get("options")), str(q.get("picture")), str(q.get("table")), str(q.get("sequence")))
        if key in words:
            found.append(f"same as {words[key]}")
        words.setdefault(key, qid)
        out += [(qid, m) for m in found]
    out += sequence.problems(ds)  # under the sequence's id, so that an importer can check its parts one by one
    out += [(a, "answer has no question") for a in ds.answers if a not in ds.questions]
    if tier == "heldout":
        out += [(q, "both halves of a pair are in held-out") for v in pairs.values() if len(v) > 1 for q in v]
    return out


def check_replies(ds, replies):
    out, seen = [], set()
    for n, r in enumerate(replies):
        qid = r.get("id") if isinstance(r, dict) else None
        if not isinstance(qid, str) or qid not in ds.questions:
            out.append((str(qid or f"line {n + 1}"), "unknown question"))
            continue
        if qid in seen:
            out.append((qid, "answered twice; the last one counts"))
        seen.add(qid)
        if clean_reply(ds.questions[qid], r) is None:
            out.append((qid, "invalid or late reply; scores 0"))
        else:
            clips = {c for c, _, _ in ds.scope(ds.questions[qid])}
            if any(x["clip"] not in clips for x in [*(r.get("ranges") or []), *(r.get("alerts") or [])]):
                out.append((qid, "has ranges or alerts outside the scope; they count as wrong"))
    return out + [(q, "no reply; scores 0") for q in ds.questions if q not in seen]
