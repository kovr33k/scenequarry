---
type: documentation
status: current
created: 2026-09-23
updated: 2026-12-12
tags: [scenequarry, manual, tutorial, commands]
---

# 🎬 SceneQuarry: manual + tutorial

Version 2.5.0. Made for **video makers who are just starting to touch code**.

You ask for the B-roll, watch the preview, approve it, and **only the approved excerpt** is downloaded, with its source recorded.

## ⚡ If you read only this, you can already use it

- 💬 **In Claude Code, just ask:** `/scenequarry` + what you need + the video's folder. The agent runs the commands for you.
- 🔒 **Nothing is downloaded without two things:** you **approve** the excerpt and **record the usage rights**.
- 🧭 **Lost?** Ask for `/scenequarry-status` (or run `status`). It tells you the next step.

## 📖 Quick dictionary

**About the video:**

| Word | What it is | Think of it as |
|---|---|---|
| **Project** | Your video's folder (`--project`) | The project folder in Premiere/DaVinci |
| **Beat** | A moment of the video that needs B-roll | A marker on the timeline |
| **Candidate** | A video found that *may* work | A clip in the bin, not used yet |
| **ID** | The candidate's code (e.g. `youtube:abc123`) | The clip's name |
| **Excerpt** | The piece you want, in seconds | The in and the out |

**About the code:**

| Word | What it is |
|---|---|
| **Terminal** | The window where you type commands. On the Mac: the *Terminal* app. On Windows: *PowerShell* |
| **Command** | A line you paste into the terminal and press Enter |
| **Flag** | The options that start with `--`. E.g. `--project` says *which* project |
| **JSON** | The answer's format. Text organized as `"key": value`, which both you and a script can read |
| **Script** | A file with several commands in sequence, which runs on its own |

## 🧭 The whole path in 8 steps

```text
1 🩺 check → 2 📝 plan → 3 🔎 search → 4 👀 preview
                                              ↓
8 📦 deliver ← 7 ⬇️ download ← 6 📄 rights ← 5 ✅ approve
```

It is just like an editing workflow: **ingest → selection → client approval → export**.

## 🚀 Tutorial: your first B-roll in 5 minutes

It uses NASA, which asks for no key. **Run one at a time, in order.**

**How to read the code blocks:**
- A line that starts with `#` is an **explanation**: no need to copy it.
- Replace `/path/my-video` with your video's folder and `<ID>` with the code the search returns. **Keep the quotes.**
- Run **inside the skill folder** (where `scripts/gb.py` is). Installed it as a Claude Code plugin? The folder is the plugin's: see [installation](GUIDE.md#installation).
- On Windows, write `python` instead of `python3`.

```bash
# ── STEP 1: SEARCH ──────────────────────────────────────────
# WHAT IT DOES: looks for 3 videos of the Artemis launch in NASA's collection.
# YOU GET: a list. Each item has an "id". Copy the id of the one you want.
python3 scripts/gb.py search --provider nasa --query "Artemis launch" --limit 3 --project /path/my-video

# ── STEP 2: PREVIEW ─────────────────────────────────────────
# WHAT IT DOES: generates a GIF from second 0 to 4 of that video.
# YOU GET: the GIF and a contact sheet in brolls/previews/.
python3 scripts/gb.py preview --candidate "<ID>" --start 0 --end 4 --project /path/my-video

# ── STEP 3: STORYBOARD ──────────────────────────────────────
# WHAT IT DOES: builds the approval page and opens it in the browser.
# YOU GET: a link. Open it, click Approve and then "Save decisions".
python3 scripts/gb.py review --project /path/my-video
python3 scripts/gb.py serve --background --project /path/my-video

# ── STEP 4: BRING THE APPROVAL IN ───────────────────────────
# WHAT IT DOES: reads what you saved in the browser and closes the page.
python3 scripts/gb.py import-review --by "Your name" --project /path/my-video
python3 scripts/gb.py serve --stop --project /path/my-video

# ── STEP 5: RIGHTS ──────────────────────────────────────────
# WHAT IT DOES: records NASA's standard usage terms for that video.
python3 scripts/gb.py permit --candidate "<ID>" --preset nasa --project /path/my-video

# ── STEP 6: DOWNLOAD AND DELIVER ────────────────────────────
# WHAT IT DOES: cuts only the approved excerpt, checks the file and organizes it.
# YOU GET: the entrega/ folder, ready to drag into the editor.
python3 scripts/gb.py fetch --candidate "<ID>" --project /path/my-video
python3 scripts/gb.py verify --project /path/my-video
python3 scripts/gb.py deliver --project /path/my-video
```

