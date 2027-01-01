"""Marks a transcription in the standard way: word error rate, or cpWER if each speaker's words are kept apart. No model is involved.

normalise() is the text normaliser of the CHiME-8 and NOTSOFAR-1 challenges, which is based on Whisper's. It's copied here, and not
installed, so that an update can't change any scores. Ours differs in one way: a curly apostrophe is read as a straight one.
It gives the same result as the original on every line of NOTSOFAR-1. spelling.json is its list of British and American spellings.

From https://github.com/openai/whisper and https://github.com/microsoft/NOTSOFAR1-Challenge (utils/text_norm_whisper_like), under this licence:

MIT License. Copyright (c) 2022 OpenAI

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files
(the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge,
publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so,
subject to the following conditions: The above copyright notice and this permission notice shall be included in all copies or
substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR
ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH
THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
"""
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

SPELLING = json.loads(Path(__file__).with_name("spelling.json").read_text())
FIRST = {"shan't": "shall not", "han't": "has not", "ain't": "ain not"}
TITLES = {"mr": "mister", "mrs": "missus", "st": "saint", "dr": "doctor", "prof": "professor", "capt": "captain", "gov": "governor", "ald": "alderman", "gen": "general",
          "sen": "senator", "rep": "representative", "pres": "president", "rev": "reverend", "hon": "honorable", "asst": "assistant", "assoc": "associate",
          "lt": "lieutenant", "col": "colonel", "jr": "junior", "sr": "senior", "esq": "esquire"}
REPLACE = [(re.compile(a), b) for a, b in (  # in this order
    (r"\b(?:hm+|mhm|mm+|m+h|um+|uhm+)\b", "hmm"), (r"\b(?:a+h+|ha+)\b", "ah"), (r"[!?.]+(?=$|\s)", ""), (r"\b(?:o+h+|h+o+)\b", "oh"), (r"\b(?:u+h+|h+u+|h+u+h+)\b", "uh"),
    (r"\bwi\sfi\b", "wifi"), (r"\bgoin\b", "going"), (r"\wi-fi\b", "wifi"), (r"\bwon't\b", "will not"), (r"\bcan't\b", "can not"), (r"\blet's\b", "let us"), (r"\bain't\b", "aint"),
    (r"\by'all\b", "you all"), (r"\bwanna\b", "want to"), (r"\bgotta\b", "got to"), (r"\bgonna\b", "going to"), (r"\bi'ma\b", "i am going to"), (r"\bimma\b", "i am going to"),
    (r"\bwoulda\b", "would have"), (r"\bcoulda\b", "could have"), (r"\bshoulda\b", "should have"), (r"\bma'am\b", "madam"), (r"\bokay\b", "ok"), (r"\bsetup\b", "set up"),
    (r"\beveryday\b", "every day"), *((rf"\b{k}\b", v + " ") for k, v in TITLES.items()),
    (r"'d been\b", " had been"), (r"'s been\b", " has been"), (r"'d gone\b", " had gone"), (r"'s gone\b", " has gone"), (r"'d done\b", " had done"), (r"'s got\b", " has got"),
    (r"n't\b", " not"), (r"'re\b", " are"), (r"'s\b", " is"), (r"'d\b", " would"), (r"'ll\b", " will"), (r"'t\b", " not"), (r"'ve\b", " have"), (r"'m\b", " am"),
    (r"(\d),(\d)", r"\1\2"), (r"\.([^0-9]|$)", r" \1"))]
LETTERS = {"œ": "oe", "Œ": "OE", "ø": "o", "Ø": "O", "æ": "ae", "Æ": "AE", "ß": "ss", "ẞ": "SS", "đ": "d", "Đ": "D", "ð": "d", "Ð": "D", "þ": "th", "Þ": "th", "ł": "l", "Ł": "L"}
ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
ORDINAL = {"first": "1st", "second": "2nd", "third": "3rd", "fifth": "5th", "twelfth": "12th"}
SUFFIXED = {v: k for k, v in ORDINAL.items()} | {f"{n}th": w + ("h" if w.endswith("t") else "th") for n, w in enumerate(ONES) if n > 3 and n not in (5, 12)} | {"0th": "zeroth"}
SUFFIXED |= {f"{n}s": "sixes" if w == "six" else w + "s" for n, w in enumerate(ONES) if n} | {f"{n}0{s}": w[:-1] + e for n, w in enumerate(TENS, 2) for s, e in (("s", "ies"), ("th", "ieth"))}


