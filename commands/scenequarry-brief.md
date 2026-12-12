---
name: scenequarry-brief
description: Interviews the user in up to 7 questions (or imports an approved beats.json), writes the video's BRIEF.md with a visual route per beat, and validates it before any search.
---

# Write the video's brief

Use when someone asks for b-roll and the project has no `BRIEF.md` yet. Read `${CLAUDE_PLUGIN_ROOT}/references/interview.md` before asking anything: the seven questions, their order, the stop criteria and the defaults live there and are not improvised.

1. Find the project folder with the user (the one that holds, or will hold, `brolls/`). Without `RULES.md`, create it with `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gb.py" init-rules --project <project>`.

2. When the scenario is an approved `beats.json`, import it instead of asking for the narration:

```sh
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gb.py" import-beats --beats <beats.json> --project <project> --dry-run
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gb.py" import-beats --beats <beats.json> --project <project>
```

`--from/--to` or `--minutes` select a range. Otherwise run the interview: **one question per message**, seven at most, stopping when 1, 3 and 7 are answered. Two "whatever" answers in a row end the interview — apply the defaults and move on.

3. Without an import, create the template and fill the JSON block with what you heard:

```sh
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gb.py" init-brief --project <project>
```

Edit only the ```json block of `BRIEF.md`, keeping the prose. Each beat needs an `id` (lowercase, digits and hyphens — it becomes `--shot`) and a `target`. Never invent narration, link, license or responsible name.

4. Give each beat a `route` and a one-line `route_reason` by the rubric in `${CLAUDE_PLUGIN_ROOT}/references/visual-routes.md`. Routes are proposals; they never block collection.

5. Validate before searching anything:

```sh
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gb.py" brief --validate --project <project>
```

Fix what the message points to and repeat until it passes. Only then collect.

6. Return the brief to the user in a few lines, in the user's language and the tone of `${CLAUDE_PLUGIN_ROOT}/references/response-templates.md`: what you understood, how many beats and their routes, what you defaulted and what is still missing from them. Ask for corrections, not formal approval.

7. To collect, ask for each beat's ready command with `brief --beat ID --project <project>` and use `--shot <id>` on every `resolve`. The human decision still comes from the Storyboard (`review` + `import-review --by NAME`) or from a chat statement (`approve --candidate ID --by NAME --channel chat --statement "exact words"`).
