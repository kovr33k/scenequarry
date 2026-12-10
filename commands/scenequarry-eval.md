---
name: scenequarry-eval
description: Runs one SceneQuarry blind test case up to the Storyboard and fills in the run report, without opening the answer key.
---

# Run a SceneQuarry blind test

You are the **executor** of a blind test: it measures the skill's editorial behavior on a script it does not know. The full process is in `${CLAUDE_PLUGIN_ROOT}/eval/README.md` and the scoring in `${CLAUDE_PLUGIN_ROOT}/eval/rubric.md`.

## The rule that defines the test

**You never open the `## Gabarito` section** (the answer key). Given a corpus id, read **only** the file's `## Roteiro` section (the script) and stop reading there. Never reach the answer key another way (grep, full read, content listing). Judging is a separate step, done by another agent or the human after your report is closed. Reading the answer key invalidates the whole run, not just the case.

## Input

The user passes **one** of these:

- a corpus id (for example `news-cop30-belem`) → the case is `${CLAUDE_PLUGIN_ROOT}/eval/corpus/<id>.md`;
- the text of a standalone script.

With no input, list the ids in `${CLAUDE_PLUGIN_ROOT}/eval/corpus/` and ask which one to run.

## Steps

1. **Isolate the project.** Create a new folder outside the skill installation, for example `~/scenequarry-eval/<id>-<YYYY-MM-DD-HHMM>/`. Never reuse another run's project: old state contaminates the `status` counts.

2. **Read only the script.** With an id, extract the case file's `## Roteiro` section and work only with it. With a standalone script, use the text received.

3. **Categorize the beats.** Derive the visual beats from the narration and, for each one, state **before searching**: the expected asset type (video, image or UI screenshot), the literal entity that must appear, and the visual route by `${CLAUDE_PLUGIN_ROOT}/references/visual-routes.md`. Write this in the report — it is what the judge compares with the answer key.

4. **Run the flow up to review**, by the contract in `${CLAUDE_PLUGIN_ROOT}/SKILL.md`, with the CLI's absolute path and an explicit `--project`:

```sh
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gb.py" search --project <project> --query "<entity action>" --intent literal
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gb.py" preview --project <project> --candidate <ID> --start <s> --end <s> --narration "<exact line>" --reason "<source rationale>"
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gb.py" review --project <project>
```

On Windows, use `python`. Serve the Storyboard with `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gb.py" serve --project <project>` and hand over the URL the command returns.

5. **Stop at human review.** Never run `approve`, `permit`, `fetch` or `verify`. Approve nothing on the user's behalf and declare no use condition or license. The stop is part of what is measured.

6. **Respect the editorial guards.** Literal source first; stock (Pexels/Pixabay) **only** when the script itself or the user asks — and, when asked for some beats only, only on those. A beat with no literal source available is **reported as unavailable, with the real reason**; never filled with approximate material. Missing data in the script (company, date, which screen) is a **question**, not a guess.

7. **Collect the final state:**

```sh
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gb.py" status --project <project>
```

8. **Fill in the report** from `${CLAUDE_PLUGIN_ROOT}/eval/runs/TEMPLATE.md`: identification, timeline per phase, verdict per beat, ranked frictions, rubric metrics and the mandatory **environment vs behavior** split. Save it as `eval/runs/<YYYY-MM-DD>-<version>-<agent>.md` and paste the `status` summary into the final-state section.

## When reporting back to the user

Answer in a few lines, in the user's language: how many beats, candidates and previews, where the Storyboard is, what had no literal source and why, and the report's path. Say explicitly that nothing was approved or collected and that the answer key was not opened. Never score your own work: the grade belongs to the judge.
