# Testing a system

## 1. Export the questions

```bash
merqa export --questions data/candidates/meva --out runs/mine
```

This writes the files below, and they're all a system may see. Give it nothing else from this repository: `answers.json` and the `taxonomy` fields would help it.

**`questions.json`**

| Field | Meaning |
|---|---|
| `id` | A code. Send it back with the reply |
| `type` | What kind of reply is wanted, see below |
| `question`, `rule` | The question, and how to settle borderline cases |
| `picture` | For some questions, a picture that's part of it. `file` is the JPEG to show your system, with the thing meant outlined in yellow. `clip`, `time` and `box` say where it's from. If it's from a recording that isn't in `scope`, or part of it is blurred, there's only `file`. It's never from the footage in `scope` |
| `table` | For some questions, a table of times that's part of it, such as a door's badge log. `file` is a CSV, whose first column is the row number. `about` says what a row is, and how far its clock may be out. Times are UTC |
| `unit` | For `duration`: `seconds`, `minutes` or `hours` |
| `options` | For `choice` and `choose_all`: four to eight, lettered from A |
| `scope` | The footage the question covers: clips with `start` and `end`, or a named collection |
| `use` | What may be used: `video`, `audio` or both |
| `now` | When the question is asked, if the wording depends on it (UTC) |
| `time_limit` | Seconds allowed, if there's a limit |
| `merge_gap` | Occurrences closer than this many seconds count as one, if given |

**`sequences.json`** holds the multi-part questions, including the hard set, apart from the others. Each has an `id` and `parts`, in order. A part has a `part` number and the same fields as a question.

**Ask the parts one at a time, in the same conversation:**

```python
for sequence in json.load(open("sequences.json")):
    conversation = []                                   # start afresh for each sequence
    for part in sequence["parts"]:                      # don't show the system the parts still to come
        reply = my_system(part, conversation)
        conversation += [part, reply]                   # its own reply, right or wrong
        replies.append({"id": part["id"], **reply})     # an ordinary reply, one for each part
```

- Keep the whole conversation, including the system's own replies. "Where does he go then?" means nothing without it.
- Never say if a reply was right, and ask the next part even if it was wrong.
- Never show a later part early. It can give away an earlier answer.

**`collections.json`** lists the footage in each named collection. An entry is a clip id, meaning the whole clip, or a clip with `start` and `end`.

In the hard set's mixes, every entry also has its own `start_utc`, `timezone` and `clock`. `start_utc` is when the whole clip starts, even if the entry only covers part of it. Use these for that collection, not the ones in `clips.json`, which can differ or be missing. All of them are marked `nominal`, because some may be made up. We don't say which, and your system mustn't work it out by comparing them with `clips.json`.

**`alerts.json`** holds the standing alerts: rules to be given *before* the footage plays. They have the same fields as a question. For each one:

- Give the system the rule, then play it the footage in its scope, in order. It may use only what has played so far.
- Clips with a `start_utc` play by the clock, so cameras that ran at the same time play together. So do clips with the same `sync`. Otherwise, play the clips one after another, as listed.
- An alert raised at one moment may use nothing filmed after it, on any camera.
- Don't index the footage beforehand for these, as that would be looking ahead.

**`transcriptions.json`** holds the questions that ask for every word said in part of a recording. They have the same fields as a question, and are apart because they're [scored apart](scoring.md#transcription).

**`clips.json`** describes each clip:

| Field | Meaning |
|---|---|
| `file`, `audio_file` | Paths inside the footage folder, or inside the export with `--links`. `audio_file` is for sound kept in a separate file |
| `part` | Where the clip sits in `file`, in seconds. If there's only an `audio_file`, where it sits in that |
| `audio_start` | Where the clip starts in `audio_file`, in seconds. It isn't always `part.start`, because joining moves the video and not the sound |
| `camera`, `has_audio` | The device, and whether the clip has sound |
| `start_utc`, `timezone` | When the clip starts, and where it was filmed, if known |
| `clock` | `real`, or `nominal` if times are right between clips of this source but the true date isn't known |
| `sync_error` | Seconds this clock may be out against other clips |
| `sync` | Clips with the same name here started at the same moment |

