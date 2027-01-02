"""Content-addressed, project-private style packs for custom scenes."""

import hashlib
import json
import re
import stat
from pathlib import Path

from .ledger import atomic_write, digest

SCHEMA = Path(__file__).parents[2] / "schemas/graphics-style.schema.json"
TYPES = {
    "manifest": (".json",),
    "rule": (".md", ".txt"),
    "font": (".woff", ".woff2", ".ttf", ".otf"),
    "license": (".txt", ".md"),
    "logo": (".png", ".jpg", ".jpeg", ".webp", ".svg"),
    "sample": (".jsx",),
}
LIMIT = 16 * 1024 * 1024


def _check(value, spec, key="style"):
    """Evaluate the closed subset used by this schema without a runtime dependency."""
    failure = ValueError("Invalid style field: " + key)
    if "enum" in spec:
        if value not in spec["enum"]:
            raise failure
        return
    kind = spec["type"]
    if kind == "object":
        _object(value, spec, key, failure)
    elif kind == "array":
        if not isinstance(value, list) or not spec.get("minItems", 0) <= len(value) <= spec["maxItems"]:
            raise failure
        for child in value:
            _check(child, spec["items"], key)
    elif kind == "integer":
        if type(value) is not int or not spec.get("minimum", spec.get("const")) <= value <= spec.get(
            "maximum", spec.get("const")
        ):
            raise failure
    elif (
        kind != "string"
        or not isinstance(value, str)
        or len(value) > spec["maxLength"]
        or not re.fullmatch(spec["pattern"], value)
    ):
        raise failure


def _unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Duplicate style field.")
    return dict(pairs)


