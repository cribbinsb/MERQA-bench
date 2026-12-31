"""Download footage from its original source and check it."""
import hashlib
import os
import shutil
import tarfile
import urllib.error
import urllib.request
import zipfile
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse

SCHEMES = ("http", "https")


def file_hash(path, kind="sha256"):
    h = hashlib.new(kind)
    with open(path, "rb") as f:
        while b := f.read(1 << 22):
            h.update(b)
    return h.hexdigest()


sha256 = file_hash


def token():
    """The user's own Hugging Face token, from where its tools keep it. Some footage is only given to people who have accepted its terms."""
    f = Path(os.environ.get("HF_HOME") or Path.home() / ".cache/huggingface", "token")
    return os.environ.get("HF_TOKEN") or (f.read_text().strip() if f.exists() else "")


def download(url, path):
    if urlparse(url).scheme not in SCHEMES:
        raise OSError(f"won't open {url}")
    part, ask = Path(f"{path}.download"), urllib.request.Request(url)
    if url.startswith("https://huggingface.co/datasets/MERQA-bench/") and (key := token()):
        ask.add_unredirected_header("Authorization", f"Bearer {key}")  # so it isn't passed on to wherever the file is kept
    try:
        with urllib.request.urlopen(ask, timeout=60) as r, open(part, "wb") as o:
            shutil.copyfileobj(r, o, 1 << 20)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403) and "/resolve/" in url:
            raise OSError(f"accept the terms at {url.split('/resolve/')[0]} first, then log in with `hf auth login` or set HF_TOKEN") from e
        raise
    part.replace(path)


def inside(root, f):
    """The path of a file in the media folder. A clip record can't point outside it."""
    p = PurePosixPath(f)
    if p.is_absolute() or ".." in p.parts:
        raise ValueError(f"unsafe path: {f}")
    return Path(root, f)


def files(ds):
    """The distinct files the questions need."""
    out = {}
    for q in ds.questions.values():
        for c in [c for c, _, _ in ds.scope(q)] + ([ds.picture(q)["clip"]] if ds.picture(q) else []):
            for v in (ds.clips[c].get("video"), ds.clips[c].get("audio")):
                if v and v.get("file"):
                    out[v["file"]] = v
    return out


def state(root, v, deep=False):
    p = inside(root, v["file"])
    if not p.exists():
        return "missing"
    if v.get("bytes") and p.stat().st_size != v["bytes"]:
        return "wrong size"
    if deep and any(v.get(k) and file_hash(p, k) != v[k] for k in ("sha256", "md5")):
        return "wrong hash"
    return "ok"


def unpack(box, wanted, root):
    """Copy the wanted files out of a zip or tar, in one pass, because a tar can only be read from front to back."""
    want = {v["member"].removeprefix("./"): f for f, v in wanted.items()}

    def put(name, src):
        p = inside(root, want[name])
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".part")
        with open(tmp, "wb") as o:
            shutil.copyfileobj(src, o, 1 << 20)
        tmp.replace(p)
    if zipfile.is_zipfile(box):
        with zipfile.ZipFile(box) as z:
            for name in z.namelist():
                if name.removeprefix("./") in want:
                    with z.open(name) as r:
                        put(name.removeprefix("./"), r)
    else:
        with tarfile.open(box, "r|*") as t:
            for m in t:
                if m.isfile() and m.name.removeprefix("./") in want:
                    put(m.name.removeprefix("./"), t.extractfile(m))


def fetch(ds, root, deep=False, dry=False):
    """Returns the files still missing. Ones with no address must be supplied by the user."""
    todo = files(ds)
    need = {f: v for f, v in todo.items() if state(root, v, deep) != "ok"}
    pack = [f for f, v in need.items() if v.get("packed")]
    hand = [f for f, v in need.items() if not v.get("url") and not v.get("packed")]
    get = {f: v for f, v in need.items() if v.get("url") and not v.get("packed")}
    boxes = defaultdict(dict)  # archive address -> files wanted from it
    for f, v in get.items():
        if v.get("member"):
            boxes[v["url"]][f] = v
    print(f"{len(todo)} files needed, {len(todo) - len(need)} here. {len(get)} can be downloaded, {sum(v.get('bytes') or 0 for v in get.values()) / 1e9:.1f} GB"
          + (f", of which {sum(map(len, boxes.values()))} are inside {len(boxes)} archives that are bigger than the files used" if boxes else ""))
    for what, fs in (("have to be got by hand (see docs/footage.md)", hand), ("are made by merqa pack", pack)):
        if fs:
            print(f"{len(fs)} files {what}: " + ", ".join(f"{k} {n}" for k, n in Counter(f.split("/")[0] for f in fs).items()))
    if dry:
        return []
    for f, v in sorted(get.items()):
        if not v.get("member"):
            try:
                p = inside(root, f)
                p.parent.mkdir(parents=True, exist_ok=True)
                download(v["url"], p)
            except OSError as e:
                print(f"{f}: {e}")
    for url, wanted in boxes.items():  # an archive is kept until all its files are out and right
        box = Path(root, ".archives", hashlib.md5(url.encode()).hexdigest())
        try:
            if not box.exists():
                box.parent.mkdir(parents=True, exist_ok=True)
                download(url, box)
            unpack(box, wanted, root)
        except (OSError, EOFError, zipfile.BadZipFile, tarfile.TarError) as e:
            print(f"{url}: {e}")
        if all(state(root, v, True) == "ok" for v in wanted.values()):
            box.unlink()
        elif box.exists():
            print(f"Kept {box}, because some files didn't come out of it")
    left = hand + pack
    for f, v in get.items():
        s = state(root, v, True)
        if s != "ok":
            print(f"{f}: {s}")
            left.append(f)
            if s != "missing":  # so it isn't taken for a good one next time
                p = inside(root, f)
                p.replace(p.with_name(p.name + ".bad"))
    return left
