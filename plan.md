# MERQA-bench plan

Draft 2, 23 December 2026, revised after an independent review of draft 1. Much of it is now built; section 10 has the progress.

Items marked **[decided]** were settled by the project owner. Everything else is a proposal, and all numbers are starting points to test in the trial and pilot.

## 1. Goal

Measure how well a system finds things in video and audio, and answers questions about them, across many kinds of camera.

**Fixed requirements [decided]**
1. Public and non-commercial, with open-source code. Data that carries a non-commercial licence isn't "open source" by the usual definition, so we describe it as "open code, non-commercial data".
2. Scoring is 100% objective. A program does all of it, with no LLM judge.
3. Covers CCTV, body-worn, vehicle, drone, film and general video.
4. Questions use video, audio, both, or several streams together.
5. Several thousand questions, reusing existing questions and labels where possible.
6. Every question defines its search scope carefully.
7. Some questions have "can't tell" as the right answer.
8. The dataset has development, held-out and lockbox tiers.
9. We don't host video. A script downloads it.
10. Questions are spread over four axes as well as camera type: how many devices are needed, what has to be understood, how much reasoning is needed, and haystack size. Haystacks range from minutes to hundreds of hours.

**Not in version 1:** conversations and follow-up questions, free-text answers, live streams, working out the scope from the wording, and drawing boxes around objects.

## 2. What's in it

### Kinds of question

Every question is placed on these axes, separate from camera category. The full rules are in [taxonomy.md](taxonomy.md).

| Axis | Values |
|---|---|
| Devices | single; search many, where any one is enough; combine, where several are needed together |
| Understanding | still image; action; reading; speech; sound; sound and picture together |
| Reasoning | search; detail; combine facts; multi-step |
| Haystack | tiny (under 5 minutes); small (to 1 hour); medium (1–10 hours); large (10–100 hours); huge (over 100 hours) |
| Asked with | text only; text and a picture |

A person records only what the question needs, whether devices must be combined, and the steps to the answer. A program works out the axis values from those.

This is used to draw a profile of each system, and to test a system only on the kinds of question it supports.

**Target mix** for held-out, lockbox and the core part of development:

| Devices | | Understanding | | Reasoning | |
|---|---|---|---|---|---|
| Single | 45% | Still image | 28% | Search | 35% |
| Search many | 30% | Action | 32% | Detail | 25% |
| Combine | 25% | Reading | 10% | Combine facts | 25% |
| | | Speech | 12% | Multi-step | 15% |
| | | Sound | 6% | | |
| | | Sound and picture | 12% | | |

**Haystack mix:** tiny 15%, small 25%, medium 30%, large 20%, huge 10%.

So 30% need audio. Drone and vehicle footage is mostly silent, so indoor, body-worn, general video and film need about 50–60% each. Not every combination needs filling: no group is given a score unless it has at least 50 questions.

The rest of development won't match this. Most of it is generated from labels, so it will lean heavily to Single and Search. It can still cover haystack size well, because many questions can share one large collection.

### Haystacks

**No question searches more than 1,000 hours [decided].** The limit was 400 until the hard set was added. Downloads matter as much as hours: a proposed limit is about 150 GB for any one collection. All of MEVA, at 476 GB, is too much.

Large scopes are built as **named collections** that many questions share. A system can then load a collection once, and a question's scope can just name it.

| Possible collection | Footage | Labels |
|---|---|---|
| MEVA, evaluation part | 64 hours, 108 GB | Complete for its event types, by its own account |
| MEVA, extended | about 150 hours, 145 GB: the evaluation part plus the other clips with the smallest files | Complete for 64 hours, partly labelled beyond that |
| AMI meetings | about 100 hours | Speech transcripts |
| EPIC-KITCHENS | about 100 hours | Actions and sounds, not complete |
| EgoLife | about 266 hours, six wearers. Download size to check | Captions and transcripts |

