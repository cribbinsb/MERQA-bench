# Question taxonomy

Draft 1, 23 December 2026. The tools follow it; the wording is still to be tested in the trial.

It has two uses:
1. **Show where a system is strong or weak**, instead of one overall number.
2. **Test a system only on what it can do.** A system with no audio can skip audio questions, by a fixed rule, not by choice of question.

## 1. What a person records

Only three things. Everything else is worked out from them by a program, so two people are less likely to label the same question differently.

| Field | Values | Meaning |
|---|---|---|
| `needs` | one or more of `image`, `motion`, `text`, `speech`, `sound` | The smallest set that's enough to answer |
| `combine` | true or false | Must two or more devices be used together? |
| `steps` | a list of `find`, `describe`, `count`, `order`, `compare`, `follow` | The steps needed to reach the answer |

**`needs`**
- `image`: visible in one good still frame. Objects, colours, clothing, places.
- `motion`: needs continuous video. Actions, direction, picking up or putting down.
- `text`: has to be read. Signs, plates, screens.
- `speech`: what is said, or who says it.
- `sound`: any other sound.

Test: show someone only the best single frame. If they can answer, it's `image`, not `motion`. `motion` includes anything one frame shows, so it doesn't need `image` beside it. Many older questions list both; filters and groups count those as `motion`. Then take each remaining item away in turn. If the question can still be answered, that item doesn't belong.

**`steps`**
- `find`: locate a moment, person or thing.
- `describe`: report something about it.
- `count`, `order`, `compare`: work across several findings.
- `follow`: keep track of the same person or thing across a gap or between cameras.

For "can't tell" questions, record what would have been needed to answer.

Extra details in a description count only if they're needed to pick out the right moment. "Just after a bus pulls away" adds a second `find`, so the question becomes `combine_facts`, not `search`.

## 2. What the program works out

**Devices**

| Value | Rule |
|---|---|
| `single` | One device in scope. A camera and its own microphone count as one |
| `search_many` | Several in scope, `combine` is false |
| `combine` | `combine` is true |

**Understanding** (one value each, so chart totals add up)

| Value | Rule, first match wins |
|---|---|
| `sound_and_picture` | `needs` has something heard and something seen |
| `reading` | has `text` |
| `action` | has `motion` |
| `still_image` | has `image` |
| `speech` | has `speech` |
| `sound` | has `sound` |

**Reasoning**

| Value | Rule, first match wins |
|---|---|
| `multi_step` | has `follow`, or three or more `find` steps |
| `combine_facts` | has `count`, `order` or `compare`, or two `find` steps |
| `detail` | has `describe` |
| `search` | a single `find` |

**Haystack size**

How much footage has to be searched: the scope's length added up over all its devices. Six cameras for ten minutes is one hour.

| Value | Footage in scope |
|---|---|
| `tiny` | under 5 minutes |
| `small` | 5 minutes to 1 hour |
| `medium` | 1 to 10 hours |
| `large` | 10 to 100 hours |
| `huge` | 100 hours or more. The largest is 713, and the limit is 1,000 |

This is separate from the reasoning axis. "Find the man in the yellow hat" is a simple search, but a very different test in 5 minutes and in 300 hours. For sound-only questions, it counts hours of sound. The size is the total. Hours from the same camera category are worked out beside it as `similar_hours`, because unrelated footage is easier to rule out. In a 600-hour mix they're between 10 and 243 hours. Reports split scores by that as well, in the same five sizes.

Some questions over the 713-hour mix first describe a place or a kind of recording, because what they ask is only true there. Finding that is the real search. `left_hours` is the footage that remains once it's found, and reports also split scores by it, as `left_to_search`. For every other question it's the whole haystack. It's stored with the answers, so systems don't see it.

**Asked with**

What the question itself is made of. This isn't about the footage: what has to be seen or heard there is in `needs` and Understanding.

| Value | Rule |
|---|---|
| `text` | Only words |
| `text_and_picture` | The question has a `picture`, such as "the thing outlined in the picture" |
| `text_and_table` | The question has a `table` of times, such as a door's badge log |

A sound or a video clip as part of a question would become new values here.

**Asked as**

