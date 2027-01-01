"""Marks short written answers against a fixed list of accepted wordings. No model is involved, so the same reply always gets the same mark.

An accepted wording is a few words that must all be in the reply, in any order. "a|b" means either word will do:

    "fridge|refrigerator"           any reply with one of those words
    "window|windowsill bed|bedroom" one of the first pair and one of the second

A wording that starts with "=" must be the whole reply, apart from words such as "the" and "in". "=school" takes "at the school" but not "the school car park".

A rejected wording has the same form, and makes a reply wrong whatever else it says.
"""
import re
import unicodedata

SMALL = {"the", "a", "an", "at", "in", "on", "of", "to", "by", "into", "from", "inside", "outside", "it", "was", "is", "there", "their", "his", "her"}
MOST = 25  # words in one answer. More than that is a list of guesses, or an essay
HEDGES = {"or", "either", "neither", "nor", "not", "maybe", "perhaps", "possibly", "probably", "unless"}


def one(word):
    """A plural and its singular are the same word."""
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def tokens(s):
    s = "".join(c for c in unicodedata.normalize("NFKD", str(s)) if not unicodedata.combining(c)).casefold().replace("’", "'").replace("ı", "i")  # café and cafe are the same
    return [one(w) for w in re.findall(r"[^\W_]+", re.sub(r"'s\b|(?<=s)'(?=\s|$)", "", s))]


def has(said, wording):
    want = [{one(w) for w in x.casefold().replace("ı", "i").split("|")} for x in wording.removeprefix("=").split()]
    if wording.startswith("=") and set(said) - SMALL - set().union(*want):
        return False
    return all(w & set(said) for w in want)


def matches(reply, accept, reject=()):
    said = tokens(reply)
    return 0 < len(said) <= MOST and not HEDGES & set(said) and not any(has(said, w) for w in reject) and any(has(said, w) for w in accept)


def split(reply):
    """The items of a list. A list is best, but one string with commas, semicolons, arrows, new lines, "and" or "then" between the items will do."""
    if isinstance(reply, list):
        return reply
    return [x.strip() for x in re.split(r"[,;\n>→]|\band\b|\bthen\b", str(reply)) if x.strip(" -.")]


def list_matches(reply, accept, ordered=False, reject=()):
    """Every item once and nothing else. In order, if that was asked for."""
    said = split(reply)
    if len(said) < len(accept):  # two things given as one, such as "bottles + cans"
        said = [y for x in said for y in re.split(r"\band\b|[+&]", str(x)) if y.strip()]
    if len(said) != len(accept):
        return False
    ok = [[matches(s, a, reject) for a in accept] for s in said]
    if ordered:
        return all(ok[i][i] for i in range(len(said)))

    def fit(i, used):
        return i == len(said) or any(ok[i][k] and k not in used and fit(i + 1, used | {k}) for k in range(len(accept)))
    return fit(0, frozenset())