def number(w):
    """A number up to 1000 in words. Larger ones are left as they are."""
    if not w.isdigit():
        return SUFFIXED.get(w, w)
    n = int(w)
    if w == "000" or n == 1000:
        return "thousand"
    if n == 100:
        return "hundred"
    if n > 1000:
        return w
    h, rest = divmod(n, 100)
    out = [ONES[h], "hundred"] if h else []
    if rest >= 20:
        out += [TENS[rest // 10 - 2]] + ([ONES[rest % 10]] if rest % 10 else [])
    elif rest or not n:
        out.append(ONES[rest])
    return " ".join(out)


def plain(c):
    if c in ".%$¢€£":
        return c
    kind = unicodedata.category(c)
    return LETTERS.get(c) or ("" if kind == "Mn" else " " if kind[0] in "MSP" else c)


@lru_cache(4096)
def normalise(text):
    """The words that are compared, as a tuple."""
    s = re.sub(r"\(([^)]+?)\)", "", re.sub(r"[<\[][^>\]]*[>\]]", "", text.lower().replace("’", "'")))
    s = re.sub(r"\s+'", "'", " ".join(FIRST.get(w, w) for w in s.split()))
    for a, b in REPLACE:
        s = a.sub(b, s)
    s = "".join(map(plain, unicodedata.normalize("NFKD", s)))
    s = re.sub(r"(\d+(\.\d+)?)%", r"\1 percent", re.sub(r"\$(\d+(\.\d+)?)", r"\1 dollars", s))
    s = " ".join(SPELLING.get(w, w) for w in " ".join(map(number, s.split())).split())
    s = re.sub(r"([^0-9])%", r"\1 ", re.sub(r"[.$¢€£]([^0-9])", r" \1", s))
    return tuple(re.sub(r"\b(hmm|uh|ah|eh)\b", "", s).split())


def errors(ref, hyp):
    """The fewest words to change, leave out or put in to turn one list into the other. Each column of the usual table is kept as the bits of two numbers (Myers 1999)."""
    if not ref or not hyp:
        return len(ref) + len(hyp)
    where = {}
    for i, w in enumerate(ref):
        where[w] = where.get(w, 0) | 1 << i
    full, last = (1 << len(ref)) - 1, 1 << len(ref) - 1
    up, down, out = full, 0, len(ref)
    for w in hyp:
        eq = where.get(w, 0)
        x = (((eq & up) + up) ^ up) | eq | down
        right, left = down | ~(x | up) & full, up & x
        out += bool(right & last) - bool(left & last)
        right, left = (right << 1 | 1) & full, left << 1 & full
        eq |= down
        up, down = left | ~(eq | right) & full, right & eq
    return out


def turns(reply):
    """{speaker: everything they said}, from lines such as "A: Good morning". A line with no colon carries on from the one before."""
    out, who = {}, ""
    for line in reply.splitlines():
        name, colon, said = re.sub(r"^[\s\-*•]*([\[(][\d:.,\s–-]+[\])])?", "", line).partition(":")
        if colon:
            who = " ".join(re.findall(r"\w+", name.casefold()))
        out[who] = f"{out.get(who, '')} {said if colon else name}"
    return out


def mark(value, reply):
    """(errors, words in ours). value is a text, or a list of turns with speaker and text, which are matched to the reply's speakers in whichever way gives the fewest errors."""
    if isinstance(value, str):
        ours = normalise(value)
        return errors(ours, normalise(reply)), len(ours)
    said = {}
    for t in value:
        said.setdefault(t["speaker"], []).extend(normalise(t["text"]))
    ours, best = list(said.values()), {0: 0}  # best: the fewest errors so far, by which of our speakers are taken
    for got in turns(reply).values():
        got = normalise(got)
        if not got:
            continue
        cost, new = [errors(x, got) for x in ours], {k: v + len(got) for k, v in best.items()}
        for k, v in best.items():
            for i, c in enumerate(cost):
                if not k >> i & 1:
                    new[k | 1 << i] = min(new.get(k | 1 << i, v + c), v + c)
        best = new
    missed = lambda k: sum(len(x) for i, x in enumerate(ours) if not k >> i & 1)
    return min(v + missed(k) for k, v in best.items()), sum(map(len, ours))


def text(value):
    """A transcript as it would be written in a reply."""
    return value if isinstance(value, str) else "\n".join(f"{t['speaker']}: {t['text']}" for t in value)
