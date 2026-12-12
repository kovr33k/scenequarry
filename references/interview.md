---
type: reference
status: current
created: 2026-09-17
updated: 2026-12-10
tags: [scenequarry, brief, interview, onboarding]
---

# Brief interview — 7 questions, one at a time

For a project with no `BRIEF.md` when someone asks for b-roll. The goal is a valid brief, not a filled-in form. **One question per message**, seven at most. Nobody has to answer everything: with questions 1, 3 and 7 answered you can write the file. Ask in the person's language.

When the scenario already exists as an approved `beats.json`, run `import-beats` instead of question 3 and keep only the questions whose answers the beat file lacks.

## The questions, in order

1. **What is the video, and what must it prove?** → `video.title`, `video.objective`. Required.
2. **Who is it for, and where will it be published?** → `video.audience`, `video.delivery.platform`, `video.delivery.format`.
3. **Paste the narration, or tell me the moments in order.** → `beats[].narration`. Required. Segment it yourself and confirm the split **once** ("that makes 6 parts, starting at X and ending at Y — right?"), without asking for approval beat by beat.
4. **In this part, what must appear on screen?** → `beats[].target`. Only for beats whose target does not follow from the line. If the narration says "the NASA rocket lifting off", the target is obvious: do not ask.
5. **Do you have your own material or links you already want to use?** → adds `local` to the beat's `allowed_sources` and later becomes `resolve --file` or `resolve --url`.
6. **When no real record exists of what the line names, may stock footage (Pexels/Pixabay) be used?** → `rights.stock_allowed`, and `stock` on beats. A **global** question, asked once for the whole video.
7. **Who takes responsibility for using this material?** → `rights.posture`. Required. `per_item_evidence` = the person checks source by source; `user_declaration` = someone declares and takes responsibility, and RULES.md then needs a name and a statement (`init-rules --mode user_declaration --responsible "NAME" --declaration "statement" --force`).

Then propose a visual route per beat (`route` + `route_reason`) by [the visual routes rubric](visual-routes.md); it is not an interview question.

## When to stop

- Stop as soon as **1, 3 and 7** are answered, even if questions remain.
- Stop at **seven questions**, always.
- **Two "whatever" / "you decide" / "trust me" in a row**: stop asking, apply the defaults, write the file and **show what you assumed** in three to five lines, asking only for corrections. Do not rephrase the same question.

## Defaults when the person does not decide

| Field | Default |
| --- | --- |
| `video.delivery.format` | the `video_format` already in RULES.md |
| `beats[].intent` | `literal` |
| `beats[].route` | `pending`, then your proposal by the rubric |
| `allowed_sources` | `["youtube", "commons", "nasa"]` |
| `stock` / `rights.stock_allowed` | `false` — literal material first |
| `duration_hint_s` | `4` |
| `rights.posture` | `per_item_evidence` |

A default is not an invention: it stays visible in the file and in your reply, and the person can change any of them. A responsibility statement filled in on someone's behalf **never** has a default.

**When the person names the platform, RULES.md changes too.** "Reel", "Stories", "Shorts" (→ `reels`) or "horizontal video", "YouTube", "TikTok on desktop" (→ `horizontal`) name the video's format — and RULES.md `video_format`, which starts as `native`, must say the same **before** you validate. Run `init-rules --format reels --force --project ...` (or `--format horizontal`) together with `init-brief`, and only then `brief --validate`. Skipping it makes `brief` report a format conflict that looks like a file error when it is only the RULES.md default nobody aligned — and the conflict blocks review later.

## After the interview

1. Write `BRIEF.md` in the project folder (`init-brief --project ...` starts from the template, or write the file directly — one single ```json block).
2. Run `brief --validate --project ...` and fix what it reports. **Search only after it passes.**
3. Return the brief in a few lines using the format in [`response-templates.md`](response-templates.md) (the same voice as the other replies): what you understood, how many beats, their routes, what you defaulted and what is missing.
4. Collect beat by beat with `brief --beat ID --project ...`: it hands you ready `search`, `resolve --shot <id>` and `preview --narration` commands. Every candidate of a beat enters with `--shot <beat.id>` — that field links the beat to the candidate.
5. Close with the usual human decision: Storyboard (`review` + `import-review --by NAME`) or an explicit chat statement (`approve --candidate ID --by NAME --channel chat --statement "exact words"`). Never infer approval from silence.

## Checkpoints — the three stops with the person

Each checkpoint fits in a few lines and ends with a closed question. Do not repeat a checkpoint that already has an answer.

### C1 — after the brief, before searching

- What the video must prove, in one line.
- How many beats, their routes, and which sources you will try, in order.
- What came from defaults and who signs the responsibility.
- "Shall I lock it?" — and wait. A correction here is cheap; after downloading, it is not.

### C2 — after the shortlist, before downloading

- 5 to 8 candidates, one per line: title, channel/creator, duration.
- The window `inspect` pointed to and the subtitle or chapter that justifies it.
- Say what you have not checked yet; never describe a frame you did not see.
- "Go ahead with these?" — the person picks, drops, or asks for another source.

### C3 — after the previews, instead of the board

- One summary per contact sheet, citing the cells and times you looked at.
- "Approve all, or which ones?"
- Approve exactly the IDs you showed: `approve --candidate ID1 --candidate ID2 … --by NAME --channel chat --statement "exact words"`.
- `--all` only when every candidate with a preview was shown: it takes what is on disk, including what you dropped without rejecting.
- Silence is never approval. With a third-party reviewer, prefer the Storyboard (`review` + `import-review --by NAME`).

## Cross-project library

Before searching, run `library --search TERM --project ...`: it remembers searches that paid off, sources that failed and clips already used in other videos. It is editorial memory, not a license — every answer carries `rights_not_transferable: true`, and approval and `permit` stay per project. After a useful decision, save it with `learn --from-candidate ID` (needs `remember` first), `learn --query "..." --provider SOURCE --outcome hit|miss` or `learn --preference "the person's sentence"`. `GB_LIBRARY=off` disables reading and writing.