- **Small files can mean poor footage.** Some of the smallest MEVA files work out at very low data rates, so they need checking by eye before they're used.
- **Any dataset can be added to any haystack.** Footage already downloaded for other questions makes a haystack bigger at no extra download cost. For example, 64 hours of MEVA plus 100 hours of AMI and 100 of EPIC gives about 264 hours.
- **Added footage must not contain a match.** That's easy to be sure of for something specific, or for something that can't happen there, such as a vehicle making a U-turn in a kitchen. It isn't for "find every time someone picks something up".
- **Keep plenty of similar footage too.** A system can rule out kitchens quickly when looking for a van. Each question records total hours and *similar* hours (same camera category), and both are reported.
- **Clip names, folders and metadata are neutral**, so a system can't skip a dataset by its name.
- **Held-out haystacks use no development footage.** A system could recognise it and skip it.
- **Sizes are nested in development.** The same question is asked over, say, 10 minutes, 1 hour, 10 hours and 64 hours, with the answer checked at each size. This shows how fast a system degrades.
- **Never nested in held-out.** The small version would show where to look in the large one.
- **Loading cost is reported separately**, in total and per hour of footage. Otherwise only big budgets could be compared fairly.

**Labels run out at the large end.** MEVA's 64 complete hours contain only 36 event types, and all but one happen more than 10 times. Splitting by day, site and hour gives a few hundred medium questions, but only about 30 above 10 hours, many of them overlapping. So most large and huge questions must describe one specific moment, as in "Find the man in a yellow hat loading a bicycle into a van". See "Complete labels" in section 5.

### Categories

| Category | Development | Held-out | Lockbox | Main development sources |
|---|---|---|---|---|
| Fixed CCTV and street | 1,290 | 120 | 60 | MEVA, CHAD, MAVD, WILDTRACK, AGH, RoundaboutHD |
| Indoor fixed cameras | 1,250 | 90 | 45 | MultiSensor-Home, AMI, STARSS23 |
| Body-worn and first-person | 1,300 | 120 | 60 | HD-EPIC, EPIC, SuperMemory-VQA, MA-EgoQA, police clips |
| Vehicle | 350 | 70 | 35 | L2D, PIE, JAAD |
| Drone | 200 | 70 | 35 | KABR |
| General video | 740 | 60 | 30 | Perception Test, Out the Window, AgentVidBench |
| Film | 770 | 70 | 35 | MF2, NIST DVU, short clips |
| **Total** | **5,900** | **600** | **300** | |
| Core development (all categories) | **+300** | | | written in the pilot |

Development is a ceiling, not a promise. It shrinks if sources fail their checks. Held-out and lockbox sizes are set after the trial has measured how long a question takes. Police body-worn is inside the third category because it is too small to report alone.

### How development questions are made

| Route | Number | How |
|---|---|---|
| Our own existing questions | about 650 | Convert to the new format, with a new scope and rule |
| Imported ready-made questions | about 1,470 | Convert, check scope and evidence |
| Generated from timed labels | up to 3,730 | A person writes wording and rule per event type; a script does the rest |
| Core development | 300 | Newly written in the pilot, to the same mix and checks as held-out |

### Answer balance

In held-out, lockbox and core development:
- "Yes" and "no" are equally common among `yes_no` questions that have an answer.
- About 10% of all questions are "can't tell", and about 10% of `find_all` and `count` questions have the answer nothing or 0.
- No question type is more than 40% of a category.
- MF2's true/false pairs are at most a third of film in any headline score, and score only if both halves are right.

## 3. Tiers

| Tier | Public | Use |
|---|---|---|
| Development | Questions, answers, footage links | Anything, including training and tuning |
| Held-out | Questions and footage links | Comparing systems; only totals are returned |
| Lockbox | Nothing until it's used | Rare final check |

- **Split by recording group**, never by question. A recording group is everything recorded at one place in one session, on all cameras. Different clips of one film are one group.
- Held-out and lockbox questions are newly written and checked by two people. They must not be answerable by looking up a source dataset's public labels.
- Held-out returns only the headline, and scores for categories and axis values with at least 50 questions. Finer breakdowns would reveal individual answers.
- Held-out runs are limited per owner, not per system (proposed: two a month). Every run is logged.
- Nobody reads individual lockbox failures. If someone does, those questions move to development and are replaced.
- The lockbox can be used more than once, but only for major releases, and each use is recorded. Running it on a system behind somebody else's API shows them the questions, so those runs are avoided or noted.
- People who tune a system don't write or check held-out or lockbox questions.

### Footage for held-out and lockbox

This must be settled before writing starts. The target is at least 25 recording groups per category in held-out and 12 in lockbox. A category that misses it is still included, but its own score isn't reported.