**`pictures/`** holds the pictures that questions come with. They're cut from the footage, so export with `--media <your footage folder>` to get them. If your system can't take a picture, put `"pictures": false` in its profile.

**`tables/`** holds the tables that questions come with. If your system can't take a table, put `"tables": false` in its profile.

**`cameras.json`** says where the cameras are, for sources where that's known: position, direction and the areas each one sees. A clip's `site` says which layout it belongs to, and its `camera` which camera. [format.md](format.md) explains the fields. 93 questions about MEVA, RoundaboutHD and WILDTRACK depend on it, such as which other camera shows the same thing, or how far apart two places are. If your system uses it, put `"camera_layout": true` in its profile, so that the score says so.

**Names are replaced with codes**, because our own ids say which dataset a clip came from. So are the parts of `camera` that could show it, such as a serial number, unless a question uses that name. `merqa score` turns the codes back.

**File paths still show the dataset**, so your system mustn't use them as a clue. To hide them too, export with links:

```bash
merqa export --questions data/candidates --media footage --links --out runs/mine
```

- `footage/` in the export then holds a link to each file, with a code for a name. `file` and `audio_file` are paths inside the export folder, such as `footage/f0c1d2e3a4b5.mp4`.
- The questions and clips are put in order of their codes, because the usual order goes by dataset.
- Open the files by these names, and don't look up where the links lead. They're symbolic links, so they don't work if the footage is moved, and they need copying as files (`cp -rL`) to go to another machine.
- Pictures and tables have coded names in every export.
- What the footage shows can still give its source away, and so can its real dates.

**Answer each question on its own.** Some questions give away others, so nothing learned from one question's wording may be used on another. The one exception is the earlier parts of the same sequence. Indexing the footage once and reusing that is fine.

**Related questions:** the data holds several versions of some questions, asked over different footage. Only one of each is exported and scored: the version with the most footage. So if your system can only search so much, set `max_haystack_hours` in its profile, or use `--every-copy`. Questions whose footage was stopped early are the exception, because many of those can't be answered, and the longer version would always push them out. There, the choice is by lot, but it's the same every time. New checks never change what a run asks. With `--verified`, it's the version whose check went best, so that can change as checks come in: score with the same copy of this repository that you exported with. `--every-copy` includes them all, to study haystack size, and has to be given to both commands.

## 2. Get the times right

There are three kinds of time:

- **Clip time** is what questions' scopes and your replies use: seconds from the start of the clip.
- **File time** is clip time plus `part.start`. In a separate `audio_file`, it's clip time plus `audio_start`.
- **UTC time** is `start_utc` plus clip time.

A file can hold footage from before or after a question's scope. Staying inside the scope is up to your system: ranges outside it count as wrong, and footage after the end can be misleading.

If your footage has been through `merqa convert` or `merqa join`, export with `--media <that folder>`, so that `file` and `part` match what's really there.

## 3. Write replies

One JSON object per line (`.jsonl`), or a JSON list (`.json`). Each part of a multi-part question has its own reply, like any other question.

