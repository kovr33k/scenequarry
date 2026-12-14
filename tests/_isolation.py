"""No test reads or writes the real personal folder.

`GB_HOME` points to a temporary folder per run, created on the first import and
deleted on exit. Whoever already exported `GB_HOME` in the environment still decides,
but then the folder is theirs, not the real `~/.getbrolls`.

`discover -s tests` does not import `tests/__init__.py`, so every module that
touches the library (directly or indirectly, through `next_action`/`search`)
imports this one before importing `getbrolls`.
"""

import atexit
import os
import shutil
import tempfile
import unittest
from pathlib import Path

if not os.environ.get("GB_HOME"):
    _home = tempfile.mkdtemp(prefix="gb-home-")
    os.environ["GB_HOME"] = _home
    atexit.register(shutil.rmtree, _home, ignore_errors=True)

GB_HOME = Path(os.environ["GB_HOME"])
_ERROR_PRIVILEGE_NOT_HELD = 1314


def symlink_or_skip(link, target, *, target_is_directory=False):
    """Skip only when Windows denies the symlink privilege; keep other errors visible."""
    try:
        link.symlink_to(target, target_is_directory=target_is_directory)
    except OSError as exc:
        if os.name == "nt" and getattr(exc, "winerror", None) == _ERROR_PRIVILEGE_NOT_HELD:
            raise unittest.SkipTest("Windows symlink privilege is unavailable") from exc
        raise
