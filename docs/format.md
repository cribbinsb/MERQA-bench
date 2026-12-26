# Data files

```
data/
  sources/<source>/clips.json          the footage
  sources/<source>/collections.json    named groups of clips, shared by many questions
  sources/<source>/cameras.json        where the cameras are, for sources that have it
  sources/<source>/pack.json           how short pieces are joined, for sources that need it
  candidates/<source>/questions.json   questions
  candidates/<source>/answers.json     answers, never shown to a system
  candidates/<source>/attention.json   fixes that no longer fit and need another look
  written/<source>.json                questions written by hand, before import
  fixes/<source>.jsonl                 corrections, applied on every rebuild
  history/<source>.jsonl               every change to every question
  reviews/<source>.jsonl               who has checked which question, and what they found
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

- **`scope`** lists clips with `start` and `end` in clip time, or collections, or both. At most 400 hours.
- **`taxonomy`** is explained in [taxonomy.md](../taxonomy.md). It's never given to a system.
- **`nest`** links copies of a question asked over different amounts of footage.
- **`options`, `now`, `time_limit`, `merge_gap`** are used only where they apply; see [running.md](running.md).

## Answer

```json
{"id": "...", "group": "meva-2018-03-15-14",
 "events": [[{"clip": "...-G336", "start": 167.9, "end": 176.0}, {"clip": "...-G339", "start": 171.13, "end": 176.3}]],
 "ignore": [{"clip": "...", "start": 402.0, "end": 405.0}],
 "checking": "extended", "provenance": {"route": "generated", "complete": "source", "source": "meva"}}
```

- **`events`**: each event is a list of views, one for each camera that recorded it.
- **`ignore`**: unclear moments. Finding one is neither right nor wrong.
- **`value`**: the answer, for types other than `find`.
- **`evidence`**: `all` if every event is needed to support the answer. The default is any one.
- **`provenance.complete`** says who vouches that nothing was missed: `source` or `watched`. Questions asking for all, first, last or a count need it, and so do the answers "no" and "can't tell".
- **`provenance.route`** says how the question was made: `generated` from labels, `imported`, `converted` from an earlier question, or `written`.
- **`provenance.origin`** names an entry in `origins.json`, and `provenance.source_label` is the question's id in the original dataset.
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
{"question": "...", "version": 1, "date": "2026-12-26", "by": "...", "kind": "person", "saw": "footage", "verdict": "bad", "note": "..."}
```

- **`verdict`** is `right`, `wrong`, `unclear`, or `bad` for a poor question, whatever its answer. All but `right` need a note.
- **`kind`** is `person`, `model` or `program`. A program can raise a doubt, but it can't pass a question.
- **`part`** marks a review of only some of the answer, such as one moment of several. It can raise a doubt, but it can't pass a question.
- **`version`** is what the reviewer saw. 0 is an unpublished draft.

A question's status is worked out from the reviews of its present version:

| Status | Means |
|---|---|
| `passed` | A person found it right, and nobody found a problem |
| `passed_model` | The same, but only AI models have checked it |
| `doubted` | A reviewer found a problem or couldn't confirm it |
| `outdated` | Only earlier versions were reviewed |
| `unreviewed` | Nobody has checked it |

## Times in questions

Clock times are UTC. A time such as 5:38 means minutes and seconds from the start of the clip, and the question's rule says so.
