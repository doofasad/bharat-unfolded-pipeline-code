// dashboard/app/Stepper.js

import { memo } from "react";

const STAGES = [
  { key: "proposed", label: "Proposed" },
  { key: "written", label: "Written" },
  { key: "reviewed", label: "Reviewed" },
  { key: "voiced", label: "Voiced" },
  { key: "built", label: "Built" },
  { key: "posted", label: "Posted" },
];

const dateOnlyFormatter = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata",
  day: "2-digit",
  month: "short",
  year: "numeric",
});

const timeFormatter = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata",
  day: "2-digit",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  hour12: true,
});

const styles = {
  root: {
    width: "100%",
    boxSizing: "border-box",
    color: "var(--step-text)",
    fontFamily:
      'system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif',
  },
  header: {
    marginBottom: 10,
  },
  titleBlock: {
    minWidth: 0,
  },
  title: {
    margin: 0,
    fontSize: 19,
    lineHeight: 1.25,
    fontWeight: 700,
    letterSpacing: "-0.012em",
    overflowWrap: "anywhere",
  },
  slug: {
    marginTop: 3,
    fontSize: 11,
    lineHeight: 1.4,
    color: "var(--step-muted)",
    fontFamily:
      'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", monospace',
    overflowWrap: "anywhere",
  },
  list: {
    listStyle: "none",
    margin: 0,
    padding: 0,
  },
  item: {
    position: "relative",
    display: "flex",
    gap: 10,
    alignItems: "flex-start",
    boxSizing: "border-box",
    minHeight: 44,
  },
  band: {
    position: "absolute",
    left: -8,
    right: -8,
    top: -3,
    bottom: -3,
    borderRadius: 8,
    backgroundColor: "var(--step-band)",
    zIndex: 0,
  },
  rail: {
    position: "absolute",
    top: 22,
    bottom: -2,
    left: 9,
    width: 2,
    zIndex: 0,
  },
  railDone: {
    backgroundColor: "var(--step-rail-done)",
  },
  railComplete: {
    backgroundColor: "var(--step-done)",
  },
  railPending: {
    backgroundColor: "var(--step-rail-pending)",
  },
  iconBase: {
    width: 20,
    height: 20,
    display: "inline-flex",
    alignItems: "center",
    justifyContent: "center",
    flexShrink: 0,
    position: "relative",
    zIndex: 1,
    boxSizing: "border-box",
    marginTop: 2,
  },
  iconDone: {
    borderRadius: 999,
    backgroundColor: "var(--step-done)",
    color: "var(--step-icon-white)",
  },
  iconCurrent: {
    borderRadius: 999,
    border: "2px solid var(--step-current-border)",
    backgroundColor: "transparent",
  },
  iconBlocked: {
    borderRadius: 3,
    backgroundColor: "var(--step-blocked)",
  },
  iconFuture: {
    borderRadius: 999,
    border: "2px solid var(--step-rail-pending)",
    backgroundColor: "transparent",
  },
  markerNumber: {
    fontSize: 10.5,
    lineHeight: 1,
    fontWeight: 650,
    fontVariantNumeric: "tabular-nums",
    letterSpacing: 0,
  },
  currentDot: {
    width: 8,
    height: 8,
    borderRadius: 999,
    backgroundColor: "var(--step-accent)",
    display: "block",
  },
  body: {
    flex: 1,
    minWidth: 0,
    position: "relative",
    zIndex: 1,
  },
  row: {
    display: "flex",
    alignItems: "baseline",
    justifyContent: "space-between",
    gap: 10,
    minHeight: 22,
    paddingTop: 2,
  },
  stageName: {
    fontSize: 14,
    lineHeight: 1.35,
    fontWeight: 500,
    color: "var(--step-text)",
    overflowWrap: "anywhere",
  },
  stageNameFuture: {
    color: "var(--step-muted)",
    fontWeight: 400,
  },
  stageNameCurrent: {
    fontWeight: 650,
  },
  time: {
    marginTop: 1,
    overflowWrap: "anywhere",
    fontSize: 11.5,
    lineHeight: 1.45,
    color: "var(--step-time)",
  },
  reason: {
    marginTop: 5,
    marginBottom: 2,
    paddingLeft: 9,
    borderLeft: "2px solid var(--step-reason-border)",
    fontSize: 12.5,
    lineHeight: 1.45,
    color: "var(--step-reason-text)",
    overflowWrap: "anywhere",
  },
  srOnly: {
    position: "absolute",
    width: 1,
    height: 1,
    padding: 0,
    margin: -1,
    overflow: "hidden",
    clip: "rect(0 0 0 0)",
    whiteSpace: "nowrap",
    border: 0,
  },
};

