"""Command line. Run `merqa <command> --help` for details."""
import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from . import audit, baselines, check, convert, explore, fetch, hide, history, join, pack, picture, repair, report, review, sequence, spotcheck, suspects, table, verify
from .data import Dataset, read_json, write_json
from .score import alone, compare, score_all
from .taxonomy import AXES, OWN_TRACK, PROFILES, place, supported


def load(a, answers=True, every=None):
    """One question from each family, unless every copy is asked for."""
    ds = history.History(Path(a.sources).parent).mark(Dataset.load(a.questions, a.sources))
    if not (a.every_copy if every is None else every):
        hide.one_each(ds, checked=bool(getattr(a, "verified", None)))
    if getattr(a, "verified", None):
        ok = ("passed",) if a.verified == "person" else ("passed", "passed_model")
        ds.questions = {i: q for i, q in ds.questions.items() if ds.verification[i]["status"] in ok}
        ds.answers = {i: x for i, x in ds.answers.items() if i in ds.questions}
        sequence.drop_broken(ds)
        if not ds.questions:
            raise SystemExit("No questions have been verified yet")
    if not answers:
        ds.answers = {}
    if not ds.questions:
        raise SystemExit(f"No questions in {a.questions}. The candidates are in data/candidates: add --questions data/candidates")
    return ds


def profile(value):
    if not value:
        return {}
    if value in PROFILES:
        return {"system": value, **PROFILES[value]}
    try:
        return read_json(value)
    except (OSError, json.JSONDecodeError):
        raise SystemExit(f"--profile must be one of {', '.join(PROFILES)}, or a JSON file")


def cmd_check(a):
    ds = load(a, every=True)
    bad = check.check_dataset(ds, a.tier)
    for i, m in bad[:50]:
        print(f"{i}: {m}")
    todo = [x for p in Path(a.questions).rglob("attention.json") for x in read_json(p)]
    for x in todo[:50]:
        print(f"{x['id']}: {x['problem']}")
    h = history.History(Path(a.sources).parent)
    lost = (h.problems(ds) if h.log else []) + [(f, "has lost or changed something since the last commit, but it should only grow") for f in history.shrunk(h.data)]
    for i, m in lost[:50]:
        print(f"{i}: {m}")
    n = len(sequence.groups(ds))
    print(f"{len(ds.questions)} questions{f', counting each part of {n} sequences' if n else ''}, {len(bad)} problems, {len(todo)} fixes that need another look, {len(lost)} problems with histories. Labels version {ds.labels()}")
    return bool(bad or todo or lost)


def cmd_history(a):
    """One question's origin, versions and reviews, or a count of them all."""
    ds, h = load(a, every=True), history.History(Path(a.sources).parent)
    if not a.id:
        for title, c in (("Reviews", Counter(h.status(i) for i in ds.questions)), ("Versions", Counter(f"version {h.version(i)}" for i in ds.questions)),
                         ("Wrote the question", Counter(h.origin(x).get("wrote", "not recorded") for x in ds.answers.values()))):
            print(f"{title}:\n" + "\n".join(f"  {n:5} {k}" for k, n in c.most_common()))
        print(f"{sum(map(h.retired, h.log))} questions retired")
        hide.one_each(ds, checked=True)
        print(f"Leaving out copies, {len(ds.questions)} questions:\n" + "\n".join(f"  {n:5} {k}" for k, n in Counter(h.status(i) for i in ds.questions).most_common()))
        return
    i = hide.Codes(ds).back.get(a.id, a.id)
    if i not in h.log:
        raise SystemExit(f"No question called {a.id}")
    if a.version:
        if (i, a.version) not in h.records:
            raise SystemExit(f"{i} has no version {a.version}")
        print(json.dumps(h.at(i, a.version), indent=1, ensure_ascii=False))
        return
    if i in ds.questions:
        print(f"{i}, version {h.version(i)}, {h.status(i)}" + "".join(f"\n  {c['verdict']}: version {c['version']}, by {c['by']} ({c['kind']}){' for part of it' if c['part'] else ''}" for c in h.verified(i)["checks"]) + f"\n{ds.questions[i]['question']}\n")
        for k, v in h.origin(ds.answers[i]).items():
            print(f"{k}: {v}")
    print("\nChanges")
    for x in h.log[i]:
        print(f"  version {x['version']}, {x['date']}, {x['change']} by {x['by']}: {x['why']}" + "".join(f"\n    {k} was {json.dumps(v, ensure_ascii=False)}" for k, v in x.get("was", {}).items()))
    for x in h.issues(i):
        print(f"\nIssue {x['issue']}, {x.get('outcome') or 'open'}\n  version {x['version']}, {x['date']}, by {x['by']} ({x['kind']}): {x['note']}" + (f"\n  settled by {x['settled']['by']} ({x['settled']['kind']}): {x['settled']['note']}" if x.get("settled") else ""))
    print("\nReviews" if h.reviews.get(i) else "\nNobody has reviewed it")
    for r in h.reviews.get(i, []):
        print(f"  version {r['version']}, {r['date']}, {r['verdict']}{' (part of it)' if r.get('part') else ''}, by {r['by']} ({r['kind']}, saw {r['saw']}): {r.get('note') or ''}")


