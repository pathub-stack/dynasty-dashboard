# Claude Code Instructions — Dynasty Dashboard

Read this file and README.md and LEARNING_NOTES.md before doing anything else.

---

## About This Project

Building a browser-accessible fantasy football dashboard for a 12-team dynasty
league called "This Is Never Going To Work" on Sleeper. Pulls live data from
the Sleeper API and displays league stats for all leaguemates.

Full project details, league info, API endpoints, and build roadmap are in README.md.

---

## About the Developer

- **SQL background** — strong experience with queries, aggregations, joins
- **Python experience** — beginner, learning through this project
- **Goal** — understand what the code is doing and why, not just copy/paste solutions

---

## How to Work With Me

**Always explain the why, not just the what.**
Don't just write code — explain what each part does and why we're doing it that way.

**Use SQL analogies.**
Whenever a Python concept maps to something in SQL, call it out explicitly.
Examples:
- A Python function → like a stored procedure
- A list → like a result set
- A dictionary → like a row with named columns
- Iterating a list → like a cursor or row-by-row operation
- An API call → like a linked server query
- A package → like a built-in SQL function you didn't have to write

**Go step by step.**
Don't build everything at once. Get one thing working, explain it, then move on.

**Call out mistakes.**
If something errors, explain what went wrong and why before fixing it.
Mistakes are learning opportunities — don't just silently fix them.

**Flag patterns worth remembering.**
If we write something that will be reused later, say so explicitly.

---

## After Every Session — Update LEARNING_NOTES.md

At the end of every coding session, update `LEARNING_NOTES.md` with a new entry.

**Writing style:**
- First person, casual tone — like personal notes, not documentation
- Explain concepts like I'm writing to my future self
- Use SQL analogies where helpful
- Keep code snippets short with comments on every line explaining what it does
- Note mistakes made and how they were fixed
- Flag anything still confusing with ❓
- Flag anything that clicked with ✅

**Format for each session entry:**
```
## Session [DATE] — [what we worked on]

### What we built

### New concepts learned

### Mistakes & fixes

### Questions / still confused about ❓

### Code snippets worth remembering
```

---

## Project Files

| File | Purpose |
|---|---|
| `README.md` | Full project context, league info, API reference, build roadmap |
| `CLAUDE.md` | This file — auto-read by Claude Code every session |
| `LEARNING_NOTES.md` | Running learning journal — update after every session |
| `STARTUP_CHECKLIST.md` | Step-by-step guide for starting VS Code correctly |
| `sleeper.py` | All Sleeper API calls (build this first) |
| `calculations.py` | Logic for survivor, start/sit %, high score |
| `app.py` | Flask web app |
| `templates/index.html` | HTML for the dashboard |
| `analysis/draft_odds.py` | Side project (2026-11-19), not used by the site: Monte Carlo sim of the rest of the regular season and rookie draft slot odds, with a `--trade` scenario. Own `analysis/requirements.txt` (numpy, pandas) |
| `RUNBOOK.md` | Season rollover steps, run once a year after the league renews |
| `HOWTO.md` | Everyday jobs the developer does without Claude (health check, git loop, undo, backups, bylaws sync). Keep it in step when a workflow changes |
| `scripts/rollover_check.py` | Read-only checks to run after a season rollover (`python scripts/rollover_check.py <db path>`), see `RUNBOOK.md` |
| `scripts/backup_lineups.py` | Spare copy of every finished week's lineups, saved to `backups/lineups-<season>/`. Run once a year before the rollover, see `RUNBOOK.md` |
| `migrations/` | Numbered one-time schema migration scripts (`python migrations/NNN_name.py <db path>`). Test on a copy of a Render backup first. Backups live in gitignored `backups/` |
| `requirements.txt` | Package list. Add new packages by hand, don't overwrite with `pip freeze` (gunicorn is only installed on Render, so freeze would drop it and break deploys) |

---

## Current Build Stage

