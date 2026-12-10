---
name: scenequarry-review
description: Builds the local Storyboard, hands over the URL for the person to decide, and imports the saved decisions.
---

# Send the previews for review

Use when the candidates already have previews and someone has to approve. Especially when the reviewer **is not** the person in the chat.

1. Build the Storyboard from the existing previews:

```sh
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gb.py" review --project <project>
```

2. Serve the page in the background, so the conversation does not hang:

```sh
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gb.py" serve --background --project <project>
```

3. Give the user the URL the command returned (by default `http://127.0.0.1:8767/review.html`) and say, in one line in the user's language, what they do there: look at each clip, click **Approve**, **Request changes** or **Reject**, and click **Save decisions** at the end. Warn that opening the file straight from disk, without this URL, can turn saving off. Then **stop and wait** for the person to say they saved.

4. When they say so, import:

```sh
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gb.py" import-review --by "REVIEWER NAME" --project <project>
```

Without `--file`, it picks the latest file in `brolls/reviews/` by itself. `--by` is the real name of whoever decided — never yours, never "user".

5. The response lists what was applied and `skipped[]` with each skipped item's reason (`stale_epoch` = the interval changed after the decision; `signature_mismatch` = the clip is no longer the same). Pass the skipped ones on to the user and regenerate the previews that need it.

6. Stop the server when done:

```sh
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gb.py" serve --stop --project <project>
```

When the person who decides is in the chat, you do not need the board: describe the contact sheets, ask "approve all, or which ones?" and record the IDs you showed with `approve --candidate ID1 --candidate ID2 … --by NAME --channel chat --statement "exact words"` (`--all` only when you showed them all). Silence is never approval.
