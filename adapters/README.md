# Examples of connecting a system

Each script here reads the files that `merqa export` writes, asks a system the questions, and writes replies that `merqa score` can read. [docs/running.md](../docs/running.md) describes both formats.

## `text_only.py`: answering without the footage

This asks a language model every question without showing it any video or sound. It gets the question, the rule, the options, and when each recording starts and how long it is. Whatever it gets right above chance comes from the wording, common sense or what it remembers, not from watching. Use it in two ways:

- **As a baseline.** A system that watches the footage should beat it clearly.
- **As a starting point.** Put your own system's call in place of `chat`, and give it the footage.

It needs Python and [Ollama](https://ollama.com), and nothing else. Nothing leaves your computer.

```bash
ollama pull gemma4:12b
merqa export --questions data/candidates --out runs/text
python3 adapters/text_only.py runs/text --out runs/text/replies.jsonl --model gemma4:12b
merqa score runs/text/replies.jsonl --questions data/candidates --out runs/text
```

If it stops, run it again and it carries on. What was asked and said is kept in `replies.log.jsonl`.

- **`--order 1`** shuffles the options, so that you can tell a real hint from a liking for one letter. With `--closed`, it asks only questions with set answers.
- **`--may-pass`** lets the model answer "can't tell". Otherwise it has to guess.

**What it leaves out:**

- Standing alerts and transcriptions, which make no sense without the footage.
- File paths and most camera names, because they can show which dataset a clip is from. A camera's name is kept if the question uses it.
- Some of the recordings, if there are more than 30. It lists 30, evenly spaced, and says how many there are in all.
- Pictures that come with questions. It says there was one.