**Stage 3 — Polished UI**
Stages 1, 1.5, and 2 are done (local scripts, SQLite database layer,
Flask app deployed live on Render.com). The design direction is decided
and built (dark theme, Oswald headings, a real dashboard home page with
bar-chart cards and a payout summary) and approved. Only optional item
left is charts, not requested for v1.

Switched from `TEST_LEAGUE_ID` to the real `LEAGUE_ID` on 2026-08-23,
locally and on Render. (That switch used a delete-and-rebuild
checklist, retired 2026-12-26: the DB can't be rebuilt anymore, see
`RUNBOOK.md`.) While the league was still `pre_draft`, every
stat table was genuinely empty -- fixed three real bugs in
`calculations.py` this uncovered (`get_survivor_results()` and
`get_season_high_scores()` both crashed calling `min()`/`max()` on an
empty week's matchups, and `get_start_sit_percentages()` crashed on a
missing `fpts_decimal` key pre-season) plus a related bug in `app.py`'s
`survivor_leader` logic, which was picking an arbitrary "leader" out of
several still-alive teams instead of only declaring one once exactly one
team remains. The same pre-season state comes back every summer after
the rollover, and those fixes cover it.

---

## Key Info

- **League ID:** `1364983086189649920`
- **Sleeper API base URL:** `https://api.sleeper.app/v1/`
- **No auth required** — fully public read-only API
- **Rate limit:** 90 requests/minute

---

## Database Layer

A SQLite database (`dynasty.db`) stores data pulled from the Sleeper API. All database setup and write functions live in `database.py`. Flask queries the database rather than hitting the API directly on each page load.

### Tables
- `teams` — roster_id, team_name, owner_name
- `weekly_scores` — roster_id, week, points
- `survivor_status` — roster_id, week_eliminated (NULL = still alive)
- `faab_transactions` — season, transaction_id, player_id, player, roster_id,
  week, amount_spent (keyed by transaction_id + player_id — a plain
  autoincrement id would've made every re-run duplicate the whole season's
  rows, and transaction_id is Sleeper's own globally-unique id for the
  claim. Was keyed on the player NAME until 2026-12-26, which duplicated
  claims when Sleeper renamed a player)
- `leagues` — season, league_id, previous_league_id
- `owners` — user_id, display_name
- `team_owners` — roster_id, user_id, start_key, end_key (ownership history)
- `team_seasons` — season, roster_id, user_id, team_name
- `season_results` — season, champion / runner_up / third_place roster_id
  (filled once the title game is final)
- `weekly_scores.matchup_id` — the two rows with the same (season, week,
  matchup_id) played each other; NULL = no game (bye). Added 2026-12-26
  by migrations/003 for head-to-head / blowouts / streaks.
- `roster_weeks` — season, week, roster_id, player_id, started (0/1),
  points. The player rows behind each `weekly_scores` total, written by
  `insert_roster_week()` inside `insert_weekly_scores()` (same download, no
  extra API calls). started = 0 covers bench, taxi and IR. Added 2026-12-29.
- Every week-keyed table also has `season` in its key (since 2026-12-26)
- `start_sit` — roster_id, week, pf, max_pf, percentage
- `page_visits` — id (autoincrement), route, visited_at. Unlike every
  table above, this one genuinely wants a surrogate key: it's an
  append-only event log (one row per request), not something that gets
  re-derived and replaced on refresh, so there's no natural key to key
  off of.

### Key rules for survivor logic
- Lowest scorer each week is eliminated
- **Ties = both teams eliminated**
- Survivor pot ends after Week 14 (playoffs start Week 15)

