# Private Bharat Unfolded timeline

Vercel project root: `dashboard`. Next.js preset. Production branch: `main`. Before deploying, set Deployment Protection to Vercel Authentication, **All Deployments**, including production. Verify that a signed-out browser cannot open the page or `/status.json`. Do not deploy this data to an unprotected project or reconnect the Telegram bot project.

GitHub Actions produces `dashboard/public/status.json` from `content/queue.json` in the same commit as a stage change. Vercel builds the pushed snapshot. The page and static data have no token, secrets, or API calls. Vercel's GitHub App must only be granted the repository `doofasad/bharat-unfolded`.

`npm ci && npm run build` exports the static Next app. A dash across a historical gap means completion times were not recorded.

## Wabi component contract

Replace `app/Stepper.js` with a default export `Stepper({ episode })`. One object contains `slug`, `title`, `status` (`proposed | built | posted | blocked`), and `stages` with keys `proposed`, `written`, `reviewed`, `voiced`, `built`, `posted`. Each stage is an ISO 8601 timestamp, a `YYYY-MM-DD` date when only the day is known, or `null`. A blocked object also has `reason` and optionally `blocked_stage` (one of the six stage keys). The shell owns page layout, headings, title, counts, episode cards, filtering and data loading. Render only the track, stage times and the blocked reason; no fetching or secrets. The existing visual component is a development placeholder, not approved for deployment.
