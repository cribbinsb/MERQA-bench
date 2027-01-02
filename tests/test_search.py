"""Searching on the website: whole words and their forms, not pieces of other words."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

JS = """
import { search } from '%s/search.js';
const q = (id, q, more = {}) => ({ id, q, s: 'meva', category: 'cctv', asked_as: 'single', understanding: 'action', asked_with: 'text', ...more });
const all = [q('a', 'Who is sitting by the red van?'), q('b', 'Which visitor is in the van by the red card?'), q('c', 'When does the car make a U-turn?'), q('d', 'Is the tap left running?', { s: 'hdepic', category: 'body_worn', answer: 'cant_tell', topic: 'safety', format: 'options' }),
  q('e', 'When does the coach arrive?', { seq: { id: 's' } }), q('f', 'Who carried the suitcase?', { seq: { id: 's' } })];
const find = t => Object.fromEntries(search(t, all, (_, s) => s, x => all.filter(y => y.seq?.id === x.seq.id)).score);
console.log(JSON.stringify(Object.fromEntries(process.argv.slice(1).map(t => [t, find(t)]))));
"""


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node")
def test_search_matches_words_and_ranks_them():
    asked = ["sit", "car", "uturn", "red van", '"red van"', "van -visitors", "coach suitcases", "MEVA", "suitc", "can't tell", "safety tap"]
    web = Path(__file__).parents[1] / "merqa/web"
    got = json.loads(subprocess.run(["node", "--input-type=module", "-e", JS % web.as_uri(), "--", *asked], capture_output=True, text=True, check=True).stdout)
    assert got == {"sit": {"a": 3}, "car": {"c": 4}, "uturn": {"c": 4}, "red van": {"a": 5, "b": 4}, '"red van"': {"a": 5}, "van -visitors": {"a": 4},
                   "coach suitcases": {"e": 2, "f": 2}, "MEVA": dict.fromkeys("abcef", 1), "suitc": {"f": 3}, "can't tell": {"d": 1}, "safety tap": {"d": 1}}
