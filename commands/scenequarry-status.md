---
name: scenequarry-status
description: Reports where the project's B-roll collection stands and what the next step is, without changing anything.
---

# Where the collection stands

Use when the person asks "so, how is it going?", when you resume a paused project, or when you do not know the next step. The command is **read-only**: it writes nothing to the project.

1. Find the project folder with the user (the one that holds `brolls/`).

2. Run the summary:

```sh
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gb.py" status --project <project>
```

On Windows, use `python` instead of `python3`.

3. Read the JSON `summary` object. It carries `line` (the current stage), `stages` (what is done per stage), `brief` (beats covered and missing) and `do`, the ready next step.

4. Answer the user in a few lines and **convey `summary.do.for_human` in the user's language, faithfully, without inventing**: that sentence already states what to do. Keep its meaning, its command and its order intact. If `do.command` exists, you may run it; if `do.blocking_human` is `true`, **stop and wait for the person** — it is human review, per-item use conditions or a format conflict, and none of them resolves itself.

5. Never invent state: cite only what `status` returned. If it reports a missing `BRIEF.md`, call `/scenequarry-brief`. If it reports a missing tool, call `/scenequarry-setup`.