// One bad timestamp must not be able to take the list down: Intl.format throws RangeError on an
// invalid date, and there is no error boundary above this. An unreadable value renders as no
// time at all, which is the same thing the page shows for a time that was never recorded.
function formatTime(value) {
  if (typeof value !== "string" || !value) return null;

  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    const date = new Date(`${value}T00:00:00+05:30`);
    return Number.isNaN(date.getTime()) ? null : dateOnlyFormatter.format(date);
  }

  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? null
    : timeFormatter.format(date).replace(/\b(am|pm)\b/i, (match) => match.toUpperCase());
}

function iconForState(state, number) {
  if (state === "done") {
    return (
      <svg
        width="11"
        height="11"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="3.4"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
      >
        <path d="M20 6 9 17l-5-5" />
      </svg>
    );
  }

  if (state === "blocked") {
    return (
      <span style={{ ...styles.markerNumber, color: "var(--step-on-accent)" }} aria-hidden="true">
        {number}
      </span>
    );
  }

  return (
    <span
      style={{
        ...styles.markerNumber,
        color: state === "current" ? "var(--step-text)" : "var(--step-muted)",
      }}
      aria-hidden="true"
    >
      {number}
    </span>
  );
}

function Stepper({ episode }) {
  if (!episode) return null;

  const stages = episode.stages || {};
  const isBlocked = episode.status === "blocked";

  // A stage is done because it has a timestamp (or the episode is posted), never because of its
  // position. Deriving state from an index fabricated completion for gaps and erased it after a
  // stale blocked_stage; anomalous data now looks anomalous instead of being papered over.
  const blockedIndex = STAGES.findIndex((stage) => stage.key === episode.blocked_stage);
  const firstMissingIndex = STAGES.findIndex((stage) => !stages[stage.key]);
  const isPosted = episode.status === "posted";
  const currentIndex =
    isPosted || firstMissingIndex === -1
      ? STAGES.length
      : blockedIndex >= 0
        ? blockedIndex
        : firstMissingIndex;

  return (
    <div data-status={episode.status} style={styles.root}>
      <div style={styles.header}>
        <div style={styles.titleBlock}>
          <h3 style={styles.title}>{episode.title || episode.slug}</h3>
          {episode.slug ? <div style={styles.slug}>{episode.slug}</div> : null}
        </div>
      </div>

      <ol style={styles.list}>
        {STAGES.map((stage, index) => {
          const value = stages[stage.key];
          const formattedTime = formatTime(value);

          let state;
          if (isBlocked && blockedIndex >= 0 && index === blockedIndex) state = "blocked";
          else if (isPosted || stages[stage.key]) state = "done";
          // A blocked episode's current stage is the blocked one. Without this, the stage that
          // would have come next also renders as current, so two stages claim attention at once.
          else if (index === firstMissingIndex && !isBlocked) state = "current";
          else state = "future";

          const iconStyle =
            state === "done"
              ? { ...styles.iconBase, ...styles.iconDone }
              : state === "blocked"
                ? { ...styles.iconBase, ...styles.iconBlocked }
                : state === "current"
                  ? { ...styles.iconBase, ...styles.iconCurrent }
                  : { ...styles.iconBase, ...styles.iconFuture };

          const nameStyle = {
            ...styles.stageName,
            ...(state === "future" ? styles.stageNameFuture : null),
            ...(state === "current" || state === "blocked" ? styles.stageNameCurrent : null),
          };

          return (
            <li
              key={stage.key}
              data-stage={stage.key}
              data-state={state}
              aria-current={
                state === "current" || state === "blocked" ? "step" : undefined
              }
              style={{
                ...styles.item,
                paddingBottom: index === STAGES.length - 1 ? 0 : 20,
              }}
            >
              {state === "current" ? <span aria-hidden="true" style={styles.band} /> : null}

              {index < STAGES.length - 1 ? (
                <span
                  aria-hidden="true"
                  style={{
                    ...styles.rail,
                    ...(index < currentIndex
                      ? isPosted
                        ? styles.railComplete
                        : styles.railDone
                      : styles.railPending),
                  }}
                />
              ) : null}

              <span aria-hidden="true" style={iconStyle}>
                {iconForState(state, index + 1)}
              </span>

              <div style={styles.body}>
                <div style={styles.row}>
                  <span style={nameStyle}>
                    <span style={styles.srOnly}>{state}: </span>
                    {stage.label}
                  </span>
                </div>

                {formattedTime ? (
                  <div style={styles.time}>
                    <time dateTime={value}>{formattedTime}</time>
                  </div>
                ) : state === "done" ? <div style={styles.time}>—</div> : null}

                {state === "blocked" && episode.reason ? (
                  <div style={styles.reason}>{episode.reason}</div>
                ) : null}
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

export default memo(Stepper);
