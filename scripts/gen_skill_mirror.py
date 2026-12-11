#!/usr/bin/env python3
"""Generates `skills/scenequarry/SKILL.md` from the root `SKILL.md`.

The root `SKILL.md` is the canonical source of the clone-as-skill flow. The mirror
in `skills/scenequarry/` is what the Claude Code plugin discovers; the real diff
between the two files is closed under three rules:

1. the frontmatter is copied literally;
2. the only `<!-- ... -->` line of the body is replaced by the mirror's fixed
   line, which points back to the root;
3. every relative path of the body that exists as a file in the repository
   receives the `${CLAUDE_PLUGIN_ROOT}/` prefix, with an idempotence guard
   so it is not prefixed twice. It is the `exists()` against the repository root
   that keeps `BRIEF.md`/`RULES.md` — cited as file names, not as
   paths — from being prefixed: neither exists at the repo root.

No external dependencies (stdlib). Usage:

    python3 scripts/gen_skill_mirror.py            # writes the mirror
    python3 scripts/gen_skill_mirror.py --check     # only compares, exits 1 if it diverges

`--check` writes nothing; it prints a unified diff and exits with code 1
when the versioned mirror is out of sync with what the generator
would produce.
"""

from __future__ import annotations

import argparse
import contextlib
import difflib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ROOT_SKILL = ROOT / "SKILL.md"
MIRROR_SKILL = ROOT / "skills" / "scenequarry" / "SKILL.md"

FRONTMATTER_RE = re.compile(r"\A(---\n.*?\n---\n)(.*)\Z", re.DOTALL)

# The only HTML comment line of the body: in the canonical file it describes
# the mirror; in the mirror it points back to the root.
SYNC_COMMENT_RE = re.compile(r"^<!--.*-->$", re.MULTILINE)
MIRROR_SYNC_COMMENT = (
    "<!-- Generated from the root SKILL.md (canonical source of the "
    "clone-as-skill flow) by scripts/gen_skill_mirror.py. Edit the root, then regenerate. -->"
)

# Relative path cited in the body: starts with a letter/digit/`_`, continues with
# those characters plus `.`, `/` and `-`, and ends in `.extension`. The idempotence
# guard (negative lookbehind) avoids prefixing again a path that already
# came with `${CLAUDE_PLUGIN_ROOT}/` in the source file.
PLUGIN_PREFIX = "${CLAUDE_PLUGIN_ROOT}/"
RELATIVE_PATH_RE = re.compile(r"(?<!\$\{CLAUDE_PLUGIN_ROOT\}/)([\w][\w./\-]*\.[A-Za-z0-9]+)")

# Known top-level folders of the repository: a candidate starting with one
# of them looks like a real repo path (not a loose file name like
# `BRIEF.md`), so it must exist — otherwise it is a broken path written in the
# root SKILL.md, and masking it by leaving it unprefixed would be worse than failing.
KNOWN_TOP_LEVEL_DIRS = (
    "scripts/",
    "references/",
    "docs/",
    "commands/",
    "assets/",
    "schemas/",
    "eval/",
)


def split_frontmatter(text: str) -> tuple[str, str]:
    match = FRONTMATTER_RE.match(text)
    if not match:
        raise ValueError(f"{ROOT_SKILL}: no recognizable frontmatter")
    return match.group(1), match.group(2)


def replace_sync_comment(body: str) -> str:
    matches = SYNC_COMMENT_RE.findall(body)
    if len(matches) != 1:
        raise ValueError(
            f"{ROOT_SKILL}: expected exactly 1 sync comment line in the body, found {len(matches)}"
        )
    return SYNC_COMMENT_RE.sub(MIRROR_SYNC_COMMENT, body, count=1)


class BrokenRepoPathError(ValueError):
    """A candidate looks like a repository path (starts with a known top-level
    folder) but exists neither as a file nor as a folder."""


def add_plugin_prefix(body: str) -> str:
    def repl(match: re.Match[str]) -> str:
        candidate = match.group(1)
        target = ROOT / candidate
        if target.is_file():
            return PLUGIN_PREFIX + candidate
        if candidate.startswith(KNOWN_TOP_LEVEL_DIRS) and not target.exists():
            raise BrokenRepoPathError(
                f'{display(ROOT_SKILL)}: path "{candidate}" seems to point into the '
                "repository but does not exist (neither file nor folder)."
            )
        return candidate

    return RELATIVE_PATH_RE.sub(repl, body)


def render_mirror(root_text: str) -> str:
    frontmatter, body = split_frontmatter(root_text)
    # Prefix before replacing the comment: the original sync line
    # also cites `SKILL.md` and must not get a prefix — only the mirror's fixed
    # line, which replaces the whole original afterwards.
    body = add_plugin_prefix(body)
    body = replace_sync_comment(body)
    return frontmatter + body


def display(path: Path) -> str:
    """Path relative to the repository root for messages; falls back to the
    absolute path when `path` is outside it (e.g.: tests with a target in `tmp`)."""
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="only compares the versioned mirror with the generated one; writes nothing",
    )
    args = parser.parse_args(argv)

    root_text = ROOT_SKILL.read_text(encoding="utf-8")
    try:
        mirror_text = render_mirror(root_text)
    except BrokenRepoPathError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    if args.check:
        current = MIRROR_SKILL.read_text(encoding="utf-8") if MIRROR_SKILL.exists() else ""
        if current == mirror_text:
            print(f"{display(MIRROR_SKILL)} is in sync with {display(ROOT_SKILL)}.")
            return 0
        diff = difflib.unified_diff(
            current.splitlines(keepends=True),
            mirror_text.splitlines(keepends=True),
            fromfile=display(MIRROR_SKILL),
            tofile=f"{display(MIRROR_SKILL)} (generated)",
        )
        sys.stdout.writelines(diff)
        return 1

    MIRROR_SKILL.parent.mkdir(parents=True, exist_ok=True)
    MIRROR_SKILL.write_text(mirror_text, encoding="utf-8")
    print(f"{display(MIRROR_SKILL)} generated from {display(ROOT_SKILL)}.")
    return 0


def _utf8_output() -> None:
    """Print non-ASCII text as UTF-8 even where the console default is a legacy code page."""
    for stream in (sys.stdout, sys.stderr):
        # TextIO does not declare `reconfigure`; streams without it fall into the except.
        with contextlib.suppress(AttributeError, OSError):
            stream.reconfigure(encoding="utf-8")  # pyright: ignore[reportAttributeAccessIssue]


if __name__ == "__main__":
    _utf8_output()
    sys.exit(main())
