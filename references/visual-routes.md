---
type: reference
status: current
created: 2026-12-10
updated: 2026-12-23
tags: [scenequarry, visual-routes, brief, dossier, graphics]
---

# Visual routes — footage or graphics, per beat

An imported scenario with chapters gets its pictures from the [chapter picture plan](../docs/GUIDE.md#chapter-picture-plan), which decides per stretch of narration; routes there are only a first idea.

Read this before you set `route` on a BRIEF beat: after `import-beats`, while writing a brief by hand, or when a footage search ends short. Every beat carries one route and a one-line `route_reason`. The route is a proposal: collection never stops to wait for it, and the author can override any beat.

> **Paths.** Examples write `scripts/gb.py` for brevity. Always run it by the **absolute path of the skill installation** (in the plugin, `${CLAUDE_PLUGIN_ROOT}/scripts/gb.py`) and pass `--project` with the user's absolute folder on every command. On Windows, use `python` instead of `python3`.

## The rubric

Take the first rule that fits the beat.

| Route | Use when the beat… |
|---|---|
| `footage` | names a real filmed event, person or place, or quotes somebody: the recording of those words, or the original page ([quotations at their source](../docs/GUIDE.md#quotations-at-their-source)). |
| `footage+graphics` | names something filmed **and** its point is a figure, date or label. Graphics ride over the footage. Prefer this to bare graphics whenever footage of the subject exists. |
| `graphics` | is essentially numbers, a comparison, a chronology, a map or a mechanism. Never a quotation. Motion graphics through the [graphics workflow](graphics-workflow.md). |
| `pending` | is not decided yet. `import-beats` leaves new beats here. |

A footage chain that ends with fewer than three confirmed options is a reason to propose graphics to the author for a decision.

## Recording and showing the route

Write both fields in the beat inside the BRIEF.md ```json block, then run `brief --validate`:

```json
{"id": "b014", "narration": "<exact beat text>", "route": "footage+graphics",
 "route_reason": "Names the dam opening; the reservoir level goes over the footage.",
 "target": "Aerial footage of the dam gates opening"}
```

Allowed values: `pending`, `footage`, `graphics`, `footage+graphics`. `import-beats` never overwrites `route`, `route_reason` or `target` on re-import.

Show the proposals to the author in the author's language, one line per beat: id, route, reason. In GeoSpoiler that is `ПРЕДЛОЖЕНИЯ.md` in the project folder, in Russian. Keep the BRIEF itself in English.

## Footage: dossier videos first

When the project was imported from an approved `beats.json`, the scenario's dossier already cites videos. Use them before any catalog search:

```sh
python3 scripts/gb.py dossier-videos --project <project>
python3 scripts/gb.py dossier-videos --beat b014 --project <project>
python3 scripts/gb.py dossier-videos --search "dam gates" --project <project>
```

1. **Cited clips.** Per beat, the videos the dossier cites for that beat's conclusions, with the timecodes written next to them and ready `resolve`/`preview` commands. Start here.
2. **Topic pool.** The research case's other collected videos, with transcripts. `--search` returns time-coded transcript passages. The pool lives under `GB_RESEARCHER_ROOT/cases/<case>/materials`; pass `--materials` when it is elsewhere.
3. **Catalogs.** Then the planned search chain in [providers](providers.md).

A dossier timecode is a researcher's note. Confirm the interval with `inspect` and `preview` before you present it, like any other candidate. `dossier-videos` only reads; it writes nothing to the project.

## Graphics

Follow [Sequential graphics production](graphics-workflow.md) and the [graphics guide](../docs/GUIDE.md#graphics). For `footage+graphics`, collect and approve the footage as usual; the graphics assignment references it.
