---
type: reference
status: current
created: 2026-09-17
updated: 2026-12-10
tags: [scenequarry, rights, permit, license]
---

# Use conditions — what to record before collecting

No final cut leaves without the clip's use conditions on record. **Never invent a license.** Responsibility for the material's use conditions lies with whoever produces the video; the skill answers for the clip's fidelity and for recording each asset's provenance.

> **Paths.** Examples write `scripts/gb.py` for brevity. Always run it by the **absolute path of the skill installation** (in the plugin, `${CLAUDE_PLUGIN_ROOT}/scripts/gb.py`) and pass `--project` with the user's absolute folder on every command. On Windows, use `python` instead of `python3`.

## The three `permit` routes

Real conditions you read on the source page:

```sh
python3 scripts/gb.py permit --candidate <ID> --evidence "real conditions, with what the page says" --project <project>
```

The source's generic text, when it has standard terms:

```sh
python3 scripts/gb.py permit --candidate <ID> --preset youtube|nasa|commons|pexels|pixabay --project <project>
```

The preset fills the source's generic conditions and asks that the real page be checked; `--evidence` alongside appends the specific text.

A statement spoken by the responsible person, in chat:

```sh
python3 scripts/gb.py permit --candidate <ID> --declared-by "NAME" --declaration-text "the exact sentence the person said" --project <project>
```

It needs a real name ("user" does not count) and text of at least 20 characters. It records `rights.basis = user_declaration` and the responsible person.

## Project mode

`RULES.md` sets the mode: `per_item_evidence` (each item needs its own evidence) or `user_declaration` (the responsible person's statement covers the project). Create or adjust it with:

```sh
python3 scripts/gb.py init-rules --mode per_item_evidence --responsible "NAME" --declaration "TEXT" --project <project>
```

`copyright` is never inherited from a layer outside the project: responsibility and declaration hold only in the project where the video is made.

## After permit

```sh
python3 scripts/gb.py fetch --candidate <ID> --project <project>
python3 scripts/gb.py verify --project <project>
python3 scripts/gb.py deliver --project <project>
```

The cut uses the reviewed bytes and keeps source and author. `brolls/credits.md` keeps source, author and decision; `entrega/` comes out with one folder per beat and an `ORIGEM.md` in each.

Generated AI stills and clips are not documentary sources: their delivery follows [Shared AI handoff for Resolve](../docs/GUIDE.md#shared-ai-handoff-for-resolve).
