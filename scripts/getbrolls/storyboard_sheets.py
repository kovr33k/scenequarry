"""Overview picture of a whole YouTube video from its storyboard, with no video download.

YouTube publishes small frame sheets for its own seek bar. A few dozen of those frames on one
picture show what a long video contains. The cells carry a number, not a time: a model names
the cell and the code knows the exact second behind it.
"""

import subprocess
import tempfile
from collections import Counter
from itertools import pairwise
from pathlib import Path

from .config import tool_path
from .http import ProviderError, download
from .media import _filter_path, drawtext_available, find_font, probe, run

CELLS = 24
COLUMNS = 6
CELL_WIDTH = 256
MAX_SHEETS = 120
MAX_SHEET_BYTES = 8 * 1024 * 1024
HASH_SIDE = 8
FLAT_RANGE = 12


def pick(info):
    """The widest storyboard in yt-dlp metadata as {width, height, rows, columns, step_s, count, urls}, or None."""
    boards = [f for f in info.get("formats") or [] if f.get("format_note") == "storyboard" and f.get("fragments")]
    duration = info.get("duration")
    if not boards or not duration:
        return None
    best = max(boards, key=lambda f: f.get("width") or 0)
    per_sheet = best["rows"] * best["columns"]
    step = 1 / best["fps"] if best.get("fps") else duration / (per_sheet * len(best["fragments"]))
    return {
        "width": best["width"],
        "height": best["height"],
        "rows": best["rows"],
        "columns": best["columns"],
        "step_s": step,
        "count": max(1, min(int(duration / step), per_sheet * len(best["fragments"]))),
        "urls": [fragment["url"] for fragment in best["fragments"]][:MAX_SHEETS],
    }


def spread(count, wanted=CELLS):
    """Evenly spaced frame numbers, each from the middle of its stretch."""
    wanted = min(wanted, count)
    return sorted({min(count - 1, int((k + 0.5) * count / wanted)) for k in range(wanted)})


def difference_hash(gray):
    """64-bit hash of one 9x8 gray frame, or None for a flat one: black screens match everything."""
    if max(gray) - min(gray) < FLAT_RANGE:
        return None
    bits = 0
    for row in range(HASH_SIDE):
        line = gray[row * (HASH_SIDE + 1) : (row + 1) * (HASH_SIDE + 1)]
        for left, right in pairwise(line):
            bits = bits << 1 | (left > right)
    return bits


def frame_hashes(path, frames):
    """One hash for every frame that the ffmpeg chain `frames` picks from a file; flat frames are None."""
    chain = f"{frames},scale={HASH_SIDE + 1}:{HASH_SIDE}:flags=area,format=gray"
    raw = subprocess.run(
        [tool_path("ffmpeg"), "-v", "error", "-i", str(path), "-vf", chain, "-f", "rawvideo", "-"],
        capture_output=True,
        check=True,
        timeout=60,
    ).stdout
    size = (HASH_SIDE + 1) * HASH_SIDE
    return [difference_hash(raw[i : i + size]) for i in range(0, len(raw) - size + 1, size)]


def _hashes(sheets, grids, count):
    """One hash per storyboard frame."""
    found = []
    for path, (columns, rows) in zip(sheets, grids, strict=True):
        found += frame_hashes(path, f"format=yuv444p,untile={columns}x{rows}")
    return found[:count]


def tile(inputs, chains, target, cells, columns=COLUMNS):
    """Number the frames that `chains` select from `inputs` and tile them into one picture."""
    font = find_font() if drawtext_available() else None
    if not font:
        raise ValueError("Numbered overviews need ffmpeg with drawtext and a TrueType font; run doctor.")
    number = (
        f"drawtext=fontfile='{_filter_path(font)}':text='%{{eif\\:n+1\\:d}}':x=5:y=4:fontsize=22:"
        "fontcolor=white:box=1:boxcolor=black@0.75:boxborderw=4"
    )
    chained = "".join(f"[{i}:v]{chain}[c{i}];" for i, chain in enumerate(chains))
    labels = "".join(f"[c{i}]" for i in range(len(chains)))
    layout = f"tile={columns}x{-(-cells // columns)}:nb_frames={cells}:padding=4:color=white"
    graph = f"{chained}{labels}concat=n={len(chains)}:v=1:a=0,settb=1/25,setpts=N,{number},{layout}[out]"
    arguments = [part for path in inputs for part in ("-i", str(path))]
    picture = ["-filter_complex", graph, "-map", "[out]", "-frames:v", "1", "-q:v", "3", str(target)]
    run(["ffmpeg", "-v", "error", "-y", *arguments, *picture], op="overview")


