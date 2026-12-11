"""User-editable, local declarative rules. No YAML dependency or code evaluation."""

import logging
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

from . import logs
from .brief import read_json_block
from .models import invalidate_approval
from .queue import validate_pacing_block

ROOT = Path(__file__).resolve().parents[2]
TYPES = {"video", "image", "news_screenshot", "web_screenshot"}

log = logs.get("rules")


def read_rules_block(path):
    """The single ```json block of a RULES.md, already validated as an object."""
    return read_json_block(
        path,
        missing=(
            "RULES.md needs exactly one ```json block — delete the extra "
            "blocks or run `init-rules --force` to generate a clean file."
        ),
        syntax=(
            "The RULES.md json block has a typo (a stray comma or "
            "quote). Run `init-rules --force` to generate a clean file."
        ),
        not_object=(
            "The RULES.md json block has to be an object in braces. Run "
            "`init-rules --force` to generate a clean file."
        ),
    )


# The global layer is editorial convenience: it never speaks for a person. Whoever
# signs the responsibility is always the project where the video is being made.
NEVER_INHERITED = ("copyright",)


def home_dir():
    """The skill's personal folder; `GB_HOME` exists so tests do not touch the real one."""
    return Path(os.environ.get("GB_HOME") or Path.home() / ".getbrolls")


def _merge(base, extra):
    """Lists merge (without repeats, in order from the most general to the most specific)."""
    if isinstance(base, list) and isinstance(extra, list):
        joined = list(base)
        for value in extra:
            if value not in joined:
                joined.append(value)
        return joined
    if isinstance(base, dict) and isinstance(extra, dict):
        merged = dict(base)
        for key, value in extra.items():
            merged[key] = _merge(base[key], value) if key in base else value
        return merged
    return extra


def _strip_never_inherited(path, data, warnings, label):
    """Removes from a layer outside the project what only the project can say."""
    for key in NEVER_INHERITED:
        if key in data:
            del data[key]
            warnings.append(
                f'"{key}" in RULES.md ({label}, {path}) was ignored: '
                "responsibility and declaration only count in the project where the "
                "video is made. Fill them in this project's RULES.md."
            )
            logs.event(log, logging.INFO, "rules_key_not_inherited", rule=key, layer=label)
    return data


def rules_layers(project):
    """Layers in general → specific order, with the warnings of what was ignored."""
    layers, warnings = [], []
    project_path = Path(project) / "RULES.md"
    template_base = not project_path.exists()
    if template_base:
        # Without a file in the project, the skill's template is only the floor: whoever is on top
        # (global, GB_RULES_FILE) still counts more than it.
        template = ROOT / "docs" / "RULES.md"
        layers.append((template, read_rules_block(template)))
        project_path = None
    global_path = home_dir() / "RULES.md"
    if global_path.exists():
        # A corrupted global layer vanishes, but its restrictions (blocked_domains,
        # asset_types...) vanish with it — the person keeps thinking they apply. Fail
        # closed: better to stop the command than to stop applying a safety rule
        # without warning. Only a MISSING file is harmless (the skill's floor
        # covers that); a present and unreadable file cannot be treated as absent.
        try:
            data = read_rules_block(global_path)
        except ValueError as e:
            raise ValueError(
                f"The global RULES.md ({global_path}) could not be read: {e} Fix "
                "that file or delete it to use only this project's rules."
            ) from None
        layers.append(
            (
                global_path,
                _strip_never_inherited(global_path, data, warnings, "global"),
            )
        )
    middle = os.environ.get("GB_RULES_FILE")
    if middle:
        middle = Path(middle)
        if not middle.exists():
            raise ValueError(
                "GB_RULES_FILE points to a file that does not exist: fix the path "
                "or delete that variable to use the RULES.md of the work folder."
            )
        # GB_RULES_FILE is also outside the project: it cannot sign for anyone.
        layers.append(
            (
                middle,
                _strip_never_inherited(middle, read_rules_block(middle), warnings, "GB_RULES_FILE"),
            )
        )
    if project_path is not None:
        layers.append((project_path, read_rules_block(project_path)))
    logs.event(
        log,
        logging.DEBUG,
        "rules_layers",
        **{"global": global_path.exists()},
        env_file=bool(middle),
        project=project_path is not None,
        template_base=template_base,
    )
    return layers, warnings


