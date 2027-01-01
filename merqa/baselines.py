"""Simple replies that need no footage. A real system must beat all of them."""
from collections import Counter

from . import transcript
from .score import CANT_TELL, tiles
from .taxonomy import FIND_TYPES, MOMENTS


def _ranges(rs):
    return [{"clip": c, "start": s, "end": e} for c, s, e in rs]


def cant_tell(ds, q):
    if q["type"] == "alert":
        return {"alerts": []}
    return {"ranges": []} if q["type"] in FIND_TYPES else {"answer": CANT_TELL, "ranges": []}


def always(word, number=1):
    def f(ds, q):
        if q["type"] == "yes_no":
            return {"answer": word, "ranges": []}
        if q["type"] == "choice":
            return {"answer": "A", "ranges": []}
        if q["type"] == "choose_all":
            return {"answer": list(q["options"]) if word == "yes" else ["A"], "ranges": []}
        return {"answer": number, "ranges": []} if q["type"] in ("count", "duration", "estimate") else cant_tell(ds, q)
    return f


def commonest(ds, q):
    """The commonest answer to each question type. It looks at the answers, so it's an upper limit."""
    if q["type"] in (*MOMENTS, "transcribe"):
        return cant_tell(ds, q)
    if q["type"] == "choose_all":
        return {"answer": list(q["options"]), "ranges": []}
    if not hasattr(ds, "_common"):
        ds._common = {}
        for t in {x["type"] for x in ds.questions.values()}:
            c = Counter(str(ds.answers[i].get("value")) for i, x in ds.questions.items() if x["type"] == t)
            ds._common[t] = c.most_common(1)[0][0]
    return {"answer": ds._common[q["type"]], "ranges": []}


def tiling(ds, q):
    if q["type"] == "alert":
        return {"alerts": [{"clip": c, "at": s, "raised": s} for c, s, _ in tiles(ds.scope(q))]}
    if q["type"] == "transcribe":
        return cant_tell(ds, q)
    base = {} if q["type"] in FIND_TYPES else {"answer": list(q["options"])} if q["type"] == "choose_all" else {"answer": "yes" if q["type"] == "yes_no" else "A" if q["type"] == "choice" else 1}
    return {**base, "ranges": _ranges(tiles(ds.scope(q)))}


def whole_scope(ds, q):
    return tiling(ds, q) if q["type"] == "alert" else {**tiling(ds, q), "ranges": _ranges(ds.scope(q))}


def perfect(ds, q):
    """The right answers. Used to test the scorer."""
    a = ds.answers[q["id"]]
    if q["type"] == "alert":
        first = [min(e, key=lambda v: (ds.clock(v["clip"]) or 0) + v.get("met", v["start"])) for e in a["events"]]
        return {"alerts": [{"clip": v["clip"], "at": v.get("met", v["start"]), "raised": v.get("met", v["start"])} for v in first]}
    out = {"ranges": [v for e in a.get("events", []) for v in e]}
    if q["type"] in ("find_first", "find_last") and out["ranges"]:
        from .score import target, views
        out["ranges"] = _ranges(target(ds, q["type"], [views(e) for e in a["events"]])[:1])
    if q["type"] not in FIND_TYPES:
        out["answer"] = transcript.text(a["value"]) if q["type"] == "transcribe" else a["value"]
    return out


BASELINES = {"cant-tell": cant_tell, "always-yes": always("yes"), "always-no": always("no"), "always-2": always("no", 2),  # 2 is the commonest count
            
             "commonest": commonest, "tiling": tiling, "whole-scope": whole_scope, "perfect": perfect}


def run(name, ds):
    return [{"id": i, **BASELINES[name](ds, q)} for i, q in ds.questions.items()]