✅ **Done:** the cut is in `entrega/`, with an `ORIGEM.md` saying where it came from. Since this test used no BRIEF, it lands in the `00-sem-beat/` folder.

---

# 📚 Every command, step by step

Look things up when you need them. Each block is one step of the path.

## 1 🩺 Check

> 💬 **In the chat:** `/scenequarry-setup` installs and checks · `/scenequarry-status` says where you stopped.

```bash
# ── providers ───────────────────────────────────────────────
# WHAT IT DOES: lists where video can be pulled from (YouTube, NASA, Pexels…).
# YOU GET: each source, whether it is on and whether it needs an API key.
# WHEN TO USE: to know which sources are available on your machine.
python3 scripts/gb.py providers

# ── doctor ──────────────────────────────────────────────────
# WHAT IT DOES: checks that FFmpeg, Node, yt-dlp and the rest are installed.
# YOU GET: what is fine and what is missing, with the name of what to install.
# WHEN TO USE: the first time and whenever something fails.
# IT WORKED WHEN: "summary.missing" comes back empty: [].
python3 scripts/gb.py doctor

# ── doctor --live ───────────────────────────────────────────
# WHAT IT DOES: like doctor, but runs real test searches on the sources.
# CAREFUL: it spends quota of the pay-per-use APIs (Pexels, Pixabay).
python3 scripts/gb.py doctor --live

# ── status ──────────────────────────────────────────────────
# WHAT IT DOES: shows which stage the project is at.
# YOU GET: how many candidates, previews, approvals, downloads…
#          and the NEXT COMMAND ready to copy (in "summary.do").
# WHEN TO USE: whenever you get lost. It only reads; it changes nothing.
python3 scripts/gb.py status --project /path/my-video
```

## 2 📝 Plan (optional, but recommended)

> Think of it as **pre-production**: RULES is the channel's standard, BRIEF is this video's script.
> 💬 **In the chat:** `/scenequarry-brief` runs an interview of up to 7 questions and writes the BRIEF for you.

```bash
# ── init-rules ──────────────────────────────────────────────
# WHAT IT DOES: creates the RULES.md file in the project folder.
# INSIDE IT: the video format, preferred sources and blocked sites.
# --format: reels (vertical 9:16) · horizontal (16:9) · native (original format)
# WHEN TO USE: once, at the start of the project.
python3 scripts/gb.py init-rules --format reels --project /path/my-video

# ── rules ───────────────────────────────────────────────────
# WHAT IT DOES: shows the rules in force right now in this project.
python3 scripts/gb.py rules --project /path/my-video

# ── init-brief ──────────────────────────────────────────────
# WHAT IT DOES: creates BRIEF.md, the video's plan divided into beats.
# AFTERWARDS: open and fill it in (see "📐 The files you edit" further down).
python3 scripts/gb.py init-brief --project /path/my-video

# ── brief ───────────────────────────────────────────────────
# WHAT IT DOES: reads the BRIEF and, for each beat, builds the ready search command.
# YOU GET: the beats, what is left to cover and the commands to copy.
python3 scripts/gb.py brief --project /path/my-video

# ── brief --validate ────────────────────────────────────────
# WHAT IT DOES: only checks that the BRIEF is filled in correctly.
# YOU GET: the list of errors, or nothing if everything is right.
# WHEN TO USE: every time you edit the BRIEF by hand.
python3 scripts/gb.py brief --validate --project /path/my-video

# ── brief --beat ────────────────────────────────────────────
# WHAT IT DOES: shows a single beat, with its ready command.
# THE BEAT ID is the "id" in the BRIEF (e.g. "opening").
python3 scripts/gb.py brief --beat "<BEAT_ID>" --project /path/my-video
```

## 3 🔎 Search

> This is the **ingest**: each result enters the project as a candidate. **Nothing is downloaded yet.**
> 💡 Search with **few words** and **in the video's language** (a foreign video, search in English).

