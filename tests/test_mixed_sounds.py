"""The answers about synthetic sound rest on what the mixer says it placed."""
import subprocess

import numpy as np

from merqa.build.mixed_sounds import RATE, db, place, weighted


def test_a_sound_starts_ends_and_stands_out_as_noted(tmp_path):
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=3000:duration=2:sample_rate=48000", str(tmp_path / "tone.wav")], check=True)
    rng = np.random.default_rng(1)
    background = rng.standard_normal((2, 30 * RATE)).astype(np.float32) * 0.01
    spec = {"file": "tone.wav", "from": 0, "to": 2}
    first, x, placed = place({"at": 10, "times": 3, "level": 6, "place": "near"}, spec, tmp_path, background, rng)
    assert abs(first / RATE - 10) < 0.01 and abs(placed["start"] - 10) < 0.05 and abs(placed["end"] - 16) < 0.1
    assert abs(db((weighted(x[0]) ** 2).mean()) - db((weighted(background.mean(0).astype(float)) ** 2).mean()) - 6) < 0.5
    assert placed["stands_out"] > 15
