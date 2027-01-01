"""Mix alarms, gunshots and other sounds into ordinary recordings, so that what sounds, when and how loud is known exactly.

These recordings are synthetic. Nothing that's added really happened in them, and the source's name and documents say so.

data/written/mixed_sounds-recipe.json has everything needed to make them again. "sounds" lists the clips that are added, with the part of each
that's used, its licence and its author. "mixes" lists the recordings:

    {"id", "background", "start", "seconds", "seed",
     "add": [{"sound", "at", "times", "level", "place", "side"}]}

"at" is where the sound starts, in seconds, and "times" how often the part is played in a row.
"level" is how much louder the sound is than the background around it, in decibels, both weighted as ears hear them (A-weighting). For a sustained
sound it compares the parts when it sounds, and for a bang the loudest 50 ms, with the background from 2 seconds before to 2 seconds after.
"place" adds an echo and takes off high notes: "near" none, "room" a room's echo, "open" a street's, and "far" a longer echo
and duller sound.

Making a mix writes down in "placed" what came out: when the sound can be heard, its level, and by how much it stands out from the background in
the third of an octave where it stands out most. Every sound has to stand out by at least LEAST decibels there.

The picture is copied as it is, and the whole soundtrack is encoded once, in the recordings that nothing was added to as well. So no join can be
found from the encoding, and a recording with nothing in it looks like the others.

    python -m merqa.build.mixed_sounds --backgrounds merqa_standard --sounds media --out media/MixedSounds
"""
import argparse
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from ..data import read_json, write_json

RATE, LEAST = 48000, 9
PLACES = {"near": None, "room": (0.45, 0.35, 9000), "open": (0.9, 0.3, 9000), "far": (1.3, 0.6, 3800)}  # echo length in seconds, its share, and the highest note kept


