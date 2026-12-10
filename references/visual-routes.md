---
type: reference
status: current
created: 2026-12-10
updated: 2026-12-10
tags: [scenequarry, visual-routes, brief, dossier, ai, graphics]
---

# Visual routes — footage, graphics or AI, per beat

Read this before you set `route` on a BRIEF beat: after `import-beats`, while writing a brief by hand, or when a footage search ends short. Every beat carries one route and a one-line `route_reason`. The route is a proposal: collection never stops to wait for it, and the author can override any beat.

> **Paths.** Examples write `scripts/gb.py` for brevity. Always run it by the **absolute path of the skill installation** (in the plugin, `${CLAUDE_PLUGIN_ROOT}/scripts/gb.py`) and pass `--project` with the user's absolute folder on every command. On Windows, use `python` instead of `python3`.

## The rubric

Take the first rule that fits the beat.

| Route | Use when the beat… |
|---|---|
| `footage` | names a real filmed event, person or place. |
| `footage+graphics` | names something filmed **and** its point is a figure, date, quote or label. Graphics ride over the footage. Prefer this to bare graphics whenever footage of the subject exists. |
| `graphics` | is essentially numbers, a comparison, a chronology, a map, a mechanism, or quoted text (a post, a document). Motion graphics through the [graphics workflow](graphics-workflow.md). |
| `ai` | shows what cannot be filmed and is not data: an unfilmed past, a hypothesis, a metaphor. |
| `ai+graphics` | is an AI scene that also needs a label, date or figure on top. |
| `pending` | is not decided yet. `import-beats` leaves new beats here. |

AI guardrails, both absolute:

- **AI depicts no real, identifiable person.** When the beat needs that person, route `footage` or `graphics` (a photo or quote card).
- **AI is always marked generated.** Present it as illustration, never as a record of the event.

A footage chain that ends with fewer than three confirmed options is a reason to propose another route to the author (graphics, or AI when the rubric allows). Propose it; the author decides.

## Recording and showing the route

Write both fields in the beat inside the BRIEF.md ```json block, then run `brief --validate`:

```json
{"id": "b014", "narration": "<exact beat text>", "route": "footage+graphics",
 "route_reason": "Names the dam opening; the reservoir level goes over the footage.",
 "target": "Aerial footage of the dam gates opening"}
```

Allowed values: `pending`, `footage`, `graphics`, `ai`, `footage+graphics`, `ai+graphics`. `import-beats` never overwrites `route`, `route_reason` or `target` on re-import.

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

## AI: stills, then a Flow clip

Subscriptions only. A paid OpenRouter launch happens only when the author explicitly asks for it.

**Stills.** Two subscription routes:

- `gpt-subscription` — the default, through Codex. Handles text-only stills, reference-guided stills and **Instruction → Apply** revisions.
- `antigravity-subscription` — through the `agy` CLI in the author's Google account. Text-only stills. Use it when the GPT quota is exhausted or the author asks. Reference-guided stills and Apply stay on GPT; Antigravity refuses them.

Set the project default in the `ai-plan` file with `"still_provider": {"route": "antigravity-subscription"}`, or choose per launch with `ai-generate-still --route antigravity-subscription`. An exhausted quota is a known rejection; switch routes or wait. A lost turn is never resent: `ai-resume` only reads what was saved. The measured Antigravity output is 1344×756, below Full HD; see [QUALITY](../docs/QUALITY.md#antigravity-headless-still--2026-12-10).

**Video.** Google Flow has no subscription API, so the editor generates the clip. Record the setup in the plan as `"native_video": {"model": "<Flow model name>", "tool": "image_to_video"}` (`reference_to_video` for Ingredients to Video). After the still is approved and the narration interval resolved:

```sh
python3 scripts/gb.py ai-generate-video --beat <beat> --version <approved-still> --request-id <nonce> --model "<Flow model name>" --resolution 1080p --project <project>
```

This writes `brolls/ai-work/<job>/flow/` with `first-frame.<ext>`, `prompt.txt` (steps, duration, sound flags, prompt) and an empty `inbox/`. Give the editor that folder. They generate in Flow from that exact first frame, download the chosen take and put **exactly one** video file in `inbox/`. Then:

```sh
python3 scripts/gb.py ai-resume --job <job> --project <project>
```

The clip enters the Storyboard for its own review. Flow durations are 4, 6 or 8 s; the job asks for the shortest one that covers the interval, so a longer interval needs an ordered sequence. Resolution is measured after import; 720p never counts as Full HD.