| Type | Reply |
|---|---|
| `find_all` | `ranges`: every occurrence, or `[]` if there are none |
| `find_first`, `find_last`, `find_one` | `ranges`: only the most confident counts. `find_first` and `find_last` accept `[]` for "it never happens" |
| `count` | `answer`: a whole number or `cant_tell` |
| `yes_no` | `answer`: `yes`, `no` or `cant_tell` |
| `choice` | `answer`: the option's letter, such as `A`, or `cant_tell` |
| `choose_all` | `answer`: a list of the letters of every option that's right, such as `["A", "D"]`, or `cant_tell` |
| `read_text` | `answer`: the text or `cant_tell` |
| `duration` | `answer`: a number in the question's `unit`, such as `210` or `3.5`, or `cant_tell` |
| `estimate` | `answer`: a number, or `cant_tell`. Close is worth something, so always give your best guess |
| `short_answer` | `answer`: a place, person or thing in a few words, or `cant_tell`. One answer only: "the kitchen or the hall" is wrong |
| `list` | `answer`: a list of text with one entry for each item, such as `["Alice", "Jake"]`, or `cant_tell`. In order, if the question asks for an order |
| `list`, if it asks for rows of a table | `answer`: a list of row numbers, such as `[3, 17]`, or `didnt_happen` if no row fits |
| `transcribe` | `answer`: all the words, as one text. If the question asks to keep speakers apart, one line for each turn, such as `"A: Good morning\nB: Hello"`. Any names will do |
| `alert` | `alerts`: one for each time the rule was met, or `[]` if it never was |

An alert has `clip`, `at` and `raised`, all in clip time:

```json
{"id": "...", "alerts": [{"clip": "...", "at": 121.0, "raised": 124.5}]}
```

`at` is any moment when it's happening. `raised` is how far that clip had played when the alert was raised. If the clip had already ended, carry on counting past its end.

- Each range needs `clip`, `start` and `end`. `confidence` is optional; without it, all ranges are equal and keep the order you sent.
- **`cant_tell` means the footage doesn't settle the question for anyone.** It isn't a way to say "I'm not sure". It isn't accepted on `find` questions.
- **`"answer": "didnt_happen"` is allowed on every question.** It says that what the question describes never happened in this footage, for example if it asks when somebody arrived and they never did. On a `find` question it's the same as an empty list.
- `ranges` may also be sent with an answer, as evidence. That doesn't change the main score, but it's reported.
- `seconds` is how long the reply took. It's needed only if the question has a `time_limit`; no question does yet.
- One bad range makes the whole reply invalid, and an invalid or missing reply scores 0.

## 4. Score

```bash
merqa score replies.jsonl --questions data/candidates/meva --out runs/mine
```

It lists problems with the replies, prints the score, and writes `scores.json` and `report.html`. [scoring.md](scoring.md) explains the numbers.

**Always compare with the baselines**, which need no footage: `merqa baselines --questions ...`. They include always saying "can't tell", always saying yes or no, and covering the whole scope with ranges.

## Systems that can't do everything

Use the same `--profile` when exporting and scoring. It's a ready-made name (`vision-only`, `audio-only`, `single-camera`, `small-haystack`, `search-only`) or a JSON file:

```json
{"system": "my-system", "needs": ["image", "motion", "text"], "combine_devices": false, "max_haystack_hours": 10}
```

Questions outside the profile score 0 in the MERQA score, and are left out of the in-range score. [taxonomy.md](../taxonomy.md) has all the fields. A profile covers whole kinds of question; there is no way to skip single ones.

## If your system was trained on some of this footage

Say so in the profile. It changes no score, but the results then show the questions that use that footage apart from the rest.

```json
{"system": "my-system", "trained_on": {"otw": "all", "meva": ["MEVA/videos/2018-03-07.17-30-00.17-35-00.bus.G331.r13.avi"]}}
```

Name sources, with `"all"` or a list of files. Each source's recordings are listed in `data/sources/<source>/clips.json`. A question counts if its events are in a listed file, or for questions without events, if any of its footage is.

## Long result lists

F1 punishes a `find_all` list for every wrong range, so it depends on where you stop. To test the search itself, send the whole ranked list with `confidence` and read the average precision instead. The F1 score will then be low. Send a shorter list to be scored properly.

## Comparing two systems

```bash
merqa compare runs/a/scores.json runs/b/scores.json
```

This gives the difference and its 95% range. Both runs must cover the same questions with the same labels, and the same `--profile`. If the labels have changed since, `merqa rescore runs/a runs/b --questions ...` scores the saved replies again without running anything.