def cmd_record(a):
    ds, h = load(a, every=True), history.History(Path(a.sources).parent)
    todo = h.pending(ds)
    c = Counter(x[1] for x in todo)
    print(", ".join(f"{n} {k}" for k, n in c.items()) or "Nothing has changed")
    if not a.dry_run and todo:
        h.record(ds, a.who, a.why)


def cmd_audit(a):
    """Run the automatic checks and save the doubts they raise."""
    ds, h = load(a, every=True), history.History(Path(a.sources).parent)
    new = audit.run(ds, h)
    for name, i, note in new:
        if not a.dry_run:
            h.add_issue(i, note, audit.verifier(h, name))
    print(f"{len(new)} new issues" + "".join(f"\n  {n:4} {k}" for k, n in Counter(x[0] for x in new).items()))


def checker(a, h):
    """The verifier's id, from --verifier, or from --who for a person."""
    if bool(a.verifier) == bool(a.who):
        raise SystemExit("Give --who for a person, or --verifier for anything else, not both")
    if a.verifier and a.verifier not in h.verifiers:
        raise SystemExit(f"No verifier called {a.verifier}. List it first with merqa verifier")
    return a.verifier or h.person(a.who)


def cmd_verifier(a):
    """List the verifiers, or add one."""
    h = history.History(Path(a.sources).parent)
    if a.name:
        try:
            print(h.add_verifier(a.kind, a.name, a.saw, a.method, Path(a.prompt).read_text() if a.prompt else None, limits=a.limits, agree=a.agree, settings=a.settings, no_prompt=a.no_prompt))
        except ValueError as e:
            raise SystemExit(str(e))
        return
    n = Counter(r["verifier"] for v in h.reviews.values() for r in v)
    m = Counter(r["verifier"] for v in h.raised.values() for r in v)
    for v in h.listed:
        print(f"{v['id']}  ({v['kind']}, saw {v['saw']})  {n[v['id']]} reviews, {m[v['id']]} on issues\n  {v['method']}" + (f"\n  Limits: {v['limits']}" if v.get("limits") else "") + (f"\n  Prompt: data/prompts/{v['prompt']}.md" if v.get("prompt") else ""))


def cmd_issue(a):
    """Log a possible problem with a question, or settle one."""
    ds, h = load(a, every=True), history.History(Path(a.sources).parent)
    i = hide.Codes(ds).back.get(a.id, a.id)
    try:
        by = checker(a, h)
        x = h.settle(a.id, a.outcome, a.note, by) if a.outcome else h.add_issue(i, a.note, by)
    except ValueError as e:
        raise SystemExit(str(e))
    print(f"Issue {x['issue']} on {x['question']}, version {x['version']}: {x.get('outcome') or 'open'}")


def cmd_issues(a):
    """List open issues, or write them for a checker to work through."""
    ds, h = load(a, every=True), history.History(Path(a.sources).parent)
    rows = [{"id": i, "version": h.version(i), "question": ds.questions[i]["question"], "issues": v} for i in ds.questions if (v := [x for x in h.issues(i) if not x.get("outcome")])]
    if a.out:
        write_json(a.out, rows)
    else:
        for r in rows[:200]:
            print(f"{r['id']}, version {r['version']}: {r['question']}" + "".join(f"\n  {x['issue']}  {x['by']}, about version {x['version']}: {x['note']}" for x in r["issues"]))
    print(f"{sum(len(r['issues']) for r in rows)} open issues on {len(rows)} questions" + (f", written to {a.out}" if a.out else ""))


def cmd_verify(a):
    """Prepare blind checks for an outside checker, or mark its replies."""
    ds, h = load(a, every=True), history.History(Path(a.sources).parent)
    if a.replies:
        verify.grade(ds, h, a.key, a.replies, a.models or [], a.agent, a.dry_run, a.leave_out and read_json(a.leave_out) or ())
    else:
        if not a.out:
            raise SystemExit("give --out to prepare packets, or --replies to mark them")
        verify.GPU = a.gpu
        if a.media:
            join.place(ds, a.media)
        verify.prepare(ds, h, a.out, a.key, a.media, a.originals, a.limit, a.per_batch, a.only or (), a.seed, a.again, a.jobs, a.ids and read_json(a.ids), earlier=a.earlier)


def cmd_repair(a):
    """Prepare questions with open issues for a model to repair, or look at and apply its repairs."""
    ds, h = load(a, every=True), history.History(Path(a.sources).parent)
    if a.replies:
        repair.finish(ds, h, a.key, a.replies, a.model or sys.exit("--model must give the exact model"), a.agent, a.apply)
    else:
        if not a.out:
            raise SystemExit("give --out to prepare packets, or --replies to look at repairs")
        if a.media:
            join.place(ds, a.media)
        repair.prepare(ds, h, a.out, a.key, a.media, a.originals, a.limit, a.per_batch, a.only or (), a.jobs)


