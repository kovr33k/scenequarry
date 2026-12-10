---
type: reference
status: current
created: 2026-09-17
updated: 2026-12-10
tags: [scenequarry, instagram, reels, playwright]
---

# Instagram — browser, two streams and MP4

This is the skill's most fragile route. Follow the procedure as written; yt-dlp is another possible route and **does not replace** the browser process.

> **Paths.** Examples write `scripts/gb.py` for brevity. Always run it by the **absolute path of the skill installation** (in the plugin, `${CLAUDE_PLUGIN_ROOT}/scripts/gb.py`) and pass `--project` with the user's absolute folder on every command. On Windows, use `python` instead of `python3`.

Read the guide's [Instagram](../docs/GUIDE.md#instagram--navegadorplaywright-dois-streams-e-mp4) section first.

## One Reel

1. Reuse the signed-in Chrome the user points to. Never ask for a password or create a new session.
2. Open the Reel in that browser/Playwright and identify the streams **of the same post**: one video and one audio.
3. Save the private `_video.conf` / `_audio.conf` pairs.
4. Run the collector, which downloads, joins and verifies both channels:

```sh
python3 scripts/getbrolls/instagram_pairs.py
```

5. Import the resulting MP4 as a candidate:

```sh
python3 scripts/gb.py resolve --file <MP4> --source-url <post URL> --creator <@author> --shot <beat.id> --project <project>
```

Keep the session and **never publish signed URLs or the `.conf` files**.

When the Reel already entered through `search-import`, use the linked handoff with `resolve --original-for`, the same canonical `--source-url` and `--original-conditions` describing the observed pair. The [common-flow guide](../docs/GUIDE.md#4-entrar-no-fluxo-comum-de-b-roll) has the full command and checks; the link preserves the discovery without granting rights or approval.

## Batches of Reels

Queue them, respect the pace and close each item:

```sh
python3 scripts/gb.py queue --action add --provider instagram --project <project> <URLs>
python3 scripts/gb.py queue --action next --project <project>
python3 scripts/gb.py queue --action mark --id <ID> --done --project <project>
python3 scripts/gb.py queue --action mark --id <ID> --failed --reason "..." --project <project>
```

When `next` returns `wait_seconds` without an `item`, **wait that long** before calling again. Capture the pairs of the returned item and only then close it with `mark`.

Run the batch collector with `--pace 20-60 --max-per-run 25 --continue-on-error --project <project>`. Always use `--project`, not `--config-output-root`, so the cooldown lands in the right queue.

In batch, use `--fail-on-duplicate-audio`: it catches one post's audio pasted onto another.

An HTTP 403 or 429 opens a cooldown on the queue. **Stop. Do not insist.** Tell the user and come back after the stated time.

## Recovery and audit

When a batch breaks midway, the checking routine is in [Instagram — recovery and audit](../docs/GUIDE.md#instagram--recuperação-e-auditoria).
