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

## Recording changes and reviews

```bash
Q="--questions data/candidates"
# After a rebuild, and before committing: add what changed to each question's history.
merqa record $Q --who yourname --why "Bends in a road no longer count as turns"
# Add a reviewer's verdicts, from a JSON or JSONL list of {"id", "verdict", "note"}.
merqa reviewed verdicts.jsonl $Q --who "model or person" --kind model --saw footage
# See one question's origin, changes and reviews, or count them all.
merqa history $Q reva-qa-train_008979
merqa history $Q
```

- `merqa audit` runs automatic checks on the labels, such as one event counted twice, and records any doubts. Run it after every rebuild.
- Commit after each `merqa record`, because it gets the old values from the last commit.
- A fixed question's history takes its reason from the fix.
- `merqa review` records its verdicts itself.
- If a question changes after it was reviewed, the review counts as out of date.
- [format.md](format.md) explains versions and what each review status means.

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
- Finish with `merqa record`, then `merqa check --questions data/candidates`.

**Adding a source:** read its licence first, then copy the nearest importer. Use `Out` from [merqa/build/common.py](../merqa/build/common.py), which rejects questions that break the rules. Look at the footage before trusting labels: past problems include clocks out by 9 seconds, events too small to see, and labels lasting far longer than the action.