def cmd_reviewed(a):
    """Add a reviewer's verdicts. All of them are checked before any is saved."""
    ds, h = load(a, every=True), history.History(Path(a.sources).parent)
    back, rows, settle, by = hide.Codes(ds).back, [], [], checker(a, h)
    for n, r in enumerate(read_json(a.verdicts), 1):
        i = back.get(r.get("id"), r.get("id"))
        day = r.get("date") or a.date or date.today().isoformat()
        rows.append({"question": i, "version": r.get("version") or h.version(i, day), "date": day, "verifier": by, "verdict": r.get("verdict"),
                     **({"part": True} if r.get("part") else {}), "note": r.get("note") or ""})
        bad = "unknown question" if i not in ds.questions else "that version didn't exist" if not 1 <= rows[-1]["version"] <= h.version(i) else history.review_problem(rows[-1], h.verifiers[by])
        if bad:
            raise SystemExit(f"{a.verdicts}, number {n} ({r.get('id')}): {bad}. Nothing was saved")
        known = {x["issue"] for x in h.issues(i) if not x.get("outcome")}
        for k, x in (r.get("issues") or {}).items():
            if k not in known or x.get("outcome") not in history.OUTCOMES or not x.get("note"):
                raise SystemExit(f"{a.verdicts}, number {n} ({r.get('id')}): issue {k} must be open, and needs an outcome and a note. Nothing was saved")
            settle.append((k, x["outcome"], x["note"], by, day))
    for r in rows:
        h.add_review(r)
    for x in settle:
        h.settle(*x)
    left = [r["question"] for r in rows if r["verdict"] == "right" and h.status(r["question"]) == "flagged"]
    if left:
        print(f"{len(left)} were found right but still have an open issue, so they don't pass yet, such as {left[0]}")
    print(f"{len(rows)} reviews added: " + ", ".join(f"{n} {k}" for k, n in Counter(r["verdict"] for r in rows).most_common()))


def cmd_stats(a):
    ds = load(a, False)
    many = sequence.groups(ds)
    rows = [place(ds, q) for q in ds.questions.values() if not q.get("sequence") and q["type"] not in OWN_TRACK]
    alerts, said = (sum(q["type"] == t for q in ds.questions.values()) for t in OWN_TRACK)
    print(len(rows), "questions" + (f", and {alerts} standing alerts, which aren't counted below" if alerts else "") + (f", and {said} transcriptions, which aren't either" if said else "") + (f", and {len(many)} sequences with {sum(map(len, many.values()))} parts, which aren't counted below" if many else ""))
    for ax in ("category", *AXES, "type"):
        c = Counter(r[ax] for r in rows)
        print(f"{ax}: " + ", ".join(f"{k} {n} ({100 * n / max(1, len(rows)):.0f}%)" for k, n in c.most_common()))


