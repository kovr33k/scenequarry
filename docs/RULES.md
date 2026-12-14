---
type: rules
status: template
created: 2026-09-15
updated: 2026-12-12
tags: [scenequarry, user-preferences]
---

# User rules

Copy it to the project with `gb.py init-rules --project ./video-01`. To record your declaration right away without opening the file, use `init-rules --mode user_declaration --responsible NAME --declaration "sentence"` (`--force` rewrites an existing RULES.md). `init-rules --format native|reels|horizontal --force` changes only `video_format`, preserving the rest — it is the command that resolves the conflict between the format in `BRIEF.md` and the one in this file. Edit the JSON block below: the CLI reads it without running code. `.env` keeps technical parameters; this file keeps your editorial choices. The skill never fills in a responsibility declaration on your behalf.

```json
{
  "version": 1,
  "asset_types": ["video", "image", "news_screenshot", "web_screenshot"],
  "video_format": "native",
  "preferred_providers": {
    "literal": ["youtube", "commons", "nasa"],
    "illustrative": ["pexels", "pixabay"]
  },
  "preferred_domains": [],
  "blocked_domains": [],
  "editorial_rules": [],
  "copyright": {
    "mode": "per_item_evidence",
    "responsible_person": null,
    "declaration": null
  },
  "browser": {
    "viewport": "mobile",
    "mobile_width": 390,
    "mobile_height": 844,
    "desktop_width": 1440,
    "desktop_height": 900,
    "full_page": false
  }
}
```

## What you decide

- `asset_types`: videos, images, news screenshots or web pages. GIF is a video preview format, not a new editorial category. Audio and vectors are not supported in this version.
- `video_format`: `native`, `reels` (9:16) or `horizontal` (16:9). The report states the fit; the skill preserves the framing, without cropping people/text automatically.
- `preferred_providers`: the real order of the automatic search for each intent. Supported providers only; those unavailable for lack of a key are reported.
- `preferred_domains`: sites to prioritize in browser research and in result ordering; `blocked_domains` excludes the domain and its subdomains.
- `editorial_rules`: instructions for the agent, for example “preserve the date/headline”, “do not use stock to represent the person quoted”. Editorial text requires the agent's interpretation; it is not an automatic visual classifier.
- `copyright.mode`: `per_item_evidence` or `user_declaration`. The second requires a name and a declaration filled in by the user — in the file or through `init-rules --responsible/--declaration` — and `permit --declaration` on each asset. A declaration said in the chat can also go straight onto the asset with `permit --declared-by NAME --declaration-text "sentence"`. The record identifies a user declaration, not an automatically verified license. Neither mode changes the source's conditions nor proves rights by itself.
- `browser`: mobile/desktop viewport and capture size. A mobile viewport changes the layout; on its own it does not simulate a phone's hardware, touch and user agent.

## Reference memory

Use `remember --candidate ID --decision approved|rejected --reason "reason" --by "Person" --project ...`. A positive approval must exist in the ledger. `references --project ...` returns examples and reasons; the agent should consult them before new searches. Do not copy a decision from one asset to another automatically. Each insert still requires its own review.

Rules never authorize the agent to bypass authentication, get around a paywall or remove evidence of the origin. The user chooses materials and takes on the declarations they provide; the tool records source, decision and evidence without encouraging misuse.