def label_pictures(pictures, folder):
    """Copies with "PICTURE 1", "PICTURE 2"... printed on a band above each picture, in this order.

    A model that is shown several pictures loses count of them and describes a neighbour; it can read a label.
    """
    font, out = find_font(), []
    for number, path in enumerate(pictures, 1):
        target = Path(folder) / f"picture-{number}.jpg"
        band = (
            f"pad=iw:ih+44:0:44:color=yellow,drawtext=fontfile='{_filter_path(font)}':text='PICTURE {number}':"
            "x=8:y=6:fontsize=34:fontcolor=black"
        )
        run(["ffmpeg", "-v", "error", "-y", "-i", str(path), "-vf", band, "-q:v", "3", str(target)], op="label")
        out.append(target)
    return out


def build(info, target):
    """Write the overview to `target`; return {cells: [seconds], hashes: [int]} or raise ProviderError."""
    board = pick(info)
    if board is None:
        raise ProviderError("This video has no storyboard, so it cannot be viewed without a download.")
    per_sheet = board["rows"] * board["columns"]
    with tempfile.TemporaryDirectory(prefix="gb-sheets-") as folder:
        sheets = []
        for number, url in enumerate(board["urls"]):
            sheets.append(download(url, Path(folder) / f"{number:03}.jpg", max_bytes=MAX_SHEET_BYTES))
        # The last sheet is cut to the cells it needs, so its size tells how many it holds.
        last = probe(sheets[-1])
        grids = [(board["columns"], board["rows"])] * (len(sheets) - 1)
        grids.append((max(1, last["width"] // board["width"]), max(1, last["height"] // board["height"])))
        count = min(board["count"], per_sheet * (len(sheets) - 1) + grids[-1][0] * grids[-1][1])
        hashes = _hashes(sheets, grids, count)
        chosen = spread(count)
        used, chains = [], []
        for sheet in sorted({frame // per_sheet for frame in chosen}):
            wanted = "+".join(f"eq(n\\,{frame % per_sheet})" for frame in chosen if frame // per_sheet == sheet)
            used.append(sheets[sheet])
            chains.append(
                f"format=yuv444p,untile={grids[sheet][0]}x{grids[sheet][1]},select='{wanted}',scale={CELL_WIDTH}:-2,setsar=1,format=yuv420p"
            )
        portrait = board["height"] > board["width"]
        Path(target).parent.mkdir(parents=True, exist_ok=True)
        tile(used, chains, target, len(chosen), columns=8 if portrait else COLUMNS)
    return {
        "cells": [round(frame * board["step_s"], 2) for frame in chosen],
        "hashes": hashes,
        "cell_hashes": [hashes[frame] if frame < len(hashes) else None for frame in chosen],
    }


CHUNKS = 8
# A re-encoded copy with a logo keeps 94 % of its frames this close. Six bits kept 99 %, but took a
# speech at a lectern for a rocket on a dark sky.
NEAR_BITS = 4
MIN_SHARED_CHUNKS = CHUNKS - NEAR_BITS


def _chunks(value):
    return [(k, value >> (k * 8) & 0xFF) for k in range(CHUNKS)]


def coverage(videos):
    """{(a, b): share of a's overview frames that also appear in b}, for the pairs that share any.

    `videos` maps id -> {"cell_hashes", "hashes"}. Two hashes at most NEAR_BITS apart agree on at
    least four of their eight bytes, so an index by byte finds every near pair without comparing all.
    One frame of b answers for one frame of a: a still camera is not a copy of a long video that
    happens to hold one similar frame.
    """
    index, frames = {}, {}
    for name, video in videos.items():
        frames[name] = Counter(h for h in video["hashes"] if h is not None)
        for value in frames[name]:
            for chunk in _chunks(value):
                index.setdefault(chunk, []).append((name, value))
    shares = {}
    for name, video in videos.items():
        mine = [h for h in video["cell_hashes"] if h is not None]
        hits, seen = Counter(), {}
        for value in mine:
            tally = Counter(entry for chunk in _chunks(value) for entry in index.get(chunk, ()))
            near = {}
            for (other, found), same in tally.items():
                if same >= MIN_SHARED_CHUNKS and other != name and (found ^ value).bit_count() <= NEAR_BITS:
                    near.setdefault(other, set()).add(found)
            for other, values in near.items():
                hits[other] += 1
                seen.setdefault(other, set()).update(values)
        for other, count in hits.items():
            shares[name, other] = min(count, sum(frames[other][value] for value in seen[other])) / len(mine)
    return shares