def cmd_export(a):
    """What a system is given: no taxonomy, answers or nesting."""
    if a.links and not a.media:
        raise SystemExit("--links needs --media, the folder with the footage to link to")
    ds, p = load(a), profile(a.profile)
    pictures, ds.answers = {i: ds.picture(q) for i, q in ds.questions.items()}, {}  # some pictures' sources are kept with the answers
    if a.media:
        join.place(ds, a.media)
    only = sequence.with_all_parts(ds, read_json(a.only)) if a.only else None
    qs = {i: q for i, q in ds.questions.items() if supported(p, q, place(ds, q)) and (only is None or i in only)}
    qs = list(sequence.drop_broken(Dataset(questions=qs)).questions.values())  # a system that can't be asked one part isn't asked the others
    out, used, codes = [], set(), hide.Codes(ds)
    for q in qs:
        scope = [{"clip": c, "start": s, "end": e} for c, s, e in ds.scope(q)]
        used |= {x["clip"] for x in scope}
        named = [e["collection"] for e in q["scope"] if "collection" in e]
        out.append({k: q[k] for k in ("id", "type", "question", "rule", "unit", "options", "use", "now", "time_limit", "merge_gap") if q.get(k) is not None}
                   | {"scope": codes.scope(q["scope"] if named else scope)})
        out[-1].update(id=codes.questions[q["id"]], **{k: codes.text(q[k]) for k in ("question", "rule") if q.get(k)})
        if q.get("options"):
            out[-1]["options"] = {k: codes.text(v) for k, v in q["options"].items()}
        if t := q.get("table"):
            name = f"tables/{codes.questions[q['id']]}.csv"
            out[-1]["table"] = {"title": t["title"], "about": codes.text(t["about"]), "file": name, "columns": ["row", *t["columns"]], "n_rows": len(t["rows"])}
            table.save(t, Path(a.out, name))
        if q.get("picture"):
            x, secret = pictures[q["id"]], "hidden" in q["picture"]
            out[-1]["picture"] = {} if secret else {**x, "clip": codes.clips[x["clip"]]}
            if not secret:
                used.add(x["clip"])
            f = a.media and x and Path(a.media, ds.clips[x["clip"]]["video"]["file"])
            if f and f.exists():
                out[-1]["picture"]["file"] = f"pictures/{codes.questions[q['id']]}.jpg"
                picture.cut(f, ds.clips[x["clip"]]["part"]["start"] + x["time"], x, Path(a.out, out[-1]["picture"]["file"]), secret)
    cols = {e["collection"] for q in qs for e in q["scope"] if "collection" in e}
    made = {codes.back[x["id"]]: x for x in out}
    many = [{"id": hide.code("m", s), "parts": [{"part": n, **made[i]} for n, i in enumerate(v, 1)]} for s, v in sequence.groups(ds).items() if v[0] in made]
    single = [made[q["id"]] for q in qs if not q.get("sequence") and q["type"] not in OWN_TRACK]
    said = [made[q["id"]] for q in qs if q["type"] == "transcribe"]
    alerts = [made[q["id"]] for q in qs if q["type"] == "alert"]
    keep = ("id", "camera", "start_utc", "timezone", "clock", "sync_error", "sync", "has_audio", "part")
    if a.links:  # the usual order goes by dataset
        for x in (single, many, alerts, said):
            x.sort(key=lambda q: q["id"])
    write_json(Path(a.out, "questions.json"), single)
    write_json(Path(a.out, "sequences.json"), many)  # apart, so that nobody asks a part by itself by mistake
    write_json(Path(a.out, "alerts.json"), alerts)  # apart too, as the footage has to be played in order
    write_json(Path(a.out, "transcriptions.json"), said)  # and these, as they're scored apart
    told = {c: ds.told(c) for c in cols if c in ds.dates}  # recordings in these have their own start times, some of them made up
    whole = lambda c, e: {**({"clip": e} if isinstance(e, str) else e), **told[c][e if isinstance(e, str) else e["clip"]]} if c in told else e
    write_json(Path(a.out, "collections.json"), {codes.collections[c]: codes.scope([whole(c, e) for e in ds.collections[c]]) for c in sorted(cols)})
    plain = {c for q in qs if not ds.dated(q) for c, _, _ in ds.scope(q)} | {x["clip"] for x in pictures.values() if x}
    path = lambda c, k: (c.get(k) or {}).get("file")
    names = hide.links({f for i in used for k in ("video", "audio") if (f := path(ds.clips[i], k))}, a.media, a.out) if a.links else {}
    clips = [{k: None if k in ("start_utc", "timezone", "clock", "sync_error") and i not in plain else c.get(k) for k in keep} | {"camera": codes.camera(c["dataset"], c.get("camera")), "sync": c.get("sync") and hide.code("t", c["sync"])} | ({"site": hide.code("p", c["dataset"])} if c["dataset"] in ds.layouts else {}) | {"id": codes.clips[i], "file": names.get(f := path(c, "video"), f), "audio_file": names.get(f := path(c, "audio"), f)}
             | ({"audio_start": c.get("audio_start", c["part"]["start"])} if c.get("audio") else {})
             for i, c in ds.clips.items() if i in used]
    write_json(Path(a.out, "clips.json"), sorted(clips, key=lambda c: c["id"]) if a.links else clips)
    cams = defaultdict(set)
    for i in used:
        cams[ds.clips[i]["dataset"]].add(ds.clips[i].get("camera"))
    sites = [{**{k: x for k, x in v.items() if k != "source"}, "site": hide.code("p", d), "cameras": [{**c, "camera": codes.camera(d, c["camera"])} for c in v["cameras"] if c["camera"] in cams[d]]} for d, v in sorted(ds.layouts.items()) if d in cams]
    write_json(Path(a.out, "cameras.json"), sites)
    print(f"{len(single)} of {sum(not q.get('sequence') and q['type'] not in OWN_TRACK for q in ds.questions.values())} questions, {len(alerts)} of {sum(q['type'] == 'alert' for q in ds.questions.values())} standing alerts, {len(said)} of {sum(q['type'] == 'transcribe' for q in ds.questions.values())} transcriptions, {len(many)} of {len(sequence.groups(ds))} sequences, {len(used)} clips, {len(sites)} camera layouts, written to {a.out}")
    if gone := sum(not Path(a.out, n).exists() for n in names.values()):
        print(f"{gone} of {len(names)} footage files aren't in {a.media}, so their links weren't made")
    if bare := sum("picture" in q and "file" not in q["picture"] for q in out):
        print(f"{bare} questions have a picture that wasn't made. Give --media, the folder with the footage, to make them")


def read_replies(files, ds):
    """All the replies, the last one for each question. Ones saved by an earlier run are refused if the question has changed since."""
    out, codes = {}, hide.Codes(ds)
    for f in files:
        try:
            got = read_json(f)
        except json.JSONDecodeError as x:
            raise SystemExit(f"{f} isn't valid JSON: {x}")
        if not isinstance(got, list):
            raise SystemExit(f"{f} should hold a list of replies")
        run = Path(f).with_name("scores.json")
        asked = {r["id"]: r["asked"] for r in read_json(run)["rows"]} if Path(f).name == "replies.jsonl" and run.exists() else {}
        for r in map(codes.restore, got):
            i = r.get("id") if isinstance(r, dict) else None
            i = i if isinstance(i, str) else f"line {len(out) + 1}"
            old = i in asked and i in ds.questions and asked[i] != ds.asked(ds.questions[i])
            out[i] = (r, old)
    stale = [i for i, (_, old) in out.items() if old]
    if stale:
        raise SystemExit(f"{len(stale)} saved replies answer questions that have changed since, such as {stale[0]}. Use merqa rescore, or run those questions again")
    return [r for r, _ in out.values()]


