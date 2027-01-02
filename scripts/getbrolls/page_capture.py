"""The original page behind quoted words: captured as it is, with the place of every word.

A page is opened in the browser that also renders the scenes, narrow like a phone, because there
the text is large. Its scripts stay off, except for a post that needs them to appear. Nothing is
typed anew: a scene shows this picture, and the translation stands beside it.
"""

import json
import re
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

from . import graphics
from .http import ProviderError, SourceRefusedError, public_url, url_refusal
from .visuals_export import _tokens

SCRIPT = Path(graphics.PACKAGE_ROOT) / "capture.mjs"
WIDTH, SCALE = 480, 3
LIMIT_S = 60
# What a scene needs above and below the quotation, in pixels of the page, and from where on it gets a sheet of its own.
HEAD, ONE_SHEET, SHEET_GAP = 700, 2600, 16
REFUSED = (403, 429, 503)
MISSING = 400
LINK_CHARS = 42
MARGIN = 24
# A site without its scripts may start with an empty band; more than this is not shown.
BLANK, BLANK_LEFT, ONE_COLOUR = 40, 14, 6
# How much of a page is seen at first. A headline further down is brought up, with this much above it.
FIRST_VIEW, ABOVE = 400, 44


def is_post(url):
    """Whether a Telegram address names one post and not a channel or a search in it."""
    return bool(re.match(r"https://t\.me/(?:s/)?\w+/\d+", url))


def route(url):
    """How to open a link: the address, the selectors of its text and its shapes, the width, whether it needs scripts."""
    post = re.match(r"https://t\.me/(?:s/)?(\w+)/(\d+)", url)
    if post:
        widget = ".tgme_widget_message"
        return {
            "url": f"https://t.me/{post[1]}/{post[2]}?embed=1&mode=tme",
            "text": widget + "_text.js-message_text," + widget + "_text",
            "shapes": [(widget + "_user_photo", 18), (widget + "_bubble", 15)],
            "width": 620,
            "scripts": False,
        }
    post = re.match(r"https://(?:www\.|mobile\.)?(?:x|twitter)\.com/\w+/status/(\d+)", url)
    if post:
        return {
            "url": f"https://platform.twitter.com/embed/Tweet.html?id={post[1]}&theme=light&dnt=true&hideThread=true",
            "text": '[data-testid="tweetText"]',
            "shapes": [("article", 12)],
            "width": 550,
            "scripts": True,
        }
    return {"url": url, "text": None, "shapes": [], "width": WIDTH, "scripts": False}


def shown_link(url):
    """The address as the viewer reads it: short, without the parts that only a browser needs."""
    video = re.search(r"(?:youtube\.com/watch\?(?:.*&)?v=|youtu\.be/)([\w-]{11})", url)
    if video:
        return f"youtu.be/{video[1]}"
    plain = re.sub(r"^https?://(www\.)?", "", url).split("?")[0].split("#")[0].rstrip("/")
    return plain if len(plain) <= LINK_CHARS else plain.split("/")[0]


def _browser():
    status = graphics.runtime_status()
    if graphics.os.environ.get(graphics.WORKER_ENV):
        raise ValueError("Pages are captured with the prepared graphics browser, not with a test worker.")
    return graphics._require_browser(status)["path"]


def _blank_top(picture):
    """How many pixels of the page are one empty band at its very top."""
    width, _height = struct.unpack(">II", picture.read_bytes()[16:24])
    raw = subprocess.run(  # noqa: S603 - own argv without a shell
        ["ffmpeg", "-v", "error", "-i", str(picture), "-f", "rawvideo", "-pix_fmt", "gray", "-"],  # noqa: S607
        capture_output=True,
        timeout=LIMIT_S,
        check=True,
    ).stdout
    rows = [raw[at : at + width] for at in range(0, len(raw), width)]
    band = next((n for n, row in enumerate(rows) if max(row) - min(row) > ONE_COLOUR), 0) // SCALE
    return band - BLANK_LEFT if band > BLANK else 0


