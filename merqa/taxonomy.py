"""Work out a question's place on each axis, and which questions a system can take."""

NEEDS = ("image", "motion", "text", "speech", "sound")
STEPS = ("find", "describe", "count", "order", "compare", "follow")
SEEN, HEARD = {"image", "motion", "text"}, {"speech", "sound"}
CATEGORIES = ("cctv", "indoor", "body_worn", "vehicle", "drone", "general", "film", "audio_only")
APART = ("audio_only",)  # shown on its own, and left out of the MERQA score
TYPES = ("find_all", "find_first", "find_last", "find_one", "count", "yes_no", "choice", "read_text", "duration", "short_answer", "list", "estimate", "choose_all", "alert", "transcribe")
FIND_TYPES = TYPES[:4]
OWN_TRACK = ("alert", "transcribe")  # scored by themselves, and in no other number
MOMENTS = (*FIND_TYPES, "alert")  # what's answered with moments, and has no value
ASKED_WITH = ("text", "text_and_picture", "text_and_table")  # what the question itself is made of, not what the footage has to show. A sound or a video clip would be added here
AXES = {
    "devices": ("single", "search_many", "combine"),
    "understanding": ("still_image", "action", "reading", "speech", "sound", "sound_and_picture"),
    "reasoning": ("search", "detail", "combine_facts", "multi_step"),
    "haystack": ("tiny", "small", "medium", "large", "huge"),
    "asked_with": ASKED_WITH,
}
VERIFICATION = ("passed", "passed_model", "evidence_person", "evidence_model", "flagged", "doubted", "outdated", "unreviewed")  # worked out from the reviews of a question's present version; see history.py
AXES["verification"] = VERIFICATION
FORMATS = {"moments": FIND_TYPES, "options": ("choice", "yes_no", "choose_all"), "exact": ("count", "duration", "estimate", "read_text", "short_answer", "list"), "separate": OWN_TRACK}
ANSWERS = ("ordinary", "cant_tell", "nothing")
UNITS = ("seconds", "minutes", "hours")  # what a duration is given in
LEVELS = ("hard",)  # a set that's scored and reported by itself. Everything else has no level
MAX_HOURS = 1000


def understanding(needs):
    n = set(needs)
    if n & SEEN and n & HEARD:
        return "sound_and_picture"
    for need, name in (("text", "reading"), ("motion", "action"), ("image", "still_image"),
                       ("speech", "speech"), ("sound", "sound")):
        if need in n:
            return name
    raise ValueError("needs is empty")


def reasoning(steps):
    finds = steps.count("find")
    if "follow" in steps or finds >= 3:
        return "multi_step"
    if {"count", "order", "compare"} & set(steps) or finds == 2:
        return "combine_facts"
    return "detail" if "describe" in steps else "search"


def haystack(hours):
    for name, limit in (("tiny", 5 / 60), ("small", 1), ("medium", 10), ("large", 100)):
        if hours < limit:
            return name
    return "huge"


def asked_with(question):
    return "text_and_picture" if question.get("picture") else "text_and_table" if question.get("table") else "text"


def answer_format(kind):
    """What sort of reply a question type asks for."""
    return next(f for f, types in FORMATS.items() if kind in types)


def answer_kind(question, answer):
    """Whether there's something to find. It gives the answer away, so it's only for score files and sites that show the answers, and place() leaves it out."""
    value = answer.get("value")
    if value == "cant_tell":
        return "cant_tell"
    return "nothing" if value == "didnt_happen" or question["type"] in MOMENTS and not answer.get("events") else "ordinary"


def needs(question):
    """What a question needs, for filters and groups. Motion includes what one frame shows, so image isn't counted beside it."""
    n = question["taxonomy"]["needs"]
    return [x for x in n if x != "image" or "motion" not in n]


def device(clip):
    """A camera and its own microphone are one device."""
    return clip["dataset"], clip.get("camera") or clip["id"]


def place(ds, question):
    """All derived values for one question."""
    t, scope = question["taxonomy"], ds.scope(question)
    hours = sum(e - s for _, s, e in scope) / 3600
    similar = sum(e - s for c, s, e in scope if ds.clips[c]["category"] == question["category"]) / 3600
    left = ds.answers.get(question["id"], {}).get("provenance", {}).get("left_hours", hours)  # a question that first says where to look leaves less to search
    n = len({device(ds.clips[c]) for c, _, _ in scope})
    v = ds.verification.get(question["id"], {"status": "unreviewed", "version": None, "issues": 0, "checks": []})
    return {
        "category": question["category"],
        "type": question["type"],
        "format": answer_format(question["type"]),
        "devices": "combine" if t["combine"] else "single" if n == 1 else "search_many",
        "understanding": understanding(t["needs"]),
        "reasoning": reasoning(t["steps"]),
        "haystack": haystack(hours),
        "asked_with": asked_with(question),
        "verification": v["status"],
        "version": v["version"],
        "open_issues": v["issues"],
        "checks": v["checks"],
        "hours": hours,
        "similar_hours": similar,
        "similar_haystack": haystack(similar),
        "left_hours": left,
        "left_to_search": haystack(left),
        "n_devices": n,
    }


PROFILES = {
    "everything": {},
    "vision-only": {"needs": ["image", "motion", "text"]},
    "audio-only": {"needs": ["speech", "sound"], "pictures": False},
    "single-camera": {"max_devices": 1, "combine_devices": False},
    "small-haystack": {"max_haystack_hours": 1},
    "search-only": {"question_types": list(FIND_TYPES)},
}
PROFILE_KEYS = {"system", "needs", "combine_devices", "max_devices", "max_haystack_hours", "question_types", "trained_on", "camera_layout", "pictures", "tables"}


def supported(profile, question, placed):
    """True if a system with this declaration supports everything the question requires."""
    unknown = set(profile) - PROFILE_KEYS
    if unknown:
        raise ValueError(f"unknown capability fields: {sorted(unknown)}")
    t = question["taxonomy"]
    return (
        set(t["needs"]) <= set(profile.get("needs", NEEDS))
        and (profile.get("pictures", True) or not question.get("picture"))
        and (profile.get("tables", True) or not question.get("table"))
        and (profile.get("combine_devices", True) or not t["combine"])
        and placed["n_devices"] <= profile.get("max_devices", float("inf"))
        and placed["hours"] <= profile.get("max_haystack_hours", float("inf"))
        and question["type"] in profile.get("question_types", TYPES)
    )