def load_rules(project):  # noqa: C901, PLR0912 - existing size; validator with one check per RULES.md field
    layers, warnings = rules_layers(project)
    r, sources = {}, {}
    for path, data in layers:
        for key, value in data.items():
            r[key] = _merge(r[key], value) if key in r else value
            sources[key] = str(path)
    if type(r.get("version")) is not int or r["version"] != 1:
        raise ValueError('In RULES.md, "version" has to be the number 1. Fix that line.')
    if (
        not isinstance(r.get("asset_types"), list)
        or not r["asset_types"]
        or any(not isinstance(t, str) or t not in TYPES for t in r["asset_types"])
    ):
        raise ValueError(
            'In RULES.md, "asset_types" has to be a list with at least one of these: '
            + ", ".join(sorted(TYPES))
            + "."
        )
    if r.get("video_format") not in ("native", "reels", "horizontal"):
        raise ValueError('In RULES.md, "video_format" has to be "native", "reels" or "horizontal".')
    providers = {
        "youtube",
        "pexels",
        "pixabay",
        "commons",
        "nasa",
        "archive",
        "loc",
        "dvids",
        "europeana",
        "nara",
        "mapillary",
        "telegram",
        "gdelt_tv",
        "ec_audiovisual",
        "un_webtv",
    }
    if not isinstance(r.get("preferred_providers"), dict):
        raise ValueError(
            'In RULES.md, "preferred_providers" has to have the keys "literal" and '
            '"illustrative", each with a list of sources.'
        )
    for intent in ("literal", "illustrative"):
        v = r["preferred_providers"].get(intent)
        if (
            not isinstance(v, list)
            or any(not isinstance(x, str) or x not in providers for x in v)
            or len(set(v)) != len(v)
        ):
            raise ValueError(
                'In RULES.md, the list "preferred_providers.' + intent + '" only accepts, '
                "without repeats: " + ", ".join(sorted(providers)) + "."
            )
    for key in ("preferred_domains", "blocked_domains"):
        if not isinstance(r.get(key), list) or any(
            not isinstance(v, str) or not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", v)
            for v in r[key]
        ):
            raise ValueError(
                "In RULES.md, " + key + " only accepts lowercase domains like "
                '"youtube.com" — without "https://" and without a path after the slash.'
            )
    if not isinstance(r.get("editorial_rules"), list) or any(not isinstance(v, str) for v in r["editorial_rules"]):
        raise ValueError('In RULES.md, "editorial_rules" has to be a list of sentences in quotes.')
    rights = r.get("copyright", {})
    if not isinstance(rights, dict) or rights.get("mode") not in (
        "per_item_evidence",
        "user_declaration",
    ):
        raise ValueError(
            'In RULES.md, "copyright.mode" has to be "per_item_evidence" (you check '
            'source by source) or "user_declaration" (you take the responsibility).'
        )
    for key in ("responsible_person", "declaration"):
        if rights.get(key) is not None and not isinstance(rights[key], str):
            raise ValueError(
                'In RULES.md, "copyright.responsible_person" and "copyright.declaration" '
                "have to be text in quotes (or null)."
            )
    if rights["mode"] == "user_declaration" and any(
        not (rights.get(k) or "").strip() for k in ("responsible_person", "declaration")
    ):
        raise ValueError(
            "In user_declaration mode, someone takes the responsibility: run "
            '`init-rules --responsible "YOUR NAME" --declaration "..." '
            "--mode user_declaration --force` or fill in those two fields in RULES.md."
        )
    browser = r.get("browser", {})
    if (
        not isinstance(browser, dict)
        or browser.get("viewport") not in ("mobile", "desktop")
        or not isinstance(browser.get("full_page"), bool)
    ):
        raise ValueError(
            'In RULES.md, "browser" needs "viewport" ("mobile" or "desktop") and "full_page" (true or false).'
        )
    for key in ("mobile_width", "mobile_height", "desktop_width", "desktop_height"):
        if type(browser.get(key)) is not int or not 240 <= browser[key] <= 3840:  # noqa: PLR2004 - matches the "entre 240 e 3840" message below
            raise ValueError("In RULES.md, " + key + " has to be an integer between 240 and 3840.")
    # Optional `pacing` block for the social queue; the environment still wins.
    validate_pacing_block(r.get("pacing"))
    # Additive: `sources` says which file each field came from and `rules_warnings` what
    # was ignored along the way. No existing consumer reads these two keys.
    r["sources"] = sources
    r["rules_warnings"] = warnings
    if warnings:
        from .runtime import record_warning

        for message in warnings:
            record_warning("RULES_LAYER_IGNORED", message)
    return r