| Category | Candidate footage, none of it used in development | Position |
|---|---|---|
| CCTV | MEVA sessions with no published annotations | Good. Silent |
| Indoor | Unused AMI meetings; MEVA indoor cameras | Good, if AMI's server returns |
| Body-worn | Unused Chicago clips; unused EPIC videos | Good |
| Vehicle | BDD100K, which allows not-for-profit use | Likely. Audio unchecked |
| Drone | MEVA drone footage; A2Seek if licensed | **Weak.** Probably too few groups |
| General | Perception Test's test split, whose labels are withheld | Good |
| Film | Blender open movies; unused public-domain films | Good. Rights outside the US need checking |

**Limits of this.** Systems run on their owner's machine, so an owner could answer held-out questions by hand. Results are marked "self-run" or "run by us". Lockbox is only ever run by us.

## 4. Data format

Questions and answers live in separate files, so held-out answers can be kept back. Files are JSON. The examples below use YAML only because it's easier to read. YAML turns `no` into false and `12:30` into a number.

### Source clip
```yaml
- id: meva-school-g421-0315-1550
  dataset: meva
  group: meva-school-0315-1550        # recording group, used for splitting
  camera: G421
  video: {url: ..., sha256: ..., licence: CC-BY-4.0}
  audio: null                         # separate file, if any, with its offset in seconds
  microphones: []                     # audio-only clips that recorded the same scene
  part: {start: 0.0, end: 180.0}      # seconds in the original file
  start_utc: "2018-03-15T19:50:00Z"   # when the part starts; null if it was never published
  timezone: America/Indiana/Indianapolis   # where it was filmed, for working out local time; null if not known
  clock: real                         # or nominal: right between this source's clips, but the date or time zone isn't known
  sync_error: 0.5                     # seconds this clock may be out against other clips
  sync: null                          # clips with the same name here started at the same moment
  has_audio: false
  gaps: []
```

**Times.** All clock times are UTC: in clips, in questions ("between 19:00 and 20:00 UTC on 15 March") and in `now`. A time such as 5:38 in a question means minutes and seconds from the start of the clip, and the question's rule says so. Answers give a clip and seconds from its start, so the UTC time of any moment is `start_utc` plus those seconds. A clip is one continuous recording. The file it sits in is only a container, so clips can be packed together without changing a question.

**Packed files.** EgoLife comes as 13,718 half-minute pieces. They're joined into 194 recordings, one file for each camera and clock hour. `sources/egolife/pack.json` lists which pieces go where, and `merqa pack` makes the files. Each piece is placed at its recorded start time, because laying them end to end would drift by seconds over an hour. Scopes still end at the moment a question is asked, so a system must not look past the scope's end, even though the file goes on.

Other sources go through two commands:
1. `merqa convert` makes the standard edition, one file per original, with a key frame wherever a clip or scope starts.
2. `merqa join` puts those into fewer files of up to an hour without encoding again. Only clips a decoder treats alike share a file. `packed.json`, kept with the files, says where each one went, so clips and questions don't change.

Systems read the packed files directly, and `merqa export --media` gives each clip's place in them. Staying inside a question's scope is the system's job.

### Question
```yaml
- id: basket-carried-all
  type: find_all
  question: Find every time someone carries the fruit basket.
  rule: The basket is off the surface and in someone's hand. Touching it does not count.
  merge_gap: 5
  scope:
    - {clip: kitchen-1000, start: 0, end: 900}
    - {clip: corridor-1000, start: 0, end: 900}
    # or a shared collection:  - {collection: meva-64h}
  use: [video]                        # what may be used: video, audio or both
  now: "2026-09-23T18:00:00+01:00"    # only if the wording uses relative time
  options: null                       # for choice
  taxonomy: {needs: [motion], combine: false, steps: [find]}   # never shown to the system
```

### Answer
```yaml
- id: basket-carried-all
  events:
    - - {clip: kitchen-1000, start: 131.0, end: 139.0}
      - {clip: corridor-1000, start: 137.0, end: 145.0}
  ignore: [{clip: kitchen-1000, start: 402.0, end: 405.0}]
  checking: core
  pair_id: null                       # links can't-tell pairs, true/false pairs and rewordings
  provenance: {route: own, source_label: ..., checked_by: [a, b]}
```