| Value | Rule |
|---|---|
| `single` | On its own |
| `multi` | One part of a [multi-part question](docs/format.md#multi-part-questions), which can mean something from an earlier part |
| `hard` | The same, in the [hard set](docs/scoring.md#the-hard-set) |

This is a filter in the explorer. In a score, multi-part questions and the hard set are each reported apart instead of as one more breakdown.

**Answer format**

| Value | Question types |
|---|---|
| Find moments | `find_all`, `find_one`, `find_first`, `find_last` |
| Pick from options | `choice`, `yes_no`, `choose_all` |
| Exact answer | `count`, `duration`, `estimate`, `read_text`, `short_answer`, `list` |
| Separate tracks | `alert`, `transcribe`, which are scored apart |

**Kind of answer**

| Value | Rule |
|---|---|
| Ordinary | Anything else, including "no" and a count of 0 |
| Can't tell | The answer is `cant_tell` |
| Nothing happened | A `find` question with no moments, `didnt_happen`, or an alert that never comes true |

This gives the answer away. Only score files, reports and the explorer have it. It's never in the question files or in what a system is given.

**Camera category:** `cctv`, `indoor`, `body_worn`, `vehicle`, `drone`, `general`, `film`, and `audio_only` for sound with no picture. `audio_only` is reported apart and isn't in the MERQA score.

**Verification**

Whether the question and its answer have been checked since they were written, worked out from the reviews of its present version. A change to the question or answer starts it again.

| Value | Rule, first match wins |
|---|---|
| `doubted` | A person or model found a problem or couldn't confirm it, or confirmed an issue |
| `flagged` | It has an open issue: a possible problem that nobody has settled yet |
| `passed` | A person found it right |
| `passed_model` | An AI model found it right, and no person has checked all of it |
| `evidence_person` | A person found it right, but saw only part of the footage or had been shown the answer |
| `evidence_model` | The same, for AI models |
| `outdated` | Only an earlier version was checked |
| `unreviewed` | Nothing has checked it |

Each status comes with what it rests on: every checker's newest verdict, the version of the question they checked, and whether they were a person or an AI model (by exact name). Score files keep this for each question, in `version`, `checks` and `open_issues`.

`merqa score --verified person` and `--verified any` use only questions that have passed. [docs/format.md](docs/format.md) explains the reviews behind this.

**Also worked out:** camera category, question type, and number of devices in scope.

## 3. Examples

| Question | `needs` | `steps` | Devices | Understanding | Reasoning |
|---|---|---|---|---|---|
| Find the red van (one camera) | image | find | single | still image | search |
| Find every time someone picks up the box (six cameras) | motion | find | search many | action | search |
| When does the car with plate AB12 CDE appear? | text | find | single | reading | search |
| What is the person who opened the door wearing? | motion | find, describe | single | action | detail |
| When does someone ask for an ambulance? | speech | find | single | speech | search |
| How many times does the alarm sound? | sound | find, count | single | sound | combine facts |
| What is he holding when someone shouts "stop"? | speech, image | find, describe | single | sound and picture | detail |
| Did the van arrive before the cyclist left? | motion | find, find, order | single | action | combine facts |
| Which camera does she appear on after leaving the courtyard? | motion | find, follow, describe | combine | action | multi-step |

## 4. Testing a system on what it can do

A system declares what it supports, once, before the run:

```json
{"system": "example-vision-only", "needs": ["image", "motion", "text"], "combine_devices": false,
 "max_devices": 6, "max_haystack_hours": 10, "question_types": ["find_all", "find_first", "find_last", "choice", "yes_no"]}
```

`"pictures": false` is for a system that can't be given a picture as part of a question, and `"tables": false` for one that can't be given a table.

A question is in range only if the system supports everything it requires. The program decides this for whole kinds of question. Nobody can leave out individual questions.

Two scores are always shown together:

| Score | Meaning |
|---|---|
| **MERQA score** | All questions. Anything out of range scores 0 |
| **In-range score** | Only supported questions, always with the share of questions covered |

For example: "MERQA 41. In-range 63, covering 65% of questions." In-range scores can only be compared between systems with the same declaration, or on the questions both support.

**Ready-made profiles**, so common cases are comparable: `everything`, `vision-only`, `audio-only`, `single-camera`, `small-haystack` (up to 1 hour), `search-only` (only `find` question types).

## 5. Showing the results

One report page per run:

1. **Headline:** MERQA score, in-range score and coverage.
2. **Profile:** one bar for each value on every axis and each camera category, with its uncertainty and the score from guessing.
3. **Heatmap: understanding by reasoning.** Shows, for example, good search on still images but poor multi-step on actions.
4. **Heatmap: devices by understanding.**
5. **Haystack curve:** score against hours of footage. On development, the same questions are asked at several sizes, so the curve shows the effect of size alone. Cost and time are drawn beside it.
6. **Two systems side by side**, showing the difference and whether it's bigger than the uncertainty.

Out-of-range cells are hatched. Cells with fewer than 50 questions show the count but no score, so noise isn't read as a result. On held-out, that also stops small cells revealing individual answers.

The heatmaps have 24 and 18 cells, so most held-out cells will be under 50. **Heatmaps are mainly for development; held-out shows the headline and bars.**

## 6. Where it's stored

`needs`, `combine` and `steps` sit in the question file, because held-out answers aren't public and the filter has to work without them. They are for the runner and the report only. **Passing them to the system under test isn't allowed**, since they hint at how to answer. Whether a question is a "can't tell" is never included.

## 7. To settle in the trial

- Do two people record the same three fields? Aim for at least 85% agreement on each.
- Is `motion` or `image` clear enough in practice?
- Are any values too rare to be worth keeping?