def domain_matches(url, domains):
    host = (urlsplit(url or "").hostname or "").lower()
    return any(host == d or host.endswith("." + d) for d in domains)


def _host(url):
    """Host only, never the full URL: safe to log."""
    hostname = urlsplit(url or "").hostname
    return hostname.lower() if hostname else None


def allowed(c, rules):
    if c.get("asset_type", "video") not in rules["asset_types"]:
        logs.event(
            log,
            logging.INFO,
            "rule_block",
            candidate=c.get("id"),
            rule="asset_type",
            provider=c.get("provider"),
            host=_host(c.get("source_url")),
        )
        return False
    if domain_matches(c.get("source_url"), rules["blocked_domains"]):
        logs.event(
            log,
            logging.INFO,
            "rule_block",
            candidate=c.get("id"),
            rule="blocked_domain",
            provider=c.get("provider"),
            host=_host(c.get("source_url")),
        )
        return False
    return True


def format_report(c, rules):
    w = c.get("media", {}).get("width")
    h = c.get("media", {}).get("height")
    target = rules["video_format"]
    fit = (
        "unknown"
        if not w or not h
        else "native"
        if target == "native"
        else "matches"
        if abs(w / h - (9 / 16 if target == "reels" else 16 / 9)) < 0.025  # noqa: PLR2004 - aspect-ratio tolerance
        else "needs_layout_review"
    )
    return {
        "target": target,
        "source_width": w,
        "source_height": h,
        "fit": fit,
        "transform": "preserve_native",
    }


def sync_formats(ledger, rules, confirm=False):
    """Aligns the items' target format to the rules in force.

    When the change would erase human decisions already given, it stops before touching
    any item and names who would be affected: the person decides whether to accept reviewing
    everything again (`--confirm-format-change`) or prefers to revert the format.
    """
    invalidated = [
        c["id"]
        for c in ledger.data["items"]
        if c.get("format", {}).get("target", "native") != format_report(c, rules)["target"]
        and (c.get("approval") or {}).get("status") == "approved"
    ]
    if invalidated and not confirm:
        raise ValueError(
            "Changing the target format to "
            + rules["video_format"]
            + " would invalidate "
            + str(len(invalidated))
            + " approval(s) already given: "
            + ", ".join(invalidated)
            + ". If that is really what you want, repeat the command with --confirm-format-change; "
            "otherwise, revert video_format in RULES.md before continuing."
        )
    invalidated_ids = set(invalidated)
    changed = []
    for c in ledger.data["items"]:
        new = format_report(c, rules)
        old = c.get("format", {}).get("target", "native")
        if old != new["target"]:
            invalidate_approval(c, bump_revision=True)
            c["format"] = new
            changed.append(c)
            logs.event(
                log,
                logging.INFO,
                "format_invalidation",
                candidate=c["id"],
                **{"from": old, "to": new["target"]},
                confirmed=c["id"] in invalidated_ids,
            )
        else:
            c["format"] = new
    if changed:
        ledger.save_many("format_changed", changed)
