## What changes

Describe the change and the problem it solves. Reference the issue (`Closes #N`) when there is one.

## Verification

Choose the checks as described in CONTRIBUTING.md and give the real evidence of the validated revision. The commands below describe the full battery:

```sh
bash scripts/install.sh --check
python3 scripts/gb.py doctor
python3 -m unittest discover -s tests -v
```

On Windows PowerShell, replace the first command with `powershell -ExecutionPolicy Bypass -File scripts/install.ps1 -Check` and use `python` in the next two.

- [ ] The full suite passed for the final revision, locally or in CI (give the revision and the total of tests/skips).
- [ ] A regression test was added for the fixed defect or for the new behaviour.
- [ ] `./scripts/check.ps1` or the equivalent CI checks passed: `ruff`, `pyright`, the skill mirror, anchors and the suite; reuse valid evidence without repeating the same battery.
- [ ] Affected documentation updated (GUIDE, README, SKILL, references, QUALITY, CHANGELOG). The mirror in `skills/scenequarry/SKILL.md` is generated: run `python3 scripts/gen_skill_mirror.py`, never edit it by hand.
- [ ] No key, session, signed URL, original or client project in the diff.

`--check` validates the installer prerequisites; it does not install libraries nor test session/network. `doctor` reports availability. Neither replaces a real trial of the affected source — describe below what was tested live, if anything.

## Evidence