For questions that aren't `find`, the answer also has `value`, such as `B`, `yes`, `3` or `cant_tell`. `evidence: all` means every listed event is needed; the default is `any`. In `read_text` answers, `?` marks a character nobody can read. For `find_first` and `find_last`, all events are listed and the scorer picks the right one.

### Reply
```yaml
- id: basket-carried-all
  ranges: [{clip: kitchen-1000, start: 130.0, end: 140.0, confidence: 0.9}]
- id: van-colour
  answer: B
  probabilities: {A: 0.1, B: 0.7, C: 0.1, D: 0.05, cant_tell: 0.05}   # optional
  ranges: [...]
```

All times in questions, answers and replies are seconds **from the start of the delivered clip**. The clip record's `part` says where that is in the original file, so the fetch script can cut it. A checker rejects bad files before anything is scored.

## 5. Question rules

### Types

| Type | Reply |
|---|---|
| `find_all` | ranges, possibly none |
| `find_first`, `find_last` | one range, or none |
| `find_one` | one range, for a described moment that happens once |
| `count` | whole number or `cant_tell` |
| `yes_no` | `yes`, `no` or `cant_tell` |
| `choice` | one of four to eight options or `cant_tell` |
| `read_text` | short text or `cant_tell` |

### Scope
- An explicit list of clips with start and end times. The system always receives it.
- The wording must describe the same footage as the scope.
- Ranges outside the scope are wrong.
- The full scope must have been checked before a label says all, none, first, last or a number.
- Systems may have more footage loaded than the scope covers.

### "Can't tell"
- It means the footage doesn't settle the question for anyone. It isn't a way to say "I'm not sure".
- **The test: could it have happened without being recorded?** For "Did anyone enter?", the answer is `no` if the door is visible throughout, apart from gaps too short for someone to enter. It is `cant_tell` if the door is hidden for long enough. `rule` says what must be visible and how long is long enough.
- "Is anyone seen entering?" is `no` if nobody is seen. Both wordings are used with both kinds of answer, so the wording isn't a clue.
- It is an allowed reply on every type except `find`.
- Agreement between checkers on these questions is measured separately.

**Pairs.** One good way to make them is to take an answerable question and remove the clip or sound that answers it. But if both halves are public, comparing their scopes gives the answer away. So:
- In held-out, only one half of a pair is ever used.
- Scope also shrinks on some questions that stay answerable.
- Both halves may appear in development, and in lockbox.
- Removing footage can turn an answer into "no" or a smaller number instead. A person checks which it is.

### Complete labels

`find_all`, `find_first`, `find_last`, `count`, `no` and "nothing" are only allowed when one of these is true:
- A person has watched or listened to the whole scope for that question.
- The source says its labels are complete for that event type, **and** it passed the whole-scope check in section 7.

**Large haystacks.** Nobody can watch 100 hours for each question. For `find_one`, and for detail questions about that one moment, this is enough instead:
1. The writer picks a real moment and describes it closely enough that a second match is unlikely.
   - Add details about the background, nearby objects, or what happened just before or after: "...into a white van parked beside a skip, just after a bus pulls away".
   - Being unique matters most. If in doubt, add another detail; these questions stay hard, because the system has to find the moment and check every detail.
   - Prefer details with near-matches elsewhere, such as other people loading vans, so that every detail matters.
   - Don't name the camera, date or time unless the scope is already limited to it. That shrinks the haystack.
   - Every detail must be clearly visible or audible, and must be true of the labelled moment.
2. At least three different search methods look for other matches across the whole scope. A person checks the top 20 from each.
3. If another match is found, it's added as a correct answer or the question is reworded.
4. If a system later finds a real match, the label is corrected and everyone is rescored.

At this size, `count`, `find_all`, "no" and "nothing" still need complete labels. "Can't tell" does too.

Everything else can only be used for `choice`, `yes`, and other questions where one piece of evidence settles it. Footage with areas its labellers skipped, as in MEVA, is left out unless a person has checked it.

### Wording
- No judgement words, such as "suspicious".
- `rule` settles borderline cases, and is written before labelling.
- `merge_gap` says when two occurrences are one event.
- Wrong options come from the same footage. Order is shuffled with a fixed seed.

