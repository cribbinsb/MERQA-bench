# First baseline: Gemma 4 12B, text only

**It saw and heard nothing, so this isn't a video system's score.** A language model was given each question's wording, its options, and when each recording starts and how long it is. It shows how far guessing gets, and any system that watches the footage should beat it clearly.

| | MERQA score |
|---|---|
| **Gemma 4 12B, no footage** | **20.3** (95% range 19.0 to 21.4) |
| Always the commonest answer to that type of question | 19.5 |
| Chance | 15.4 |

The commonest answers are worked out from the answer key, so that line is an upper limit for a system that never looks. For searches it always says that nothing happened.

## By category

Plain averages over the questions. The headline [limits how much one source or a small category counts](../../docs/scoring.md#the-headline), so it isn't the average of this column.

| Category | Questions | Gemma | Commonest | Chance |
|---|---|---|---|---|
| Drone | 1,314 | **42.7** | 24.8 | 23.7 |
| Film | 250 | 24.8 | 22.4 | 23.3 |
| CCTV | 2,335 | 20.3 | 21.6 | 14.2 |
| Indoor | 1,747 | 18.8 | 20.8 | 14.6 |
| General | 840 | 18.2 | 17.0 | 11.5 |
| Body-worn | 1,748 | 17.9 | 16.3 | 13.8 |
| Vehicle | 597 | 9.6 | 14.1 | 10.7 |
| Sound only (scored apart) | 284 | 9.1 | 20.1 | 8.5 |

**Drone questions are the easiest to guess.** Most are ReVA's multiple-choice questions, about 24 seconds of a flight each.

## By kind of question

| | Questions | Gemma | Commonest | Chance |
|---|---|---|---|---|
| Pick from options | 4,849 | 37.5 | 28.9 | 28.5 |
| Exact answer | 1,083 | 6.9 | 19.9 | 0.0 |
| Find moments | 3,183 | 2.6 | 6.4 | 0.0 |

It got none of the 31 hard conversations wholly right, and 4 of the 266 multi-part ones.

## What to know

- **It was made to guess.** It couldn't say "can't tell" or that nothing happened, so it scored 0 on the 428 questions where one of those is right.
- **The adapter doesn't show it the made-up logs**, or say that there is one, so it had no fair try at the 131 questions that come with one. 63 of its replies to those weren't row numbers, so they couldn't be read and scored 0. It was told when a question has a picture, but not what the picture shows.
- **One run, one shuffled order of the options.** The 95% range covers the choice of recordings, not how the model varies.
- **Newer questions aren't in it.** It had the hard set's first 135 questions, not the 263 added since, and none of the later corrections.
- It wasn't asked the standing alerts or transcriptions. The report counts those as missing.

## How it was run

| | |
|---|---|
| Date | 2 January 2027 |
| Model | `gemma4:12b` from the Ollama library: 11.9B, Q4_K_M, file SHA-256 `bb722270d54346adc198f213851dbe0207e87c3ecf2a0aff4d92262726215391` |
| Server | llama.cpp's `llama-server`, commit `74ade5274`, from Ollama 0.30.10. Context 12,288 tokens, 8-bit cache, ten slots |
| Adapter | [`adapters/text_only.py`](../../adapters/text_only.py), unchanged since, with `--order 1 --at-once 7`. The prompt is in it |
| Model settings | Temperature 0, seed 1, thinking off, at most 700 tokens, replies held to a JSON schema |
| Questions | `data/candidates` at commit `58c82d40b`, as a normal run asks them: 9,115 questions, 266 multi-part ones and 31 hard conversations |
| Labels version | `6ff9a2f2928d` |
| Scoring rule | 2 |

```bash
llama-server --model gemma-4-12b.gguf --jinja -ngl 99 -c 12288 -np 10 -ctk q8_0 -ctv q8_0 -kvu -fa on --cache-ram 0 --ctx-checkpoints 0 --no-cache-prompt --port 8080 --alias gemma &
merqa export --questions data/candidates --out runs/text
python3 adapters/text_only.py runs/text --out runs/text/gemma.jsonl --model gemma --url http://127.0.0.1:8080 --order 1 --at-once 7
merqa score runs/text/gemma.jsonl --questions data/candidates --out runs/text
```

Seven questions were asked at once, so a repeat may differ slightly.

## Files

- [`report.html`](https://cribbinsb.github.io/MERQA-bench/results/text-only-gemma-4-12b.html): the full report
- `scores.json`: every number in it, and the score of each question. Details that are already in `data/`, such as each question's checks, are left out
- `replies.jsonl`: what the model answered. To score it again after the labels change, copy this folder and run `merqa rescore` on the copy
