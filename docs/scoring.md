# Scoring

Everything is scored by [merqa/score.py](../merqa/score.py), with no language model. If this page and the code disagree, the code is right, and please report it.

## One question: 0 to 1

| Type | Score |
|---|---|
| `find_all` | F1 over the events. If nothing happens: 1 if no range is wrong, otherwise 0 |
| `find_first`, `find_last` | 1 if the most confident range finds the right event. If nothing happens: 1 for an empty list |
| `find_one` | 1 if the most confident range finds the event |
| `count`, `yes_no`, `choice` | 1 if exactly right |
| `choose_all` | F1 over the options: 2 × right ones picked ÷ (options picked + options that are right). Picking nothing scores 0 |
| `read_text` | Partly right counts: 1 minus the edits needed, divided by the longer length. Case, spaces and punctuation are ignored. Below 0.5 scores 0. Characters nobody can read match anything |
| `duration` | 1 if the number is within a set margin of ours, otherwise 0 |
| `estimate` | 1 if the number is within 10% of ours, falling steadily to 0 at 50% out |
| `short_answer` | 1 if it matches the question's fixed list of accepted wordings, otherwise 0 |
| `list` | 1 if every item is there once and nothing else is, and in the right order if the question asks for one. Otherwise 0 |
| `list` of table rows | F1 over the rows, like `choose_all` |
| `transcribe` | 1 minus the word error rate, and never below 0. [Scored apart](#transcription) |

**`didnt_happen` can be said of any question**, and `cant_tell` of any that isn't a `find` question. Each is right only where it's our answer. On a `find` question, `didnt_happen` means the same as an empty list.

### Durations

Each has its own margin, set by how exactly the start and end can be seen: from about 3% to 30% of the answer, and under 9% for half of them. The margin is kept with the answer (`within`) and isn't shown to a system.

### Estimates

These ask about how many people there are in a dense crowd: up to 1,145 in two minutes. Nobody could be sure of the exact number, so being close counts. With an answer of 200, anything from 180 to 220 scores 1, 160 or 240 scores 0.75, 140 or 260 scores 0.5, and 100 or 300 scores 0.

Our numbers come from labels that follow each person by hand. How many it is depends on how much of somebody must show for them to count, so we counted three ways, from a tenth of them showing to two fifths. A question is only used if the lowest and highest are within 15% of the middle one, which is the answer.

### Short answers and lists

A place, person or thing is matched against wordings written beforehand, never by a model. The same reply always gets the same mark. The code is [merqa/words.py](../merqa/words.py).

1. Case, accents, punctuation, "'s" and plural endings are ignored.
2. The reply is right if it has all the words of any one accepted wording, in any order. Extra detail is fine: "top shelf of the red fridge downstairs" matches "fridge".
3. It's wrong if it has a rejected wording, such as another person's name or another place that would be a wrong answer.
4. It's wrong if it hedges, with a word such as "or", "maybe" or "not", or is over 25 words. Give one answer.

The items of a list are matched the same way, each to a different item of ours. Accepted wordings were tested on a blind checker's own replies and on likely wrong answers; [tests/test_hard.py](../tests/test_hard.py) has them. A fair answer can still be missing from a list. If you find one, please open an issue.

## When a range finds an event

Both must be true:

1. It covers at least half the event, or 5 seconds of it, whichever is shorter.
2. It isn't too long. Its overlap divided by the total length of the two together (IoU) is above 0.5, **or** it's no longer than 10 seconds or three times the event, whichever is greater, and no longer than half of that clip's scope.

So a rough 10-second range around a 2-second event is fine, but one range over the whole clip isn't.

**Some `find_one` questions ask only when something happened**, and have a margin of 5 or 10 seconds (`within`). For these, rule 1 is that the range touches the moment or comes within the margin of it. Rule 2 stays. Any recording from the same place that was running then will do, because the time is what's asked.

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

The **MERQA score** is the average of seven category scores: CCTV, indoor, body-worn, vehicle, drone, general and film. Sound-only questions are reported apart. Two limits keep it from resting on too little:

- **Within a category, no source counts as more than 200 questions.** One with more is averaged as if it had 200. Copies over more footage, cut questions and `choose_all` questions count with the source they were made from.
- **A category left with fewer than 500 questions after that counts for proportionally less.** With 250, it counts half as much as one with 500 or more.

So 900 short multiple-choice questions from one drone dataset can't decide the drone score, and 250 film questions don't weigh as much as 2,000 from CCTV.

This is **scoring rule 2**. Until 2 January 2027 the score was the plain average of the categories (rule 1). `scores.json` records its `rule`, and `merqa compare` refuses results made under an older one: run `merqa rescore` on them, which needs only the saved replies. The scores for each category, source and axis are still plain averages over their questions, under both rules.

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

Scores are also split by category, question type, source and the axes in [taxonomy.md](../taxonomy.md): devices, understanding, reasoning, haystack size, footage from the same kind of camera, footage left to search, what the question is asked with, answer format, kind of answer, and verification. Treat any group with fewer than 50 questions as too small to read.

Only the MERQA, in-range and surveillance scores, and the ones for declared training footage, are averaged by those limits. The others are plain averages over the questions they apply to. "Above guessing" takes a guess to be right half the time for `yes_no`, one in the number of options for `choice`, and never otherwise. For `choose_all` a guess is every option picked, which scores 0.63 on average.

## Multi-part questions

**They're scored apart, and change no other number.** The MERQA score, its categories and every breakdown use only questions that stand alone. So adding a sequence never moves an existing score, and following a conversation is measured by itself.

Each part is scored by the same rules as any other question. Then three numbers are reported:

| Number | Meaning |
|---|---|
| Every part right | The share of sequences in which every part scored 1, with its 95% range and how many there were |
| First parts | The average score of the opening parts, which need no context |
| Later parts | The average score of all the others |
| All parts | The average score of every part |

- A part has to be fully right to count towards its sequence, so a `find_all` part needs every event and nothing wrong.
- These cover only the sequences that the system's profile covers. If it can't do one part, the whole sequence is left out and isn't exported. The number left out is shown.
- Later parts scoring well below first parts can mean that a system loses the thread. It isn't proof, because the parts ask different things.

## The hard set

92 conversations of three to five linked questions, 398 parts in all. Most need several cameras or recordings, and a later part usually needs the earlier answers. **They're scored by themselves**, with the same numbers as the multi-part questions above, and aren't in those or in any other number. `scores.json` has them under `hard`.

- Each is asked over a mix of 21 or 22 datasets and 541 to 810 hours. That's what a normal run is given.
- `--every-copy` adds a second copy of each, over its own source's footage only (five minutes to 70 hours). Its scope would show where to look, so the two copies must be run as separate conversations with nothing shared.
- With 92 conversations, the 95% range is still wide. Read "all parts" beside "every part right".

## Transcription

A system writes down every word said in a stated part of a recording. It's marked in the way that's usual for speech recognition, by [merqa/transcript.py](../merqa/transcript.py).

**Word error rate** is the fewest words to change, leave out or put in to turn the reply into our transcript, divided by the number of words in ours. A question scores 1 minus that, and never below 0.

**When the question asks to keep speakers apart**, it's cpWER (concatenated minimum-permutation word error rate). Each speaker's lines are joined, and the speakers in the reply are matched to ours in whichever way gives the fewest errors. So names don't matter, but a word given to the wrong speaker usually counts twice: missing from one and extra in another. Words of a speaker who matches nobody all count as errors.

| Number | Meaning |
|---|---|
| Average score | The average over the questions, with its 95% range |
| Word error rate | All the errors divided by all the words, over every question together. Lower is better, and it can go over 100%. Long questions count for more here |

Both are also given for three groups: answers written as one text, answers with each speaker apart, and the 12 questions that cover three minutes or more, up to a whole meeting. Those are the hard ones.

**They're scored apart, and are in no other number.** Word error rate measures something different from finding and answering. Sound-only questions were already outside the MERQA score, but adding these to them would have moved the sound-only and in-range averages that exist now.

### What's compared

Our text and the reply are both put through the same steps first, so that writing style doesn't count:

1. Capitals, accents and punctuation are dropped. So is anything in brackets, such as `[laughs]`.
2. "Um", "uh", "hmm", "mm-hmm", "ah" and the like are dropped.
3. Contractions are written out: "we're" and "gonna" become "we are" and "going to".
4. Numbers up to 1,000 become words, so "21" and "twenty-one" are the same. Larger ones and decimals in digits are left alone, which is why the rule asks for words.
5. British spellings become American, and a few words that can be split are written one way, such as "okay" and "ok".

These are the steps of the CHiME-8 and NOTSOFAR-1 challenges, which are based on those of OpenAI's Whisper (MIT licence). The code is copied into this repository, so a new version of a library can't change a score. Ours gives the same result as theirs on every line of NOTSOFAR-1, and differs only in also reading curly apostrophes.

- **Broken-off words** aren't in our transcripts, and the rule says to leave them out. Writing one down counts as an extra word.
- **Repeated words** are kept: "I I think" is three words.
- **People talking at once** only comes up where speakers are kept apart, or where just one of them is asked for. So the order of overlapping words never matters.
- **Lines** are split at the first colon. The part before it is the speaker. A line without a colon carries on from the one before.
- **`cant_tell`, and a missing or invalid reply**, count every word as missed.

### How this differs from NOTSOFAR-1's own score

NOTSOFAR-1 ranks systems by tcpWER. It's cpWER with one more condition: a word only matches if it was said within 5 seconds of ours, so replies must have times. It also scores whole meetings. We don't ask for times, and most of our parts are under two minutes. **So don't compare these numbers with its leaderboard.** Without the time condition, ours can only be the same or lower for the same transcript.

## Standing alerts

A rule is given first, such as *Tell me when someone gets into a vehicle*. The footage then plays in order, and the system raises an alert each time the rule is met. **Alerts are scored apart**, and are in no other number.

Each alert gives the clip, a moment when it's happening (`at`), and how far the footage had played when the alert was raised (`raised`).

| Number | Meaning |
|---|---|
| Events told of | The average, over the rules that come true, of the share of events that were told of in time, with its 95% range |
| False alerts an hour | All wrong alerts, divided by all the hours of footage that the rules cover. The hours of every camera are added up |
| Delay | The median number of footage seconds from the rule being met to the alert, for the events told of |

Read the three together: a system that raises alerts all the time tells of most events. They're never combined into one. Two more are shown beside them: the share of rules that never come true for which no wrong alert was raised, and how many alerts were too late.

**When a rule is met.** As soon as the event starts. For a rule with a time limit, such as *has stood still for a full minute*, it's when the limit is reached, not when the car stops.

**Which alerts are right.** Alerts are taken in the order they were raised. One is right if all of these are true:

1. `at` is during the event, on a clip that shows it, or within 2 seconds of it.
2. It was raised no earlier than 1 second before the rule was met. The second allows for labels that aren't exact.
3. It was raised within 60 seconds of the rule being met.
4. That event hasn't been told of yet.

**The rest:**

- **Too early** is wrong. An alert for a car that has stood still for 40 seconds is a false one, even if the car goes on to stand for a minute. The event can still be told of later.
- **Too late**, by more than 60 seconds, isn't a false alert, but the event counts as missed.
- **The same event again** is wrong if it's on a camera that already had an alert for it. The first alert from each other camera that shows it is ignored.
- **Optional events**, too unclear or distant to be sure of, are ignored whether or not they're reported. So is a stop that's within a few seconds of its time limit.
- **An alert for a moment that hadn't played yet**, with `raised` before `at`, is wrong. So is one outside the scope.
- **Rules that never come true** are about a quarter of them. They have no events to be told of, but every alert for one is wrong. `[]` and `didnt_happen` both mean that nothing was raised.
- **A missing or invalid reply** counts as telling of nothing. Its hours are left out of the false alerts, so that saying nothing at all doesn't make a system look careful.

**We can't rule out looking ahead.** Replies are only a file, and nothing in it proves that `raised` is when the system really knew. So say who ran the system and how the footage was fed to it. Treat results that people report about their own systems as claims.

## Guessing without the footage

Some answers could be guessed from the wording, for example if one kind of answer is nearly always right. We look for this by training a simple classifier on each kind of `choice`, `choose_all` and `yes_no` question and testing it on other recordings. Where it beat chance clearly, we changed how the wrong options are chosen. A language model may still guess better than that classifier, so when you report a score, also run your model on the questions with no footage.

## Labels version

Labels will change as mistakes are fixed. Every score records a fingerprint of the questions and answers it used, and `merqa compare` refuses to compare scores with different ones.
