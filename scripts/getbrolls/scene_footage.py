"""Real footage inside authored scenes: the clips a scene may show, their rights, and their full copies later.

The clips are those that `chapter-fragments` checked for the same words or for the words around them. Spare options
come first: the film shows them nowhere else. A scene is written over small copies. Once a clip is approved, permitted
and fetched, `renewed` puts the full copy in its place, and the scene is drawn again without a model.
"""

import copy
import uuid

from . import graphics as g
from .ledger import digest
from .media import probe

MOST, NEAR_BEATS = 4, 2
USE = "Shown inside a graphic of the film."
LIST, SHEETS = "footage.json", "footage"
OUTPUTS = ("AuthorScene.jsx", "content.json")


def _file(ledger, c):
    """The fetched file of an approved clip, else its small copy; None when neither is there. Both begin with the clip."""
    output = c.get("output") or {}
    fetched = output.get("verified") and (c.get("approval") or {}).get("status") == "approved"
    ref = output.get("path") if fetched else (c.get("draft") or {}).get("path")
    return ref if ref and (ledger.root / ref).is_file() else None


def offered(ledger, places, ident):
    """Up to MOST clips for the author of the scene `ident`, the nearest first."""
    own = next((place for place in places if place["id"] == ident), None)
    if own is None:
        return []
    near = [p for p in places if p["chapter"] == own["chapter"]]
    beats = list(dict.fromkeys(p["beat"] for p in near))
    at, spot = {p["id"]: n for n, p in enumerate(near)}, beats.index(own["beat"])
    ranked = []
    for c in ledger.data["items"]:
        place, check = c.get("place"), c.get("check") or {}
        if place not in at or not c.get("draft") or check.get("fits") != "yes":
            continue
        far = abs(beats.index(near[at[place]]["beat"]) - spot)
        if far <= NEAR_BEATS:
            ranked.append(((far, not c.get("place_rank"), abs(at[place] - at[ident])), c))
    clips = []
    for _rank, c in sorted(ranked, key=lambda row: row[0]):
        ref = _file(ledger, c)
        if ref and len(clips) < MOST:
            clips.append({"ref": ref, "candidate": c})
    return clips


def describe(root, work, clips):
    """Tell the author of a scene about the clips: a list and a sheet of frames for each, not the clips themselves."""
    rows = []
    for number, clip in enumerate(clips, 1):
        c, known = clip["candidate"], probe(root / clip["ref"])
        preview, start = c.get("preview") or {}, (c.get("segment") or {}).get("start_s") or 0
        row = {
            "src": "refs/" + clip["ref"],
            "seconds": round(known["duration_s"], 2),
            "size": [known["width"], known["height"]],
            "shows": c["check"].get("note") or "",
            "title": c.get("title"),
            "channel": (c.get("creator") or {}).get("name"),
            "text_over": bool(c["check"].get("text_over")),
        }
        sheet = root / (preview.get("contact_sheet_path") or "-")
        if sheet.is_file():
            row["sheet"] = f"{SHEETS}/{number}{sheet.suffix}"
            row["frames_s"] = [round(max(0.0, at - start), 1) for at in preview.get("frame_times_s") or []]
            g._copy_checked(sheet, work / row["sheet"])
        rows.append(row)
    if rows:
        g._write_json(work / LIST, rows)


def with_clips(root, occ, folder, clips):
    """A copy of the scene's record with the clips that its files in `folder` name, and without those they do not."""
    from .quote_scenes import _allowed

    occ = copy.deepcopy(occ)
    text = "".join((folder / name).read_text(encoding="utf-8-sig") for name in OUTPUTS)
    gone = {e["ref"] for e in occ.get("material_use", []) if e["conditions"] == USE and e["ref"] not in text}
    occ["asset_refs"] = [ref for ref in occ["asset_refs"] if ref not in gone]
    occ["material_use"] = [e for e in occ.get("material_use", []) if e["ref"] not in gone]
    for clip in clips:
        ref, c = clip["ref"], clip["candidate"]
        if ref in text and ref not in occ["asset_refs"]:
            entry = {
                "ref": ref,
                "sha256": digest(root / ref),
                "rendered_use": "permitted" if _allowed(c) else "unknown",
                "raw_redistribution": "restricted",
                "conditions": USE,
                "evidence": [f"Clip {c['id']}"],
            }
            occ["asset_refs"].append(ref)
            occ["material_use"].append(entry)
    return occ


def renewed(ledger, ident):
    """Give a written scene the fetched copies of its clips; False when it has the best ones already."""
    from .chapter_graphics import OWN_CODE
    from .graphics_author import _bind

    data = ledger.data["graphics"]
    occ, clips, moved = data["occurrences"][ident], [], {}
    content = (occ.get("scene_content") or {}).get("source_ref")
    for entry in occ.get("material_use", []):
        c = next((c for c in ledger.data["items"] if f"Clip {c['id']}" in entry["evidence"]), None)
        ref = _file(ledger, c) if c else None
        if ref and ref != entry["ref"]:
            clips.append({"ref": ref, "candidate": c})
            moved[entry["ref"]] = ref
    if not moved or not content or not (ledger.root / content).with_name("content.json").is_file():
        return False
    folder = ledger.root / "graphics-data" / "cards" / f"{ident}-{uuid.uuid4().hex[:8]}"
    folder.mkdir(parents=True)
    for name in OUTPUTS:
        text = (ledger.root / content).with_name(name).read_text(encoding="utf-8-sig")
        for old, new in moved.items():
            text = text.replace(old, new)
        (folder / name).write_text(text, encoding="utf-8", newline="\n")
    occ["material_use"] = [e for e in occ["material_use"] if e["ref"] not in moved]
    occ["asset_refs"] = [ref for ref in occ["asset_refs"] if ref not in moved]
    data["occurrences"][ident] = _bind(ledger.root, folder, with_clips(ledger.root, occ, folder, clips), OWN_CODE, {})
    ledger.save("scene-footage")
    return True
