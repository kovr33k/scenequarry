---
type: brief
status: template
created: 2026-09-17
updated: 2026-12-12
tags: [scenequarry, brief, intake]
---

# Video brief

Copy it to the project with `gb.py init-brief --project ./video-01`, or let the agent fill it in through the `/scenequarry-brief` interview. Edit only the JSON block below: the CLI reads it without running code. `RULES.md` keeps your permanent rules; this file keeps **this** video. After editing, run `gb.py brief --validate --project ...`.

```json
{
  "version": 1,
  "video": {
    "title": "Replace with the video's real name",
    "objective": "What this video needs to prove to the viewer",
    "audience": null,
    "delivery": {
      "format": "native",
      "duration_s": null,
      "platform": null
    }
  },
  "rights": {
    "posture": "per_item_evidence",
    "stock_allowed": false,
    "notes": null
  },
  "defaults": {
    "allowed_sources": ["youtube", "commons", "nasa"],
    "intent": "literal",
    "duration_hint_s": 4,
    "stock": false
  },
  "beats": [
    {
      "id": "opening",
      "narration": "Paste the exact narration of this passage here, or leave null.",
      "target": "What needs to appear on screen in this passage",
      "queries": [],
      "notes": null,
      "blocked_reason": null
    }
  ]
}
```

## What you decide

- `video.title` and `video.objective`: required. They are the interview's first question and the criterion each beat is judged by.
- `video.delivery.format`: `native`, `reels` (9:16) or `horizontal` (16:9). If it differs from `video_format` in RULES.md, `brief` warns in `conflicts` — it is not a fatal error, but someone needs to choose before collecting.
- `rights.posture`: `per_item_evidence` (you check source by source) or `user_declaration`. The second requires a name and a declaration already filled in RULES.md; without them `brief` refuses.
- `rights.stock_allowed`: whether a generic library (Pexels/Pixabay) may enter this video. The default is `false`: literal material first.
- `defaults`: what applies to every beat that does not say otherwise — `allowed_sources`, `intent`, `duration_hint_s` and `stock`.
- `beats[]`: one per passage, in the video's order.
  - `id`: 1 to 40 characters of lowercase letters, digits and hyphens. It becomes the candidate's `--shot`, and it is how the beat and the material find each other. Unique in the file.
  - `narration`: the passage's literal narration, or `null`. It goes whole into `preview --narration`.
  - `target`: required. What needs to appear on screen.
  - `intent`: `literal` (a named entity) or `illustrative` (a generic idea).
  - `allowed_sources`: a subset of `youtube`, `instagram`, `tiktok`, `pexels`, `pixabay`, `commons`, `nasa`, `local`.
  - `stock`: `true` requires at least one library in `allowed_sources`; `false` forbids `pexels`/`pixabay` in the list. Both inconsistencies are errors, not warnings.
  - `duration_hint_s`: between 0.5 and 120 seconds, or `null`. It is a duration suggestion, not an automatic cut.
  - `queries`: searches that already worked for this beat; the first becomes the query of the suggested `search`.
  - `blocked_reason`: text or `null`. Filled in when the beat depends on a fact only the person has (the company, the date, the page link, a file of theirs). A stalled beat leaves both counts — it is neither `covered` nor `missing`, it appears in `blocked` — and `status.summary.do` becomes a question for the person, with `blocking_human: true`. While it is filled in, the skill does not search material for that passage: choosing an approximate image there would be filling a hole, which is exactly what it does not do. Delete the key (or set it back to `null`) when the answer arrives.
- The `coverage` of `brief` (and `summary.brief` of `status`) add up `covered + missing + blocked = beats`. `covered` counts only a beat with at least one **non-rejected** candidate: when every candidate of the passage was discarded, it goes back to `missing`.
- Unknown keys are ignored: you can note whatever you want without breaking the read.

## How the brief becomes a command

`gb.py brief --project ...` returns `summary` first (one line, the problems and the next step), then each beat with `resolved` (defaults already applied), `commands` (`search`, `resolve` and `preview` ready, with `--shot`, `--intent` and `--narration`) and `candidates` (what was already registered with that `--shot`). A beat that only accepts Instagram, TikTok or your own material has no API search: in place of `search` comes a `note` saying to find the URL in the browser and use `resolve`. `--beat ID` shows a single beat; `--validate` only checks the file and, when something is left to resolve, does not call the brief valid. No other command starts requiring BRIEF.md: it guides the collection, it does not block it.

`GB_BRIEF_FILE` points to another file when the brief does not live in the project folder.
