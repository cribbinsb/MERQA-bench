"""Ask a language model every question without showing it any footage.

It reads only what `merqa export` wrote, and asks a model on a server with the common chat API, such as llama.cpp, vLLM or Ollama. See README.md.
"""
import argparse
import json
import random
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock

FIND = ("find_all", "find_first", "find_last", "find_one")
CLOSED = ("choice", "choose_all", "yes_no")
SHOWN = 30  # the most clips listed for one question

TASK = """You are answering questions about video and sound recordings that you can't see or hear. You get only the text of each question and a list of its recordings. Work out the likeliest answer from the wording, the options, the rule, the recordings' lengths and common sense.
{unsure} Reply only with the JSON asked for."""
GUESS = "Always commit to your best guess, even if the rule allows \"can't tell\": that isn't accepted here. Never say that the footage is missing."
MAY_PASS = 'If nobody could settle the question even with the footage, answer "cant_tell". It doesn\'t mean "I\'m not sure": if you\'re only unsure, give your best guess.'

WANTED = {
    "choice": "Give the letter of one option.",
    "choose_all": "Give the letters of every option that's right.",
    "yes_no": "Answer yes or no.",
    "count": "Give a whole number.",
    "estimate": "Give a number.",
    "duration": "Give a number of {unit}.",
    "read_text": "Give the text, and nothing else.",
    "short_answer": "Give a place, person or thing in a few words.",
    "list": "Give a list with one entry for each item.",
    "find_all": "Give a range for every time it happens, in seconds from the start of each recording.",
    "find_first": "Give one range, in seconds from the start of the recording.",
    "find_last": "Give one range, in seconds from the start of the recording.",
    "find_one": "Give one range, in seconds from the start of the recording.",
}


LIKE = {"find_all": '{"ranges": [{"recording": 2, "start": 12.5, "end": 20}]}', "choice": '{"answer": "B"}', "choose_all": '{"answer": ["A", "D"]}', "yes_no": '{"answer": "..."}',
        "count": '{"answer": 5}', "estimate": '{"answer": 50}', "duration": '{"answer": 50}', "list": '{"answer": ["...", "..."]}', "text": '{"answer": "..."}'}


def schema(q, letters, clips, may_pass):
    """The shape the reply must have, so that every reply can be read."""
    t, extra = q["type"], ["cant_tell"] if may_pass else []
    if t in FIND:
        one = {"type": "object", "properties": {"recording": {"type": "integer", "minimum": 1, "maximum": clips}, "start": {"type": "number"}, "end": {"type": "number"}},
               "required": ["recording", "start", "end"]}
        return {"type": "object", "properties": {"ranges": {"type": "array", "items": one, "minItems": 1, "maxItems": 20 if t == "find_all" else 1}}, "required": ["ranges"]}
    kind = {"choice": {"type": "string", "enum": letters + extra}, "yes_no": {"type": "string", "enum": ["yes", "no"] + extra},
            "choose_all": {"type": "array", "items": {"type": "string", "enum": letters}, "minItems": 1, "maxItems": len(letters)},
            "count": {"type": "integer"}, "estimate": {"type": "number"}, "duration": {"type": "number"},
            "list": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 20}}.get(t, {"type": "string", "maxLength": 120})
    if extra and "enum" not in kind:
        kind = {"anyOf": [kind, {"type": "string", "enum": extra}]}
    return {"type": "object", "properties": {"answer": kind}, "required": ["answer"]}


def shuffled(q, order):
    """New letter -> exported letter. Order 0 is the order that was exported."""
    keys = list(q.get("options") or {})
    if order:
        random.Random(f"{q['id']} {order}").shuffle(keys)
    return dict(zip(sorted(keys), keys))


class Export:
    def __init__(self, folder):
        read = lambda name: json.loads(Path(folder, name).read_text())
        self.questions, self.sequences, self.collections = read("questions.json"), read("sequences.json"), read("collections.json")
        self.clips = {c["id"]: c for c in read("clips.json")}

    def scope(self, q):
        out = []
        for s in q["scope"]:
            for e in self.collections[s["collection"]] if "collection" in s else [s]:
                e = {"clip": e} if isinstance(e, str) else e
                part = self.clips[e["clip"]]["part"]
                out.append({"start": 0.0, "end": round(part["end"] - part["start"], 2), "utc": e.get("start_utc") or self.clips[e["clip"]].get("start_utc"), **e})
        return out

    def label(self, e, asked, seen):
        """A camera's name if the question uses it, and otherwise a number, as names can show which dataset a clip is from."""
        name = self.clips[e["clip"]]["camera"] or ""
        short = re.search(r"camera \w+$", name)
        if short and short[0] in asked:
            return short[0]
        number = f"camera {seen.setdefault(name, len(seen) + 1)}"
        return f"camera {name}" if name and re.search(rf"\b{re.escape(name)}\b", asked) else number

    def recordings(self, scope, asked):
        """A numbered list of the clips, without their files, as paths show the dataset too."""
        step = max(1, len(scope) / SHOWN)
        shown = [int(i * step) for i in range(min(SHOWN, len(scope)))]
        cameras, seen = {self.clips[e["clip"]]["camera"] for e in scope}, {}
        names = [self.label(e, asked, seen) for e in scope]
        hours = sum(e["end"] - e["start"] for e in scope) / 3600
        lines = [f"{i + 1}. {names[i]}, seconds {e['start']:g} to {e['end']:g}" + (f", recording starts {e['utc']}" if e["utc"] else "") for i, e in ((i, scope[i]) for i in shown)]
        more = f" Only {len(shown)} of them are listed, evenly spaced." if len(shown) < len(scope) else ""
        return f"Recordings: {len(scope)}, {hours:.2f} hours in all, from {len(cameras)} camera{'s' * (len(cameras) > 1)}.{more}\n" + "\n".join(lines)

    def ask(self, q, letters, listed=None, swap=False):
        scope = self.scope(q)
        text = self.recordings(scope, " ".join([q["question"], q.get("rule", ""), *q.get("options", {}).values()]))
        parts = ["Recordings: the same as before." if text == listed else text]
        if q.get("now"):
            parts.append(f"The question is asked at {q['now']}.")
        parts.append(f"Question: {q['question']}")
        if q.get("rule"):
            parts.append(f"Rule: {q['rule']}")
        if "picture" in q:
            parts.append("The question comes with a picture, which you can't see.")
        if letters:
            parts.append("Options:\n" + "\n".join(f"{new}. {q['options'][old]}" for new, old in letters.items()))
        wanted = "Answer no or yes." if q["type"] == "yes_no" and swap else WANTED[q["type"]]
        parts.append(wanted.format(unit=q.get("unit", "the unit the rule names")) + f" Reply with JSON like {LIKE.get(q['type'], LIKE['find_all'] if q['type'] in FIND else LIKE['text'])}")
        return "\n\n".join(parts), text, scope


