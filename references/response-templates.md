---
type: reference
status: current
created: 2026-09-17
updated: 2026-12-10
tags: [scenequarry, copy, templates]
---

# Response templates

Ready-made replies for talking to the person. Say them in the person's language (Russian for the GeoSpoiler author), keeping the meaning and tone. Fill the `<>` fields with real data only: never invent URLs, files or use conditions you do not have. Wording follows the [glossary](glossary.md).

---

## 1. Storyboard handoff

Keep the English action labels the interface displays (**Approve**, **Request changes**, **Reject**, **Save decisions**). Preserve scenario and source content in its original language, as the [language policy](../SKILL.md#language-policy) requires.

> **Your review page is ready:** <URL>
>
> Review the <N> clips and choose **Approve**, **Request changes**, or **Reject**.
> Under **Request changes**, you can ask for a different video.
>
> Click **Save decisions** when finished. With the local server, decisions are saved
> inside the project; return to the chat and say “saved”. If the page downloads a
> JSON file, tell me where you saved it.
>
> You can also approve in chat by naming which of the shown clips you approve.

Record explicit human approval only. A phrase such as “I approve all” applies to the
IDs actually shown to the reviewer. Register those IDs with
`approve --candidate ID1 --candidate ID2 --by "<NAME>" --channel chat --statement "<exact human statement>"`.
Use `--all` only when every candidate with a preview was shown. Wait for the human's
review; silence is not approval.

---

## 2. Use rights (the `permit` moment)

> Before downloading, I need one thing from you. I know **where** each clip came from, but I
> **do not know whether you may publish it** — that depends on the channel, the country and the
> kind of video, and the person who publishes answers for it.
>
> Open the original link (it is on the card) and read the license or the description. Then tell
> me, in your own words, what you found. Examples that work:
> • "Official NASA channel, public domain"
> • "Creative Commons BY license on the video itself"
> • "I messaged the author and they allowed it"
> • "Short news quotation, and I will credit it"
>
> I keep this next to the file, in a credits file. If you are unsure about one, tell me
> "skip that one" — I will not download it.

Never fill in the evidence yourself or summarize the person's sentence: record their
literal words.

---

## 3. "Where are my files?"

> 🎬 **Ready: <N> files.**
>
> `<folder path>/entrega/`
>
> | File | What it is | Duration |
> |---|---|---|
> | `<file>.mp4` | <short description> | <N>s |
>
> Drag them into your editor. The files are already cut to the part you approved.
>
> Open **`entrega/README.md`**: it is the table of everything — which clip belongs to which part
> of the video, the file, its state and its rights. Each folder has an **`ORIGEM.md`** saying
> where that clip came from, who made it and what you told me about using it. Keep it with the
> project — it is your proof if anyone asks.
>
> This folder is an organized copy; the original material stays in `brolls/`, and I can
> rebuild `entrega/` at any time.
>
> Want more clips? Call me again and say "open the folder <name>" and I will continue where we
> stopped.

---

## 4. Source unavailable

> <Source> did not let me get this clip right now: <reason in plain words — the site asked for a
> pause / the video was taken down / it is view-only, not downloadable>.
>
> It is not your fault and nothing already done is lost. Two ways forward:
> • I look for another video that shows the same thing (say so and I go), or
> • you send me a link you already have.
>
> The <N> clips I already have are still here — you can review them meanwhile.

For the site's mandatory pause, give the concrete wait and what to do meanwhile. Never retry
the same source during the pause.

---

## 5. Status in 5 lines

Convey what `status` returns in the person's language, faithfully, without inventing the next step:

> **Folder:** <work folder name>
> **Clips:** <N> found · <N> with a ready preview · <N> approved · <N> downloaded
> **Now:** <summary.do.for_human>
> **Waiting on you:** <what only you can do — or "nothing, leave it to me">
> **If it stalls:** say "status" and I will reread everything and tell you again.