```bash
# ── search ──────────────────────────────────────────────────
# WHAT IT DOES: searches the source and saves the results as candidates.
# --provider: youtube · nasa · commons · pexels · pixabay
# --limit: how many results (default 8).
# YOU GET: a list ("items"). Each item has an "id", title, channel and duration.
python3 scripts/gb.py search --provider youtube --query "Your search" --project /path/my-video

# ── search --shot ───────────────────────────────────────────
# WHAT IT DOES: the same, but links the results to a BRIEF beat right away.
# WHY: so the delivery comes out organized by beat at the end.
python3 scripts/gb.py search --provider youtube --query "Your search" --shot "<BEAT_ID>" --project /path/my-video

# ── search --dry-run ────────────────────────────────────────
# WHAT IT DOES: only peeks at the result, saving nothing in the project.
# WHEN TO USE: to test whether the search is good before it counts.
python3 scripts/gb.py search --provider youtube --query "Your search" --dry-run --project /path/my-video

# ── resolve --url ───────────────────────────────────────────
# WHAT IT DOES: registers a video by its link, with no search needed.
# WORKS FOR: YouTube · Instagram · TikTok · Wikimedia Commons · NASA
# WHEN TO USE: when you already know exactly which video you want.
python3 scripts/gb.py resolve --url "PUBLIC_URL" --project /path/my-video

# ── resolve --file ──────────────────────────────────────────
# WHAT IT DOES: registers a video or image that is already on your computer.
# TIP: use --creator "Author" and --source-url "link" to record the origin.
python3 scripts/gb.py resolve --file "/path/file.mp4" --project /path/my-video

# ── inspect --candidate ─────────────────────────────────────
# WHAT IT DOES: an x-ray of the video: duration, chapters and captions.
# WHEN TO USE: before choosing the excerpt, so you do not watch it all.
python3 scripts/gb.py inspect --candidate "<ID>" --project /path/my-video

# ── inspect --url --query ───────────────────────────────────
# WHAT IT DOES: searches the captions for the minute where the subject comes up.
# YOU GET: the most likely excerpts, with start and end in seconds.
# WHEN TO USE: a 1-hour video when you only need 5 seconds of it.
python3 scripts/gb.py inspect --url "PUBLIC_URL" --query "What to find in the video" --project /path/my-video

# ── browser-plan ────────────────────────────────────────────
# WHAT IT DOES: plans a screenshot of a page (news, site) through the browser.
# WHEN TO USE: when the B-roll is a headline or a website screen.
python3 scripts/gb.py browser-plan --url "PAGE_URL" --project /path/my-video
```

## 4 👀 Preview and Storyboard

> This is the **offline edit**: you see the excerpt in motion, lightweight, before downloading it in high quality.
> 💬 **In the chat:** `/scenequarry-review` builds it, sends the link and imports your decisions.

```bash
# ── preview ─────────────────────────────────────────────────
# WHAT IT DOES: generates the GIF of the chosen excerpt (here, from second 10 to 15).
# LIMIT: at most 10 seconds per preview.
# OPTIONAL: --narration (the script's line) and --reason (why you chose it).
#           Both appear in the Storyboard for whoever approves.
# YOU GET: GIF, poster and contact sheet in brolls/previews/.
python3 scripts/gb.py preview --candidate "<ID>" --start 10 --end 15 --narration "Exact script line" --reason "Reason for the choice" --project /path/my-video

# ── preview --scan ──────────────────────────────────────────
# WHAT IT DOES: generates a sheet with frames of the whole video, each with its time.
# WHEN TO USE: to find the right in/out and then generate the GIF of only that.
python3 scripts/gb.py preview --candidate "<ID>" --scan --project /path/my-video

# ── preview --reference-only ────────────────────────────────
# WHAT IT DOES: generates only a still reference image, without downloading the video.
python3 scripts/gb.py preview --candidate "<ID>" --reference-only --project /path/my-video

# ── review ──────────────────────────────────────────────────
# WHAT IT DOES: builds the Storyboard (brolls/review.html) with every preview.
# WHEN TO USE: after generating the previews.
python3 scripts/gb.py review --project /path/my-video

# ── serve --background ──────────────────────────────────────
# WHAT IT DOES: opens the Storyboard in the browser.
# YOU GET: a link, in "urls". Usually http://localhost:8767/review.html;
#          if the port is taken, you get another one. Use the link that appears.
# ON THE PAGE: on each excerpt → Approve · Ask for an adjustment · Reject.
#              At the end → "Save decisions".
# CAREFUL: open it THROUGH THE LINK and save BEFORE closing the tab.
python3 scripts/gb.py serve --background --project /path/my-video

# ── serve --stop ────────────────────────────────────────────
# WHAT IT DOES: closes the Storyboard.
python3 scripts/gb.py serve --stop --project /path/my-video
```

