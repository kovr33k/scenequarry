---
name: Report a bug
about: Reproducible failure in the CLI, the installer, the review or the delivery
title: ''
labels: bug
assignees: ''
---

## Environment

- Operating system and version:
- Python version (`python3 --version`):
- Installation: clone as a skill (Codex) or Claude Code plugin:

## doctor output

Paste the **complete** output of `python3 scripts/gb.py doctor` (on Windows, `python scripts/gb.py doctor`). It carries the skill version, Python, pinned paths and the `summary` verdict.

```json

```

## Project log

Since 2.5.0 each project writes `brolls/getbrolls.log`. Paste the lines of the command that failed (the error envelope carries the path in `app_log`). The log does not record names, approval sentences, search text or URLs, only the host; even so, reread it before pasting. For more detail, repeat the command with `GB_LOG_LEVEL=DEBUG`.

```text

```

## Steps to reproduce

1.
2.
3.

Include the exact commands, without keys, signed URLs, cookies or client data.

## Expected result

## Actual result

The complete error message, when there is one. If the failure is with a source, say whether the URL opens in the browser on the same machine.