def cmd_score(a):
    ds = load(a)
    replies = read_replies(a.replies, ds)
    problems = check.check_replies(ds, replies)
    for i, m in problems[:20]:
        print(f"{i}: {m}", file=sys.stderr)
    res = score_all(ds, replies, profile(a.profile))
    title = a.title or res["profile"].get("system") or Path(a.replies[0]).stem
    if a.out:
        write_json(Path(a.out, "replies.jsonl"), replies)
        save_score(a.out, res, title)
    show_score(res, title)


def save_score(out, res, title):
    write_json(Path(out, "scores.json"), {"title": title, **res})
    Path(out, "report.html").write_text(report.render(res, title))


def show_score(res, title):
    f = lambda x: "–" if x is None else f"{100 * x:.1f}"
    r = res["merqa_range"]
    n = len({x["category"] for x in alone(res["rows"])} - {"audio_only"})
    part = "" if n >= 7 else f" on {n} of 7 categories, so not a full MERQA score"
    print(f"{title}: MERQA {f(res['merqa'])}{part}" + (f" ({f(r[0])} to {f(r[1])})" if r else "")
          + f". In-range {f(res['in_range'])}, covering {100 * res['coverage']:.0f}% of questions. Labels version {res['labels']}, scoring rule {res['rule']}.")
    k, t, s = res["ranked"], res["trained"], res["surveillance"]
    if s["n"]:
        print(f"  Surveillance (CCTV and indoor), in range: {f(s['score'])} on {s['n']} questions")
    if k["n"]:
        print(f"  Find-all lists: average precision {f(k['ap'])}; events found in the first 5, 12, 50: {f(k['found5'])}, {f(k['found12'])}, {f(k['found50'])}")
    for name, m in (("Hard set", res["hard"]), ("Multi-part", res["sequences"])):
        if not m["n"]:
            continue
        print(f"  {name}, scored apart: every part right in {f(m['score'])}% of the {m['n_in_range']} sequences in range (of {m['n']}). First parts {f(m['first_parts'])}, later parts {f(m['later_parts'])}")
    if (x := res["alerts"])["n"]:
        num = lambda v, unit: "–" if v is None else (f"{v:,.0f}" if v >= 10 else f"{v:.2g}") + unit
        print(f"  Standing alerts, scored apart: told of {f(x['told'])}% of events, {num(x['false_per_hour'], '')} false alerts an hour, {num(x['delay'], ' s')} typical delay, on {x['answered']} of {x['n_in_range']} rules in range (of {x['n']}). {x['late']} too late to count")
    if (x := res["transcripts"])["n"]:
        print(f"  Transcription, scored apart: {f(x['score'])} on average, word error rate {f(x['error_rate'])}% over {x['words']:,} words, on {x['answered']} of {x['n_in_range']} in range (of {x['n']}). "
              + ", ".join(f"{k.replace('_', ' ')} {f(v['error_rate'])}%" for k, v in x["kinds"].items() if v["n"]))
    if res["profile"].get("camera_layout"):
        print("  The system used the camera layouts.")
    if res["profile"].get("trained_on"):
        print(f"  Declared training footage: {t['n']} questions use it. In-range {f(t['score'])} on those, {f(t['score_without'])} on the rest")


def cmd_rescore(a):
    """Score saved replies against the labels as they are now. Nothing is run again."""
    for run in a.runs:
        ds, old = load(a), read_json(Path(run, "scores.json"))
        asked = {r["id"]: r["asked"] for r in old["rows"]}
        # A question a system never saw, or saw with other words or footage, can't be scored from its old reply.
        stale = sequence.with_all_parts(ds, [i for i, q in ds.questions.items() if asked.get(i) != ds.asked(q)])
        again = [i for i in ds.questions if i in stale]
        for i in again:
            del ds.questions[i], ds.answers[i]
        if not ds.questions:
            print(f"{run}: none of its questions are still the same")
            continue
        res = score_all(ds, read_json(Path(run, "replies.jsonl")), old["profile"])
        res["needs_rerun"] = again
        save_score(run, res, old["title"])
        write_json(Path(run, "rerun.json"), again)
        left = {r["id"]: r["score"] for r in old["rows"]}
        moved = sum(abs(r["score"] - left[r["id"]]) > 1e-9 for r in res["rows"])
        print(f"was {100 * (old['merqa'] or 0):.1f} on labels {old['labels']}; {moved} question scores changed")
        show_score(res, old["title"])
        if again:
            print(f"  Partial: {len(again)} questions are new or reworded. Run them (merqa export --only {run}/rerun.json), then merqa score {run}/replies.jsonl <new replies> --out {run}")


def cmd_suspects(a):
    ds, runs = sequence.drop(load(a)), {}  # the review page shows one question at a time
    for r in a.runs:
        s = read_json(Path(r, "scores.json"))
        now = {x["id"] for x in s["rows"] if x["in_range"] and x["id"] in ds.questions and x["asked"] == ds.asked(ds.questions[x["id"]])}
        if s["title"] in runs:
            raise SystemExit(f"two runs are called {s['title']}; use one run per system")
        runs[s["title"]] = ({x["id"]: x for x in read_json(Path(r, "replies.jsonl"))}, now)
    if len(runs) < 2:
        raise SystemExit("needs runs from at least two systems")
    done = [x for f in a.done for x in read_json(f)]
    items = suspects.find(ds, runs, a.limit, done=done)
    write_json(a.out, items)
    print(f"{sum(i['why'] == 'disputed' for i in items)} disputed and {sum(i['why'] == 'agreed' for i in items)} agreed, mixed together in {a.out}")


