# Bharat Unfolded

Hindi Shorts on India's big engineering projects, published to the "Funda Mentality" channel. One
scheduled GitHub Actions job makes and posts an episode every day at 17:00 IST, from this repo, on
the owner's own accounts. Free tools only.

## What happens each day
1. `0-daily` picks the next `ready` episode in `content/queue.json`, or drafts one from the next
   unused seed in `content/topics/`.
2. Gate 1 checks the facts, the sources, the photo credits and the script length.
3. The reviewer reads the script against the facts. An unsupported claim or a changed meaning
   holds the episode outright; wording and style are scored out of 100 and the pipeline only
   continues at 80 or more. Either way the writer rewrites twice, and still short the episode is
   parked.
4. Gate 2 fetches every source live and finds the figure on the page.
5. Photos come from Wikimedia Commons under an allow-list of licences, with the credit on screen.
6. Voice (Sarvam Shubh, 0.92x), then render: Ken Burns stills with GSAP overlays, a silent 3 s end
   card, 1080x1920.
7. Gates 3, 4 and 5 check motion, the finished file, and the frames.
8. It posts public at once, records the URL in the queue, and commits the episode back.

Nothing is published when a gate fails. To hold a day, put any file at `content/HOLD`.

## Folders
- `content/seeds/` the seed sheet (`seeds.xlsx` plus CSVs) that anyone can fill in
- `content/topics/` one compiled seed per topic, what the writer reads
- `content/queue.json`, `content/state.json`, `content/review_log.jsonl` the queue, the last post, the reviewer scores
- `episodes/NN-name/` script.json, meta.json (facts, sources, photo licences, music), scenes.json, and the built output
- `tools/` one file per step: seed_from_sheet, queue, draft_episode, validate, review_episode, revise_episode, verify_sources, fetch_photos, voice, render/, motion_check, quality_gate, frame_gate, make_description, post
- `templates/` format_A..E scene patterns; `assets/` fonts and music

## Docs
- `ARCHITECTURE.md` the engine, the steps in order, and the flow diagram
- `AUTOMATION.md` the daily job, the reviewer, what a failure leaves behind, how to stop it
- `SCRIPT_GUIDELINES.md` what a script must have, including limits and the reviewer score
- `SEED_TEMPLATE.md` the template to paste into any AI; `SEEDS.md` the researched seed set
- `CHECKLIST.md` the defect registry and pre-flight checks
- `YOUTUBE-SETUP.md` the three secrets for direct upload, step by step, with the seven day token trap
