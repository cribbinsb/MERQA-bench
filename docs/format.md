# Data files

```
data/
  sources/<source>/clips.json          the footage
  sources/<source>/collections.json    named groups of clips, shared by many questions
  sources/hard/dates.json              made-up dates for the hard set's mixes (see footage.md)
  sources/<source>/cameras.json        where the cameras are, for sources that have it
  sources/<source>/pack.json           how short pieces are joined, for sources that need it
  candidates/<source>/questions.json   questions
  candidates/<source>/answers.json     answers, never shown to a system
  candidates/<source>/attention.json   fixes that no longer fit and need another look
  written/<source>.json                questions written by hand, before import
  written/<source>-asked.json          more of them, reworked from an earlier test set of our own
  written/<source>-sequences.json      multi-part questions
  fixes/<source>.jsonl                 corrections, applied on every rebuild
  records/<source>.jsonl               every version of every question and answer, in full
  history/<source>.jsonl               every change to every question
  reviews/<source>.jsonl               who has checked which question, and what they found
  verifiers.jsonl                      who and what checks questions: people, AI models with their prompts, and programs
  prompts/<fingerprint>.md             the exact prompts
  runs/<run>.json                      everything a model was shown and said in one sitting
  issues/<source>.jsonl                possible problems for a later checker to look into
  origins.json                         where each group of questions came from
```

`candidates` holds everything until labels have been checked. Checked questions will move to `development`, which is the default folder for the tools; until then, pass `--questions data/candidates`.

`merqa check` rejects anything that breaks the rules below.

## Clip

A clip is one continuous recording from one device. The file it sits in is only a container, so a file can hold many clips.

```json
{"id": "meva-2018-03-05-14-05-00-14-09-59-bus-G506", "dataset": "meva", "category": "cctv",
 "group": "meva-2018-03-05-14", "camera": "G506",
 "video": {"file": "MEVA/videos/....avi", "url": "https://...", "bytes": 1234, "licence": "CC-BY-4.0"},
 "part": {"start": 0, "end": 299.0},
 "start_utc": "2018-03-05T19:05:00Z", "timezone": "America/Indiana/Indianapolis", "clock": "real", "sync_error": 1.0,
 "has_audio": false}
```

- **`group`** is everything recorded at one place in one session. Tiers are split by group, and uncertainty is worked out from groups.
- **`video`, `audio`**: at least one. `audio` is for sound in a separate file. `member` names a file inside a zip, and `packed` means the file is made by `merqa pack`.
- **`part`**: where the clip sits in the file, in seconds.
- **`start_utc`** is always UTC and ends in `Z`. It's missing or `null` if the time was never published.
- **`clock`**: `real`, or `nominal` if the date or time zone is made up. Nominal times are still right between clips of the same source.
- **`sync`**: clips with the same name here started at the same moment, even if nobody knows when that was.
- **`warning`** says what's distressing in the clip. The explorer shows it before the clip can be played.

## Camera layout

`cameras.json` says where a source's cameras are. MEVA, RoundaboutHD, WILDTRACK, CHAD, MultiSensor-Home and Toulouse Campus have one. The first three come from camera calibration. The others are read off the publisher's map or floor plan, so they're rough, and CHAD and MultiSensor-Home have directions but no positions.

```json
{"areas": {"loading dock": "garage doors and a loading bay facing the east end of the hospital"},
 "cameras": [{"camera": "G301", "at": "hospital", "indoors": false, "sees": ["loading dock"],
              "x": 69, "y": -131, "height": 11, "heading": 45, "view_angle": 58}]}
```

- **`x`, `y`**: metres east and north of a point on the site. `height` is in metres.
- **`heading`**: where the camera points, in degrees clockwise from north. Where north isn't known, `about` says which direction counts as 0, and `x` and `y` follow it too. `view_angle` is how wide its view is.
- **`sees`**: areas in view, each described in `areas`. Cameras that share an area overlap.
- **`note`**: anything unusual, such as a camera that turns. Positions are left out where they aren't known, as with most indoor cameras.

## Question

```json
{"id": "...", "type": "find_all", "category": "cctv",
 "question": "Find every time a vehicle makes a U-turn on any camera on 15 March.",
 "rule": "One continuous turn of about 180 degrees. Going round a traffic island counts.",
 "scope": [{"collection": "meva-day-2018-03-15"}], "use": ["video"],
 "taxonomy": {"needs": ["motion"], "combine": false, "steps": ["find"]}}
```