### Updated build order
Stage 1 — Local scripts (sleeper.py, calculations.py) ✅
Stage 1.5 — Database layer (database.py):
- `create_tables()`, `insert_teams()`, `insert_weekly_scores()`,
  `insert_survivor_status()`, `insert_start_sit()`, `insert_faab_transactions()` ✅
  (needed two new pieces of groundwork: `sleeper.py`'s
  `get_league_transactions()` for the `/transactions/{week}` endpoint, and
  `get_all_players()`/`get_player_names()` for resolving player_ids to real
  names, caching Sleeper's ~15 MB `/players/nfl` response to
  `players_cache.json` and refetching at most once a day — confirmed
  2026-08-23. Only `type == "waiver"` + `status == "complete"` transactions
  count as spend; free agent adds are $0, failed waiver claims never had
  their bid deducted, and FAAB moved via trades doesn't fit this table's
  per-player shape.)
- Stage 1.5 is now fully complete.
Stage 2 — Flask web app (app.py):
- Basic app + routes for weekly scoreboard (`/scoreboard`), survivor
  standings (`/survivor`), start/sit % (`/start-sit`) ✅ 2026-08-23 —
  plain unstyled HTML/Jinja templates, reads dynasty.db directly, never
  calls the Sleeper API itself
- Error logging around sleeper.py's API calls (Python's `logging` module —
  log failures instead of crashing the page) — confirmed for v1 2026-08-22,
  built 2026-08-23 ✅. `sleeper.py`'s `_get_json()` is now the one place
  every API call goes through; on failure it logs the URL and re-raises.
  Each `database.py` insert function catches that, logs a
  refresh-was-skipped message, and rolls back rather than committing
  partial data — verified against both a real successful run and a
  deliberately-broken league ID.
- Simple traffic monitoring: a `page_visits` table (route, timestamp)
  written via a Flask `before_request` hook — confirmed for v1 2026-08-22,
  built 2026-08-23 ✅, no third-party analytics needed at this scale
- Deploy to Render.com ✅ 2026-08-23. Live at
  https://dynasty-dashboard-ijio.onrender.com — Starter instance (needed
  for a persistent disk, since the free tier's disk is wiped on every
  redeploy/spin-down), disk mounted at `/var/data`, `DB_PATH` env var
  pointing `database.py`'s `DB_NAME` at `/var/data/dynasty.db`. Verified
  persistence for real: ran `python database.py` via Render's Shell,
  confirmed the live pages matched, triggered a Manual Deploy, and
  confirmed the same data was still there afterward without re-running
  anything. `players_cache.json` was deliberately NOT put on the disk —
  it's not league data, just a cache that's harmless to refetch after
  each redeploy.
- Stage 2 is now fully complete.
Stage 3 — Polished UI:
- Deliberate design direction ✅ decided and built 2026-08-23. Dark
  theme, single green accent (gold/silver/bronze for top-3 ranks, red
  for "eliminated"), Oswald for headings/nav, system-ui for body text.
  Home page is now a real hub with card links instead of a paragraph.
  Reviewed live, approved as a "solid first pass." Full reasoning and
  reference points in Obsidian's `Dynasty Dashboard Feature.md`. Lives
  in `static/style.css` + `templates/*.html`.
- Tables and leaderboards ✅ (leaderboard-styled tables, status pills on
  survivor). Charts still optional, not built — not requested for v1.
- Standings ✅ 2026-11-07. `standings` table (roster_id, wins, losses,
  pf, max_pf, rank) filled by `insert_standings()` from
  `get_standings()`. `rank` is stored because the bylaws two-pass sort
  can't be a plain ORDER BY. Home page table shows it with a playoff
  cutoff line under rank 6. Nav has a Bylaws link to the league's Google
  Doc, which is the official version. `BYLAWS.md` is a copy of it
  (synced 2026-11-12) plus a Developer Notes section the Doc doesn't
  have. If the Doc changes, re-sync `BYLAWS.md`; the Doc wins.
- Draft pick ownership board ✅ 2026-11-17. `draft_picks` table
  (season, round, original_roster_id, owner_roster_id) filled by
  `insert_draft_picks()`, which tracks the next rookie draft via
  `get_target_draft_season()` (rolls over once that season's draft is
  `complete`). `/draft-picks` shows the newest season (`MAX(season)`)
  as a Sleeper-style grid (columns = draft slots, rows = rounds, gold
  tiles for traded picks), in projected bylaws order: slot =
  `13 - standings.rank`, so 1.01-1.06 are exact and 1.07-1.12 are
  projected until the playoffs. Nav label comes from `draft_season` in
  the context processor.