## 5 ✅ Approve

> This is the **client approval**. The first lock: without it, nothing downloads.

```bash
# ── import-review ───────────────────────────────────────────
# WHAT IT DOES: brings into the project what you decided in the Storyboard.
# --by: your name, recorded as whoever approved.
# WHEN TO USE: right after clicking "Save decisions".
python3 scripts/gb.py import-review --by "Your name" --project /path/my-video

# ── import-review --file ────────────────────────────────────
# WHAT IT DOES: the same, choosing a specific decisions file.
# WHEN TO USE: if you saved more than once and want an earlier version.
python3 scripts/gb.py import-review --file "/path/decisions.json" --by "Your name" --project /path/my-video

# ── approve ─────────────────────────────────────────────────
# WHAT IT DOES: approves an excerpt without opening the Storyboard.
# RECORDS: who approved (--by) and the approval's exact sentence (--statement).
# APPROVE EVERYTHING: replace --candidate "<ID>" with --all
#                     (only if you saw every preview).
python3 scripts/gb.py approve --candidate "<ID>" --by "Your name" --channel chat --statement "Exact sentence of the approval received" --project /path/my-video

# ── reject ──────────────────────────────────────────────────
# WHAT IT DOES: discards the candidate and keeps the reason.
# WHY THE REASON: months from now you will know why that excerpt was dropped.
python3 scripts/gb.py reject --candidate "<ID>" --reason "Reason for discarding" --project /path/my-video
```

## 6 📄 Usage rights

> The second lock. It records **whose material it is**. **Choose ONE of the three options.**
> ⚠️ The tool only **records**. It does not check licenses. You answer for the use.

```bash
# ── Option A: permit --evidence ─────────────────────────────
# WHAT IT DOES: records the conditions you read on the source's page.
# WHEN TO USE: you went to the video's page and saw the license.
python3 scripts/gb.py permit --candidate "<ID>" --evidence "Real usage conditions of this source" --project /path/my-video

# ── Option B: permit --preset ───────────────────────────────
# WHAT IT DOES: uses the source's standard terms text.
# VALUES: youtube · nasa · commons · pexels · pixabay
# CAREFUL: even so, check the video's page.
python3 scripts/gb.py permit --candidate "<ID>" --preset youtube --project /path/my-video

# ── Option C: permit --declared-by ──────────────────────────
# WHAT IT DOES: records that you take responsibility for the use.
# REQUIRES: first name and surname + a sentence of at least 20 characters.
python3 scripts/gb.py permit --candidate "<ID>" --declared-by "Your Name" --declaration-text "Sentence saying you take responsibility for the use" --project /path/my-video
```

## 7 ⬇️ Download

```bash
# ── fetch ───────────────────────────────────────────────────
# WHAT IT DOES: downloads and cuts only the approved excerpt (1080p when the source has it).
# GOES TO: brolls/clips/
# IF IT REFUSES: the approval (step 5) or the rights record (step 6) is missing.
python3 scripts/gb.py fetch --candidate "<ID>" --project /path/my-video

# ── verify ──────────────────────────────────────────────────
# WHAT IT DOES: checks that each downloaded file is complete and opens.
# HOW: it compares a "fingerprint" of the file (hash) and tries to decode it.
# IT WORKED WHEN: the "count" matches the number of downloaded excerpts.
python3 scripts/gb.py verify --project /path/my-video
```

## 8 📦 Deliver

```bash
# ── deliver --dry-run ───────────────────────────────────────
# WHAT IT DOES: shows how the delivery folder will look, creating nothing.
python3 scripts/gb.py deliver --dry-run --project /path/my-video

# ── deliver ─────────────────────────────────────────────────
# WHAT IT DOES: organizes everything in entrega/, one folder per beat.
# EACH FOLDER HAS: the cut, the contact sheet and ORIGEM.md (source, author, excerpt and hash).
# WITHOUT A BRIEF: everything goes to the 00-sem-beat/ folder.
# THIS is where you drag from into the editor.
python3 scripts/gb.py deliver --project /path/my-video
```