def chat(url, model, messages, form, seed):
    """Put your own system's call here. It returns the reply's text and how many tokens the question took."""
    body = {"model": model, "messages": messages, "temperature": 0, "seed": seed, "max_tokens": 700, "chat_template_kwargs": {"enable_thinking": False},
            "response_format": {"type": "json_schema", "json_schema": {"name": "reply", "schema": form, "strict": True}}}
    r = urllib.request.Request(f"{url}/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=600) as f:
        out = json.load(f)
    return out["choices"][0]["message"]["content"], out.get("usage", {}).get("prompt_tokens", 0)


def reply(q, text, letters, scope):
    """The model's words as a reply that `merqa score` can read. Anything unreadable becomes an empty reply, which scores 0."""
    try:
        x = json.loads(text)
        if q["type"] not in FIND:
            a = x["answer"]
            if letters and a != "cant_tell":
                a = letters[a] if isinstance(a, str) else sorted({letters[v] for v in a})
            return {"id": q["id"], "answer": a}
        ranges = []
        for r in x["ranges"]:
            e = scope[min(max(int(r["recording"]), 1), len(scope)) - 1]
            start = max(e["start"], min(r["start"], e["end"] - 1))
            end = min(max(r["end"], start + 1), e["end"])
            if end > start:
                ranges.append({"clip": e["clip"], "start": round(start, 2), "end": round(end, 2)})
        return {"id": q["id"], "ranges": ranges}
    except (ValueError, KeyError, TypeError, AttributeError):
        return {"id": q["id"], "ranges": []} if q["type"] in FIND else {"id": q["id"], "answer": ""}


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("export", help="the folder that merqa export wrote")
    p.add_argument("--out", required=True, help="replies, one per line. Run again with the same file to carry on")
    p.add_argument("--model", required=True)
    p.add_argument("--url", default="http://127.0.0.1:11434")
    p.add_argument("--order", type=int, default=0, help="0 keeps the options' order; any other number shuffles them")
    p.add_argument("--closed", action="store_true", help="only questions with set answers, and sequences that have one")
    p.add_argument("--may-pass", action="store_true", help='let the model answer "cant_tell"')
    p.add_argument("--sample", type=int, help="ask only this many, picked at random")
    p.add_argument("--at-once", type=int, default=4)
    a = p.parse_args()

    ex, lock, out = Export(a.export), Lock(), Path(a.out)
    jobs = [[q] for q in ex.questions] + [s["parts"] for s in ex.sequences]
    if a.closed:
        jobs = [j for j in jobs if any(q["type"] in CLOSED for q in j)]
    random.Random(1).shuffle(jobs)
    jobs = jobs[:a.sample]
    done = {json.loads(line)["id"] for line in out.read_text().splitlines()} if out.exists() else set()
    jobs = [j for j in jobs if not all(q["id"] in done for q in j)]
    print(f"{len(jobs)} conversations to go", flush=True)
    log = out.with_suffix(".log.jsonl")

    def run(job):
        talk, listed, rows = [{"role": "system", "content": TASK.format(unsure=MAY_PASS if a.may_pass else GUESS)}], None, []
        for q in job:
            letters = shuffled(q, a.order)
            text, listed, scope = ex.ask(q, letters, listed, a.order % 2)
            talk.append({"role": "user", "content": text})
            said, size = chat(a.url, a.model, talk, schema(q, list(letters), len(scope), a.may_pass), a.order)
            talk.append({"role": "assistant", "content": said})
            rows.append((reply(q, said, letters, scope), {"id": q["id"], "tokens": size, "asked": text, "said": said}))
        with lock:
            with out.open("a") as f, log.open("a") as g:
                for r, l in rows:
                    f.write(json.dumps(r) + "\n")
                    g.write(json.dumps(l) + "\n")

    with ThreadPoolExecutor(a.at_once) as pool:
        for n, _ in enumerate(pool.map(run, jobs), 1):
            if n % 200 == 0:
                print(n, flush=True)
    print("done", flush=True)


if __name__ == "__main__":
    main()