- Draft board finished ✅ 2026-11-23 (Step 2b/2c). Slots now come from a
  `draft_order` table (season, roster_id, slot, projected) filled by
  `insert_draft_order()` from `get_draft_order()`: 1.01-1.06 = `13 - rank`,
  1.07-1.12 from `/winners_bracket` by elimination round (3rd/5th place
  games ignored), still-alive teams projected. Same-round ties use
  `draft_priority_key()` (wins, lower Max PF, higher PF), also used for
  the bottom 6. 13th "Comp" column shows 1.13 (start/sit leader as of the
  latest snapshot at week <= 14; `COMP_PICK_ROUND` constant in app.py).
  Open: verify in Week 15 whether Sleeper adds playoff points/results into
  season PF / Max PF / record.

- Multi-season schema ✅ 2026-12-26 (live on Render). `season` is now in
  the key of `weekly_scores`, `start_sit` (season, roster_id, week),
  `standings`, `survivor_status` (season, roster_id), and a plain column
  on `faab_transactions`. New `leagues` table (season, league_id,
  previous_league_id) and `league_status.current_season`. Every app.py
  query filters on `get_current_season()`; the 1.13 comp pick uses draft
  season - 1. Done by `migrations/001_add_season.py` (idempotent, one
  transaction). Schema changes go in a new numbered file in
  `migrations/` from now on.
- Ownership history + FAAB fix ✅ 2026-12-26. `owners`, `team_owners`
  (type 2 SCD, keys season*100+week, end_key NULL = current) and
  `team_seasons` (season, roster_id, user_id, team_name), all written by
  `insert_teams()` / `record_ownership()`. A week already kicked off
  counts for the old owner. Orphaned teams (owner_id None) no longer
  crash insert_teams. `migrations/002_faab_player_id.py` re-keys
  `faab_transactions` on (transaction_id, player_id) and drops 3 claims
  that were stored twice after Sleeper renamed the players.
  `insert_draft_order()` orders a draft from the previous league once
  the league renews. See `RUNBOOK.md`. The 2027
  plan in Obsidian is complete.
- History groundwork ✅ 2026-12-26: `weekly_scores.matchup_id`
  (migrations/003, backfilled 2026 from Sleeper) and `season_results`
  (`insert_season_results()`, also checks the previous league so a
  champion isn't missed at rollover). No page uses them yet: the
  `/history` page is being planned.

Power rankings (weekly subjective 1-12 rank + week-over-week change
indicator) considered and intentionally deferred to "someday," not v1 —
full scoping notes in Obsidian's `Dynasty Dashboard Feature.md`.

---

## Season Rollover

Every year after the championship, follow **`RUNBOOK.md`** (switching
`LEAGUE_ID` to the renewed league, backups, checks, rollback). Never
delete `dynasty.db`.

---

## Cross-Project Notes Live in Obsidian

Vault path: `C:\Users\patri\Documents\pats-synced-vault`

- **`Dynasty Dashboard Feature.md`** — feature roadmap: ideas, context, and
  "someday" features for this project specifically. This is separate from
  `LEARNING_NOTES.md` below — add an idea here when one comes up, even if
  it's not something to build right now. Read it at the start of a session
  too, since ideas get added ad hoc outside of Claude Code sessions.
  (`fantasy-football-rankings` has its own equivalent file,
  `Dynasty Rankings Feature.md`.)
- **`Learning Notes/Python.md`** — for Python concepts general enough to
  reuse outside this one project. `LEARNING_NOTES.md` (below, in this
  repo) stays the primary session-by-session Python journal for this
  project specifically — nothing about that workflow changes.
- **`Learning Notes/Git & GitHub.md`** — git/GitHub reference, shared
  across both projects.
