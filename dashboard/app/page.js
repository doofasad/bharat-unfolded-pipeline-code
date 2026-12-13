import status from '../public/status.json';
import View from './view';
import ThemeToggle from './theme-toggle';

const GROUPS = [
  ['blocked', 'Blocked'],
  ['active', 'In progress'],
  ['proposed', 'Proposed'],
  ['posted', 'Posted'],
];

const BEYOND_PROPOSED = ['written', 'reviewed', 'voiced', 'built'];
const STAGE_ORDER = ['proposed', 'written', 'reviewed', 'voiced', 'built', 'posted'];

function bucket(row) {
  if (row.status === 'blocked') return 'blocked';
  if (row.status === 'posted') return 'posted';
  const stages = row.stages || {};
  return BEYOND_PROPOSED.some((key) => stages[key]) ? 'active' : 'proposed';
}

function latestActivity(row) {
  // Chronological, not lexicographic: "2026-12-13T01:00:00+05:30" sorts above
  // "2026-12-12T20:00:00Z" as text but is the earlier instant. Only the six stage keys count.
  const times = STAGE_ORDER.map((key) => (row.stages || {})[key])
    .filter(Boolean)
    .map((value) => Date.parse(value))
    .filter((ms) => !Number.isNaN(ms));
  if (!times.length) return '';
  const latest = new Date(Math.max(...times)).toISOString();
  return latest;
}

function startedCurrentStage(row) {
  const stages = row.stages || {};
  const done = STAGE_ORDER.filter((key) => stages[key]);
  if (row.status === 'posted') return stages.posted || latestActivity(row);
  if (row.status === 'blocked') {
    if (row.blocked_stage && stages[row.blocked_stage]) return stages[row.blocked_stage];
    return latestActivity(row);
  }
  const next = STAGE_ORDER.find((key) => !stages[key]);
  const lastDone = done.filter((key) => key !== 'posted').pop();
  return (next && stages[next]) || (lastDone && stages[lastDone]) || stages.proposed || '';
}



function episodeNumber(slug) {
  const match = /^(\d+)-/.exec(slug || '');
  return match ? Number(match[1]) : Number.MAX_SAFE_INTEGER;
}

function toRow(row) {
  // The start of the current stage travels as a timestamp; the age is computed in the browser
  // when the page renders. Computing it here froze every "stuck for N days" at build time, so a
  // long-lived deploy drifted further from the truth the longer it lived.
  return {
    slug: row.slug,
    title: row.title || row.slug,
    number: episodeNumber(row.slug),
    latest: latestActivity(row),
    started: startedCurrentStage(row) || '',
    episode: row,
  };
}

// A status file that is missing, null or not a list renders an empty page instead of throwing
// inside the module and taking the whole route down.
const EPISODES = Array.isArray(status && status.episodes) ? status.episodes : [];

const allGroups = GROUPS.map(([id, label]) => ({
  id,
  label,
  rows: EPISODES.filter((row) => bucket(row) === id).map(toRow),
}));

const groups = allGroups.filter((group) => group.rows.length > 0);

export default function Page() {
  return (
    <main>
      <header>
        <div className="page-tools">
          <p className="eyebrow"><span /> FUNDA MENTALITY</p>
          <ThemeToggle />
        </div>
        <h1>Bharat Unfolded</h1>
        <p className="balance">
          {allGroups.map((group, i) => (
            <span key={group.id}>{i > 0 ? ' · ' : ''}{group.rows.length} {group.label.toLowerCase()}</span>
          ))}
        </p>
        <p>All times IST</p>
      </header>
      <View groups={groups} />
      <footer>A dash means the completion time was not recorded.</footer>
    </main>
  );
}