def open_page(url, clips=(), files=()):
    """What is on the page, and the pictures of the asked clips in `files`."""
    if not public_url(url):
        raise ValueError(url_refusal(url) or f"Not a public HTTPS address: {url}")
    way = route(url)
    with tempfile.TemporaryDirectory(prefix="gb-page-") as folder:
        work = Path(folder)
        head = {"x": 0, "y": 0, "w": way["width"], "h": HEAD}
        job = {
            **way,
            "browser": _browser(),
            "shapes": [selector for selector, _radius in way["shapes"]],
            "scale": SCALE,
            "clips": [*clips, head],
            "files": [*(str(file) for file in files), str(work / "head.png")],
            "answer": str(work / "answer.json"),
            "timeout_ms": LIMIT_S * 1000,
        }
        (work / "job.json").write_text(json.dumps(job), encoding="utf-8")
        node = shutil.which("node")
        if not node:
            raise ValueError("Node.js is needed to capture a page.")
        try:
            done = subprocess.run(  # noqa: S603 - own script, argv without a shell
                [node, str(SCRIPT), str(work / "job.json")],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=LIMIT_S + 30,
                check=False,
            )
        except subprocess.TimeoutExpired:
            raise ProviderError(f"{url} did not answer in time.") from None
        if done.returncode or not (work / "answer.json").is_file():
            raise ProviderError(f"{url} could not be captured: {(done.stderr or '').strip()[-300:] or 'no detail'}")
        page = json.loads((work / "answer.json").read_text(encoding="utf-8"))
        shown = page["status"] < MISSING and page["blocks"] and not way["shapes"]
        page["blank"] = _blank_top(work / "head.png") if shown else 0
    if page["status"] in REFUSED:
        raise SourceRefusedError(f"{url} refuses this computer (HTTP {page['status']}).")
    if page["status"] >= MISSING or not page["blocks"]:
        raise ProviderError(f"{url} shows no text (HTTP {page['status']}).")
    radii = [radius for _selector, radius in way["shapes"]]
    page["shapes"] = [{**shape, "r": radius} for shape, radius in zip(page["shapes"], radii, strict=False)]
    return page


def paragraphs(page):
    """The text blocks split where the author broke the line, each with its own box."""
    out, look = [], ("size", "line", "weight", "color", "paper", "post")
    for block in page["blocks"]:
        rows = []
        for word in block["words"]:
            if word[5] or not rows:
                rows.append([])
            rows[-1].append(word[:5])
        for words in rows:
            left, top = min(w[1] for w in words), min(w[2] for w in words)
            box = {"x": left, "y": top, "w": max(w[1] + w[3] for w in words) - left}
            box["h"] = max(w[2] + w[4] for w in words) - top
            out.append({**{key: block.get(key) for key in look}, **box, "words": words})
    return out


def text_of(paras):
    return "\n".join(f"{n}. " + " ".join(w[0] for w in para["words"]) for n, para in enumerate(paras, 1))


def _spoken(text):
    """The words of a text, with the two around an omission apart: "tested recently...What we have"."""
    return [token for part in re.split(r"\.{2,}|[…—]", text) for token in _tokens(part)]


def locate(paras, begins, ends):
    """((paragraph, word), (paragraph, word)) of the first and last word of the original quotation, or None."""
    flat = [
        (token, (p, w))
        for p, para in enumerate(paras)
        for w, word in enumerate(para["words"])
        for token in _spoken(word[0])
    ]

    def find(text, after):
        wanted = _spoken(text)
        for i in range(after, len(flat) - len(wanted) + 1 if wanted else 0):
            if [token for token, _at in flat[i : i + len(wanted)]] == wanted:
                return i, i + len(wanted) - 1
        return None

    first = find(begins, 0)
    last = find(ends, first[0]) if first else None
    if not first or not last:
        return None
    # The same words may stand earlier on the page: the quotation starts where they come last before its end.
    while (later := find(begins, first[0] + 1)) and later[0] <= last[0]:
        first = later
    return flat[first[0]][1], flat[last[1]][1]


