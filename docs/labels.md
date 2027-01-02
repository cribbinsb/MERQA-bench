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
# A person gives --who. A model has to be listed first, with its exact prompt; merqa verifier lists them all.
merqa reviewed verdicts.jsonl $Q --who yourname
merqa verifier --name exact-model-name --method "How it checks" --prompt prompt.md --limits "What it doesn't check"
merqa reviewed verdicts.jsonl $Q --verifier exact-model-name-1a2b3c4d
# Log a possible problem for a later checker, list the open ones, and settle one.
merqa issue $Q reva-qa-train_008979 "Two beaches fit this" --who yourname
merqa issues $Q --out issues.json
merqa issue $Q 1f0c22ab "Only one is sandy" --who yourname --outcome dismissed
# See one question's origin, changes and reviews, or count them all.
merqa history $Q reva-qa-train_008979
merqa history $Q
```

- `merqa audit` runs automatic checks on the labels, such as one event counted twice, and logs what it finds as issues. Run it after every rebuild.
- A verdict can settle issues as well: add `"issues": {"1f0c22ab": {"outcome": "confirmed", "note": "..."}}` to its line.
- You can also log issues from a question's page in the explorer.
- `merqa record` adds a new version of each changed question, and keeps the old one. Never edit `data/records` or `data/history` by hand.
- A fixed question's history takes its reason from the fix.
- `merqa review` records its verdicts itself.
- If a question changes after it was reviewed, the review counts as out of date.
- [format.md](format.md) explains versions and what each review status means.

## Verifying and repairing with AI models

Three steps, so a wrong question is repaired where it can be, and never passed by whoever repaired it.

```bash
Q="--questions data/candidates"
# 1. Blind check. The model gets clips and questions, never the answers. Some packets are traps.
merqa verify $Q --media media --out check1 --key check1-key.json --limit 100
#    A model follows check1/PROMPT.md, which has it do everything twice. Then mark both runs. Try --dry-run first.
merqa verify $Q --key check1-key.json --replies check1/replies/run1 check1/replies/run2 --models exact-name exact-name --agent "Program 1.0"
# 2. Repair what has an open issue. This time the model sees the answer.
merqa repair $Q --media media --out repair1 --key repair1-key.json
#    A model follows repair1/PROMPT.md. Look at what it proposes, then add --apply to save it as fixes.
merqa repair $Q --key repair1-key.json --replies repair1/replies/run1 --model exact-name --agent "Program 1.0"
# 3. Rebuild, run merqa record, and blind check the new versions, with another --seed.
```

- **Keep the key files away from the model.** They hold the answers.
- A run counts only if it gets 90% of the traps right, out of at least 10, for each kind of question. It must also pass a self-test of seeing movement, and of hearing for questions about sound.
- A trap shows a question with another question's clips, so the right reply is "not shown". General questions, such as "What does the animal do most?", get clips from another kind of place, since any similar clip could answer them. These catch guessing, but are easier to spot than the others.
- `--leave-out FILE` stops single checks from counting if they went wrong, such as a trap whose clips do show what it asks about, or a reply that had to go by stills because a video wouldn't open. The file is a JSON list like `[{"packets": ["3f9a1c22b0"], "run": "run1", "why": "..."}]`, where `run` is optional. What a reply says about the wording still counts. The reason and the reply both stay in `data/runs`.
- `--ids` takes a JSON list of questions, to check some again or send the disputed ones to a stronger model.
- `--earlier check1 check1-key.json` uses the clips of an earlier check again wherever they show the same stretch, and `--gpu` cuts the rest on an NVIDIA card. No clip is over 25 MB, because some models can't open larger ones.
- Some programs keep only about 45 MB of video in view and drop older clips without saying so. So where clips are made on demand, a packet's clips stay under 40 MB together wherever that leaves the picture sharp, and the checker opens at most two at a time. Each reply lists any clip that wasn't seen as video in `not_seen`, and such a reply doesn't count.
- A question passes when two runs find it right and nobody has an open issue with it. A disagreement raises an issue.
- Everything a model was shown and said is kept in `data/runs`, whether or not the run counted.
- The blind check covers the marked moments, not the whole haystack. It can't find a match that everybody missed elsewhere, except where the packet shows everything that the question covers.
- **The questions over the 713-hour mix** (ids starting `haystack-public-`) keep their originals' answers, and say where that was checked. None was put to a fresh check over the whole mix. Instead we looked for other matches that would make an answer wrong:
  - We searched the captions, transcripts and questions of every source that has them.
  - A picture model compared stills, about one every five seconds, with the question's words and with its own moment. A second model judged the 50 closest recordings by each, and Claude looked at the closest 15 by each and at whatever else the second model marked. Anything doubtful was left out, or got a sentence first that says which recording is meant.
  - Quotes were searched for, by wording and by meaning, in every transcript we have. Those with a close paraphrase elsewhere were left out, and so was idle talk. Lines that could be said anywhere first say that an instructor is talking somebody through a job. Most of the films and walks have no transcript.
  - In a trial on 58 searches with known lookalikes, pictures alone missed two: a brief action and somebody far away. So questions like those are asked only where narrations can rule out others, or with a sentence that says where.
  - Speech in films, walks and other footage without a transcript wasn't searched.
- **Some questions are checked with the answer known**, by `merqa/told.py`, because no blind check can take them: they search too much, need a map of the cameras, or defeated a blind check. The checker is told the answer, sees the footage behind it, and says whether it's supported, contradicted, or can't be told. Some packets have a wrong answer or the wrong moment put in, and a group of questions counts only if at least 90% of those, out of at least 10, weren't called supported. A checker who knows the answer is easily led, so this gives "evidence confirmed" at most, never a pass, and the record says that it was told. `merqa verify --replies` marks these too.
- The two plans are [verifying.md](verifying.md) and [repairing.md](repairing.md). [checking.md](checking.md) has both in one, for a folder whose clips are made only when the checker asks for them (`merqa/ondemand.py`).
- Such a folder can use traps from an earlier check again: ones that both of its runs got right. They're judged as one group. They show up a run that guesses or doesn't look, but don't measure skill, and the run's record says so.

**In a blind check or a repair, a later part of a multi-part question comes with the earlier parts and their right answers**, since it means nothing without them. No two parts of one sequence are in the same batch of a blind check, because a later part gives away the earlier answers. A change to one part, even only to its accepted or rejected wordings, is a new version of that part and of every later one, so they all need a new check. A repair can't change the answer of a part with `in_words`, as both have to change together. One-sided checks and `merqa review` leave multi-part questions out.

### Traps left out on 28 December 2026

In the check of 1,800 questions recorded that day, three of the 198 traps were faulty. Their clips did show what they asked about, such as blue lights where a police car had them on. **We decided to leave them out after seeing the results**, so here is what it changed:

- With them, one run got 26 of 29 traps right in its largest group, just short of 90%, so none of that group counted. That gave 1,049 questions found right twice.
- Without them, it got 25 of 26, and 1,417 were found right twice.
- All 29 traps in that group were read, not only the ones missed. One of the three left out had been answered correctly by both runs. A fourth that was debatable was kept, and still counts as a miss.
- The limit stayed at 90%.

Separately, 23 replies went by stills because a video wouldn't open. They count neither way, which left 18 of those 1,417 undecided.

### The hearing test, widened on 28 December 2026

In the check of 204 questions recorded later that day, both runs failed the self-test's hearing part. The five beeps are at 1, 2.5, 6, 7 and 8.5 seconds. A model that listens in steps of a second already passed if it named the seconds with a beep in them by their starts: 1, 2, 3, 6, 7 and 8. These runs gave the middles of the same six seconds: 1.5, 2.5, 3.5, 6.5, 7.5 and 8.5. **We decided to accept that after seeing the results**, so here is what it changed:

- It let 24 questions about speech or sound count. Both runs had the right answer to all 24.
- For nearly all of them, both runs' replies quote what was said or describe the sound, such as a dog barking as a radio message ends. That was read before the change.
- Without it, those 24 would have stayed undecided.

In the same check, 8 replies went by stills because a video wouldn't open, and count neither way. In the repairs that went with it, 9 of the 264 replies weren't used: 6 went by stills, and 3 wanted to withdraw a question over a detail that can be seen in the footage. Those questions keep their open issues.

### Repairs not used on 28 December 2026

In the third check that day, 8 of the 189 repair replies weren't used, because we could show they were wrong:

- 3 wanted to withdraw a question over a detail that can be seen in the footage: a small sticker on a car, and what a sign says.
- 3 changed when a car reverses. Those times come from the car's own gear and speed, which are better evidence than the picture.
- 2 said that two cameras showed the same moment, when the recordings are over 20 minutes apart.

Those questions keep their open issues. Three replies in the blind part went by stills, and count neither way.

In the same check, the two runs said "yes" to only 13 and 10 of the 25 yes/no questions whose answer is yes. That's short of the 60% needed, so none of the yes/no answers count, right or wrong, and those questions stay as they were.

In the fourth check that day, 11 of the 72 repair replies weren't used:

- 1 wanted to withdraw a question because a sign couldn't be read. It can.
- 3 changed an answer that the footage shows was right: which side of the picture a ringing phone is on, whether a suitcase is on the ground, and how far apart two recordings started.
- 3 changed how many laughs or door sounds there are, against people's own labels, over sounds that are faint or covered by others.
- 1 swapped in a wrong option that an earlier check had found could be argued for.
- 3 went by stills, because the video wouldn't open.

Those questions keep their open issues too. In the blind part, 22 replies went partly by stills, for the same reason, and count neither way.

### Traps left out on 29 December 2026

In that day's third check, two of the 27 traps were faulty: their clips did show what they asked about. **We decided to leave them out after seeing the results**, so here is what it changed:

- One asks for an officer telling a bleeding man to sit down. The footage's own transcript has "Sit down man, sit down" in that clip, while he's being treated. The other asks whether a vehicle picks somebody up. MEVA's own labels have luggage being loaded and two people getting into a car in that clip.
- With them, one run got 23 of 27 right, short of 90%, so nothing in the main blind part counted. The other got 25 of 27.
- Without them, the runs got 23 and 25 of 25, and 112 questions were found right twice. 15 of those had passed before.
- All 27 traps were read, not only the ones missed. Both runs had missed both faulty ones. The other two misses still count. One was debatable, as its clip has bystanders shouting something close to what it asks about.
- The limit stayed at 90%.

### Repairs not used on 29 December 2026

In that day's second check, 39 of the 481 repair replies weren't used:

- 13 changed how many people speak in a meeting, or how often a word is said. The dataset's own transcripts, which people made, agree with our answers.
- 7 changed an answer, and stills of the footage didn't show that the change was right.
- 5 judged a question about five minutes of footage from less than two of them.
- 4 wanted to remove most of the moments that people had marked. Nothing would have checked those again.
- 4 wanted to withdraw a question because small writing couldn't be read. This model often misses small details.
- 2 changed who laughs, or when, against people's own labels.
- 3 changed a question in a way that was wrong or didn't match the reason given: one removed a moment when somebody is lying on a bench.
- 1 wanted to withdraw a question that is meant to have no answer.

2 more couldn't be applied. All the questions keep their open issues, except the ones about meetings, which were settled from the transcripts.

A stronger model, Gemini Neon, did most of the part that was told the answer, before a switch to the usual one, Gemini Helium. Each model's replies are recorded and judged separately. Helium's 15 weren't enough to include any planted wrong answers, so they count neither way, which left 5 questions without a result.

### Wrong options and empty answers, checked on 31 December 2026

Two kinds of new question rest on something *not* being in the footage. An AI model looked at stills before these were settled. That isn't a blind check: it knew the answers.

- **Wrong options in `choose_all` questions about MEVA.** A detector found people in every recording asked about, one frame every two seconds. The 16 that looked most like each wrong option were then looked at, with extra stills where they weren't enough. 17 options were dropped because the same person, or someone alike, did something close to it. One question went completely, because none of its wrong options was safe. Three more, from MEVA, Street Scene and EgoLife, went for being nearly the same as others.
- **HD-EPIC questions where nothing fits.** They were written from the narrations. The 24 frames most like each thing asked about were looked at, and so was every gap of over 20 seconds in the narrations. 26 of the 27 held up. One about an electric blender was retired, because that person uses an electric hand mixer.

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
- Run `cuts` after the other importers, then `haystack`, `hard`, `choose`, `alerts` and `transcribe`, because they use other sources' questions or clips.
- `cuts` leaves out multi-part questions. `haystack` asks some of them, but only over its biggest mix.
- Finish with `merqa record`, then `merqa check --questions data/candidates`.

**Adding a source:** read its licence first, then copy the nearest importer. Use `Out` from [merqa/build/common.py](../merqa/build/common.py), which rejects questions that break the rules. Look at the footage before trusting labels: past problems include clocks out by 9 seconds, events too small to see, and labels lasting far longer than the action.

## How many answers are wrong

`merqa spotcheck` draws a random sample of every question and plays each one's footage on a page, for a person to judge with a click or two.

```
merqa spotcheck make $Q --media media --out spotcheck       # outside the repository
merqa spotcheck serve --media media --out spotcheck         # then open http://127.0.0.1:8771
merqa spotcheck report --out spotcheck                      # the error rate so far, with its 95% range
merqa spotcheck record --out spotcheck                      # add the verdicts to the questions' reviews
```

- Every question that can be checked quickly has the same chance of being picked, and the order is such that stopping early still leaves a fair sample. `sample.json` counts what was left out, and why. The error rate says nothing about those.
- Multiple choice and yes or no questions are answered before our answer is shown. The rest show it, so a "right" there is recorded as `told`. It gives `evidence_person`, and never passes a question by itself.
- Where the footage is long, only marked moments are played. That's recorded as `part`, with what was played in the note, because it can't show that nothing was missed elsewhere.