def sound(path, start=0, seconds=None, channels=1):
    """Samples of part of a file, as [channel, sample]."""
    part = [*(["-ss", str(start)] if start else []), "-i", str(path), *(["-t", str(seconds)] if seconds else [])]
    raw = subprocess.run(["ffmpeg", "-v", "error", *part, "-vn", "-ac", str(channels), "-ar", str(RATE), "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, channels).T


def gains(freqs):
    """A-weighting for each frequency, as an amplitude."""
    f2 = np.maximum(freqs, 1e-3) ** 2
    return 1.2589 * 12194**2 * f2**2 / ((f2 + 20.6**2) * np.sqrt((f2 + 107.7**2) * (f2 + 737.9**2)) * (f2 + 12194**2))


def quick(n):
    """A length from n up that's quick to transform."""
    step = 2 ** max(0, n.bit_length() - 4)
    return -(-n // step) * step


def weighted(x):
    n = quick(len(x))
    return np.fft.irfft(np.fft.rfft(x, n) * gains(np.fft.rfftfreq(n, 1 / RATE)), n)[: len(x)]


def filtered(x, low, high):
    """Take off what's below one note and above another, gently."""
    n = quick(len(x))
    f = np.fft.rfftfreq(n, 1 / RATE)
    return np.fft.irfft(np.fft.rfft(x, n) / np.sqrt(1 + (low / np.maximum(f, 1e-3)) ** 6) / np.sqrt(1 + (f / high) ** 6), n)[: len(x)]


def powers(x, step):
    n = len(x) // step
    return (x[: n * step].reshape(n, step) ** 2).mean(1) if n else np.array([(x**2).mean()])


def db(power):
    return 10 * np.log10(power + 1e-14)


def repeat(x, times):
    """Play a part several times, with a 10 ms overlap at each join."""
    n, out = RATE // 100, x
    ramp = np.linspace(0, 1, n)
    for _ in range(times - 1):
        out = np.concatenate([out[:-n], out[-n:] * (1 - ramp) + x[:n] * ramp, x[n:]])
    return out


def echo(x, place, rng):
    if not PLACES[place]:
        return x
    length, share, high = PLACES[place]
    n = int(length * RATE)
    tail = rng.standard_normal(n) * 10 ** (-3 * np.arange(n) / n)
    tail[: RATE // 100] = 0
    tail /= np.sqrt((tail**2).sum())
    size = quick(len(x) + n)
    wet = np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(tail, size), size)
    return filtered(np.pad(x, (0, n)) * (1 - share) + wet[: len(x) + n] * share, 40, high)


def stands_out(x, background):
    """Decibels over the background in the best third of an octave, in the sound's louder parts."""
    size = 4096
    frames = lambda y: np.abs(np.fft.rfft(y[: len(y) // size * size].reshape(-1, size) * np.hanning(size), axis=1)) ** 2
    a, b, f = frames(np.pad(x, (0, max(0, size - len(x))))), frames(background), np.fft.rfftfreq(size, 1 / RATE)
    loud = a[a.sum(1) >= np.quantile(a.sum(1), 0.5)].mean(0)
    edges = 250 * 2 ** (np.arange(0, 17) / 3)
    return max(db(loud[m].sum()) - db(b.mean(0)[m].sum()) for lo, hi in zip(edges, edges[1:]) if (m := (f >= lo) & (f < hi)).any())


def place(item, spec, folder, background, rng):
    """One added sound, at its level: (first sample, [left and right], what came out)."""
    x = filtered(sound(Path(folder, spec["file"]), spec["from"], spec["to"] - spec["from"])[0], 50, 20000)
    fade = int(spec.get("fade", 0.005) * RATE)
    x = repeat(x, item.get("times", 1))
    x[:fade] *= np.linspace(0, 1, fade)
    x[-fade:] *= np.linspace(1, 0, fade)
    x = echo(x, item["place"], rng)
    first = int(item["at"] * RATE)
    x = x[: background.shape[1] - first]
    around = background[:, max(0, first - 2 * RATE): first + len(x) + 2 * RATE].mean(0).astype(np.float64)
    under = db((weighted(around) ** 2).mean())
    p = powers(weighted(x), RATE // 20)
    mine = db(p.max()) if spec.get("bang") else db(p[p > p.max() / 100].mean())
    x = x * 10 ** ((item["level"] + under - mine) / 20)
    fine = powers(weighted(x), RATE // 100)
    heard = np.where(db(fine) > max(db(fine.max()) - 30, under - 15))[0]
    side = item.get("side", 0)  # -1 is left, 1 is right
    return first, np.stack([x * (1 - 0.5 * max(0, side)), x * (1 + 0.5 * min(0, side))]), {
        "start": round(first / RATE + heard[0] / 100, 2), "end": round(first / RATE + (heard[-1] + 1) / 100, 2), "stands_out": round(float(stands_out(x, around)), 1)}


def make(mix, sounds, backgrounds, folder, out):
    source = Path(backgrounds, mix["background"])
    under = sound(source, mix["start"] + 0.016, mix["seconds"], 2)
    rng, ready = np.random.default_rng(mix["seed"]), []
    for item in mix["add"]:
        first, x, item["placed"] = place(item, sounds[item["sound"]], folder, under, rng)
        ready.append((first, x))
        if item["placed"]["stands_out"] < LEAST:
            raise SystemExit(f"{mix['id']}: {item['sound']} at {item['at']} stands out by only {item['placed']['stands_out']} dB")
    total = under.copy()
    for first, x in ready:
        total[:, first: first + x.shape[1]] += x
    total *= min(0.7, 0.9 / np.abs(total).max())  # the same for the whole recording, so that nothing is cut off and no part changes
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(mix["start"] + 0.016), "-t", str(mix["seconds"]), "-i", str(source), "-f", "f32le", "-ar", str(RATE), "-ac", "2", "-i", "-",
                    "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "libopus", "-b:a", "128k", "-map_metadata", "-1", "-shortest", "-movflags", "+faststart", str(Path(out, f"{mix['id']}.mp4"))],
                   input=total.T.astype(np.float32).tobytes(), check=True)
    return mix["id"]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--backgrounds", required=True, help="the folder with the standard copies of the background recordings")
    p.add_argument("--sounds", required=True, help="the folder that the added clips' files are in")
    p.add_argument("--recipe", default="data/written/mixed_sounds-recipe.json")
    p.add_argument("--out", required=True)
    p.add_argument("--only", nargs="*")
    a = p.parse_args()
    d = read_json(a.recipe)
    Path(a.out).mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(2) as pool:
        for done in pool.map(lambda m: make(m, d["sounds"], a.backgrounds, a.sounds, a.out), [m for m in d["mixes"] if not a.only or m["id"] in a.only]):
            print(done, flush=True)
    write_json(a.recipe, d)


if __name__ == "__main__":
    main()