### Audio
- An utterance starts at its first word and ends at its last. Pauses shorter than `merge_gap` by the same person don't split it.
- Repeated short sounds, such as knocks, are one event if the gaps are shorter than `merge_gap`.
- Default `merge_gap` is 1 second for speech and 2 seconds for sounds.
- `merge_gap` applies to one person or thing at a time. Two people acting close together are two events.
- Checkers use headphones at a fixed volume. A sound counts only when it's clear at that level.
- Sounds that fade in or out aren't used where exact boundaries matter.

## 6. Scoring

The rules below will be published with reference code and a table of worked cases. Where text and code disagree, the code is right.

### Matching ranges
1. Cut each range to the scope. A range wholly outside it is wrong. All events last at least 0.5 seconds.
2. Take ranges from most to least confident. Ties keep the order they were sent.
3. **Found:** the range covers at least half the event or 5 seconds of it, whichever is shorter. It must also either have IoU above 0.5, or be no longer than the largest of 10 seconds and three times the event, and no longer than half that clip's scope.
4. **Found with boundaries:** IoU above 0.5, or start and end each within 3 seconds while overlapping.
5. Each range is handled once, in this order:
   - If it finds an event not found yet, it's right. If several fit, take the one with the highest IoU.
   - If at least half of it lies inside an event already found, on any camera, it's dropped.
   - If at least half of it lies inside an `ignore` range, it's dropped.
   - Otherwise it's wrong.

A system's ranges are not joined together. The checker rejects questions where an `ignore` range overlaps an event, where an unclear moment could change which event is first or last, or where "first" depends on a gap smaller than the clock error.

### Score for each question (0 to 1)

| Type | Score |
|---|---|
| `find_all` | F1 using **found**. If there are no events: 1 if no wrong ranges, otherwise 0 |
| `find_first`, `find_last` | 1 if the most confident range finds the right event. If there are no events: 1 for an empty reply |
| `find_one` | 1 if the most confident range finds the event, otherwise 0. Whether it's in the first 5 or 12 is also reported |
| `count`, `yes_no`, `choice` | 1 if equal, otherwise 0 |
| `read_text` | `1 - edits / length of the longer text`, after removing case, spaces and punctuation; below 0.5 scores 0. `?` matches any one character |

Missing or invalid replies score 0. Each question has a published time limit, and a later reply counts as missing.

### Stopping easy points
Replying with 10-second tiles across the whole scope scores well when the scope is short or crowded. In a test of these rules on made-up scenes, tiling scored 0.50 on a 23-second scope with one event, but 0.06 on 300 seconds with one event and 0.18 with three.

So the checker works out the tiling score for every `find_all` question and rejects it above 0.3. Short clips are grouped, so that one question covers several clips.

### Headline
- **MERQA score:** the average of the seven category scores. No source counts as more than 200 questions of its category, and a category left with fewer than 500 counts for proportionally less.
- Uncertainty comes from resampling recording groups, not questions.
- When comparing two systems, use the same questions for both and report the difference with its range.

**What it can show.** With 600 held-out questions, a difference of roughly 7–8 points between two systems is detectable, and about 11 on lockbox. In one small category it takes more than 20. So category scores describe a system; they don't rank close ones. These figures assume 50% accuracy and are re-estimated from the pilot.

### Reported beside it
On development, all of these. On held-out, only the headline, categories and axis profile.
- **In-range score:** the score on the kinds of question the system says it supports, with the share covered. In the headline, unsupported questions score 0.
- **A profile over the four axes**, as bars and heatmaps, with a curve for haystack size. For example, a system may be strong on still images and weak on actions.
- The same score using **found with boundaries**.
- Scores by question type, route and source.
- A chance-corrected score, where 0 is guessing and 1 is perfect.
- **Answer and evidence both right**, for `count`, `yes_no`, `choice` and `read_text`. Evidence must reach F1 of at least 0.5, so covering the whole scope doesn't pass. "Can't tell" and "nothing" answers are left out.
- "Can't tell": how often it's said when right, and how often it's said wrongly.
- Probability score for `yes_no` and `choice`, if given.
- Cost, time and amount of footage processed. Loading footage in advance is reported separately from answering.
- Simple baselines: always "can't tell", always "no", always "yes", the commonest answer, tiling, one range over the whole scope, and a model given only the question text.

### Testing parts separately

