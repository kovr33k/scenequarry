---
type: documentation
status: current
created: 2026-09-16
updated: 2026-12-10
tags: [scenequarry]
---

# SceneQuarry — Gemini CLI

Gemini CLI loads `GEMINI.md` files hierarchically from the directory you are working in (and from `~/.gemini/GEMINI.md`), not from this skill's folder. So this file alone is not discovered while you edit a video in another folder: import the router from your own context.

## Setup

Add to your `~/.gemini/GEMINI.md` (create the file if it does not exist), replacing the path with the clone's real location:

```md
## SceneQuarry
Use to collect B-roll, cutaways, inserts or supporting images for a video or Reel, and to choose per beat between real footage, motion graphics and AI visuals — searches YouTube, Instagram, TikTok and other catalogs, Storyboard previews for human review, and delivery with recorded source and license.
@/absolute/path/to/scenequarry/SKILL.md
```

The `@/path/...` line imports the content of [SKILL.md](SKILL.md) into the session context; the sentence above it tells the model when to use the skill. Always use an absolute path. To import in one project only, put the same snippet in that project folder's `GEMINI.md`.

Alternative without import: paste the content of [SKILL.md](SKILL.md) directly into your `GEMINI.md`. Then repeat the copy on every skill update — the path import does not need that.

After setup, prepare the environment through the guide's [installation section](docs/GUIDE.md#installation) and confirm with `python3 scripts/gb.py doctor`. Use the CLI's absolute path and `--project` when working from another folder.

## Maintenance

[AGENTS.md](AGENTS.md) is the repository's central hub: file map, per-agent installation and maintenance rules. Start there to maintain code or documentation; the product's single operational guide is [GUIDE.md](docs/GUIDE.md).

This file only routes and explains the import; instructions live at their destinations. The human approval, license and provenance rules of [SKILL.md](SKILL.md) apply in full in Gemini CLI.
