---
type: reference
status: current
created: 2026-09-17
updated: 2026-12-10
tags: [scenequarry, copy, glossary]
---

# Glossary — how to talk to someone who has never opened a terminal

Identifiers stay in English in the code. **When you talk to the person**, use the middle column, said in the person's language. The right column stays out of every text the person reads: chat, Storyboard, error messages, the delivery README.

| Internal term | Say it like this | Keep out of user text |
|---|---|---|
| `candidate` / id | **clip** ("clip 3 on the list") | candidate, ID, hash |
| `provider` | **where it comes from** (YouTube, Instagram, a stock library) | provider |
| `project` / `--project` | **the work folder** | project, root |
| `ledger` / `manifest` | **the collection record** | ledger, manifest |
| export JSON | **save your decisions to a file** | export, JSON, payload |
| `permit` / `evidence` | **note where it came from and what you may use** | permit, evidence |
| contact sheet | **the clip's frames** | contact sheet, sheet |
| `fetch` | **download the approved clips** | fetch |
| `verify` | **check the files** | verify |
| cooldown / 429 | **the site's mandatory pause** | cooldown, rate limit, 429 |
| `reference_only` | **view only, cannot be downloaded** | reference_only |
| `segment` | **the part of the video** (from X to Y) | segment, interval, range |
| `preview` | **preview** (the short GIF of the clip) | poster, GIF render |
| `rights.status: unknown` | **not checked yet** | unknown, TBD |
| `rights.status: permitted` | **you noted it may be used** | permitted |
| `rights.status: restricted` | **restricted use** | restricted |
| `state: pending` (review) | **you have not decided yet** | pending |
| `alternative` (decision) | **asked for a different video** | alternative, another source |
| `route` | **how we show it**: real footage, graphics, or a generated picture | route, footage+graphics |
| AI still / AI clip | **generated picture / generated clip** — always say generated | AI asset, documentary |
| Flow handoff | **you generate the clip in Flow and drop it into the folder** | handoff, inbox, job |

## Three terms that are not synonyms

- **Approve** (in the Storyboard or in chat) = "I want this clip". It is not permission to use it.
- **May use** = the source's conditions allow publishing. The person checks this, always.
- **Download** = the file enters `brolls/clips/`. It happens only after both of the above.
