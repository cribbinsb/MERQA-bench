# Checking and fixing labels

Most questions are made from other datasets' labels, and those contain mistakes. Expect several rounds of fixing.

## The usual round

```bash
Q="--questions data/candidates/meva"
# 1. Score at least two systems, one folder each.
merqa score a.jsonl $Q --out runs/a
merqa score b.jsonl $Q --out runs/b
# 2. List the labels most likely to be wrong, where systems agree with each other and not with us.
merqa suspects runs/a runs/b $Q --out runs/suspects.json
# 3. Look at the footage in a browser. Decisions are saved as fixes.
merqa review $Q --suspects runs/suspects.json --media media --who yourname --out reviews/round1.jsonl
# 4. Rebuild the source (see below), then score the saved replies again.
merqa rescore runs/a runs/b $Q
```

- Fixes live in `data/fixes/<source>.jsonl`, apart from the generated questions. They're applied again on every rebuild. The format is at the top of [merqa/fixes.py](../merqa/fixes.py).
- One fix to a source's label reaches every question made from it.
- If an importer changes a question after somebody fixed it, the question is left out and `merqa check` says so.
- A quarter of the suspects list is questions where the systems agree with us, and the page doesn't say which. Fixing only what systems dispute would push scores up.

## Measuring how good a source is

```bash
merqa review $Q --source meva --media media --who yourname --out reviews/meva.jsonl
```

This shows a random sample: 100 moments and 10 whole scopes. The page then says whether the source passes the rule in [plan.md](../plan.md), section 7. No source has been through this yet.

## Rebuilding

Each source has an importer in [merqa/build](../merqa/build). The top of each file says what it does and how to run it, for example:

```bash
python -m merqa.build.kabr --root KABR_raw --out data
```

- Rebuilding without changes gives the same questions, and ids stay the same where possible.
- Run `cuts` after the other importers, then `haystack`, because they copy other sources' questions.
- Finish with `merqa check --questions data/candidates`.

**Adding a source:** read its licence first, then copy the nearest importer. Use `Out` from [merqa/build/common.py](../merqa/build/common.py), which rejects questions that break the rules. Look at the footage before trusting labels: past problems include clocks out by 9 seconds, events too small to see, and labels lasting far longer than the action.