- **`scope`** lists clips with `start` and `end` in clip time, or collections, or both. At most 1,000 hours.
- **`taxonomy`** is explained in [taxonomy.md](../taxonomy.md). It's never given to a system.
- **`picture`** is a picture that's part of the question, such as "the thing outlined in the picture". See below.
- **`table`** is a table of times that's part of the question, such as a door's badge log. See below.
- **`nest`** links copies of a question asked over different amounts of footage.
- **`sequence`** marks one part of a multi-part question. See below.
- **`level`** is `hard` for the hard set, which is scored by itself. Other questions don't have it. It isn't exported.
- **`unit`** is what a `duration` is given in: `seconds`, `minutes` or `hours`. The rule says so too.
- **`options`, `now`, `time_limit`, `merge_gap`** are used only where they apply; see [running.md](running.md).

### Picture

```json
"picture": {"clip": "hdepic-p02-01", "time": 1240.733, "box": [0.3692, 0.6205, 0.5453, 0.7795]}
```

- **`time`** is in clip time. **`box`** is the left, top, right and bottom of what's outlined, as shares of the frame's width and height.
- **What's shown** is that part of the frame with some room around it and a yellow outline. `merqa export` makes it from the footage.
- **It must come from outside the footage in `scope`**, or it could give the answer away. It can be another time in the same clip, or another camera or recording. The question's rule says how it relates to the footage to search.
- **If its clip isn't in `scope` at all, or anything in it is blurred, where it's from is kept with the answer.** Otherwise someone could look up the original. The question then has only a fingerprint, `"picture": {"hidden": "03b9..."}`, and the answer has the rest as `picture_from`. Such pictures are cut close, and systems and visitors see only the finished image. `picture.hide()` makes the fingerprint, and `merqa check` compares them.
- **`blur`** is optional, and only in `picture_from`: a list of boxes like `box`, to hide such things as faces and number plates. They're blurred before anything is shown.
- **Nothing is stored about it in `taxonomy`.** The question's *Asked with* value, `text_and_picture`, is worked out from this field. Questions with neither a picture nor a table are `text`.

### Table

```json
"table": {"title": "Badge log, red door", "about": "One row for each badge read. This clock may be up to 2 seconds out.",
          "columns": ["time", "reader", "badge"], "rows": [["2018-03-09T15:10:14Z", "outside", "Badge 4"]]}
```

- **Any record with times will do**: badges, door sensors, sales, alarms. The first column is always `time`, in UTC, and rows are in time order. Everything is text.
- **Rows are numbered from 1**, and questions call them by number.
- **`about`** says what a row is and how far its clock may be from the cameras'. If working that out is the question, it says so.
- **A question that asks for rows is a `list`** whose `value` is their numbers, such as `[3, 17]`. It has no `accept` or `ordered`, needs `provenance.complete`, and is marked by F1. If no row fits, it's `didnt_happen`.
- **Nothing in a question or its table says which rows we made up to be wrong.** If it matters, that's in the answer.