def cmd_baselines(a):
    ds = load(a)
    for b in baselines.BASELINES:
        res = score_all(ds, baselines.run(b, ds), samples=0)
        print(f"{b:12} {100 * (res['merqa'] or 0):5.1f}   " + "  ".join(f"{t} {100 * c['score']:.0f}" for t, c in res["axes"]["type"].items())
              + (f"   alerts: told {100 * (x['told'] or 0):.0f}, false an hour {x['false_per_hour'] or 0:.3g}" if (x := res["alerts"])["n"] else "") + (f"   transcription: {100 * x['score']:.0f}" if (x := res["transcripts"])["n"] else ""), flush=True)
        if a.out:
            write_json(Path(a.out, f"{b}.jsonl"), baselines.run(b, ds))


def cmd_compare(a):
    one, two = read_json(a.first), read_json(a.second)
    d = compare(one, two)
    if len({bool(x["profile"].get("camera_layout")) for x in (one, two)}) > 1:
        print("Only one of these runs used the camera layouts.")
    lo, hi = d["range"] or (None, None)
    print(f"Second minus first: {100 * d['difference']:+.1f}" + (f" (95% range {100 * lo:+.1f} to {100 * hi:+.1f})" if lo is not None else "")
          + (". Could be chance." if lo is not None and lo <= 0 <= hi else ""))


def cmd_fetch(a):
    left = fetch.fetch(load(a, False, every=True), a.media, a.deep, a.dry_run)
    if a.dry_run:
        return False
    print(f"{len(left)} files not available" if left else "All files are here")
    return bool(left)


def cmd_clip(a):
    from .clip import piece, seconds
    from .verify import find
    ds = load(a)
    c = ds.clips.get(a.clip)
    if not c:
        raise SystemExit(f"no clip called {a.clip}")
    lo, hi = seconds(a.start), min(seconds(a.end), ds.duration(a.clip))
    if not 0 <= lo < hi:
        raise SystemExit(f"{a.clip} lasts {ds.duration(a.clip):.1f} s, and the end must come after the start")
    src = find(c, a.media, a.originals)
    if not src:
        raise SystemExit("its footage isn't here; see merqa fetch")
    out = Path(a.out or f"{a.clip}_{lo:g}-{hi:g}.{'mp4' if src[0] else 'm4a'}")
    out.parent.mkdir(parents=True, exist_ok=True)
    s, e = piece(src, lo, hi, out)
    print(f"{out}: what you asked for is {s} s to {e} s in this file")


def cmd_convert(a):
    return bool(convert.convert(load(a, False, every=True), a.media, a.out, a.only, a.h264, a.jobs))


def cmd_pack(a):
    return bool(pack.pack(a.plan, a.media, a.out, a.only, a.jobs))


def cmd_join(a):
    return bool(join.join(load(a, False, every=True), a.media, a.out, a.jobs))


def cmd_review(a):
    ds = join.place(sequence.drop(load(a, every=True)), a.media)  # its page shows one question at a time
    if bool(a.source) == bool(a.suspects):
        raise SystemExit("give either --source or --suspects")
    items = review.prepare(ds, read_json(a.suspects)) if a.suspects else review.sample(ds, a.source, a.events, a.scopes)
    review.serve(ds, items, a.media, a.out, a.who, a.data, a.port, sampled=not a.suspects)


def cmd_spotcheck(a):
    if a.step == "serve":
        return spotcheck.serve(a.out, a.media, a.port)
    if a.step == "make":
        return spotcheck.make(a.questions, a.sources, a.media, a.out, a.count, a.seed, a.skip)
    print(spotcheck.record(a.out, Path(a.sources).parent, a.who) if a.step == "record" else spotcheck.report(a.out))


def cmd_explore(a):
    if not (a.media or a.originals):
        raise SystemExit("Say where the footage is, with --media, --originals or both")
    allowed, stills, clips, shots = explore.build(a.questions, a.sources, a.out, a.media, a.originals, a.media_url, a.published)
    if a.pictures:
        explore.pictures(stills, clips, shots, a.out, a.jobs)
    if a.serve:
        explore.serve(a.out, allowed, a.media, a.originals, a.port, Path(a.sources).parent, a.who)


