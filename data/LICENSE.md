# Licence for the questions and answers

The code in this repository is under the Apache License 2.0, in [../LICENSE](../LICENSE). This page covers everything in `data/`. The footage isn't here, and stays under its publishers' terms, listed in [../docs/footage.md](../docs/footage.md).

**What we wrote** is under [Creative Commons Attribution-NonCommercial 4.0 International](https://creativecommons.org/licenses/by-nc/4.0/legalcode) (CC BY-NC 4.0). Credit it as "MERQA-bench contributors". That covers:
- questions written by hand, in `data/written` and wherever an answer's `provenance.route` is `written`
- our wording, rules, wrong options and selection in questions generated from other datasets' labels (`route` is `generated`)

**What came from other datasets keeps its own terms**, and we don't grant any rights in it. Labels, transcripts and ready-made questions belong to their authors. Where a source's terms are stricter than CC BY-NC 4.0, follow the source's.

| Questions | Taken from | Terms |
|---|---|---|
| `minerva`, and some in `haystack` | [MINERVA](https://github.com/google-deepmind/neptune): questions, options and answers | CC BY 4.0. Unchanged, apart from the order of the options |
| `mf2` | [MF2](https://huggingface.co/datasets/sardinelab/MF2-movie-facts-and-fibs): claims about films | Stated as both CC BY 4.0 and CC BY-NC-SA 4.0. Treat as CC BY-NC-SA 4.0, including our changes. We put its true and false claims together as multiple-choice questions |
| `egolife` | [EgoLife](https://huggingface.co/datasets/lmms-lab/EgoLife) and [MA-EgoQA](https://huggingface.co/datasets/KangsanKim71/MA-EgoQA): questions, options and answers | MA-EgoQA is Apache 2.0. EgoLife is MIT on its download page and under the non-commercial S-Lab License 1.0 in its code repository. Treat as the S-Lab licence |
| `agentvid` | [AgentVidBench](https://huggingface.co/datasets/agentvidbench/agentvidbench): questions, options and answers | Stated only as "cc", without saying which Creative Commons licence. To confirm with its authors. We kept 8 of its 26 options for each question |
| `reva`, where `provenance.route` is `imported` | [ReVA](https://huggingface.co/datasets/ReVA-Benchmark/ReVA): questions, options and answers | Apache 2.0. Unchanged, apart from which are used and the 24 seconds each one searches |
| Everything generated | The source's labels, and for HoloAssist and NOTSOFAR-1 also its transcripts | The source's terms, in [../docs/footage.md](../docs/footage.md) |

A question that we've since corrected has a line in `history` saying what changed, whatever its row says above.

Each question's entry in [origins.json](origins.json), named by `provenance.origin`, says who wrote it and what we changed.

`cuts` and `haystack` copy questions from other sources, and each copy keeps its original's terms. `provenance.from` and `nest` name the original. In `hard`, `nest` only links two copies of a question of our own. Those about CHIRLA, CoMind, MultiSensor-Home, RoundaboutHD and Toulouse Campus were written from the footage itself, not from the datasets' labels.

If you hold rights in something here and want it changed or removed, open an issue on this repository, or write privately to bernandocribbenza@gmail.com.