**How the project folder looks at the end:**

```text
my-video/
├── RULES.md            # project rules (step 2)
├── BRIEF.md            # the video's plan (step 2)
├── entrega/            # ⭐ YOUR FINAL FILES, one folder per beat
│   ├── README.md       # explains the folder
│   └── 01-opening/     # beat number + id (without a BRIEF: 00-sem-beat/)
│       ├── 01-opening.mp4
│       ├── contact-sheet.jpg
│       └── ORIGEM.md
└── brolls/             # behind the scenes: no need to touch it
    ├── manifest.json   # the "record card" of every candidate
    ├── review.html     # the Storyboard
    ├── previews/       # GIFs and contact sheets
    ├── clips/          # final cuts
    ├── credits.md      # credits for everything used
    └── getbrolls.log   # a record of each step (to find errors)
```

---

# ➕ Extras

## 🧠 Memory: the tool learns from you

```bash
# ── remember ────────────────────────────────────────────────
# WHAT IT DOES: keeps an excerpt that worked (approved) or did not (rejected).
# APPLIES TO: this project.
python3 scripts/gb.py remember --candidate "<ID>" --decision approved --reason "Real reason for the approval" --by "Your name" --project /path/my-video
python3 scripts/gb.py remember --candidate "<ID>" --decision rejected --reason "Real reason for discarding" --by "Your name" --project /path/my-video

# ── references ──────────────────────────────────────────────
# WHAT IT DOES: shows everything kept with remember in this project.
python3 scripts/gb.py references --project /path/my-video

# ── learn ───────────────────────────────────────────────────
# WHAT IT DOES: keeps lessons that apply to ALL your projects.
# --outcome hit (the search paid off) or miss (it did not)
python3 scripts/gb.py learn --query "Search performed" --provider youtube --outcome hit --project /path/my-video
# Keeps a taste of yours (e.g. "I prefer images without on-screen text")
python3 scripts/gb.py learn --preference "Stated editorial preference" --by "Your name" --project /path/my-video
# Keeps a free note
python3 scripts/gb.py learn --note "Lesson from this collection" --project /path/my-video

# ── library ─────────────────────────────────────────────────
# WHAT IT DOES: searches what you already kept (searches, tastes, excerpts).
# WHEN TO USE: before starting to search in a new project.
python3 scripts/gb.py library --search "Term to look up" --project /path/my-video
```

## 📥 Queue: several Reels/TikToks without getting blocked

> Downloading 50 Reels at once is the fastest way to get blocked. The queue spaces the downloads out.
> Default: Instagram every 45–120 s, TikTok/YouTube every 15–40 s, at most 20 per hour and 60 per day.

```bash
# ── queue add ───────────────────────────────────────────────
# WHAT IT DOES: puts one or more links in the queue. A repeated link is ignored.
# --provider: instagram · tiktok · youtube
python3 scripts/gb.py queue --action add --provider instagram --url "REEL_URL" --project /path/my-video

# ── queue next ──────────────────────────────────────────────
# WHAT IT DOES: hands you the next link, if it is already allowed.
# YOU GET: {"item": {...}} → you can download this one now
#      or: {"item": null, "wait_seconds": 83} → wait 83 s and ask again
python3 scripts/gb.py queue --action next --provider instagram --project /path/my-video

# ── queue mark ──────────────────────────────────────────────
# WHAT IT DOES: tells the queue how the item you took with next went.
# ✅ Downloaded:
python3 scripts/gb.py queue --action mark --id "<QUEUE_ID>" --done --project /path/my-video
# ❌ Failed (if the reason has 403, 429 or "login", the queue pauses for 30 min up to 4 h):
python3 scripts/gb.py queue --action mark --id "<QUEUE_ID>" --failed --reason "Reason for the failure" --project /path/my-video
# ⏭️ Skipped:
python3 scripts/gb.py queue --action mark --id "<QUEUE_ID>" --skipped --reason "Reason for skipping" --project /path/my-video

# ── queue status ────────────────────────────────────────────
# WHAT IT DOES: shows how many are left, how many went and whether it is paused.
python3 scripts/gb.py queue --action status --project /path/my-video
```

## ❓ Help

```bash
# Lists every command
python3 scripts/gb.py --help

# Shows the installed version
python3 scripts/gb.py --version

# Shows everything a command accepts (replace "search" with any of them)
python3 scripts/gb.py search --help
```

