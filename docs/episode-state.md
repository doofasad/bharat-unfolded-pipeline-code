# Bharat Unfolded episode state

`content/queue.json` is the only current episode-state record. The private dashboard is a read-only mirror. `docs/seed-register.csv` contains identity only; the source and photo sheets contain evidence. The deprecated status column on `content/seeds/episodes.csv` is ignored.

States: `proposed` (including a reviewed script waiting for voice or rendering), `built` (final build exists), `posted` (durable YouTube receipt), and `blocked` (one `reason`). The `stages` fields are recorded completion times, strongest current milestone wins. Old timestamps are left blank where not recorded. A historical date without a time stays a date. No user signoff is needed for an episode to advance; the content gates still run.

Wabi proposes. To ingest a sourced proposal, put its row, facts and photo references in the three seed sheets, add its identity in the subject register, and run `python3 tools/episode_state.py propose <slug> <title>` on a fresh checkout before committing those files together. No model supplies another batch of topics. A sheet row without a queue proposal is not eligible. Tools compile and draft only submitted proposals with complete packets; missing or weak evidence is not invented.

The upload ledger and day claim prevent repeat or uncertain uploads. Neither is a parallel episode state store. Existing licences and media policy are unchanged; the Commons register in this branch is reporting only.
