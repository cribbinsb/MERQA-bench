# MERQA-bench

**Multimodal Evidence Retrieval and Question Answering Benchmark**

MERQA-bench tests how well a system finds things in video and audio, and answers questions about them. The footage comes from CCTV, homes, body-worn and head-worn cameras, cars, drones, films and online video. A question may cover one short clip or more than 600 hours.

- **Scored entirely by program.** No language model judges answers.
- **Finding counts as much as answering.** Many questions ask when something happens, and are scored on the times given.
- **Every question says exactly which footage it covers**, and "can't tell" is sometimes the right answer.
- **Built for partial systems too.** A system that can't hear, or can't search ten hours, can declare that and still get a fair in-range score.

**[Explore the questions in your browser](https://cribbinsb.github.io/MERQA-bench/)** · **[Footage on Hugging Face](https://huggingface.co/datasets/MERQA-bench/footage)**

> **Status: early preview, don't quote scores yet.** The tools work, and there are 6,956 different candidate questions (7,630 with the ones asked again over other footage), plus 223 multi-part ones and a separate hard set of 31 conversations. They were mostly built from existing datasets' labels, and no source has passed its label check yet. There is no held-out set yet.

## What's in it

| Category | Questions | Footage from |
|---|---|---|
| Body-worn and head-worn | 1,498 | HoloAssist, EgoLife, HD-EPIC, police body-worn |
| Fixed CCTV and street | 1,527 | MEVA, RoundaboutHD, CHAD, WILDTRACK, Toulouse Campus, AGH, Astoria webcam |
| Indoor cameras | 1,319 | STARSS23, MultiSensor-Home, CHIRLA, CoMind |
| General video | 388 | MINERVA, Out the Window, AgentVidBench |
| Vehicle | 456 | L2D, PIE, BDD-X |
| Film | 250 | MF2, MINERVA |
| Drone | 1,262 | KABR, MEVA drones, Okutama-Action, ReVA |
| Sound only (scored apart) | 256 | NOTSOFAR-1 meetings |

About 900 of the drone questions are ReVA's own. We corrected about half of them after checks found faults, mostly a second option that was also right. They're simple, and each covers 24 seconds of a flight.

144 questions come with a picture of what to look for: a thing (55, HD-EPIC), a vehicle seen by another camera (46, RoundaboutHD) or a person seen by another camera, with the face blurred (43, CHIRLA). If your system can't take pictures, put `"pictures": false` in its profile.

223 multi-part questions come on top of these, with 636 parts between them. Their parts are asked one at a time, and a later one can say "he" or "just after that". They're scored apart and don't change the MERQA score; see [docs/running.md](docs/running.md).

**The hard set** is 31 conversations of three to five linked questions, 135 in all, about footage from seven datasets. They're asked over about 600 hours from 20 datasets. Most need several cameras, and no camera or time is given away. Answers are a time, a length of time, a number, a list, or a few words matched against a fixed list, never multiple choice. Some things asked about never happened, or can't be told. For example:

> 1. *A woman in a red ski jacket with white panels drove to the school in a silver car this morning. When did she go into the building?*
> 2. *When did she come out again?*
> 3. *Who drove when they left?*
> 4. *How many more people were in the car when it left than when it arrived?*

It's [scored by itself](docs/scoring.md#the-hard-set) and isn't in any count or score above.

Two sources reuse others' footage. `haystack` asks specific questions again over 67 or 236 hours of mixed footage. `cuts` stops the footage early, so that some questions become "can't tell".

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

## Footage

This repository holds questions, answers and tools, **not video**. Smaller AV1 copies are being added to [Hugging Face](https://huggingface.co/datasets/MERQA-bench/footage), one source at a time, where the licence allows; its page lists what's there so far. `merqa fetch` downloads the originals from their publishers where it can. Some sources have to be fetched by hand, and a few may not be redistributed. [docs/footage.md](docs/footage.md) lists every source with its licence.

## Know before you use it

- **The labels are not finished.** When 72 questions were checked against the footage, 58 were right, 3 were wrong and 11 were unclear or couldn't be judged.
- **Most questions are generated** from other datasets' labels. Some are imported ready-made, and over a thousand were written for this benchmark. Each question records where it came from, who wrote it, and every change since. `merqa history` shows them, and so does the [explorer](https://cribbinsb.github.io/MERQA-bench/).
- **Over a third haven't passed a check.** Leaving out copies, 4,393 of 6,956 questions, and 607 of the 636 parts of multi-part ones, have passed blind checks, in which an AI model that wasn't told the answer found the same one twice from the footage. For 1,084 of these, about CHIRLA, CoMind and the Astoria webcam, one of the two was the AI model that wrote the question from a full record of the footage. Only AI models have checked those. A question asked over several amounts of footage counts as passed if one of its versions has. `--verified` and the explorer use that version. Normal runs keep to a fixed choice, so for 214 of them they ask one that hasn't passed. Another 1,878 have weaker support: two checks agreed that the marked moments are real, or were told the answer and agreed that the footage supports it. 200 have an open problem. Many others were corrected, and 78 of those need checking again. Some of those corrections change answers that were published with the footage; the original is kept in each question's history. The other 407 have no result yet. Five faulty traps were left out, and the hearing test was widened, after seeing the results; [labels.md](docs/labels.md) says what that changed. `merqa history --questions data/candidates` gives the current numbers.
- **Under half of the hard set has passed a blind check.** One AI model wrote the questions, and a different one answered them without being told the answers. Neither searched the 600-hour mix, only each question's own footage.
    - For the 84 about MEVA and EgoLife, the checker watched the footage. 59 have passed. The other 25 need checking again: the question or the wordings it's marked by were corrected after the check, or those of an earlier part were.
    - For the 51 about the other five datasets, the checker saw only still frames, so none of them counts as passed. It found the same answers for 43. The other 8 were changed after that. All 51 are to be checked again from the footage, with sound where there is any, by the same AI model that wrote them, in a separate session that isn't told so. That's a weaker check than one by another model, and the reviews will say so.
- **Models may have seen some of it.** Much of the footage, and the imported questions, were already public. Report a run without footage next to your score.
- **You can't fetch everything automatically.** About a quarter of the questions need footage you must get by hand or build.
- **All the answers here are public.** Use this version for development, not for ranking systems.
- **Some footage is distressing.** The body-worn recordings include real shootings, injuries and arrests. Don't use any of it to identify people. To ask for something to be removed, write to bernandocribbenza@gmail.com.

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