---

# 🧩 How to read the commands' answers

Every command answers in **JSON**. Think of it as the **render report**: organized text that says what happened.

```json
{
  "summary": {
    "line": "Collected the final cut of nasa:abc at clips/abc.mp4."
  }
}
```

**Three rules that hold for every command:**

- 🟢 **`summary.line`** is always one sentence in English saying what just happened. **If you read only one thing, read that.**
- 🧭 In **`status`**, **`summary.do`** brings the next step:
  - `command`: the command ready to copy.
  - `why`: why that is the next step.
  - `blocking_human`: `true` when the next step depends on **you** (approving, giving some information).
- 🔴 **An error?** The message comes out on the last line, also in JSON, with `error` (what happened) and `error_code` (the kind of error).

**Exit code** (the number the terminal keeps after each command, useful in scripts):

| Code | Means |
|---|---|
| `0` | It worked |
| `2` | A usage or data error: a wrong ID, a missing approval, a link that is down |
| `3` | An internal error (a bug). Open an issue with `brolls/diagnostics.jsonl` |

---

# 📐 The files you edit

Two files in the project folder keep your choices. Both are Markdown with **a JSON block inside**. **Edit only the JSON block.**

## BRIEF.md: this video's B-roll script

Created by `init-brief` or by the `/scenequarry-brief` interview.

```json
{
  "version": 1,
  "video": {
    "title": "Video name",
    "objective": "What the video needs to prove to the viewer",
    "delivery": { "format": "reels", "duration_s": null, "platform": null }
  },
  "rights": { "posture": "per_item_evidence", "stock_allowed": false },
  "defaults": {
    "allowed_sources": ["youtube", "commons", "nasa"],
    "intent": "literal",
    "duration_hint_s": 4,
    "stock": false
  },
  "beats": [
    {
      "id": "opening",
      "narration": "The exact line of this excerpt",
      "target": "What needs to appear on screen",
      "queries": [],
      "blocked_reason": null
    }
  ]
}
```

| Field | What you put in |
|---|---|
| `video.title` / `video.objective` | **Required.** The video's name and what it needs to show |
| `delivery.format` | `reels` (9:16), `horizontal` (16:9) or `native` |
| `rights.posture` | `per_item_evidence` (rights one by one) or `user_declaration` (you take responsibility for everything) |
| `stock_allowed` | `true` allows Pexels/Pixabay. Default: `false` (real source first) |
| `defaults` | What applies to every beat: sources, `intent`, suggested duration |
| `intent` | `literal` (the exact thing cited) or `illustrative` (a generic idea) |
| `beats[].id` | The beat's short name: lowercase letters, numbers and hyphens. E.g. `opening` |
| `beats[].narration` | The excerpt's line, or `null` |
| `beats[].target` | **Required.** What needs to appear on screen |
| `beats[].queries` | Searches that already worked. The first becomes the suggested search |
| `beats[].blocked_reason` | Fill it in if the beat depends on something only you have (a file, a link). The tool does not search for that beat until you clear it |

After editing, run `brief --validate`.

## RULES.md: your channel's standard

Created by `init-rules`. It applies to the whole project.

```json
{
  "version": 1,
  "video_format": "native",
  "preferred_providers": {
    "literal": ["youtube", "commons", "nasa"],
    "illustrative": ["pexels", "pixabay"]
  },
  "blocked_domains": [],
  "copyright": {
    "mode": "per_item_evidence",
    "responsible_person": null,
    "declaration": null
  }
}
```

| Field | What you put in |
|---|---|
| `video_format` | `native`, `reels` or `horizontal` |
| `preferred_providers` | The order of the sources for literal and for illustrative search |
| `blocked_domains` | Sites that may never come in. E.g. `["example.com"]` |
| `copyright.mode` | `per_item_evidence` or `user_declaration` |
| `responsible_person` / `declaration` | Your name and the sentence, if you use `user_declaration` |

> 💡 **Want a rule for every project?** Create the file `~/.getbrolls/RULES.md` (`~` is your user folder). The order is: global → the file in `GB_RULES_FILE` → the project's RULES. The last one wins.

## .env: the tool's settings

An optional file in the skill folder. Copy [`.env.example`](../.env.example) to `.env` and change only what you want. The complete list, with ranges and defaults, is in that file.

