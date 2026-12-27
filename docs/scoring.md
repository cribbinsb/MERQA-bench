# Scoring

Everything is scored by [merqa/score.py](../merqa/score.py), with no language model. If this page and the code disagree, the code is right, and please report it.

## One question: 0 to 1

| Type | Score |
|---|---|
| `find_all` | F1 over the events. If nothing happens: 1 if no range is wrong, otherwise 0 |
| `find_first`, `find_last` | 1 if the most confident range finds the right event. If nothing happens: 1 for an empty list |
| `find_one` | 1 if the most confident range finds the event |
| `count`, `yes_no`, `choice` | 1 if exactly right |
| `read_text` | Partly right counts: 1 minus the edits needed, divided by the longer length. Case, spaces and punctuation are ignored. Below 0.5 scores 0. Characters nobody can read match anything |

## When a range finds an event

Both must be true:

1. It covers at least half the event, or 5 seconds of it, whichever is shorter.
2. It isn't too long. Its overlap divided by the total length of the two together (IoU) is above 0.5, **or** it's no longer than 10 seconds or three times the event, whichever is greater, and no longer than half of that clip's scope.

So a rough 10-second range around a 2-second event is fine, but one range over the whole clip isn't.

An event filmed by several cameras has a time on each. Finding it on any one of them is enough, and it counts once.

## Going through a `find_all` reply

Ranges are cut to the scope, then taken from most to least confident:

1. If a range finds an event not found yet, it's **right**.
2. If it's mostly on an event already found, it's ignored.
3. If it's mostly on an unclear moment, which the labels mark as optional, it's ignored.
4. Otherwise it's **wrong**. Ranges outside the scope are always wrong.

F1 = 2 × right ÷ (2 × right + wrong + missed).

`merqa check` rejects any `find_all` question where covering the whole scope with 10-second ranges would score above 0.3.

## The headline

The **MERQA score** is the plain average of seven category scores: CCTV, indoor, body-worn, vehicle, drone, general and film. Each category score is the average of its questions, so a small category counts as much as a large one. Sound-only questions are reported apart.

| Number | Meaning |
|---|---|
| MERQA | All questions. Anything outside the system's profile scores 0 |
| In-range | Only the questions the profile covers, shown with the share covered |
| 95% range | From resampling recording groups rather than questions, because questions about the same recording aren't independent |
| Bounded | The same scores with stricter times: IoU above 0.5, or both ends within 3 seconds |
| Both | Answer right **and** supported by evidence ranges with F1 of at least 0.5 |
| Top 5, top 12 | Whether the right moment is among the first 5 or 12 ranges |
| Average precision | For `find_all` questions with events: how well the whole list is ordered. It doesn't depend on where a system cuts its list |
| Found in the first 5, 12, 50 | For the same questions: the share of all the events that the first 5, 12 or 50 ranges find |
| Wrong per hour | For the same questions: wrong ranges per hour of footage before half the events were found. Only lists that got that far count, so read it with the share that did |
| Surveillance | In-range score on fixed cameras only: the average of the CCTV and indoor categories |
| Above guessing | 0 is guessing and 1 is perfect |
| Can't tell | How often it's said when right, and when wrong |

Scores are also split by category, question type, source and the axes in [taxonomy.md](../taxonomy.md): devices, understanding, reasoning, haystack size, what the question is asked with, and verification. Treat any group with fewer than 50 questions as too small to read.

Only the MERQA and in-range scores are averages of the category scores. The others are plain averages over the questions they apply to. "Above guessing" takes a guess to be right half the time for `yes_no`, one in the number of options for `choice`, and never otherwise.

## Multi-part questions

**They're scored apart, and change no other number.** The MERQA score, its categories and every breakdown use only questions that stand alone. So adding a sequence never moves an existing score, and following a conversation is measured by itself.

Each part is scored by the same rules as any other question. Then three numbers are reported:

| Number | Meaning |
|---|---|
| Every part right | The share of sequences in which every part scored 1, with its 95% range and how many there were |
| First parts | The average score of the opening parts, which need no context |
| Later parts | The average score of all the others |

- A part has to be fully right to count towards its sequence, so a `find_all` part needs every event and nothing wrong.
- These cover only the sequences that the system's profile covers. If it can't do one part, the whole sequence is left out and isn't exported. The number left out is shown.
- Later parts scoring well below first parts can mean that a system loses the thread. It isn't proof, because the parts ask different things.

## Guessing without the footage

Some answers could be guessed from the wording, for example if one kind of answer is nearly always right. We look for this by training a simple classifier on each kind of `choice` and `yes_no` question and testing it on other recordings. Where it beat chance clearly, we changed how the wrong options are chosen. A language model may still guess better than that classifier, so when you report a score, also run your model on the questions with no footage.

## Labels version

Labels will change as mistakes are fixed. Every score records a fingerprint of the questions and answers it used, and `merqa compare` refuses to compare scores with different ones.