| Track | Given | Scored on |
|---|---|---|
| Full | question and scope | everything above |
| Search | question and scope | ranked ranges: average precision, events in the first 5 and 12 |
| Filter | a mixed list of right and wrong ranges | which are kept |
| Answer only | question and the right evidence ranges | the answer |

Only the full track produces a MERQA score. Comparing "answer only" with "full", for each kind of question, shows whether a system fails at finding or at understanding.

## 7. Making and checking labels

### Checking levels
- **Core:** two people check independently, and a third settles disagreements. All held-out and lockbox questions, and the 300 core development questions.
- **Extended:** the rest of development. Checked by sample.

### Sample check for each source
1. Take 100 random candidates from sources supplying 300 or more questions, and 50 from smaller ones. Check them against the footage.
2. Record each as right, wrong or unclear.
3. **Also watch at least 10 whole scopes from start to finish** and list anything the labels missed. Checking only listed events can't reveal missing ones.
4. Accept the source if at most 3 of 100 (or 1 of 50) are wrong, at most 5% are unclear, and no more than 1 of the 10 scopes has a missed event. If only the last test fails, the source can still be used for questions that don't need complete labels.
5. Otherwise fix the cause and draw a new sample, or drop the source.
6. Publish the result. With 3 wrong in 100, the true rate could still be up to about 9%.

Our own 650 questions are different: a person checks every one, because no earlier human check is recorded.

### Automatic checks on every question
- The format is valid, and every event is inside the scope.
- Two events by the same person or thing aren't closer than `merge_gap`.
- The tiling score is 0.3 or less.
- Both halves of a pair are in the same tier, and never both in held-out.
- **Without the footage:** three models answer from the text alone, with options in different orders. Drop questions they get right reliably. Pairs are tested as a pair, since always giving the same answer gets one half right.
- No personal data, such as a private person's name, birth date or address.

Models may draft questions and labels, and test questions this way. They never score answers.

### Corrections
Anyone can report a label. If a person confirms the problem, the label is fixed in the next version and all listed systems are rescored. Scores always name the dataset version.

## 8. Getting the footage

- One command: `merqa fetch --tier development`.
- It downloads originals and checks them. `merqa convert` then makes the standard edition: 1,280 pixels, up to 30 frames a second, AV1. Scores on original files are labelled separately. See [docs/footage.md](docs/footage.md).
- Sources needing an account or agreement are fetched by the user first.
- Film clips and videos without a permitted download are supplied by the user, and the script checks them.
- An official development score needs every question that the script can fetch. Questions needing user-supplied video (police and film clips, about 5%) form an optional extra set with its own score.
- On held-out, nobody can skip questions. If footage disappears, those questions are retired for everyone.
- Links are tested monthly. Dead questions are retired in the next version.
- Each source's licence and citation travel with its clips.

## 9. Software

```
merqa/
  schema/       format and checker, with a full example of every question type
  taxonomy/     axis values and capability filter
  score/        scorer and visual reports
  fetch/        downloading and cutting
  build/        one importer per source
  review/       simple page for people to check labels
data/
  sources/      clips and licences
  development/  questions and answers
  heldout/      questions only
adapters/       examples for connecting systems
tests/
```

- Python, with few dependencies. The scorer needs no network, GPU or video.
- Held-out answers and all lockbox files live in a separate private repository.
- An adapter takes a questions file and a folder of clips, and writes a replies file. Nothing else is assumed about a system.
- Every scoring rule in section 6 has tests, including attempts to cheat it.

## 10. Stages

**Progress, 25 December 2026.** Stage 1's format, checker, scorer, report and tests are written; a second person's separate scorer is still needed. There are 6,603 candidate questions. `reva` 973 is 922 of ReVA's own and 51 we wrote. The others are `okutama` 105, `meva` 1,044, `holoassist` 434, `starss23` 384, `cuts` 379, `hdepic` 366, `egolife` 355, `minerva` 300, `notsofar` 260, `multisensor_home` 244, `haystack` 241, `kabr` 215, `l2d` 209, `mf2` 164, `pie` 159, `chicago` 130, `roundabout` 155, `agentvid` 97, `otw` 78, `police` 77, `chad` 70, `meva_uav` 57, `wildtrack` 52, `toulouse` 30, `agh` 25. The mixed haystacks ask other sources' most specific questions again over 67 or 236 hours of footage from several datasets. No source has had its sample check yet.