[footage.md](footage.md#made-up-logs) says how our logs are made.

### Multi-part questions

A sequence is two or more parts, asked one at a time in the same conversation. A later part can say "he", "it" or "just after that", and mean something from an earlier one.

> 1. *Find a man in a checked shirt bending down to a man who's lying on the kerb.*
> 2. *What happens to the grey SUV that's parked beside them?*
> 3. *Does the man on the kerb get back to his feet before the recordings end?*
> 4. *Which way does he go then?*

Each part is an ordinary question, with its own type, answer, evidence and id, and one more field:

```json
"sequence": {"id": "chad-seq-s091", "part": 4, "of": 4, "builds_on": [1, 3]}
```

- **`builds_on`** lists the earlier parts that have to be understood for this one to make sense. At least one part must have it. If every part made sense alone, they'd be separate questions. It isn't exported.
- **`in_words`** goes in the answer of a `find` part that a later one builds on. It says what the right moment shows, for a checker who's given only the later part.

`merqa check` makes sure that:

- parts are numbered 1, 2, 3 and so on, and all of them are there, in the same tier
- they have the same `group`, so a split can't separate them
- they all search the same footage. Narrowing it for a later part would show where an earlier answer is

Three more rules need a person's judgement:

- Once the earlier parts are understood correctly, each part has exactly one meaning.
- A part doesn't give away the answer to an earlier one if that can be avoided.
- Parts can share a scenario with questions that stand alone, but a system is never told so.

If an earlier part changes, every later part gets a new version too, because what it means may have changed. A question that isn't part of a sequence has no `sequence` field.

### Standing alerts

```json
{"id": "...", "type": "alert", "question": "Tell me when the car that is filming has stood still for a full minute.", ...}
```

The type `alert` is a rule that's given before its footage plays. Its events, optional moments and complete labels are kept as for `find_all`. If the rule never comes true, `events` is empty. It can't be part of a sequence or the hard set. `provenance.alert_of` names the question it was made from, if there was one. [scoring.md](scoring.md#standing-alerts) says how it's scored.

### Transcriptions

The type `transcribe` asks for every word said in one part of one clip. The part starts and ends where nobody is talking. It can't be part of a sequence or the hard set. [scoring.md](scoring.md#transcription) says how it's scored.

## Answer

```json
{"id": "...", "group": "meva-2018-03-15-14",
 "events": [[{"clip": "...-G336", "start": 167.9, "end": 176.0}, {"clip": "...-G339", "start": 171.13, "end": 176.3}]],
 "ignore": [{"clip": "...", "start": 402.0, "end": 405.0}],
 "checking": "extended", "provenance": {"route": "generated", "complete": "source", "source": "meva"}}
```

- **`events`**: each event is a list of views, one for each camera that recorded it.
- **`ignore`**: unclear moments. Finding one is neither right nor wrong.
- **`value`**: the answer, for types other than `find`. For a `list`, a list. `cant_tell` and `didnt_happen` are allowed for every type. A `find` question about something that never happened has no events.
- **`value`** of a `choose_all` is a list of the right letters, in order: at least one, and never all of them. Its events are the right options' moments. The wrong options must be known not to happen in the scope, so it needs `provenance.complete`.
- **`value`** of a `transcribe` is the text, or a list of turns in order, each with a `speaker` and a `text`, if speakers are to be kept apart. Speakers are A, B, C and so on. It can't be `cant_tell`, and needs `provenance.complete`.
- **`met`**, on a view of an `alert`'s event, is when the rule was met, in clip time. It's given for rules with a time limit. Without it, the rule was met when the event started.
- **`evidence`**: `all` if every event is needed to support the answer. The default is any one. On a `count`, `any` means that the events only say where to look, so there needn't be one for each thing counted.
- **`within`**: the margin. For a `duration`, in its unit. For a `find_one` that asks when, in seconds. Its event then has a view for every recording from there that was running, and the ones that show it come first.
- **`value`** of an `estimate` is a whole number, 20 or more. It has no margin of its own: [scoring.md](scoring.md) says how close counts.
- **`accept`**, **`reject`**: the wordings that a `short_answer` or `list` is marked against. All the words of one wording must be in the reply. `a|b` means either word, and `=` at the start means there may be nothing else. For a `list`, `accept` has one list of wordings for each item.
- **`ordered`**: for a `list`, whether the order counts.
- **`in_words`**: what the right moment shows, for a part of a [multi-part question](#multi-part-questions).
- **`provenance.complete`** says who vouches that nothing was missed: `source` or `watched`. Questions asking for all, first, last, a count, a transcript or an alert need it, and so do the answers "no", "can't tell" and "didn't happen", and a `find_one` with no events.
- **`provenance.route`** says how the question was made: `generated` from labels, `imported`, `converted` from an earlier question, or `written`.
- **`provenance.origin`** names an entry in `origins.json`, and `provenance.source_label` is the question's id in the original dataset. `provenance.split` is the part of that dataset it was in, where that's known.
- **`provenance.checked`** is how the writer checked the answer. It isn't a review.

## History

Every question has a version number, starting at 1. The version goes up whenever the question, options, rule, footage to search, taxonomy or answer changes. Each change is a line in `history/<source>.jsonl`:

```json
{"question": "...", "version": 2, "date": "2027-01-05", "change": "changed", "by": "...", "why": "...", "content": "1f0c...", "was": {"value": "A"}}
```

- **`change`** is `added`, `changed`, `retired` or `restored`. A retired question keeps its history, and its id isn't used for anything else.
- **`was`** holds the old value of each part that changed.
- **`content`** is a fingerprint. `merqa check` fails if a question no longer matches its last line, so nothing can change without a reason being recorded.
- Version 1 is the first one published. Changes to drafts before 25 December 2026 weren't kept question by question.
- `was` can give away answers, so a held-out question's history has to stay private with it.

## Origins

`origins.json` says, for each group of questions: the dataset (`name`, `url`), who wrote the question (`wrote`), where the answer comes from (`answers`), what we changed (`changed`) and the `terms`.

## Reviews

A review is a check made after a question was written, by somebody looking for mistakes. Each is a line in `reviews/<source>.jsonl`:

```json
{"question": "...", "version": 1, "date": "2026-12-26", "verifier": "gemini-4-neon-high-1a2b3c4d", "run": "2026-12-26-9c0d1e2f", "verdict": "bad", "note": "..."}
```

- **`verdict`** is one of:
  - `right`, `wrong` or `unclear`
  - `bad`: a poor question, whatever its answer
  - `differs`: a blind check disagreed, which raises an issue for somebody to settle
  - `undecided`: a blind check couldn't say, which counts neither way
- **`verifier`** says who or what did the check, by its id in the list below.
- **`voided.jsonl`** lists verdicts that no longer count because the check itself was faulty, and why. They stay in `reviews`.
- **`run`** is the sitting it was part of, for a model. `runs/<run>.json` has everything the model was shown and said, and how it did on the traps.
- **`part`** marks a review of only some of the answer, such as one moment of several. It can raise a doubt, but it can't pass a question.
- **`told`** marks a review by a checker that knew the answer, and said only whether the footage it was shown supports it. It's easily led, so it can never pass a question.
- **`version`** is what the reviewer saw. 0 is an unpublished draft.

A checker's newer verdict on a whole question replaces their older ones, and a person who finds a question right overrules the models before them.

A question's status is worked out from its open issues and the reviews of its present version:

| Status | Means |
|---|---|
| `passed` | A person found it right, and nobody found a problem |
| `passed_model` | The same, but only AI models have checked it. Where a verifier has `agree`, that many separate runs must find it right |
| `evidence_person` | A person found it right, but saw only part of the footage or had been shown the answer. It's never a pass |
| `evidence_model` | AI models confirmed that moments it claims are real, but nobody looked for ones that were missed. Read a count as "at least". Its review notes say how many were confirmed. Or, for some questions that no blind check can take, AI models that **were told the answer** found that the footage supports it, and `told` says so |
| `doubted` | A reviewer found a problem or couldn't confirm it |
| `flagged` | It has an open issue |
| `outdated` | Only earlier versions were reviewed |
| `unreviewed` | Nobody has checked it |

## Nothing is overwritten

**A version of a question never changes.** `records/<source>.jsonl` holds each one in full with its answer, and a correction adds a new version beside the old one. Retired questions stay too. `merqa history ID --version 1` prints any version.

- `candidates/` holds only the newest version of each question, in the form the tools read. It's made from the importers and fixes.
- `records`, `history`, `reviews`, `issues`, `verifiers.jsonl`, `prompts` and `runs` only grow. `merqa check` fails if any of them has lost or changed something since the last commit, or if a version doesn't match its fingerprint.
- A question over a mix with made-up dates has a fingerprint of them, in `dates`. `records/dates.jsonl` lists them.
- A question that searches a named collection has a fingerprint of what was in it, in `footage`. `records/footage.jsonl` lists the contents.
- Reviews and issues name a question and a version, so it's always clear what was checked.

## Verifiers

`verifiers.jsonl` lists everything that checks questions. Reviews and issues name one by its id, and hold only what that check found.

```json
{"id": "gemini-4-neon-high-1a2b3c4d", "kind": "model", "name": "gemini-4-neon-high", "agent": "...", "saw": "footage", "method": "...", "limits": "...", "prompt": "2c83d9a22db9", "agree": 2, "date": "2026-12-26"}
```

- **`kind`** is `person`, `model` or `program`, and **`name`** is a model's exact name and version.
- **`prompt`** names the exact prompt, in `prompts/<prompt>.md`. If none was kept, `no_prompt` says why.
- **`method`** says how it checks, **`saw`** what it had to go on, and **`limits`** what it doesn't check.
- **Entries never change.** An id is made from the entry's contents, so a new model, prompt or method is a new verifier. `merqa check` fails if an entry, a prompt or a run has been edited.

## Issues

An issue is a possible problem, logged for a later checker to look into. Anybody can raise one without having to decide whether it's right, and automatic checks raise them too. Each is a line in `issues/<source>.jsonl`, and settling it adds another:

```json
{"issue": "1f0c22ab", "question": "...", "version": 1, "date": "2026-12-26", "verifier": "...", "note": "Two people fit this"}
{"issue": "1f0c22ab", "question": "...", "version": 1, "date": "2026-12-28", "verifier": "...", "outcome": "dismissed", "note": "The second is in a different coat"}
```

- A person, a model or an automatic check can raise one. Only a person or a model can settle one.
- **`outcome`** is `confirmed` if it was a real problem, or `dismissed`. A confirmed issue puts that version in doubt until the question is changed.
- An open issue stays open when the question changes, and the question can't pass until it's settled.

## Times in questions

Clock times are UTC. A time such as 5:38 means minutes and seconds from the start of the clip, and the question's rule says so.