```bash
# Stock library keys (free on their sites)
PEXELS_API_KEY=your_key
PIXABAY_API_KEY=your_key

# Preview: gif (default) or static (still images only)
GB_PREVIEW_MODE=gif

# GIF width in pixels (160 to 720; default 360). Raise it to read small text
GB_GIF_WIDTH=480

# Maximum length of a preview in seconds (1 to 30; default 10)
GB_PREVIEW_MAX_SECONDS=10

# Delivery with independent copies. Without it, the file in entrega/ is the SAME
# as in brolls/clips/ (it takes no extra disk) and comes read-only
GB_DELIVERY_COPY=1

# How much detail goes to brolls/getbrolls.log: DEBUG, INFO (default), WARNING, ERROR, off
GB_LOG_LEVEL=INFO
```

---

# 🤖 Automation: making the tool work on its own

Since every answer is JSON, you can **chain commands in a script**. The recipes below are for the Mac or Linux terminal (bash). Think of it as a **Photoshop action** or a **batch export preset**: you set it up once and run it whenever you want.

**You will need `jq`**, a small program that reads JSON in the terminal:

```bash
# Mac
brew install jq
```

## Recipe 1: getting the ID without copying it by hand

```bash
# WHAT IT DOES: searches and keeps the first result's ID in a variable.
# "$( ... )" runs the command and keeps the answer.
# jq -r '.items[0].id' takes the "id" of the list's first item.
ID=$(python3 scripts/gb.py search --provider nasa --query "Artemis launch" --limit 1 --project /path/my-video | jq -r '.items[0].id')

# Check what came back
echo "$ID"

# Now use the variable instead of <ID>
python3 scripts/gb.py preview --candidate "$ID" --start 0 --end 4 --project /path/my-video
```

## Recipe 2: asking "what is the next step?"

```bash
# WHAT IT DOES: shows the status sentence and the next step's command.
python3 scripts/gb.py status --project /path/my-video | jq -r '.summary.line, .summary.do.command'
```

## Recipe 3: a script that searches every beat at once

Create a `search_beats.sh` file with this:

```bash
#!/bin/bash
# WHAT IT DOES: for each beat in the list, searches 5 candidates and links them to the beat.
# HOW TO USE: change the project folder and the list of beats/searches.
PROJECT="/path/my-video"

python3 scripts/gb.py search --provider youtube --query "rocket launch" --limit 5 --shot "opening" --project "$PROJECT"
python3 scripts/gb.py search --provider nasa --query "Artemis crew" --limit 5 --shot "crew" --project "$PROJECT"
python3 scripts/gb.py search --provider commons --query "Moon surface" --limit 5 --shot "moon" --project "$PROJECT"

# At the end, show where the project stopped
python3 scripts/gb.py status --project "$PROJECT" | jq -r '.summary.line'
```

And run it:

```bash
bash search_beats.sh
```

## Recipe 4: stopping the script if something goes wrong

```bash
# WHAT IT DOES: "set -e" makes the script stop at the first command that fails
#               (an exit code other than 0), instead of carrying on in the dark.
set -e
python3 scripts/gb.py fetch --candidate "$ID" --project /path/my-video
python3 scripts/gb.py verify --project /path/my-video
python3 scripts/gb.py deliver --project /path/my-video
echo "Delivery ready"
```

> ⚠️ **What to NEVER automate:** approval and rights. `approve` and `permit` record **a decision of yours**. A script that approves everything on its own removes exactly the lock that protects your video.

---

# 🆘 Something failed?

| What happened | Do this |
|---|---|
| `python3` does not exist | On Windows, use `python` |
| `jq` does not exist | `brew install jq` (Mac) |
| Some tool is missing | Run `doctor` |
| `fetch` refused | The approval (step 5) or the rights (step 6) is missing |
| Empty search | Fewer words, in the video's language |
| "Excerpt too long" | A preview accepts at most 10 s |
| I saved in the Storyboard and nothing happened | Run `import-review` |
| I do not know where I stopped | Run `status` |
| A strange error | Look at the last lines of `brolls/getbrolls.log` |

---

Complete reference: [GUIDE.md](GUIDE.md) · Brief format: [BRIEF.md](BRIEF.md) · Rules: [RULES.md](RULES.md) · CLI code: [`scripts/getbrolls/cli.py`](../scripts/getbrolls/cli.py)