def main(argv=None):
    p = argparse.ArgumentParser(prog="merqa", description="MERQA-bench tools")
    sub = p.add_subparsers(dest="cmd", required=True)
    def add(name, fn, text):
        s = sub.add_parser(name, help=text, description=text)
        s.add_argument("--questions", default="data/development", help="folder with one tier's questions and answers")
        s.add_argument("--sources", default="data/sources")
        s.add_argument("--every-copy", action="store_true", help="include every version of a question asked over different footage; normally only one is used")
        if name in ("stats", "export", "score", "baselines"):
            s.add_argument("--verified", choices=("person", "any"), help="only questions that have passed a review by a person, or by a person or a model")
        s.set_defaults(fn=fn)
        return s
    s = add("check", cmd_check, "Check a dataset for errors")
    s.add_argument("--tier", choices=("development", "heldout", "lockbox"), default="development")
    s = add("history", cmd_history, "Show a question's origin, versions and reviews, or count them all")
    s.add_argument("id", nargs="?"); s.add_argument("--version", type=int, help="print this version in full")
    s = add("record", cmd_record, "Add new and changed questions to their histories. Run it after every rebuild, before committing")
    s.add_argument("--who", required=True, help="who made the change"); s.add_argument("--why", required=True, help="what changed, and why"); s.add_argument("--dry-run", action="store_true", help="only count them")
    s = add("audit", cmd_audit, "Run the automatic checks, and log what they find as issues")
    s.add_argument("--dry-run", action="store_true")
    s = add("verifier", cmd_verifier, "List what checks questions, or add to the list: a person, or an AI model with its prompt")
    s.add_argument("--name", help="a person's name, or a model's exact name and version"); s.add_argument("--kind", choices=("person", "model"), default="model"); s.add_argument("--saw", choices=history.SAW, default="footage")
    s.add_argument("--method", help="how it checks, in a sentence or two"); s.add_argument("--prompt", help="file with the exact prompt"); s.add_argument("--no-prompt", help="why there is no prompt to keep"); s.add_argument("--limits", help="what it doesn't check")
    s.add_argument("--settings", help="such as the reasoning level"); s.add_argument("--agree", type=int, help="how many separate runs must find a question right")
    s = add("issue", cmd_issue, "Log a possible problem with a question for a later checker, or settle one")
    s.add_argument("id", help="the question's id, or with --outcome the issue's"); s.add_argument("note", help="what might be wrong, or how it was settled"); s.add_argument("--who", help="a person's name"); s.add_argument("--verifier", help="or the id of a listed verifier")
    s.add_argument("--outcome", choices=history.OUTCOMES, help="settle this issue: it was a real problem, or it wasn't")
    s = add("issues", cmd_issues, "List the open issues")
    s.add_argument("--out", help="write them to this JSON file, for a checker to work through")
    s = add("verify", cmd_verify, "Prepare blind checks of the answers for an AI model to do, or mark its replies")
    s.add_argument("--key", required=True, help="where the answers to the checks are kept, out of the checker's sight"); s.add_argument("--out", help="a new folder for the checker"); s.add_argument("--media"); s.add_argument("--originals")
    s.add_argument("--limit", type=int, help="this many questions, spread over the sources"); s.add_argument("--per-batch", type=int, default=20); s.add_argument("--only", nargs="*", help="only these sources"); s.add_argument("--ids", help="only the questions in this JSON list, even if already checked"); s.add_argument("--seed", default="1"); s.add_argument("--again", action="store_true", help="include questions already checked"); s.add_argument("--jobs", type=int, default=4); s.add_argument("--gpu", action="store_true", help="cut the clips on an NVIDIA card, which is much faster"); s.add_argument("--earlier", nargs=2, action="append", default=[], metavar=("FOLDER", "KEY"), help="an earlier check whose clips can be used again; can be given more than once")
    s.add_argument("--replies", nargs="*", help="the folders of replies to mark, one for each run"); s.add_argument("--models", nargs="*", help="the exact model that did each run, in the same order"); s.add_argument("--agent", help="the program the model ran in, and its version"); s.add_argument("--leave-out", metavar="FILE", help="a JSON list of checks that went wrong and shouldn't count, each with packets, why and perhaps run"); s.add_argument("--dry-run", action="store_true", help="show the results without saving them")
    s = add("repair", cmd_repair, "Have an AI model repair questions with open issues, then apply its repairs")
    s.add_argument("--key", required=True, help="where the record of what each packet stands for is kept"); s.add_argument("--out", help="a new folder for the model"); s.add_argument("--media"); s.add_argument("--originals"); s.add_argument("--limit", type=int); s.add_argument("--per-batch", type=int, default=10); s.add_argument("--only", nargs="*", help="only these sources"); s.add_argument("--jobs", type=int, default=4)
    s.add_argument("--replies", help="the folder of replies to look at"); s.add_argument("--model", help="the exact model that made them"); s.add_argument("--agent", help="the program it ran in, and its version"); s.add_argument("--apply", action="store_true", help="save the repairs as fixes and settle the issues")
    s = add("reviewed", cmd_reviewed, "Add a reviewer's verdicts to the questions' records")
    s.add_argument("verdicts", help='a JSON or JSONL list of {"id", "verdict", "note"}; verdict is right, wrong, unclear or bad, and all but right need a note. "issues" can settle open ones: {"<issue>": {"outcome", "note"}}'); s.add_argument("--who", help="a person's name"); s.add_argument("--verifier", help="or the id of a listed verifier"); s.add_argument("--date", help="when they checked, if not today")
    add("stats", cmd_stats, "Count questions on every axis")
    s = add("export", cmd_export, "Write the files a system is given")
    s.add_argument("--profile"); s.add_argument("--out", required=True); s.add_argument("--only", help="a JSON list of question ids"); s.add_argument("--media", help="the folder with the footage, so clips point into packed files, and questions' pictures can be made"); s.add_argument("--links", action="store_true", help="give the footage coded names, through links to --media, so that paths don't show which dataset it's from")
    s = add("score", cmd_score, "Score a system's replies")
    s.add_argument("replies", nargs="+", help="if a question is answered twice, the last file wins"); s.add_argument("--profile", help="a ready-made profile or a JSON file"); s.add_argument("--out"); s.add_argument("--title")
    s = add("rescore", cmd_rescore, "Score saved runs again after the labels change")
    s.add_argument("runs", nargs="+", help="folders written by merqa score --out")
    s = add("suspects", cmd_suspects, "List the labels most likely to be wrong, from several systems' runs")
    s.add_argument("runs", nargs="+", help="one folder per system, written by merqa score --out"); s.add_argument("--out", required=True)
    s.add_argument("--limit", type=int, default=100); s.add_argument("--done", nargs="*", default=[], help="earlier review files, so nothing is shown twice")
    s = add("baselines", cmd_baselines, "Score simple replies that need no footage")
    s.add_argument("--out")
    s = add("fetch", cmd_fetch, "Download and check the footage")
    s.add_argument("--media", required=True); s.add_argument("--deep", action="store_true", help="also check hashes"); s.add_argument("--dry-run", action="store_true")
    s = add("clip", cmd_clip, "Get part of a recording as a small file to watch, without encoding it again")
    s.add_argument("clip"); s.add_argument("start", help="seconds, or 2:14.9"); s.add_argument("end"); s.add_argument("--media", required=True, help="the folder with the footage"); s.add_argument("--originals", help="another folder to look in"); s.add_argument("--out", help="the file to write")
    s = add("convert", cmd_convert, "Make the standard edition of the footage: 1280 pixels, up to 30 frames a second, AV1")
    s.add_argument("--media", required=True); s.add_argument("--out", required=True); s.add_argument("--only", nargs="*", help="only files whose path starts with one of these")
    s.add_argument("--h264", action="store_true", help="for software that can't read AV1; larger files"); s.add_argument("--jobs", type=int, default=5)
    s = sub.add_parser("pack", help="Join a source's short pieces into fewer, longer files", description="Join a source's short pieces into fewer, longer files"); s.set_defaults(fn=cmd_pack)
    s.add_argument("plan", help="data/sources/<source>/pack.json"); s.add_argument("--media", required=True, help="where the original pieces are"); s.add_argument("--out", required=True)
    s.add_argument("--only", nargs="*", help="only files whose path starts with one of these"); s.add_argument("--jobs", type=int, default=1)
    s = add("join", cmd_join, "Put converted clips into fewer files of up to an hour, without encoding again")
    s.add_argument("--media", required=True, help="written by merqa convert"); s.add_argument("--out", required=True, help="a different folder, on the same disk"); s.add_argument("--jobs", type=int, default=2)
    s = add("review", cmd_review, "Check labels against the footage in a browser, and save fixes")
    s.add_argument("--source", help="check a random sample of this source"); s.add_argument("--suspects", help="check a list from merqa suspects"); s.add_argument("--data", default="data", help="folder whose fixes are added to"); s.add_argument("--media", required=True); s.add_argument("--out", required=True); s.add_argument("--who", required=True)
    s.add_argument("--events", type=int, default=100); s.add_argument("--scopes", type=int, default=10); s.add_argument("--port", type=int, default=8765)
    s = add("spotcheck", cmd_spotcheck, "A page where a person checks a random sample of all the questions, to find how many are wrong")
    s.add_argument("step", choices=("make", "serve", "report", "record"), help="make the sample, open the page, show the error rate so far, or add the verdicts to the questions' records")
    s.add_argument("--out", required=True, help="folder for the sample and the answers; keep it outside the repository"); s.add_argument("--media", help="footage made by merqa convert"); s.add_argument("--count", type=int, default=100); s.add_argument("--seed", type=int, default=1)
    s.add_argument("--skip", nargs="*", default=[], help="leave out footage with any of these in its clip names"); s.add_argument("--port", type=int, default=8771); s.add_argument("--who", default="Maintainer")
    s = add("explore", cmd_explore, "Make a website for looking through the questions and playing their footage")
    s.add_argument("--media", help="footage made by merqa convert, pack or join"); s.add_argument("--originals", help="original footage, played on this machine only, where there's no converted copy yet")
    s.add_argument("--media-url", help="make the public version: footage is played from this address, and sources we can't share have none"); s.add_argument("--published", help="a folder with files.json and packed.json, listing what that address has, if the joined files aren't on this machine"); s.add_argument("--out", required=True)
    s.add_argument("--pictures", action="store_true", help="also make the small stills; slow the first time"); s.add_argument("--jobs", type=int, default=4)
    s.add_argument("--serve", action="store_true", help="then open it on this machine"); s.add_argument("--port", type=int, default=8770); s.add_argument("--who", default="Local reviewer", help="the name put on issues logged from the page")
    s = sub.add_parser("compare", help="Compare two scores.json files"); s.add_argument("first"); s.add_argument("second"); s.set_defaults(fn=cmd_compare)
    a = p.parse_args(argv)
    return int(bool(a.fn(a)))


if __name__ == "__main__":
    sys.exit(main())
