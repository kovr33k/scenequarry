---
type: reference
status: current
created: 2026-09-17
updated: 2026-12-10
tags: [scenequarry, sources, providers]
---

# Sources — which to try, in this order

**Literal first.** Look for footage, a screenshot or a real image of the fact, person, product, news item or screen the narration names. A generic library never replaces a literal source: Pexels and Pixabay enter **only when the user explicitly asks for stock**, never to fill a beat that ended without a source.

> **Paths.** Examples write `scripts/gb.py` for brevity. Always run it by the **absolute path of the skill installation** (in the plugin, `${CLAUDE_PLUGIN_ROOT}/scripts/gb.py`) and pass `--project` with the user's absolute folder on every command. On Windows, use `python` instead of `python3`.

For a scenario imported from `beats.json`, the dossier's cited videos come before every catalog: see [visual routes](visual-routes.md#footage-dossier-videos-first).

Before searching, check what is already known:

```sh
python3 scripts/gb.py rules --project <project>
python3 scripts/gb.py references --project <project>
python3 scripts/gb.py library --search "term" --project <project>
```

The personal library (`~/.getbrolls/library`, off with `GB_LIBRARY=off`) remembers which search paid off, which source failed and which clip already served. It is an editorial pointer and nothing more: `rights_not_transferable` comes in every answer and no hint from it approves or permits anything. The library mixes projects — never paste its text into a conversation with a client. Hints attached to `search` (`library_hints[]`) arrive without the reason written in another project; the full text appears only when you deliberately run `library --search`.

Rules apply in layers: `~/.getbrolls/RULES.md` → `GB_RULES_FILE` → the project's `RULES.md`. `rules` shows in `sources` where each field came from. Responsibility and declaration **never** come from the global layer.

After a useful decision, save it:

```sh
python3 scripts/gb.py learn --from-candidate <ID> --project <project>
python3 scripts/gb.py learn --query "..." --provider <source> --outcome hit --project <project>
python3 scripts/gb.py learn --preference "the person's sentence" --project <project>
```

## YouTube

No API key — it uses yt-dlp.

```sh
python3 scripts/gb.py search --provider youtube --query "entity action" --intent literal --project <project>
python3 scripts/gb.py resolve --url <URL> --shot <beat.id> --project <project>
```

Operational detail in the guide's [YouTube](../docs/GUIDE.md#provider--youtube) section.

`--shot <beat.id>` also works on `search`: it links each candidate to the BRIEF.md beat right away, with no re-registration by URL. `--dry-run` lists what the source returned **without writing anything** to the project — use it to probe a query before polluting the `status` counts with material you will not use.

## Instagram

Its own procedure, with the browser and two streams. It is all in [`references/instagram.md`](instagram.md) — read it before touching any Reel.

## TikTok

Find the full URL in the browser and register it with `resolve --url` — the record already carries title, `@handle` and duration, from a single metadata request.

The public grid at `tiktok.com/@user` **breaks for a signed-out visitor**: it loads by JavaScript behind a session check and returns an empty page or a challenge. To list a profile's recent posts without a session, open `https://www.tiktok.com/embed/@user`: that embed page carries the recent posts with their ids in the HTML. Take the ids, build `https://www.tiktok.com/@user/video/<id>` and pass each to `resolve --url`. Finding the address is not permission: the post's conditions go through `permit`.

