"""Make the time-lapse videos that the wildfire questions are about, from HPWREN's picture sequences.

FIgLib's pictures are about a minute apart, and each file's name says how long before or after the first smoke it was taken. Here each picture
is shown for one second, so a minute of real time is a second of ours. We cut each sequence at a different place, because in the originals the
smoke always starts half way through, and gave the videos names that don't say what's in them. Some videos stop five minutes before the smoke.

    mkdir FIgLib/x && for f in FIgLib/tar/*.tgz; do tar xzf $f -C FIgLib/x; done
    python -m merqa.build.figlib --pictures FIgLib/x --out FIgLib/videos

The sequences are at https://cdn.hpwren.ucsd.edu/HPWREN-FIgLib-Data/Tar/. Data courtesy of HPWREN, University of California San Diego.
"""
import argparse
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# our name: (the sequence, its first and last picture, in seconds from when HPWREN first saw smoke)
VIDEOS = {
    "ridge-01": ("20240701_Kitchenfire_pi-e-mobo-c", -1500, 1500),
    "ridge-02": ("20250823_Clubfire_stgo-s-mobo-c", -2400, -300),
    "ridge-03": ("20250107_PalisadesFire_dwpgm-s-mobo-c", -700, 2000),
    "ridge-04": ("20240828_KeysFire_bh-w-mobo-c", -2100, 1200),
    "ridge-05": ("20231026.103121-prescribed-bm-s-mobo-c", -2400, -300),
    "ridge-06": ("20251102_ScissorsFire_mp-n-mobo-c", -1300, 2340),
    "ridge-07": ("20240806_Border68FireMayBeHardToFind_om-w-mobo-m", -2400, -300),
    "ridge-08": ("20180806_Holy_sp-s-mobo-c", -1100, 2000),
    "ridge-09": ("20200806_SpringsFire_lp-w-mobo-c", -1900, 1300),
    "ridge-10": ("20201202_WillowFire-nightime-near-CDF-HQ_sm-n-mobo-c", -1700, 1900),
    "ridge-11": ("20250530_HendersonFire_bh-w-mobo-c", -2400, -300),
    "ridge-12": ("20220727-Casnerfire-bm-s-mobo-c", -2000, 1800),
    "ridge-13": ("20231027.095419-prescribed-bm-s-mobo-c", -1000, 2000),
    "ridge-14": ("20240718_EggStructureFire_bm-s-mobo-c", -2300, 1500),
    "ridge-15": ("20251009_RanchoFire_bm-s-mobo-c", -1600, 2340),
    "ridge-16": ("20240622_Border58Fire_om-w-mobo-c", -800, 2300),
    "ridge-17": ("20190610_FIRE_bh-w-mobo-c", -2200, 1600),
    "ridge-18": ("20230716-FIRE-bh-w-mobo-c", -2400, -300),
    "ridge-19": ("20240813_PapaFire_rm-w-mobo-c", -900, 1800),
    "ridge-20": ("20251102_ScissorsFire_vo-e-mobo-c", -2000, 1300),
    "ridge-21": ("20240701_Kitchenfire_mlo-s-mobo-c", -1500, 1500),
    "ridge-22": ("20240701_Kitchenfire_ws-w-mobo-c", -1500, 2000),
    "ridge-23": ("20250107_EatonFire_wilson-s-mobo-c", -1500, 2300),
    "ridge-24": ("20201206_JEEP-ON-FIRE_om-w-mobo-c", -2400, -300),
    "ridge-25": ("20200806_SpringsFire_om-n-mobo-c", -1900, 1300),
    "ridge-26": ("20240616_BuckmanFire_pi-s-mobo-c", -2400, -300),
    "ridge-27": ("20190716_Riverfire_rm-w-mobo-c", -2400, -300),
    "ridge-28": ("20201202_WillowFire-nightime-near-CDF-HQ_lp-w-mobo-c", -1400, 2000),
    "ridge-29": ("20240924_OtayLakesFire_om-w-mobo-c", -2200, 1800),
    "ridge-30": ("20240625_DelMarFire_tdlln-n-mobo-c", -1900, 2340),
}


def pictures(root, name):
    """[(seconds from the first smoke, file)] for one of our videos, in order."""
    seq, first, last = VIDEOS[name]
    found = sorted((int(re.search(r"_([+-]\d+)$", f.stem)[1]), f) for f in Path(root).glob(f"**/{seq}/*.jpg"))
    return [(t, f) for t, f in found if first <= t <= last]


def make(root, out, name):
    with tempfile.NamedTemporaryFile("w", suffix=".txt") as f:
        for _, p in pictures(root, name):
            f.write(f"file '{p.resolve()}'\nduration 1\n")
        f.flush()
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-r", "1", "-f", "concat", "-safe", "0", "-i", f.name, "-vf", "scale=1920:-2", "-r", "10", "-map_metadata", "-1",
                        "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-g", "10", "-pix_fmt", "yuv420p", str(Path(out, f"{name}.mp4"))], check=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pictures", required=True)
    p.add_argument("--out", required=True)
    a = p.parse_args()
    Path(a.out).mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda n: make(a.pictures, a.out, n), VIDEOS))


if __name__ == "__main__":
    main()