def passage(paras, span):
    """The quotation on its page: {words, size, line, paper, top, bottom, right, column, begins}.

    Words of a neighbouring column are not its text. `column` holds the left and the right edge of the text in which
    it stands, and `begins` is where the text of the page starts.
    """
    (first, word), (last, end) = span
    column, chosen, words = paras[first], [], []

    def same(para):
        shared = min(para["x"] + para["w"], column["x"] + column["w"]) - max(para["x"], column["x"])
        return shared >= min(para["w"], column["w"]) / 2

    for n in range(first, last + 1):
        if same(paras[n]):
            chosen.append(paras[n])
            words += paras[n]["words"][word if n == first else 0 : end + 1 if n == last else None]
    near = [p for p in paras if p["size"] == column["size"] and abs(p["y"] - column["y"]) <= HEAD and same(p)]
    text = [*chosen, *near]
    return {
        "words": words,
        **{key: column[key] for key in ("size", "line", "paper")},
        "top": min(w[2] for w in words),
        "bottom": max(w[2] + w[4] for w in words),
        "right": max(para["x"] + para["w"] for para in chosen),
        "column": [min(para["x"] for para in text), max(para["x"] + para["w"] for para in text)],
        "begins": paras[0]["y"],
    }


def rows(words, line):
    """The boxes of the rows in which words of a page stand, each as high as a line of its text."""
    out = []
    for _text, x, y, w, h in words:
        middle = y + h / 2
        if out and abs(middle - out[-1]["middle"]) < out[-1]["h"] / 2:
            row = out[-1]
            right = max(row["x"] + row["w"], x + w)
            row["x"] = min(row["x"], x)
            row["w"] = right - row["x"]
        else:
            out.append({"x": x, "w": w, "h": max(h, line - 1), "middle": middle})
    return [{"x": row["x"], "y": row["middle"] - row["h"] / 2, "w": row["w"], "h": row["h"]} for row in out]


def _shown_from(page, quoted, starts):
    """The height from which a page is shown: below an empty band, and not with a place for advertisements first.

    `starts` are the words of the page at which a person wants it to begin.
    """
    head, paras, wanted = page.get("blank") or 0, paragraphs(page), _tokens(starts)
    if wanted:
        said = [(para, _tokens(" ".join(word[0] for word in para["words"]))) for para in paras]
        first = next((para for para, words in said if words[: len(wanted)] == wanted), None)
        if first is None:
            raise ValueError(f"No paragraph of the page starts with these words: {starts}")
    else:
        title = max((para for para in paras if para["y"] < head + HEAD), key=lambda para: para["size"], default=None)
        first = title if title and title["y"] > head + FIRST_VIEW else None
    return max(head, min(first["y"], quoted["top"]) - ABOVE) if first else head


def sheets(page, quoted, starts=""):
    """The clips of the page a scene needs around a passage, each with the place it takes in the scene.

    Near the head the page is one sheet. Far below it there are two, the head and the quotation, with a gap between.
    """
    foot = min(page["height"], quoted["bottom"] + HEAD)
    if page["shapes"]:
        left, right = min(s["x"] for s in page["shapes"]), max(s["x"] + s["w"] for s in page["shapes"])
        low = min(foot, max(s["y"] + s["h"] for s in page["shapes"]))
        clip = {"x": left - 4, "y": 0, "w": right - left + 8, "h": low + 4}
        return [{**clip, "at": 0}]
    whole = {"x": 0, "w": page["width"]}
    if quoted["right"] > page["width"]:
        # A site that does not follow a narrow screen: the column of the quotation instead of its left half.
        whole = {"x": max(0, quoted["column"][0] - MARGIN)}
        whole["w"] = quoted["column"][1] + MARGIN - whole["x"]
    head, start = _shown_from(page, quoted, starts), quoted["top"] - HEAD
    if quoted["top"] - head <= ONE_SHEET:
        return [{**whole, "y": head, "h": foot - head, "at": 0}]
    return [{**whole, "y": head, "h": HEAD, "at": 0}, {**whole, "y": start, "h": foot - start, "at": HEAD + SHEET_GAP}]
