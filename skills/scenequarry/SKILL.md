---
name: scenequarry
description: 'Collect, preview and deliver B-roll with human review and recorded provenance, choosing per beat between real footage and motion graphics. Use when someone asks for b-roll, supporting footage, cutaways, inserts, stock video, screen grabs, "a clip of X saying Y", a screenshot of a site or news page, or visuals for a video, Reel or lesson. Searches the scenario dossier, YouTube, Instagram, TikTok, Wikimedia Commons, NASA, Archive.org and other catalogs, or stock (Pexels, Pixabay) on request; prepares previews for human review; delivers cuts with source and use conditions. Russian triggers: б-ролл, футаж, перебивки, подложка, нарезка видео, скриншот сайта. Not for editing or rendering the finished video.'
license: MIT
metadata:
  version: "0.1.0"
  type: "skill"
  status: "current"
  created: "2026-09-15"
  updated: "2026-12-23"
  tags: "b-roll, youtube, instagram, tiktok, storyboard, motion-graphics"
---

<!-- Generated from the root SKILL.md (canonical source of the clone-as-skill flow) by scripts/gen_skill_mirror.py. Edit the root, then regenerate. -->

# SceneQuarry

You plan literal sources, show each clip to a person, take their decision, and only then deliver the cut. Speak plainly, without CLI jargon, and never turn the conversation into a form.

## Language policy

Talk with the user in the user's language (Russian for the GeoSpoiler author). The checkpoint questions below are examples: ask them in the conversation's language and record decisions in the person's exact words.

Storyboard interface text, print/export controls and preview/contact-sheet labels stay in English. Scenario narration, source content, editorial comments and saved decisions stay in their original language, never auto-translated or rewritten. An explanatory translation sits beside the original and never replaces it in the record.

## Three guards

**Literal first.** Look for the fact, person, product, news item or screen the narration names. A generic stock library never covers a beat that lacks a literal source.

**Stock only on request.** Pexels and Pixabay enter only when the user asks for stock in so many words. Never as filler.

**Mandatory stop at review.** Approval always comes from a person: through the Storyboard (`import-review`) or an explicit statement in chat, recorded with `approve --candidate <ID> --by NAME --channel chat --statement "exact words"`. Silence is not approval. Never approve yourself.

## Step 1 — Interview or import before searching

With no `BRIEF.md` in the project folder, run the `/scenequarry-brief` interview from [`${CLAUDE_PLUGIN_ROOT}/references/interview.md`](${CLAUDE_PLUGIN_ROOT}/references/interview.md): seven questions, one per message, stopping as soon as 1, 3 and 7 are answered. Two "whatever" answers become defaults, shown in your reply. Never invent narration, target, link or responsible person.

When the scenario arrives as an approved `beats.json`, import it instead of interviewing for narration: `import-beats --beats <file> --project <project>` writes the beats into BRIEF.md. `--from/--to` or `--minutes` select a range; `--dry-run` reports without writing. A re-import keeps authored fields, flags changed text for re-check and blocks removed beats instead of deleting them.

## Step 2 — Confirm the brief and the routes

Run the CLI by the **absolute path of the skill installation**; examples write `${CLAUDE_PLUGIN_ROOT}/scripts/gb.py` for brevity. `--project` is always the user's folder, also absolute, on **every** command.

Write `BRIEF.md` with `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gb.py" init-brief --project <project>`, fill the JSON block and check it with `brief --validate`. When the person named the platform (Reel, Shorts, horizontal), align RULES.md `video_format` before validating: `init-rules --format reels --force --project <project>`.

Give every beat a `route` — `footage`, `graphics` or `footage+graphics` — and a one-line `route_reason`, by the rubric in [`${CLAUDE_PLUGIN_ROOT}/references/visual-routes.md`](${CLAUDE_PLUGIN_ROOT}/references/visual-routes.md). Routes are proposals: show them to the author and keep working; the author overrides any beat.

**Checkpoint C1.** In five lines at most: what the video must prove, how many beats and their routes, sources in order, what was defaulted and who signs. End with "shall I lock it?" and wait.

## Step 3 — Search for literal footage

**Imported scenario with chapters: work one chapter at a time**, in this order, each with `--chapter <ID> --project <project>`:

1. `chapter-wanted` decides for every line what the viewer should see and why, before anything is searched. Read `wanted.json` before you search: a picture that only illustrates a noun, or a person who is not saying the quoted words, is decided again with `--beat <ID> --replace`. After a script change run steps 1 to 4 again without `--replace`: what still says the same keeps its pictures, and only the rest is searched.
2. `chapter-gather` searches, views and listens for those pictures. Look for everything in `speech_not_heard` yourself, then add the recording with `--beat <ID> --url <link>`.
3. `chapter-plan` chooses among the found shots and searches again for what is missing. Never pass a stand-in off as the wanted picture: tell the person what stands in `not_as_wanted`.
4. `chapter-fragments` checks the real seconds and prepares up to three options per place. If the source refuses this computer (`SOURCE_REFUSED`, places that "wait"), run no other YouTube command for a few hours, then the same command again; run one chapter at a time.
5. `chapter-quotes` shows every quotation at its source: the recording with the person's own voice under the translator, or the original page, and beside it one sheet with the date, the person and the translation. A quotation is never a graphic or a card. For each one under `waiting`, find the original yourself and pass it with `--page <PLACE>=<link>`. Look at every finished scene: the date and office, the face beside the sheet, the stressed words (the main thought, whole) in the translation and on the page. Correct with `--file`.
6. `chapter-graphics` prepares the planned scenes (once before it: `graphics-style --confirm-fps <editing fps>`, with `--pack <folder>` for the person's own style); `--author N` has a model write N of them. Ask before spending on more than the person agreed to.
7. `chapter-draft` plays the chapter through and lists its problems. Use `--no-watch` while pictures still change; have a model watch the finished chapter once, because that costs a noticeable part of its weekly limit. Its remarks are hints: check a doubtful one against the source before replacing a picture. Fix what you can, then go to Step 5: the chapter player opens the Storyboard.

These steps need no confirmation of the found videos: they fetch small working copies only. Details: [Chapter picture plan](${CLAUDE_PLUGIN_ROOT}/docs/GUIDE.md#chapter-picture-plan). The rest of this step and Step 4 are for single beats, for projects without chapters, and for gaps that need another source.

For footage beats of an imported scenario, run `dossier-videos --project <project>` first: per beat, the videos the dossier cites with their noted timecodes and ready commands, then the research case's topic pool (`--search`). A dossier timecode is a note until you inspect it. Once Voiceover has voiced the beats, `voice-timing --project <project>` gives each beat's narration-clock window and word times; time graphics with `graphics-assign --timing explicit --voice-beat <id>`. For the episode assembler, `visuals-export --project <project>` writes `visuals.json`: which clip or graphic goes under which words. Right after it, `chapter-openings --project <project>` leads from the last picture of every chapter to the first one of the next, with its number and name, in a longer silence. Look at every border, and with `--file` keep captions out of the small pictures, name a better first picture, or let a map fly there when the chapter moves to another country. Last, `chapter-captions --project <project>` writes who is seen, where and when on the clips that need it. Look at every caption: a wrong name or date is a wrong claim of the film, and `--file` corrects it.

`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gb.py" brief --beat <ID> --project <project>` returns the beat's ready command. Every candidate enters with `--shot <beat.id>`. Check `library --search "term"` first: it remembers what worked, without approving or permitting anything. Sources, presets, batches, the planned search chain and special access routes are in [`${CLAUDE_PLUGIN_ROOT}/references/providers.md`](${CLAUDE_PLUGIN_ROOT}/references/providers.md). **Instagram Reel: read [`${CLAUDE_PLUGIN_ROOT}/references/instagram.md`](${CLAUDE_PLUGIN_ROOT}/references/instagram.md) before touching the browser** — that route breaks first.

**Planned search.** Per fragment, record a chain of one to five catalogs with `search-plan`, then run `search --planned --shot <beat.id>`: at most three meaningfully different queries per catalog per pass, each assessed with `search-assess`.

The goal is **three suitable, distinct options per fragment**, each recorded with `search-confirm` after you actually open the material or a preview. Stop at three. With fewer, one second pass (`search-plan --pass 2`) over other catalogs is allowed; then report what you confirmed and why the rest is missing. An empty result never proves footage is absent.

Go on to previews without asking the person to confirm the found list. For images, state measured dimensions, never an invented duration.

## Step 4 — Inspect and preview

`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gb.py" inspect --candidate <ID> --query "line or target" --language <LANG> --project <project>` reads duration, chapters and subtitles and returns scored windows. Write `--query` in the source language (that of the chosen subtitle track) and pass `--language` (for example `es`, `ru`, `uk`); the scenario language can differ. Check `obtained_subtitle_langs` and the missing-text warnings; see [language and moment inspection](${CLAUDE_PLUGIN_ROOT}/docs/GUIDE.md#language-and-moment-inspection-inside-the-video). For an image, `inspect` measures dimensions only; never upscale to fake resolution.

Then `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gb.py" preview --candidate <ID> --start <START> --end <END> --narration "<original beat line>" --project <project>` builds poster, contact sheet and GIF: up to 10 s per preview (`GB_PREVIEW_MAX_SECONDS`) and **one `preview` per call**, or the call times out. The response carries `files.contact_sheet` (in `status` and the manifest, `preview.contact_sheet_path`, relative to `brolls/`) and `preview.frame_times_s`. **Open it and look before moving on.**

Cite in `--reason` the cells and times you saw; adjust the interval when they miss. Never describe a frame you did not check.

`--narration` copies the scenario line the clip illustrates; it is not a verified quote of the person in the source. With no clue at all, `preview --scan` sweeps the whole video after `inspect`. `--reference-only` makes a static reference only. A preview may fetch working media; it never replaces approval and use conditions.

## Step 5 — Human review

Two routes; you stop on both.

**Board**, when someone else reviews: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gb.py" review --ready-only --project <project>`, then `serve --background --project <project>`. Hand over the URL, ask for the decision, then `import-review --by NAME --project <project>`; without `--file` it takes the page's latest save. `--ready-only` shows only candidates with narration and a real preview. Before C3, reject what you dropped: `reject --candidate ID1 … --reason "why" --project <project>`.

**Chat**, when the person is here. **Checkpoint C3:** describe what each contact sheet shows and ask "approve all, or which ones?". Approve exactly the IDs you showed: `approve --candidate ID1 --candidate ID2 … --by NAME --channel chat --statement "exact words" --project <project>`; use `--all` only when every candidate with a preview was shown. `--statement` is mandatory on the chat channel.

A changed interval or context invalidates approval. Ready copy for both routes: [`${CLAUDE_PLUGIN_ROOT}/references/response-templates.md`](${CLAUDE_PLUGIN_ROOT}/references/response-templates.md).

## Step 6 — Rights, cut and delivery

Record conditions with `permit` (`--evidence`, `--preset` or `--declared-by/--declaration-text`), then `fetch`, `verify` and `deliver`. The three routes are in [`${CLAUDE_PLUGIN_ROOT}/references/rights.md`](${CLAUDE_PLUGIN_ROOT}/references/rights.md). Never invent a license. `deliver` builds `entrega/`, one folder per beat, each with `ORIGEM.md`.

## Report status

`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gb.py" status --project <project>` reports where collection stands without changing anything. Convey `summary.do.for_human` to the user in the user's language, faithfully, without inventing: it already carries the next step.

## Graphics beats

Graphics are explicit project records, never invented candidates. To produce, continue or revise motion graphics, read [Sequential graphics production](${CLAUDE_PLUGIN_ROOT}/references/graphics-workflow.md) first and work one occurrence at a time; `graphics-doctor` diagnoses the Remotion runtime. A full render is neither approval nor delivery. Details: [Graphics](${CLAUDE_PLUGIN_ROOT}/docs/GUIDE.md#graphics).

## When there is no source

Say what you tried and the real reason. Ask whether the person has their own material or a link, or propose another route. Never invent permanent unavailability or change architecture on your own.

## Environment

`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gb.py" doctor` reports what is ready and what is missing. On Windows, use `python` instead of `python3`. When something is missing, ask for `/scenequarry-setup`. On a version different from this file, read the [CHANGELOG](${CLAUDE_PLUGIN_ROOT}/CHANGELOG.md).

## References

- [`${CLAUDE_PLUGIN_ROOT}/references/interview.md`](${CLAUDE_PLUGIN_ROOT}/references/interview.md) — the seven brief questions.
- [`${CLAUDE_PLUGIN_ROOT}/references/visual-routes.md`](${CLAUDE_PLUGIN_ROOT}/references/visual-routes.md) — footage, graphics and dossier videos.
- [`${CLAUDE_PLUGIN_ROOT}/references/providers.md`](${CLAUDE_PLUGIN_ROOT}/references/providers.md) — sources, planned search, special access routes, library and batches.
- [`${CLAUDE_PLUGIN_ROOT}/references/instagram.md`](${CLAUDE_PLUGIN_ROOT}/references/instagram.md) — the two-stream procedure.
- [`${CLAUDE_PLUGIN_ROOT}/references/rights.md`](${CLAUDE_PLUGIN_ROOT}/references/rights.md) — use conditions and `permit`.
- [`${CLAUDE_PLUGIN_ROOT}/references/response-templates.md`](${CLAUDE_PLUGIN_ROOT}/references/response-templates.md) — ready copy.
- [`${CLAUDE_PLUGIN_ROOT}/references/glossary.md`](${CLAUDE_PLUGIN_ROOT}/references/glossary.md) — plain words for each term.
- [`${CLAUDE_PLUGIN_ROOT}/docs/GUIDE.md`](${CLAUDE_PLUGIN_ROOT}/docs/GUIDE.md) — technical detail per provider, planned search, access and Storyboard.
- [`${CLAUDE_PLUGIN_ROOT}/docs/SOURCE-CATALOGS.md`](${CLAUDE_PLUGIN_ROOT}/docs/SOURCE-CATALOGS.md) — catalog material, routes and limitations.
- [`${CLAUDE_PLUGIN_ROOT}/docs/QUALITY.md`](${CLAUDE_PLUGIN_ROOT}/docs/QUALITY.md) — dated evidence and unverified capabilities.