def safe(path):
    for part in (path, *path.parents):
        if part.is_symlink() or (
            part.exists() and getattr(part.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise ValueError("Linked style or author paths are forbidden.")
    return path


def _files(manifest):
    yield "manifest", "style.json"
    faces = set()
    licenses = set()
    for font in manifest["fonts"]:
        face = (font["family"].strip().casefold(), font["weight"], font["style"])
        if face in faces:
            raise ValueError("Duplicate font face.")
        faces.add(face)
        yield "font", font["file"]
        if font["license"] not in licenses:
            licenses.add(font["license"])
            yield "license", font["license"]
    for ref in manifest["rules"]:
        yield "rule", ref
    for ref in manifest["logos"].values():
        yield "logo", ref
    for sample in manifest.get("samples", {}).values():
        yield "sample", sample["file"]


def _layout(manifest):
    from .graphics import relative_artifact

    _check(manifest, json.loads(SCHEMA.read_text(encoding="utf-8")))
    files = list(_files(manifest))
    seen = {"contract.txt", "packet.json", "content.json", "authorscene.jsx"}
    for role, ref in files:
        relative_artifact("graphics-data/" + ref, ("graphics-data/",))
        if (
            any(not part or part.casefold() == "node_modules" or part.endswith(".") for part in ref.split("/"))
            or Path(ref).suffix.lower() not in TYPES[role]
            or ref.casefold() in seen
        ):
            raise ValueError("Invalid or colliding style path: " + ref)
        seen.add(ref.casefold())
    if set(manifest.get("terms", {})) - {ref for role, ref in files if role in ("font", "logo")}:
        raise ValueError("Terms must identify a declared font or logo.")
    return files


def _read(path, role):
    bound = LIMIT if role in ("logo", "font") else 256 * 1024
    if not safe(path).is_file() or path.stat().st_size > bound:
        raise ValueError("Missing or oversized style file: " + path.name)
    data = path.read_bytes()
    if not data or len(data) > bound:
        raise ValueError("Invalid style file size.")
    if bound < LIMIT:
        data.decode("utf-8-sig")
    return data


def location(root, style):
    return safe(root / "graphics-data" / "styles" / style["pack_sha256"])


def _source(pointer, pack):
    if not pack:
        if not pointer.is_file():
            raise ValueError("Configure a private style with --pack before --refresh.")
        pack = pointer.read_text(encoding="utf-8")
    if "://" in str(pack) or str(pack).startswith(("//", "\\", "~")) or ".." in Path(pack).parts:
        raise ValueError("Use a local style directory.")
    folder = safe(Path(pack).absolute())
    if not folder.is_dir():
        raise ValueError("The configured style directory is unavailable.")
    return folder


def snapshot(root, pack):
    from .graphics import _payload_hash

    pointer = safe(root / ".graphics-style-path")
    folder = _source(pointer, pack)
    raw = _read(folder / "style.json", "manifest")
    manifest = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique)
    files = []
    blobs = {}
    total = 0
    for role, ref in _layout(manifest):
        blob = raw if role == "manifest" else _read(folder / ref, role)
        total += len(blob)
        if total > 64 * 1024 * 1024:
            raise ValueError("Style exceeds 64 MiB.")
        files.append({"role": role, "ref": ref, "sha256": hashlib.sha256(blob).hexdigest(), "bytes": len(blob)})
        blobs[ref] = blob
    style = {
        "pack_sha256": _payload_hash(files),
        "manifest_sha256": files[0]["sha256"],
        "files": files,
        "manifest": manifest,
    }
    base = location(root, style)
    for item in files:
        target = safe(base / item["ref"])
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            with target.open("xb") as stream:
                stream.write(blobs[item["ref"]])
        if digest(target) != item["sha256"]:
            raise ValueError("Stored style snapshot has changed.")
    if not pointer.is_file() or pointer.read_text(encoding="utf-8") != str(folder):
        atomic_write(pointer, str(folder))
    return style


def validate(style):
    from .graphics import _payload_hash, _sha256

    if "pack_sha256" not in style:
        if any(k in style for k in ("files", "manifest", "manifest_sha256")):
            raise ValueError
        return
    files = style["files"]
    if not isinstance(files, list):
        raise ValueError
    if _payload_hash(files) != style["pack_sha256"] or not files or files[0]["sha256"] != style["manifest_sha256"]:
        raise ValueError
    for item, (role, ref) in zip(files, _layout(style["manifest"]), strict=True):
        if item["role"] != role or item["ref"] != ref or not _sha256(item["sha256"]) or not 0 < item["bytes"] <= LIMIT:
            raise ValueError


def public(role, ref):
    return ("fonts/style/" if role == "font" else "style/") + ref


def props(style):
    m = style["manifest"]
    return {
        **{k: m[k] for k in ("colors", "text_sizes", "id")},
        "fonts": [
            {**{k: f[k] for k in ("family", "style", "weight")}, "src": public("font", f["file"])} for f in m["fonts"]
        ],
        "logos": {k: public("logo", v) for k, v in m["logos"].items()},
    }


def assets(style):
    for item in style.get("files", []):
        role, ref = item["role"], item["ref"]
        if role in ("font", "logo"):
            terms = style["manifest"].get("terms", {}).get(ref, {})
            if (
                terms.get("rendered_use") != "permitted"
                or terms.get("raw_redistribution") not in ("permitted", "restricted")
                or not terms["conditions"].strip()
                or not all(s.strip() for s in terms["evidence"])
            ):
                raise ValueError("Declare rendered use and raw redistribution for " + ref)
            yield {
                **terms,
                "ref": "graphics-data/styles/" + style["pack_sha256"] + "/" + ref,
                "sha256": item["sha256"],
                "frozen_ref": "public/" + public(role, ref),
            }


def declared(files):
    for item in files:
        role, ref, sha = item["role"], item["ref"], item["sha256"]
        yield "inputs/style/" + ref, sha
        if role == "font":
            yield "inputs/" + public(role, ref), sha
        if role in ("font", "logo"):
            yield "public/" + public(role, ref), sha


def freeze(root, version_dir, style):
    from .graphics import _copy_checked

    base = location(root, style)
    for item in style["files"]:
        for rel, sha in declared([item]):
            _copy_checked(safe(base / item["ref"]), version_dir / rel, sha)


def _object(value, spec, key, failure):
    if (
        not isinstance(value, dict)
        or len(value) > spec.get("maxProperties", 128)
        or not set(spec.get("required", [])) <= value.keys()
    ):
        raise failure
    for name, child in value.items():
        if "propertyNames" in spec:
            _check(name, spec["propertyNames"], key)
        sub = spec.get("properties", {}).get(name, spec["additionalProperties"])
        if not sub:
            raise failure
        _check(child, sub, key + "." + name)


def validate_frozen(fingerprints, style, assignment, clip_props):
    if fingerprints.get("style_files") != style.get("files"):
        raise ValueError
    if "pack_sha256" in style:
        if assignment["template"] != "custom" or clip_props.get("style") != props(style):
            raise ValueError
        list(assets(style))
