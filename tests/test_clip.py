import subprocess

import pytest

from merqa.clip import piece, seconds


def make(f, *more):
    """Twenty seconds that get steadily brighter, with a group of pictures every four."""
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=black:s=64x64:r=25:d=20,format=yuv420p,geq=lum='16+T*10':cb=128:cr=128", *more, "-c:v", "libx264", "-g", "100", "-keyint_min", "100", "-sc_threshold", "0", "-c:a", "aac", "-shortest", str(f)], check=True)


def light(f, t):
    return subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(f), "-frames:v", "1", "-vf", "scale=1:1,format=gray", "-f", "rawvideo", "-"], check=True, capture_output=True).stdout[0]


def kinds(f):
    return subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(f)], check=True, capture_output=True, text=True).stdout.split()


TONE = ["-f", "lavfi", "-i", "sine=d=20"]


@pytest.mark.parametrize("own, apart", [(True, False), (False, False), (False, True)])
def test_a_piece_starts_where_it_says(tmp_path, own, apart):
    src, snd, out = tmp_path / "a.mp4", tmp_path / "a.wav", tmp_path / "out.mp4"
    make(src, *(TONE if own else []))
    subprocess.run(["ffmpeg", "-v", "error", *TONE[:2], *TONE[2:], str(snd)], check=True)
    s, e = piece((src, snd if apart else None, 1.0, 1.0, own or apart), 8.4, 14.4, out)  # the clip starts a second into its file
    assert 0 < s < 4.2 and abs(e - s - 6) < 0.11
    assert abs(light(out, s + 2) - light(src, 11.4)) <= 2 and abs(light(out, s + 2) - light(src, 13.4)) > 8
    assert ("audio" in kinds(out)) == (own or apart)


def test_times():
    assert seconds("2:14.9") == pytest.approx(134.9) and seconds("7") == 7 and seconds("1:00:01") == 3601