**Labels are expected to need several rounds of fixing.** So label checking isn't a gate on building: it's needed before scores are published. Fixes are kept apart from generated questions and reapplied on every rebuild, saved replies can be scored again, and `merqa suspects` lists the labels that systems dispute (see the README). Held-out and lockbox questions are frozen last, after the importers have been through a few rounds on development questions.

Four rules came out of looking at the footage:
- **Check clocks by eye before pairing cameras.** MEVA's drone clocks turned out to be about 9 seconds behind its ground cameras. The same cars, seen from both, showed it. The importer corrects for it and stays 6 seconds clear of any change of view.
- **Small events are optional.** Many MEVA labels are of people or vehicles too small to make out. Events under 50 pixels tall go in `ignore`, and counts, "no" and ordering questions avoid them.
- **Look at the longest labels.** In MultiSensor-Home, "turns on a lamp" normally takes two seconds, but one label lasted 15 and showed somebody at a window blind. Recordings with a lamp label over 8 seconds are left out.
- **Check who is labelled.** In Toulouse Campus only the actors are, so a question can't say "the only person there".

| Stage | Work | Finished when |
|---|---|---|
| **0. People and footage** | Agree who writes and checks. List held-out footage and count its recording groups | Both are written down |
| **1. Format and scorer** | Schema, checker, scorer, tests, on made-up scenes with no video | Every rule in section 6 has a passing test, two people's separate code gives the same scores, and tiling and other tricks score low |
| **2. Trial** | About 30 questions covering every question type and every value on the axes up to a 10-hour haystack, on AGH, WILDTRACK, MEVA and one source with sound (MultiSensor-Home). Time 20 of them from writing to final check | Someone else can fetch, run and score from the README alone, and hours per question are known |
| **3. Source checks** | MEVA, MultiSensor-Home, Perception Test, HD-EPIC and KABR first, then the rest | Each source is accepted, limited or dropped |
| **4. Pilot** | Write the 300 core development questions. Run at least two real systems and the baselines | Two checkers agree on at least 90% of answers; repeat runs of one system differ by less than 3 points; every axis value has been tried, including one haystack over 100 hours |
| **5. Freeze** | Settle rules, numbers and tier sizes | Version 1 format published |
| **6. Development set** | Import, generate and check | Every source used has passed |
| **7. Held-out and lockbox** | Write and check the new questions | Two people agree on each |
| **8. Release** | Report, leaderboard, first results | Public |

Stages 6 and 7 can overlap. If time is short, release development and held-out first and add lockbox later.

**Human effort.** The review estimated 600 to 1,300 hours for 900 new questions, before any that are thrown away. That rests on guesses: 20 minutes to write one, two checks at 1.5 times the footage length, and 5 minutes to settle it. The trial replaces those guesses. Models can draft questions, but people write the hardest ones, and two people still check every one.

## 11. Main risks

| Risk | Response |
|---|---|
| Large haystacks hide matches nobody labelled | Specific `find_one` questions, several search methods, corrections with rescoring |
| Large haystacks cost too much to download or process | Shared collections; systems can declare a smaller limit and get an in-range score |
| Too little human time for new questions | Measure in the trial, then set tier sizes to fit |
| Labels miss occurrences | Sample checks; use `find_all`, counts and "no" only where completeness is claimed or checked |
| Development is mostly simple, single-camera search questions | Report by axis and route; 300 core questions match the held-out mix |
| Drone and vehicle are too small | Ask A2Seek's authors for a licence; review Nexar's terms; label MEVA's drone footage |
| Footage disappears | Prefer stable sources, especially for held-out |
| Models already know the public datasets or films | Text-only check; new questions in held-out |
| Licences conflict or don't allow this use | Record per clip; ask authors where unclear |

## 12. Decisions needed

1. Who writes and checks the held-out and lockbox questions? At least three people are needed, and none can be tuning a system on them.
2. Who runs held-out and lockbox scoring?
3. Is the target mix on the four axes right? In particular, 15% multi-step, 25% needing several devices together, and 30% over 10 hours.
4. Settled on 2 January 2027: small categories count for less. See [docs/scoring.md](docs/scoring.md#the-headline).
5. Can we record new footage, especially with sound from several cameras?
