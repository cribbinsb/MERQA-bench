# MERQA-bench

**Multimodal Evidence Retrieval and Question Answering Benchmark**

MERQA-bench tests how well a system finds things in video and audio, and answers questions about them. The footage comes from CCTV, homes, body-worn and head-worn cameras, cars, drones, films and online video. A question may cover one short clip or more than 700 hours.

- **Scored entirely by program.** No language model judges answers.
- **Finding counts as much as answering.** Many questions ask when something happens, and are scored on the times given.
- **Every question says exactly which footage it covers**, and "can't tell" is sometimes the right answer.
- **Built for partial systems too.** A system that can't hear, or can't search ten hours, can declare that and still get a fair in-range score.

**[Explore the questions in your browser](https://cribbinsb.github.io/MERQA-bench/)** · **[Footage on Hugging Face](https://huggingface.co/datasets/MERQA-bench/footage)**

> **Status: early preview, don't quote scores yet.** The tools work, and there are 9,115 different candidate questions (10,585 with the ones asked again over other footage), plus 266 multi-part ones, 492 standing alerts, 121 transcriptions and a separate hard set of 92 conversations. They were mostly built from existing datasets' labels, and no source has passed its label check yet. There is no held-out set yet.

## What's in it

| Category | Questions | Footage from |
|---|---|---|
| Body-worn and head-worn | 1,748 | HoloAssist, EgoLife, HD-EPIC, police body-worn |
| Fixed CCTV and street | 2,335 | MEVA (some with camera faults that we added), RoundaboutHD, Street Scene, MOT17, MOT20, CHAD, WILDTRACK, Toulouse Campus, AGH, Astoria webcam, a factory (Safe and Unsafe Behaviours), FIgLib (wildfire lookouts), MmodalFire (small test fires), R2PPE (a trauma room), Wikimedia Commons |
| Indoor cameras | 1,747 | STARSS23, MultiSensor-Home, CHIRLA, CoMind, MNNIT shoplifting, Jülich's crowd experiments, CAUCAFall, GMDCSA-24, University of Edinburgh offices and ceilidh dances |
| General video | 840 | MINERVA, Out the Window, AgentVidBench, MOT17, city walks, trains, building sites, alarms and more from Wikimedia Commons, some with sounds we added |
| Vehicle | 597 | L2D, PIE, BDD-X, drives and streets from Wikimedia Commons, police dash cameras |
| Film | 250 | MF2, MINERVA |
| Drone | 1,314 | KABR, MEVA drones, Okutama-Action, ReVA, Stanford Drone Dataset |
| Sound only (scored apart) | 284 | NOTSOFAR-1 meetings |

About 900 of the drone questions are ReVA's own. We corrected about half of them after checks found faults, mostly a second option that was also right. They're simple, and each covers 24 seconds of a flight.

219 questions come with a picture of what to look for: a thing (55, HD-EPIC), a vehicle seen by another camera (46, RoundaboutHD), a person seen by another camera, with the face blurred (43, CHIRLA), or photos of MEVA's actors, with their faces (75, MEVID). If your system can't take pictures, put `"pictures": false` in its profile.

**81 questions and 12 alerts are about [matching people](docs/footage.md#matching-people)**: when, where or whether one of MEVA's actors appears, often days after the photo was taken and in other clothes. The actors signed consent forms. Don't use these to find out who anyone is. Another copy of the AI model that wrote them answered each one without seeing our answers, and we settled the differences. The two can share mistakes, so they're still counted below as having no result.

131 questions and 20 alerts about MEVA come with a log, such as badges shown at a door or sales at a till, to compare with the footage. [We made the logs up](docs/footage.md#made-up-logs) and put mistakes in them. If your system can't take a table, put `"tables": false` in its profile.

266 multi-part questions come on top of these, with 780 parts between them. Their parts are asked one at a time, and a later one can say "he" or "just after that". They're scored apart and don't change the MERQA score; see [docs/running.md](docs/running.md).

492 standing alerts are rules given before the footage plays, such as *Tell me when someone gets into a vehicle*. The system says when each one comes true, and 120 never do. They're [scored apart](docs/scoring.md#standing-alerts) too, and aren't in the counts below.

121 transcriptions ask for every word said in part of a NOTSOFAR-1 meeting, or in all of it. Some ask for each speaker's words to be kept apart. They're marked by word error rate, [scored apart](docs/scoring.md#transcription), and not in the counts below.

**The newest questions haven't had a blind check.** These are 799 of the questions, 3 parts of multi-part ones, and all the transcriptions and alerts, apart from the ones about matching people. 131 of the questions compare a made-up log with MEVA footage. An AI model answered 30 of an earlier version of those blind, which led to two corrections, but not the final ones. 120 are searches with a "not", a "without" or an "except" in them, most of them resting on existing labels. [170 are about cameras that go wrong](docs/footage.md#camera-faults), such as a covered lens or a frozen picture. Another 170 are about wildfires, small test fires, alarms and protective clothing in a trauma room, 81 of them about sounds that we added to recordings. 49 are about people, bikes and vehicles on a campus filmed from straight above, 45 are about doors, queues, gatherings and traffic on fixed cameras, 42 are about queues and crowds filmed from above in staged experiments, 23 are about people coming and going in an office, seen from above, and 9 are about when a car was standing still. More than half of the other 40 ask for short hand actions.

**The hard set** is 92 conversations of three to five linked questions, 398 in all, about footage from 16 datasets. Each is asked over 541 to 810 hours from 21 or 22 datasets, mostly about 650. Most need several cameras or recordings, and the rest a long stretch of one. No camera or time is given away. Answers are a time, a length of time, a number, a list, or a few words matched against a fixed list, never multiple choice. Some things asked about never happened, or can't be told. For example:

> 1. *A woman in a red ski jacket with white panels drove to the school in a silver car this morning. When did she go into the building?*
> 2. *When did she come out again?*
> 3. *Who drove when they left?*
> 4. *How many more people were in the car when it left than when it arrived?*

It's [scored by itself](docs/scoring.md#the-hard-set) and isn't in any count or score above.

Two sources reuse others' footage. `haystack` asks specific questions again over 67, 236 or 713 hours of mixed footage. Of the 847 searches over the 713 hours, 790 questions and the starts of 57 multi-part ones, 607 first say where to look. 508 describe one recording, which leaves under four hours to search once it's found, and usually under one. 99 describe a kind of recording, which leaves 25 or 125. So 713 hours isn't how hard they all are, and scores are [split by what's left](taxonomy.md) too. `cuts` stops the footage early, so that some questions become "can't tell".

Example questions:

- *Find every time a vehicle makes a U-turn on any camera on 15 March.*
- *How many times does this happen in this recording: someone sits down?*
- *The person wearing the camera puts the lens cover on in this recording. What does the instructor say straight afterwards?*

## Quick start

You need Python 3.10 or later. Converting footage, checking labels and most importers also need `ffmpeg`.

```bash
pip install -e .[build,test]
pytest

Q="--questions data/candidates/kabr"        # one source; use data/candidates for everything
merqa stats $Q                              # what's in it
merqa fetch $Q --media media --dry-run      # how much footage it needs
merqa fetch $Q --media media                # download it from the original publisher
merqa export $Q --out runs/mine             # the files your system is given
# ... run your system and write replies.jsonl ...
merqa score replies.jsonl $Q --out runs/mine    # writes scores.json and report.html
merqa baselines $Q                          # scores from replies that need no footage
```

A reply is one JSON object per line. Times are seconds from the start of the clip.

```json
{"id": "q1", "ranges": [{"clip": "kabr-...", "start": 130.0, "end": 140.0, "confidence": 0.9}]}
{"id": "q2", "answer": "B"}
{"id": "q3", "answer": "cant_tell"}
```

To look through the questions and play their footage in a browser, use `merqa explore`; see [docs/exploring.md](docs/exploring.md).

[docs/running.md](docs/running.md) explains the files and how to connect a system.

## First baseline

**A language model that saw and heard nothing scored 20.3 out of 100.** Gemma 4 12B was given only each question's text, its options, and the times of its recordings. This isn't a video system's score, and none has been measured yet. It shows how far guessing gets.

| | MERQA score |
|---|---|
| Gemma 4 12B, no footage | **20.3** (95% range 19.0 to 21.4) |
| Always the commonest answer | 19.5 |
| Chance | 15.4 |

| Category | Questions | Gemma, no footage | Commonest | Chance |
|---|---|---|---|---|
| Drone | 1,314 | 42.7 | 24.8 | 23.7 |
| Film | 250 | 24.8 | 22.4 | 23.3 |
| CCTV | 2,335 | 20.3 | 21.6 | 14.2 |
| Indoor | 1,747 | 18.8 | 20.8 | 14.6 |
| General | 840 | 18.2 | 17.0 | 11.5 |
| Body-worn | 1,748 | 17.9 | 16.3 | 13.8 |
| Vehicle | 597 | 9.6 | 14.1 | 10.7 |
| Sound only (scored apart) | 284 | 9.1 | 20.1 | 8.5 |

- **Drone questions are the easiest to guess.** Most are ReVA's multiple-choice ones.
- **It was run on labels version `6ff9a2f2928d`**, on 2 January 2027. The hard set's 263 newest questions weren't in it, nor any later corrections. Rescore it before comparing it with a newer run.
- The categories are plain averages. The headline [limits how much one source or a small category counts](docs/scoring.md#the-headline).

[The results page](results/text-only-gemma-4-12b/README.md) has the full report, the replies, what the model wasn't shown, and how to repeat it.

## Footage

This repository holds questions, answers and tools, **not video**. The footage for about five in six questions, and for all but one of the hard set's conversations, is on [Hugging Face](https://huggingface.co/datasets/MERQA-bench/footage) as smaller AV1 copies, 383 GB in all:

```bash
hf download MERQA-bench/footage --repo-type dataset --local-dir standard
```

Then give the tools `--media standard`. Its page lists the sources, in case you only want some.

The released police recordings, which the other hard conversation is about, are [on a page of their own](https://huggingface.co/datasets/MERQA-bench/police-records), because some are violent. `merqa fetch --questions data/candidates/policefile --media standard` downloads them, 3 GB in all.

The other questions use footage we can't share: AgentVidBench, AGH, CHAD, the Chicago body-worn recordings, MINERVA, three police videos from YouTube and WILDTRACK. `merqa fetch` downloads the first and the Chicago recordings from their publishers. The rest have to be fetched by hand. [docs/footage.md](docs/footage.md) lists every source with its licence.

## Know before you use it

- **Most questions are generated** from other datasets' labels. Some are imported ready-made, and over a thousand were written for this benchmark. Each question records where it came from, who wrote it, and every change since. `merqa history` shows them, and so does the [explorer](https://cribbinsb.github.io/MERQA-bench/).
- **More than a third of the questions haven't passed a check**, not counting copies or the hard set. To pass, an AI model that wasn't told the answer has to find the same one from the footage, in two separate runs for most of them. Only AI models have checked them.

    | | Questions |
    |---|---|
    | Passed | 5,451 |
    | Weaker support: two checks agreed that the marked moments are real, or were told the answer and agreed that the footage supports it | 1,781 |
    | Have an open problem | 203 |
    | Corrected, and need checking again | 397 |
    | No result yet, including the 799 newest and the 81 about matching people | 1,283 |
    | **All** | **9,115** |

    - 609 of the 780 parts of multi-part questions have passed too. 136 others were corrected, or follow a part that was, and need checking again.
    - 1,127 of those that passed, mostly about Wikimedia Commons videos, police recordings, Street Scene, HD-EPIC, EgoLife, MEVA and Jülich's crowd experiments, were found right in one blind run, not two. So were 111 of the parts.
    - For 933 of those that passed, about CHIRLA, CoMind and the Astoria webcam, one of the two checks was by the AI model that wrote the question from a full record of the footage.
    - A question asked over several amounts of footage counts as passed if one of its versions has. `--verified` uses that version. Normal runs and the explorer use the one over the most footage, except where the footage was also stopped early, so for 987 of them a normal run asks one that hasn't been checked itself.
    - Some corrections change answers that were published with the footage. The original is kept in each question's history.
    - Five faulty traps were left out, and the hearing test was widened, after seeing the results. [labels.md](docs/labels.md) says what that changed.
    - `merqa history --questions data/candidates` gives the current numbers.
- **134 of the hard set's first 135 questions have passed a blind check.** An AI model answered them from the footage, with sound where there is any, without being told the answers. It searched only each question's own footage, not the whole mix.
    - For the 84 about MEVA and EgoLife, the checker was a different model from the one that wrote them. 83 have passed.
    - For the 51 about the other five datasets, it was the same model that wrote them, in a separate session that wasn't told so, except for 5 that a closely related model checked again after a correction. All 51 have passed. That's a weaker check, and the reviews say so. A different model had found the same answers for most of them, but from still frames only.
    - The other one asks which room a guitar turns up in. Its last check described the same room as our answer, but in words that the scorer doesn't accept, so it hasn't passed.
- **The hard set's 263 newest questions, in 61 conversations, count as not verified.** Claude wrote them from still frames and transcripts, and nobody has listened to the ones about speech. Other copies of Claude have answered 254 of them as they're now worded, or nearly, without being told the answers, and we settled the differences from the footage. That isn't an independent check, so none is marked as passed. The other 9 have no settled blind answer yet. Each answer's `checked` note says what was done.
- **Models may have seen some of it.** Much of the footage, and the imported questions, were already public. Report a run without footage next to your score.
- **You can't get everything automatically.** About one question in eight needs footage that you must fetch by hand.
- **All the answers here are public.** Use this version for development, not for ranking systems.
- **Some footage is distressing.** The body-worn recordings include real shootings, injuries and arrests, and one man dies. The [public explorer](https://cribbinsb.github.io/MERQA-bench/) shows a warning before the violent ones. Don't use any of it to identify people. To ask for something to be removed, write to bernandocribbenza@gmail.com.

## Documentation

| Document | For |
|---|---|
| [docs/running.md](docs/running.md) | Testing a system: exported files, replies, partial systems, comparing runs |
| [docs/exploring.md](docs/exploring.md) | Looking through the questions and footage in a browser |
| [docs/scoring.md](docs/scoring.md) | How replies are scored, and what the numbers mean |
| [docs/format.md](docs/format.md) | The data files: clips, collections, questions and answers |
| [docs/footage.md](docs/footage.md) | Sources, licences, downloading and converting |
| [docs/labels.md](docs/labels.md) | Checking, verifying and fixing labels, and rebuilding questions |
| [CITATIONS.md](CITATIONS.md) | The datasets this is built on, and how to credit them |
| [taxonomy.md](taxonomy.md) | How questions are grouped, and declaring what a system can do |
| [plan.md](plan.md) | The full plan, rules and stages |

## Licence

- **Code:** [Apache License 2.0](LICENSE).
- **Questions we wrote:** [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/), so non-commercial use with credit.
- **Questions and labels taken from other datasets** keep those datasets' terms. [data/LICENSE.md](data/LICENSE.md) says which is which.
- **Footage** isn't included. Its publishers' terms are in [docs/footage.md](docs/footage.md).