See [TikTok](../docs/GUIDE.md#provider--tiktok).

## Generic stock libraries (on request only)

```sh
python3 scripts/gb.py search --provider pexels --query "..." --project <project>
python3 scripts/gb.py search --provider pixabay --query "..." --project <project>
```

Pexels/Pixabay keys are optional and live in the environment or in a `.env` passed with `--env-file`. See [stock libraries](../docs/GUIDE.md#stock-libraries--search-preview-and-collection).

## Public domain and archives

Wikimedia Commons and NASA need no key and are often the fastest literal route for historical fact, space and science: `--provider commons` or `--provider nasa`. With the item's link in hand, `resolve --url` registers it directly: `https://images.nasa.gov/details/<id>` for the NASA archive and `https://commons.wikimedia.org/wiki/File:<name>` for Commons — video or still in both.

For a photo beat, ask the source for images: `search --provider commons --media image` (or `--provider nasa`); `--media` takes `image`, `video` and `any` (default). NASA, Commons and Archive.org publish both. On `search`, `--media image` with YouTube, Pexels or Pixabay is an explicit refusal: those catalogs do not search photos. `auto` with `--media image`, or an image-only project, walks only Commons, NASA and Archive.org.

Pexels and Pixabay records saved by search are `illustrative` and `stock: true`; that neither confirms the visual nor authorizes use. A Commons thumbnail with `time=` is not a cut, and a Pexels/Pixabay poster frame index is not a second of the video. Commons timed-text tracks keep language and address, without downloading the VTT or inventing subtitle times. On NASA, center, date and third-party authorship stay on the candidate; rights stay unknown until `permit`. A local file enters with `resolve --file --source-url --creator --shot`.

Full overview in [sources and transports](../docs/GUIDE.md#sources-and-transports). Dated catalog samples are in [QUALITY.md](../docs/QUALITY.md).

## Planned search chain

Use it for resumable fragment search; the commands are in [the Archive workflow](../docs/GUIDE.md#provider--archiveorg-and-fragment-search).

1. **Fragments.** Select them directly from the original scenario, keeping each beat's narration and visual purpose. No recursive subdivision.
2. **Chain.** Per fragment, one to five distinct catalogs (usually two or three), each with a reason and the material you expect: `search-plan`, repeating `--provider`, `--reason` and `--expected-material` in order. One catalog is enough when the exact source is known. Use only sources allowed for that fragment; a chain never unlocks stock or a source the user excluded.
3. **Queries.** `search --planned --shot <beat.id>` uses the current catalog: at most three meaningfully different queries per catalog per pass. Pick wording and language by source, country, event and original names. Translations, filter changes and automatic shortening spend the same allowance; switching language never renews it. Viewing more previews costs no query. Repeating a completed query replays its saved result; restarts, journal recovery, narration changes and advancing never erase attempts or renew limits. Without `--planned`, `search` stays one ordinary provider call.
4. **Assess.** Record `search-assess` before trying another wording. An interrupted attempt is still spent and needs an assessment before you continue, advance or stop. Close a catalog with `search-plan --advance` and the real reason: allowance spent, access unavailable, unsuitable source, or route not implemented. Leave an inaccessible or unsuitable source early; keep the useful options already found.
5. **Confirm.** The goal is **three suitable, distinct options per fragment**, confirmed after opening the real material or a preview. Title, description, search caption and thumbnail alone never confirm the visual. Record `search-confirm` with `--viewed preview` plus `--preview gif|contact-sheet|poster`, or `--viewed material`, and give `--observation` (what you saw) and `--match` (why it fits). The CLI records the path/hash and the representation, interval or image. Confirmation is neither human approval nor permission to use.
6. **Distinctness.** Reposts, identical images and near-identical trims of one shot count as one option. Really different scenes of one recording may count separately: use `preview --option` and explain the visual difference. A rejection removes the option from the count; only a fresh visual confirmation restores it. Relevant changes of context, interval or representation require new evidence and may invalidate earlier approval.
7. **Stop.** At three confirmed options, stop and present the prepared previews for human review; do not open another source or pass to raise the count.
8. **Second pass.** With fewer than three after the first chain, assess every returned or interrupted attempt, then open **one** second chain with `search-plan --pass 2`: one to five other catalogs, none from the first. There is no third pass. With no other suitable catalog, record `--no-further-catalog` with the reason. Then present the zero, one or two options actually confirmed and explain the shortfall. Distinguish empty result, failed access and incomplete coverage; none of them proves the footage does not exist. A long raw-hit list is no reason to stop either: only three confirmed options end the search.

Consult [SOURCE-CATALOGS.md](../docs/SOURCE-CATALOGS.md) for the retained routes and `providers` for current support. A collection name never clears rights.

## Access, originals and special routes

Implementation, configured key, authenticated session and live trial are separate facts. Never announce search or acquisition as working because a catalog appears in a table or a credential exists. Private access data stays in the environment or private configuration, out of examples, reports and the Storyboard.

- **Archive.org and other public catalogs.** A page can hold several objects and several representations of one original. Select the real file with `resolve --catalog-file` (or `--archive-file` on Archive); never turn a search thumbnail into final media or let a refresh silently swap the chosen representation. A collection name, public access or a public-domain label does not replace the item's conditions. LoC, DVIDS, Europeana and NARA have their own selection rules in [their guide](../docs/GUIDE.md#providers--loc-dvids-europeana-and-nara).
- **Browser-operated search.** Instagram, TikTok, UN Audiovisual Library and Destockd use their real browser/URL routes. In a planned search, reserve the attempt with `search-browser` before navigating and record the observed result with `search-import`; this spends the same allowance without inventing a keyword API. Link a paired Instagram MP4 to the imported Reel with `resolve --original-for`, the canonical URL and the observed pair conditions. Read [browser attempts and locators](../docs/GUIDE.md#browser-attempts-and-archive-locators). Use the session the person authorized; never export cookies or signed URLs into the delivery.
- **LoC CAPTCHA.** `BROWSER_VERIFICATION_REQUIRED` asks for verification in the authorized browser. The clearance belongs to the browser: never bypass it or treat it as a bad key or an empty catalog. Use the same query, language, media and filters in `search-browser`; the recognized failure becomes the reservation without spending another query. Import only items actually observed. A manual locator is not an acquired original: link the file actually obtained with `resolve --file --original-for --original-conditions`. For a known LoC card, `resolve --url <item> --locator-metadata <json>` imports only the observed public metadata; TIFF keeps measured dimensions without invented duration/FPS.
- **EC Audiovisual, UN Web TV and GDELT TV.** Keep shot and recording identity, source-clock times and coverage limits; never add a cache or locator offset twice. Restricted EC media and UN media need an explicit access decision recorded with `access`, which replaces neither approval nor rights. GDELT gives a caption/broadcast locator, not visual search or download; matching text does not confirm the picture. See [the EC/UN/GDELT guide](../docs/GUIDE.md#providers--gdelt-tv-ec-audiovisual-and-un-web-tv).
- **Archive reference vs. editing original.** UN Audiovisual Library and Destockd may offer a reference/preview without an editing-ready original. Such previews stay deferred in the suitable count until an associated original is viewed and confirmed; link it with `--original-for` and record the supplied conditions. Never infer the film interval from a shot number, and never assume the record sends an order, accepts terms or pays a license. For a known URL/Asset ID, `resolve --locator-metadata` imports the observed public JSON; a real UN player may use its canonical URL as `preview_url`, still as a reference.
- **Mapillary and Telegram.** Mapillary searches images by real geography; the subject text is a label, not a keyword search. Telegram uses a local login and only the explicit public whitelist, never DMs or the account's subscriptions. See [the access routes](../docs/GUIDE.md#providers--mapillary-telegram-and-x-access).
- **X posts.** There is no X search route. Find the post in an authorized browser and register it with `resolve --url https://x.com/<author>/status/<id>`: that records post and account identity only, never text, date or media. Attach what you actually viewed — a screenshot or media obtained separately — with `resolve --file --asset-type web_screenshot --source-url <post-url> --original-for <x-candidate-id> --original-conditions "..."`. Verify exact quotations against the original; a translation or styled quote card is a separate representation.

## Quantity

A single insert needs no full script. For a full script, the editorial standard is 8+ literal clips when the content allows; prefer named people, products and facts, and 1080p when available. Never fill with generic stock to reach a count.

## No clue to choose the interval

When `inspect` returns no window at all — no subtitles, no chapters, no time written in the description — sweep the whole video in a low-resolution contact sheet:

```sh
python3 scripts/gb.py preview --scan --candidate <ID> --project <project>
```

`--scan` defines no interval: it only shows the whole video, one frame every N seconds (N = duration/12), capped by `GB_SCAN_MAX_SECONDS` (default 900 s). **It downloads working media** — up to that cap — so it can take minutes on a long video; run it in the background if your shell has a time limit. The response carries `scan.downloaded_seconds`, `scan.start_s`/`scan.end_s` and a `note` saying which part of the source entered the grid — `frame_times_s` labels are source time, even when the working media starts after zero. **Prefer `inspect --query` first:** it answers for free, downloading nothing; the scan (which downloads the whole video up to the cap) pays off only when no clue is left. The scan ignores the interval already chosen on the candidate: it is exploratory and neither sets nor invalidates a segment. Choose `--start/--end` by looking at the result.

When `inspect` finds nothing matching the line, it still returns windows with `score: 0` and the `source` that produced them (chapter, subtitle or clock spacing): starting points to confirm in the contact sheet, never a ready answer.

When the request is a static reference — a screenshot, a cover, a single frame — `preview --reference-only` makes only that reference, without a GIF.

## Where the preview files are

Every `preview` response — normal cut, `--reference-only`, `--scan` and still image — carries `files`, with the **absolute path** of `contact_sheet`, `poster`, `gif`, `review` and, for the scan, `scan`. That is the path you open to look.

In `status` and inside `manifest.json` the same file appears as `preview.contact_sheet_path`, and there it is **relative to `brolls/`** (`previews/<id>.jpg`). Both name the same file; only the form differs. To build the absolute path from the manifest, prefix `<project>/brolls/`.

## One `preview` per call

Never chain several previews in one shell call. Each `preview` downloads working media and runs FFmpeg; three or four in a row exceed the tool's time limit, and the call dies midway — with half-written files and no summary. Run one `preview` per call, read that item's `files.contact_sheet`, and only then ask for the next. The same holds for `preview --scan`, which alone can take minutes.

## Screenshot of a screen (UI)

When the beat needs the real screen of a product, dashboard or site — not a video of it — capture the page and register the file as a candidate:

```sh
python3 scripts/gb.py browser-plan --url <PUBLIC_URL> --project <project>
# run the returned steps (open / resize / snapshot / screenshot), then:
python3 scripts/gb.py resolve --file <PNG_PATH> --source-url <PUBLIC_URL> \
  --asset-type web_screenshot --shot <beat.id> --project <project>
python3 scripts/gb.py preview --reference-only --candidate <ID> --project <project>
```

`--source-url` is mandatory for a screenshot: without it the origin is lost and `resolve` refuses. Capture the real page with the browser: never describe it from memory or rebuild the interface. The viewport size `browser-plan` suggests is a **hint**, not a rule — if the screen that matters only appears at another width, use the one that shows what the narration names and say so in the review.

`--reference-only` also serves video whose source does not release the clip: run it **alone**, without `--start/--end`, and the skill makes only the static poster (source thumbnail or first frame), enough for the person to decide.

**Cookie banner before capturing.** Many pages open with a consent bar right over what the narration names, and the screenshot comes out covered. Close the bar with the browser helpers before `screenshot` — click the most privacy-preserving option the page offers ("Reject all", "Only essential", "Continue without accepting"), never "Accept all", and never accept terms on the user's behalf. None of this is automatic: no code in the skill dismisses a banner by itself; it is a visible browser interaction before the capture. If the bar will not close, say so in the review instead of delivering a covered screenshot.

**Desktop application screen.** When the beat needs the interface of a program that runs on the machine — an editor, an IDE, a terminal, an installed dashboard — there is no URL for `browser-plan`. Two routes, in this order: (1) the user's own screen — ask them for a screenshot of their own computer and register the file with `resolve --file --source-url` (here `--source-url` is the product's official page) and `--asset-type web_screenshot`; or (2) a public capture of the interface — a tutorial or demo on YouTube showing the same screen, found with `search --provider youtube`, located with `inspect --query` and confirmed with `preview`. Route (1) shows their real screen and is always best when they can send it; route (2) is third-party material and goes through `permit` like any other. Recreating the interface from memory is never a route.

## When there is no source

Report what you tried, with the real source of the error, and ask the user whether they have their own material or a link — or propose another visual route by [the rubric](visual-routes.md). Report an extraction failure with its real reason: never invent permanent unavailability or change architecture on your own.
