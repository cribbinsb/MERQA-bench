# Exploring the questions

`merqa explore` makes a website for looking through the questions and playing the footage they ask about. You can filter by anything in the [taxonomy](../taxonomy.md), try to answer a question, then see the answer marked on the timeline.

The public one is at https://cribbinsb.github.io/MERQA-bench/. Footage plays there once it's on Hugging Face, so some sources only show the question for now.

Each question's page also says where it came from, who has reviewed it and what has changed. The **Verification** filter picks out the ones that have passed, or are in doubt. *Topic* → *Safety* shows the questions about dangers at work and people falling; `SAFETY` in `merqa/explore.py` lists the sets it covers.

**Each question is listed once**, even if it's asked over several amounts of footage: the version with the most, as a normal run asks it. Its page says if the check was done over less footage, and if it first says where to look, about how much that leaves to search. Questions whose footage was stopped early are the exception: there it's the version whose check went best. *Include repeats* lists them all, and fetches the rest of the list only then.

*Kind of answer* picks out the questions where nothing happened or the footage can't settle it. That gives those answers away, so a question's own page doesn't show it.

**Multi-part questions** have one card, with their parts in order. If only some parts match your filters, the others are faded. Each part has its own page, which lists them all. *Asked as* → *Multi-part* shows only these, and *Hard conversation* the hard set.

**Log a possible issue**, on each question's page, notes something for a later checker. On your own machine it's saved to `data/issues`; `--who` sets the name on it. On the public site it opens a GitHub issue.

## On your own machine

```bash
merqa explore --questions data/candidates --media standard --out runs/explorer --pictures --serve
```

- `--media` is the folder made by `merqa convert`, `merqa pack` or `merqa join`.
- `--originals` can name the folder of original footage. Those files are played where there's no converted copy yet, if a browser can play them.
- `--pictures` makes a small still for each card. It's slow the first time.
- `--serve` opens the site at http://127.0.0.1:8770, for this machine only. After converting more footage, run the command again.

Browsers must be able to play AV1. Chrome, Edge and Firefox can. Safari only can on newer Apple devices.

## On the web

```bash
merqa explore --questions data/candidates --media standard --media-url https://huggingface.co/datasets/<owner>/<name>/resolve/main --out site --pictures
```

The `site` folder is plain files, so GitHub Pages or any other host will do. The footage isn't copied into it, but played from the address you give, which must be open to everyone.

- MINERVA and the police videos are played by YouTube's own player.
- Some sources show the question but no footage, because their terms for the video are unclear or it's distressing. `WITHHELD` in `merqa/explore.py` lists them.
- The police videos only play after a warning. They have no still on their cards. `WARN`, in the same file, sets which sources get a warning and what it says. A clip can also have a `warning` of its own.
- The released police records (`policefile`) play from [their own page](https://huggingface.co/datasets/MERQA-bench/police-records) on Hugging Face, not from `--media-url`. `RECORDS` holds its address.
- The links under *Start with* are in `merqa/web/index.html`. Each shows how many questions it opens, so don't put `repeats=1` in one: the repeats aren't there to count when the page opens. The numbers on that page are filled in from the questions.
- **The site holds every answer.** It only accepts questions from a `candidates` or `development` folder, so held-out answers can't be published by mistake.

## Keys

| Key | Does |
|---|---|
| Space | Play or pause |
| Left, right | Back or forward 5 seconds; with Shift, 1 second |
| `,` and `.` | Previous or next marked moment |
| `p` and `n` | Previous or next question |
| Escape | Back to all the questions |
