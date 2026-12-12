"""Single wrapper for invoking `scripts/gb.py` as a subprocess in the tests.

Gathers the pattern now reimplemented in `test_brief.py`, `test_approve_chat.py`,
`test_env_paths.py`, `test_init_rules_flags.py`, `test_library.py` and
`test_permit_declaration.py`: builds `[sys.executable, CLI, *args]`, runs it with
`capture_output=True, text=True, encoding="utf-8"`, checks the exit code and
returns the JSON: from `stdout` when the expected code is 0 (success), from
`stderr` for any other code (an error handled by the CLI, which prints its error
JSON there).

`env` merges variables into the inherited environment, as in `test_env_paths.py` and
`test_library.py`. `project` is a convenience: when given, it appends
`--project <project>` to the arguments, for callers that do not want to repeat the
pair on every call.

Without an explicit `--env-file` it uses an empty file: the source checkout's personal
`.env` must not change what the tests expect.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

# The skill's personal folder goes to a temporary one: no test touches ~/.getbrolls.
import _isolation  # noqa: F401  (import side effect: sets GB_HOME)
from _paths import CLI

_EMPTY_ENV_DIR = tempfile.TemporaryDirectory(prefix="gb-test-env-")
_EMPTY_ENV_FILE = Path(_EMPTY_ENV_DIR.name) / ".env"
_EMPTY_ENV_FILE.write_text("", encoding="utf-8")


def run_cli(*args, project=None, expect=0, env=None):
    command_args = list(args)
    if not any(str(arg).split("=", 1)[0] == "--env-file" for arg in command_args):
        command_args[:0] = ["--env-file", str(_EMPTY_ENV_FILE)]
    if project is not None:
        command_args += ["--project", str(project)]

    environment = None
    if env is not None:
        environment = dict(os.environ)
        environment.update(env)

    done = subprocess.run(
        [sys.executable, str(CLI), *map(str, command_args)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=environment,
        check=False,
    )
    assert done.returncode == expect, done.stderr or done.stdout
    return json.loads(done.stdout if expect == 0 else done.stderr)
