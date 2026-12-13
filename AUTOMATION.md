# Bharat Unfolded - unattended daily production

One workflow, `.github/workflows/0-daily.yml`, runs every day at 11:30 UTC (17:00 IST) and
publishes one Short with no approval step. The manual stages (`1-validate` ... `5-post`) are
still there for hands-on episodes; they keep their own approval gates.

## What one run does

0. Compiles `content/seeds/*.csv` into `content/topics/*.json` (`tools/seed_from_sheet.py`).
1. Picks the next episode marked `ready` in `content/queue.json`.
2. If nothing is ready, drafts the next unused seed from `content/topics/` (Sarvam-105B writes
   the nine Hindi lines, but only from the seed's verified facts).
3. If neither exists, the run ends without doing anything and says so in the job summary.
4. Runs, in order: fact and credit gate, live source check (`tools/verify_sources.py` fetches
   both source URLs of every fact and looks for the figure or the quoted sentence), photo
   download with licence check, Sarvam voice,
   base render, overlays, motion gate, assembly, quality gate, frame gate.
5. Posts to the Funda Mentality channel through the Apps Script poster (public at once for
   series `bharat`) and writes the `youtu.be` link into `content/queue.json`.
6. Commits the episode folder and the queue back to the repo.

## When it refuses to post

- Any gate fails. The job stops before the posting step, so nothing goes public.
- The queue has no ready episode and no unused seed.
- Today's slot is already used (`content/state.json` holds the last post date).
- The poster answers `duplicate` for that filename, which means it was already posted.

## The reviewer pass (gate 1b)

Before any photo, voice or render work, `tools/review_episode.py` reads the script the way an
editor would and scores it out of 100. It passes at 80 or more.

Hard flags hold the episode whatever it scores, because they are accuracy and copyright rather
than style:

- a figure that is not in the verified facts;
- a magnitude said in words with no figure behind it;
- the structure rules: nine lines, the series closer last, hook 60 characters or less, 450 to 750
  characters;
- `model:drift`: the line changes a fact's meaning. A tunnel inaugurated on a date is not
  "completed" that year, a date moved to another event, a number attached to the wrong thing;
- `model:unsupported`: a claim no fact backs. A superlative, a name, a date, an added benefit, or a
  premise the seed never gave, such as a route "closed every winter" when no fact says so.

The 80 threshold applies to wording and style only. A style score can never buy an unsupported
claim back.

The score is made of the style flags alone:

| flag | means | costs |
|---|---|---|
| `model:language` | a line a Hindi narrator would not say | -5 each, 15 max |
| `model:pronunciation`, `pronunciation` | a name, a long compound word or an English word inside a Hindi line that the voice will garble | -5 each, 10 max |
| `mixed_language` | English grammar inside a Hindi line ("north of Manali") | -5 each, 10 max |
| `photo_repeat` | the same photo twice within three scenes | -5 each, 10 max |

The model pass is one Sarvam call (`sarvam-105b`, then `gemma4`) given the verified facts and the
numbered lines. The score itself is computed in code from the flags, so it is reproducible and
auditable rather than a number the model picks.

Under 80, `tools/revise_episode.py` hands the writer the reviewer's line-by-line notes and
rewrites the script, up to two rewrites. Still under 80 after that, the episode is parked as
`failed` in `content/queue.json` and nothing is rendered or posted. If the reviewer cannot run at
all, the step retries once and then fails without posting, leaving the episode queued.

Every verdict is on the record: `episodes/<slug>/review.json` holds the score, the flags and
every attempt, and `content/review_log.jsonl` gets one line per review.

`tools/reviewer_selftest.py` proves the gate on known-bad text, and the dispatch-only workflow
`9-reviewer-selftest` runs it: a script that says the tunnel was completed in the year it was
inaugurated, and one that carries the winter premise, must both be held, and a clean script built
only from the facts must pass. Run it after any change to the reviewer, its prompt or the
hard-flag list.

## Voice is never regenerated

The voice is the one part of an episode that costs money per call, so it is made once and reused:

- `tools/voice.py` writes `episodes/<slug>/audio/segN.wav` and `voice_manifest.json`, which records
  each line's text and the checksum of the audio. Both are committed to the repo.
- A rerun, a retry after a failure, or a manual dispatch keeps every existing segment and only
  calls Sarvam for a line that has no audio yet. The run log prints `keep` for each reused segment.
- If the script text no longer matches the manifest, the step fails instead of quietly re-buying the
  voice. `tools/revise_episode.py` refuses outright once audio exists, so a rewrite can never spend
  voice credits twice.
- The reviewer gate runs before the voice step, so a redraft is paid for in chat tokens only, never
  in voice credits.

## What a failure leaves behind

- Content gates (validate, sources, photos, motion, quality, frame): the episode is marked `failed` in
  the queue with the gate name, stays in the repo for a fix, and an issue titled
  "Bharat Unfolded run failed" is opened. The next day moves on to the next episode.
- Infrastructure steps (voice, render, overlays, assembly, post): the episode stays `ready`
  and retries on the next run, so one bad runner night does not burn the queue.
- Later failures comment on the same issue instead of opening a new one.

## Cost per episode

One Sarvam voice call per line (about Rs 2 for a whole episode) and one Sarvam chat call for
the drafting step (about Rs 0.05). Nothing else is paid.

## Daily cadence and runway

`python3 tools/queue.py status` prints ready episodes plus unused seeds, which is the number
of days of runway left. One episode per day means seven a week, so the seeds have to keep up.

## How to stop or slow it

- Actions tab, `0-daily`, "..." menu, Disable workflow.
- Put any file at `content/HOLD` and the job builds and posts nothing while it exists; the first
  lines of that file appear in the run summary. Delete the file to let the next run go ahead.
- Or leave `content/queue.json` without a `ready` episode and `content/topics/` without an
  unused seed; the run then does nothing.
- To change the cadence, edit the `cron:` line (times are UTC: 11:30 UTC is 17:00 IST).

## The seed sheet

`content/seeds/` holds three CSVs (episodes, facts, photos) that anyone can fill: the owner,
ChatGPT, Claude, Gemini or this agent. `SEED_TEMPLATE.md` is the prompt to hand another AI so
its rows come back in the right shape. `content/seeds/README.md` explains the columns.
A row only becomes an episode when it is `ready` and passes the sheet checks and the live
source check, so who filled it does not change what gets published.

## Adding work by hand

- A finished episode: drop `episodes/NN-slug/{script.json,meta.json,scenes.json}` in, then
  `python3 tools/queue.py add episodes/NN-slug "Title"`.
- A future episode: add `content/topics/NN-slug.json` (format in `content/topics/README.md`).

## Reference material for the writer

`content/reference/ai-drafts.md` holds the five AI documents the owner supplied, filtered to the lines a
verified fact backs, with every dropped line and its reason. `content/reference/kept_lines/<slug>.json`
holds the same kept lines per episode, and the writer reads that file when it drafts that episode: reuse
or rephrase is allowed because each line was checked against the seed's facts. When a seed is enriched,
add the newly backed lines to both files.

The writer may return 9 to 12 lines and gets four attempts. A draft that comes back under the 450
character floor is handed the shortfall as a number ("you wrote 389, add at least 91"), because the model
counts Devanagari characters badly; a rewrite keeps every unflagged line word for word so a fix cannot
lose the length the draft already earned.

## Render size

`tools/render/spec.py` holds the size. An episode whose `meta.json` carries `"scale": 2` renders at
2160x3840; without the key it renders at 1080x1920. New episodes get `"scale": 2` from the writer, so the
switch applies from the next episode on and Atal Setu keeps the 1080x1920 it was built and reviewed at.
Every geometry constant in the renderer is written for 1080x1920 and multiplied by the scale; overlay
pages keep the 1080x1920 stage and scale it as one block so text stays vector-sharp at 4K.

Cost measured on one core: 1080x1920 veryfast crf14 encodes at 7.5 fps, 2160x3840 veryfast at 1.8 fps,
2160x3840 ultrafast crf18 at 7.2 fps, so 4K uses ultrafast crf18 to keep the wall clock near today's run.
One real 4K scene (63 frames) took 25 s end to end including the PIL pass, against 7 s at 1080p.

## Post fail-safe: three layers and the day claim

Written 11 Dec 2026, after GitHub's scheduler dropped both of the day's 0-daily fires and no video went
out at all. Everything here is in the repo; nothing needs a person.

### The failure mode this exists for

GitHub's scheduled triggers are best effort. A due fire can be late by one to two hours, or dropped
entirely: no run is created and nothing in the repo records that anything was missed. On 11 Dec 2026
both 0-daily crons (11:32 and 11:50 UTC) produced no run at all, while other workflows on the same
account fired normally, so this is per-workflow and silent. A cron is therefore a hint, not a promise,
and the post cannot depend on one fire happening.

### Layer 1: the poster's own schedule

`0-daily.yml`. Crons 11:32 and 11:50 UTC (17:02 and 17:20 IST), then two catch-up fires at 14:00 and
16:30 UTC (19:30 and 22:00 IST). It picks the oldest queued script, voices it if the audio is missing,
renders, runs the motion, quality and frame gates, uploads through the Apps Script poster, records the
queue row and tells him one line. If nothing is queued it does nothing.

### Layer 2: the watchdog dispatching the poster

`0b-daily-watchdog.yml`, job `watch`. Crons 12:15, 13:15, 14:15, 15:15 and 16:45 UTC (17:45 to 22:15
IST), five fires so the worst case gap is about an hour. Each fire asks three questions: has anything
posted today, is anything queued, and was a 0-daily run created in the last 90 minutes. When the answer
is no, no and no, it dispatches `0-daily.yml` through the API and sends him a miss line. It publishes
nothing itself.

### Layer 3: a trigger outside GitHub

Not built. It needs his Vercel account, which I do not have credentials for. The shape is a Vercel Cron
function that POSTs to
`https://api.github.com/repos/doofasad/bharat-unfolded/actions/workflows/0-daily.yml/dispatches`
with `{"ref":"main"}` and a fine-grained GitHub token limited to Actions:write on this one repo. Cost:
Vercel Hobby is free but allows one cron a day at an approximate time, which is enough for a single
safety net; Pro is 20 USD a month for finer schedules. If this layer never exists, layers 1 and 2 still
cover the day; if it exists and lapses, nothing else breaks.

### The day claim: what makes the guard atomic

`tools/day_claim.py` plus `content/day-claim.json`. The claim is taken in the guard job of `0-daily`,
which every layer passes through, and it is a `git push`, not a read:

1. `day_claim.py claim` reads the queue and the claim file. Posted today, or a claim younger than 90
   minutes held by someone else, means stand down.
2. Otherwise it writes `content/day-claim.json` with `state: posting`, the run id and the time, commits
   and pushes.
3. A push that is rejected because the remote moved means another run wrote first. It pulls, re-reads,
   and loses. Only one push can win, because git refuses a non-fast-forward update.
4. The guard job's `skip` output is `yes` for the loser, so the rest of the run never starts.
5. After the queue row is written, `day_claim.py release` rewrites the claim as `state: posted` and
   pushes. A run that dies mid-post leaves a `posting` claim that goes stale after 90 minutes, so the
   day is never blocked forever by a crashed run.

Two layers firing in the same minute therefore end the same way: one wins the push, the other sees a
claim it did not write and exits before rendering anything. GitHub's `concurrency: bharat-daily` group
serialises them as well, but the claim does not depend on it.

### How to tell, from the repo alone, whether today posted and who carried it

- `content/queue.json`: a row with `posted_at` today and a `video_url` means the day is done. That is
  the authoritative record.
- `content/day-claim.json`: `by` names the run id that claimed the day. A `posting` claim with no queue
  row means a run started and did not finish.
- `content/state.json`: `last_post_date` and `last_video_url` are the same fact in one line.
- Which layer: the claim's run id resolves with `gh run view <id>`; a run whose `event` is
  `workflow_dispatch` was dispatched, and the dispatching watchdog run is the one that logged
  "dispatching the poster". A run whose `event` is `schedule` is layer 1.

### Disabling a layer on purpose (this is how to test)

- Layer 1 only: comment out the four crons under `on.schedule` in `0-daily.yml` and push. The workflow
  stays dispatchable, so layers 2 and 3 still work.
- Layer 2 only: comment out the crons in `0b-daily-watchdog.yml`.
- Layer 3: delete the Vercel cron, or leave it; it is not built.
- Never disable the claim. It is the only thing that stops two videos going up.

### What a day costs, and where it is wasted (audit, 11 Dec 2026)

Measured, not estimated, from the run history and content/usage.jsonl for 11 Dec, the worst day so far.

**Runner minutes.** 108.8 minutes of GitHub Actions time across 57 runs. 85.1 of them, 78 per cent,
were spent on runs that failed or were cancelled. 0-daily alone accounted for 88.4 minutes, of which 80
were waste: three failed post attempts that each rebuilt episode 03 from scratch, plus a fourth build
that hung 30 minutes in the poster step and was cancelled.

**Sarvam credits.** 0.56 credits of paid text usage: 19 reviewer calls and 2 fallback writer calls. The
voice was already cached, so nothing was spent on narration. Groq and Gemini are free tiers and cost
nothing; the 29 Gemini writer calls and 24 Groq seed calls today are free.

**Where the money and the minutes actually went**

1. **Retries rebuild instead of reposting.** Each failed 0-daily run re-rendered the same episode
   (about 5.5 minutes of render and assemble) before reaching the poster again. Three artifacts of
   episode 03 exist from three separate builds of identical input. `5b-post-artifact` already posts an
   existing artifact in 18 seconds, which is how 03 finally went out at 21:04. The daily run should
   check for today's artifact before it renders anything.
2. **The Apps Script fallback hangs instead of failing.** The 20:25 watchdog run started before the
   YouTube secrets existed, so `post.py` silently took the poster path and sat in it for 30 minutes
   until it was cancelled. A missing secret must fail in seconds with a reason, not fall back to the
   path that has never once succeeded at this file size.
3. **A failed run marks the day as posted.** `day_claim.py release` writes `state: posted` even when it
   is called from the failure step, so after a failed post the claim file says the day is done. The
   90-minute staleness timeout is the only thing that lets a later attempt through, which is why the
   evening recovered at all. A failure should release the claim as free, not as posted.
4. **Drafts that fail the reviewer spend a seed and the credits.** 8 drafts were attempted today, 4
   failed Gate 1b (08, 09, 11, 14) and are parked. Each one costs a writer call, two to three reviewer
   calls and one topic seed. A score in the high seventies is a rewrite, not a discard: one targeted
   rewrite using the reviewer's own flags would cost about 0.03 credits and save the seed.
5. **Duplicate and empty schedules.** `0d-credit-check` (09:30 IST, opens a GitHub issue) computes the
   same runway as `0f-credits` (09:00 IST, Telegram). Two signals for one fact, in two channels, and
   the issue channel is one he does not read. The `9-*` workflows are manual-only and cost nothing until
   dispatched. `0e-replies` is the largest recurring cost at 64 fires a day, about 2.5 minutes, and that
   drops to an hourly reconciler once the Vercel webhook is switched on.

**Paths that can start a post, and whether they can double up**

`0-daily` (four crons plus manual dispatch) is the only path with a day guard: the posted-today check
plus the git-push claim. `0b-daily watchdog` dispatches `0-daily` and is therefore covered by the same
guard. `5b-post-artifact` shares the `bharat-daily` concurrency group and refuses an episode already
marked posted, but it takes no claim, so it could post a second, different episode on a day that has
already posted. `5-post` has neither a concurrency group nor a guard: a manual run of it can post in
parallel with `0-daily`. Both are manual-only, so the exposure is a hand-run mistake, not the schedule.

## Posting to YouTube: the two paths

The runner uploads through the YouTube Data API (tools/post_youtube.py) when YT_CLIENT_ID,
YT_CLIENT_SECRET and YT_REFRESH_TOKEN all exist, and falls back to the Apps Script poster when they do
not. The API path exists because the Apps Script poster inlines the whole video in one request and died
at Google's six minute limit four times on 11 Dec 2026, which cost the channel its post that day.

Two things about the credentials are decided once, at setup, and both are easy to get wrong:

- **The project must not sit in Testing.** Google's own documentation: "Authorizations by a test user
  will expire seven days from the time of consent. If your OAuth client requests an `offline` access type
  and receives a refresh token, that token will also expire." A Testing project therefore posts for a
  week and then fails with `invalid_grant`. Use Personal mode, or publish an External app to production.
- **One scope.** `https://www.googleapis.com/auth/youtube.upload` is the only one the code needs: it calls
  `videos.insert` and nothing else. No analytics, no channel management, no broader `youtube` scope.

The full walkthrough is `YOUTUBE-SETUP.md`. `9-yt-token-check` runs weekly and exchanges the token without
uploading anything, so an expired or revoked token is caught before a post is lost.

## Notifications on every event

`tools/notify_line.py` sends one line per event on the bot and chat the script hand-off already uses:
`posted`, `failed`, `queued`, `miss`, `retry`. A retry line is sent when the wait before the retry is
20 seconds or more; the poster retries up to three times, 30 seconds apart, and the final line says how
many retries it took.
