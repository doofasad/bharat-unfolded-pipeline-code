'use client';
import { useEffect, useState } from 'react';
import Stepper from './Stepper';

const SORTS = [
  ['newest', 'Newest activity'],
  ['oldest', 'Oldest activity'],
  ['number', 'Episode number'],
  ['title', 'Title A-Z'],
  ['stuck', 'Longest stuck'],
];

const SORT_KEY = 'bharat-sort';
const SHORT = { blocked: 'Blocked', active: 'Progress', proposed: 'Proposed', posted: 'Posted' };

// The age of a stage is measured when the page renders, not when it was built.
const stuckMs = (row) => {
  const started = Date.parse(row.started || '');
  return Number.isNaN(started) ? 0 : Math.max(0, Date.now() - started);
};

const text = (value) => (typeof value === 'string' ? value : '');

const COMPARE = {
  newest: (a, b) => text(b.latest).localeCompare(text(a.latest)),
  oldest: (a, b) => text(a.latest).localeCompare(text(b.latest)),
  number: (a, b) => a.number - b.number,
  title: (a, b) => text(a.title).localeCompare(text(b.title), 'en', { sensitivity: 'base' }),
  stuck: (a, b) => stuckMs(b) - stuckMs(a),
};

// A stored value like "toString" or "__proto__" resolves through Object.prototype; only the
// keys this component defines are accepted.
const isSort = (value) => SORTS.some(([id]) => id === value);

export default function View({ groups }) {
  const [bucket, setBucket] = useState('all');
  const [sort, setSort] = useState('newest');

  useEffect(() => {
    try {
      const stored = window.localStorage.getItem(SORT_KEY);
      if (stored && isSort(stored)) setSort(stored);
    } catch (error) {
      /* storage can be unavailable; the default order still applies */
    }
  }, []);

  const chooseSort = (next) => {
    setSort(next);
    try {
      window.localStorage.setItem(SORT_KEY, next);
    } catch (error) {
      /* the choice still applies for this page view */
    }
  };

  const shown = bucket === 'all' ? groups : groups.filter((group) => group.id === bucket);

  return (
    <>
      <div className="controls">
        <nav className="filters" aria-label="Timeline filter">
          <button type="button" aria-pressed={bucket === 'all'} onClick={() => setBucket('all')} aria-label="All episodes">All</button>
          {groups.map((group) => (
            <button key={group.id} type="button" aria-pressed={bucket === group.id} onClick={() => setBucket(group.id)} aria-label={`${group.label} episodes`}>{SHORT[group.id] || group.label}</button>
          ))}
        </nav>
        <label className="sort">
          <span className="sort-label">Sort</span>
          <select value={sort} onChange={(event) => chooseSort(event.target.value)} aria-label="Sort within each group">
            {SORTS.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
          </select>
        </label>
      </div>
      <div className="groups">
        {shown.map((group) => (
          <section key={group.id} className="group" aria-label={`${group.label} episodes`}>
            <h2 className="group-head">{group.label}<span className="group-count">{group.rows.length}</span></h2>
            {[...group.rows].sort(COMPARE[sort]).map((row) => (
              <article key={row.slug} className="episode"><Stepper episode={row.episode} /></article>
            ))}
          </section>
        ))}
      </div>
    </>
  );
}
