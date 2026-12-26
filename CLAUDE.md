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

Switched from `TEST_LEAGUE_ID` to the real `LEAGUE_ID` on 2026-08-23
(Pre-Release Checklist below), done locally and confirmed working. The
real league is still `pre_draft` status, so every stat table is
genuinely empty (no games played yet) -- fixed three real bugs in
`calculations.py` this uncovered (`get_survivor_results()` and
`get_season_high_scores()` both crashed calling `min()`/`max()` on an
empty week's matchups, and `get_start_sit_percentages()` crashed on a
missing `fpts_decimal` key pre-season) plus a related bug in `app.py`'s
`survivor_leader` logic, which was picking an arbitrary "leader" out of
several still-alive teams instead of only declaring one once exactly one
team remains. Render's copy still needs the same switch -- see the
Pre-Release Checklist.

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
  the league renews. See the Season Rollover Runbook below. The 2027
  plan in Obsidian is complete.

Power rankings (weekly subjective 1-12 rank + week-over-week change
indicator) considered and intentionally deferred to "someday," not v1 —
full scoping notes in Obsidian's `Dynasty Dashboard Feature.md`.

---

## Season Rollover Runbook (2026 -> 2027, and every year after)

Sleeper renews the league after the championship as a NEW league with a
new `league_id` (its `previous_league_id` points back at the old one).
The dashboard keeps every season in the same tables, keyed by `season`,
so rolling over is just pointing `LEAGUE_ID` at the new league. **Never
delete `dynasty.db`** (`start_sit` can't be rebuilt from Sleeper).

**Before switching:**
1. Wait until the old season is fully over (championship played, league
   status `complete`) and at least one refresh has run after that, so
   `standings`, `start_sit`, `team_seasons` and `draft_order` hold final
   values for the old season.
2. Back up Render's DB (Render Shell):
   `python -c "import sqlite3; c = sqlite3.connect('/var/data/dynasty.db'); c.execute(\"VACUUM INTO '/var/data/dynasty-backup-pre2027.db'\"); c.close(); print('ok')"`
   then download it (PowerShell, from the project folder):
   `scp -s srv-da5gm5bncjis738sdsr0@ssh.virginia.render.com:/var/data/dynasty-backup-pre2027.db backups/`
   (if the first connect says "is unavailable", retry after ~20 seconds)

**Switch:**
3. Find the new league_id: the number in the Sleeper league URL, or
   check `https://api.sleeper.app/v1/league/<new id>` returns
   `"previous_league_id": "<old LEAGUE_ID>"` and `"season": "2027"`.
4. In `sleeper.py`, set `LEAGUE_ID` to the new id (the old one stays
   recorded in the `leagues` table). `analysis/draft_odds.py` follows
   automatically, it imports `LEAGUE_ID`.
5. Commit and push. Render redeploys and its startup refresh runs
   against the new league.

**Check (Render Shell, `python -c "..."` or locally on a downloaded copy):**
6. `SELECT * FROM leagues` -> 2 rows, the 2027 one with
   `previous_league_id` = the 2026 id.
7. `SELECT * FROM league_status` -> `current_season` = 2027.
8. `SELECT season, COUNT(*) FROM start_sit GROUP BY season` -> 2026
   still has its 192 rows. Same idea for `weekly_scores`.
9. Live site: home page shows the empty pre-season state (2026 data is
   still in the DB, just filtered out). Draft Picks still shows the
   2027 board in the right order, and 1.13 comes from 2026 start/sit %.

**What handles itself (no action needed):**
- Draft order: while the 2027 rookie draft isn't done, `insert_draft_order()`
  orders it from the PREVIOUS league's results, and never touches an
  order once every slot is final.
- Board rollover: once the 2027 rookie draft is `complete` in Sleeper,
  the board switches to 2028 picks (traded picks included). Until Week 1
  of 2027 is final, it shows "Order TBD" (no `draft_order` rows,
  alphabetical columns), then a projected order from 2027 standings.
  This only works if `LEAGUE_ID` was switched BEFORE the rookie draft.
- Owner changes: `insert_teams()` closes/opens `team_owners` rows on
  every refresh. An offseason change credits all of 2026 to the old
  owner and 2027 onward to the new one.
- ❓ Unverified until it happens: that the new league carries over
  traded future picks (`/traded_picks`), and whether old league ids keep
  returning data. Check the Draft Picks board against Sleeper's after the
  switch.

**Schema changes** from now on: a new numbered script in `migrations/`
(copy `001`'s pattern: one transaction, row-count check, idempotent).
Test it on a copy of a Render backup, push the code, then run it in the
Render Shell right after the deploy goes live.

---

## Pre-Release Checklist

**Before switching from `TEST_LEAGUE_ID` to the real `LEAGUE_ID`** (in
`sleeper.py`, and anywhere it's passed into `database.py`'s insert
functions): delete the database file and re-run `database.py` (via its
`create_tables()`/insert functions) to rebuild it fresh from the real
league's data. **Do this in both places** — they're separate files:

- **Locally:** `dynasty.db` in the project folder.
- **On Render:** `/var/data/dynasty.db` on the persistent disk, via the
  service's Shell tab. Local and production are two independent files —
  fixing one doesn't touch the other.

**NO LONGER TRUE as of 2026-12-15, do not delete the DB anymore:**
`start_sit` holds weekly snapshots of running PF/Max PF totals that
Sleeper doesn't keep, so it can't be regenerated. Render's
`/var/data/dynasty.db` is the master copy. Schema changes are now
migrations (copy rows into the new table shape), never a wipe. Back up
first. The multi-season + ownership plan (Obsidian, logged 2026-12-15)
replaces this checklist for the 2027 rollover. Original reasoning,
kept for history:

**Why:** the database is fully regenerable from the Sleeper API — nothing
in it is hand-entered. Its tables (other than `page_visits`) are keyed by
`roster_id`, which Sleeper only guarantees is unique *within one league*,
not globally. Test league and real league data happening to share
`roster_id` numbers means old test rows would mostly get silently
overwritten by `INSERT OR REPLACE` when pointed at the real league, but
if the team counts ever differ, leftover test-league rows could stick
around unnoticed — and since `database.py` never turns on SQLite's
`PRAGMA foreign_keys`, that wouldn't even error, just silently display
wrong data joined against the wrong team. Deleting the file and
rebuilding removes that risk entirely rather than relying on it working
out.

Deleting the whole file also wipes `page_visits` (traffic history),
even though that table has nothing to do with `roster_id` or league
data — decided 2026-08-23 that's an acceptable, low-stakes trade-off for
the simplicity of one clean wipe-and-rebuild step, rather than writing a
more surgical "delete these tables, keep that one" script.

```bash
# Locally:
rm dynasty.db          # or delete it manually in the file explorer
python database.py     # rebuilds all tables fresh, from LEAGUE_ID's data

# On Render, via the service's Shell tab:
rm /var/data/dynasty.db
python database.py
```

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
