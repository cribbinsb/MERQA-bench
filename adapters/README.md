# Examples of connecting a system

Each script here reads the files that `merqa export` writes, asks a system the questions, and writes replies that `merqa score` can read. [docs/running.md](../docs/running.md) describes both formats.

## `text_only.py`: answering without the footage

This asks a language model every question without showing it any video or sound. It gets the question, the rule, the options, and when each recording starts and how long it is. Whatever it gets right above chance comes from the wording, common sense or what it remembers, not from watching. Use it in two ways:

- **As a baseline.** A system that watches the footage should beat it clearly.
- **As a starting point.** Put your own system's call in place of `chat`, and give it the footage.

It needs Python, and a server with the common chat API that can hold a reply to a JSON schema, such as [llama.cpp](https://github.com/ggml-org/llama.cpp), vLLM or [Ollama](https://ollama.com). Nothing leaves your computer if the server runs on it.

```bash
llama-server --model your-model.gguf --jinja -ngl 99 -c 16384 -np 4 --port 8080 &
merqa export --questions data/candidates --out runs/text
python3 adapters/text_only.py runs/text --out runs/text/replies.jsonl --model your-model --url http://127.0.0.1:8080
merqa score runs/text/replies.jsonl --questions data/candidates --out runs/text
```

If it stops, run it again and it carries on. What was asked and said is kept in `replies.log.jsonl`.

- **`--order 1`** shuffles the options, so that you can tell a real hint from a liking for one letter. With `--closed`, it asks only questions with set answers.
- **`--may-pass`** lets the model answer "can't tell". Otherwise it has to guess.

Check a few replies by eye first. Some servers ignore the schema for some models, and then a reply such as "can't tell" to a multiple-choice question can't be read and scores 0.

**What it leaves out:**

- Standing alerts and transcriptions, which make no sense without the footage.
- File paths and most camera names, because they can show which dataset a clip is from. A camera's name is kept if the question uses it.
- Some of the recordings, if there are more than 30. It lists 30, evenly spaced, and says how many there are in all.
- Pictures that come with questions. It says there was one.
