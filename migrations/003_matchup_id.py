"""Migration 003: add matchup_id to weekly_scores and fill it in for every
week already stored.

matchup_id says who played whom: the two rows with the same (season,
week, matchup_id) were opponents. Head-to-head records, win streaks,
blowouts and closest games all need it.

Why now: the hourly refresh would fill matchup_id for the CURRENT season
on its own, but not for past seasons, and once the league renews it's
unverified whether Sleeper keeps answering for the old league id. So
2026 gets backfilled here while the 2026 league definitely still answers.

Run it against a COPY first, never the real file:
    python migrations/003_matchup_id.py backups/test-migration.db

Needs migration 001 (reads `leagues`). Fetches everything from Sleeper
BEFORE touching the database, so a Sleeper outage stops it with nothing
changed. Standard library only. All-or-nothing, safe to run twice.
"""

import json
import sqlite3
import sys
import urllib.request

if len(sys.argv) != 2:
    sys.exit("usage: python migrations/003_matchup_id.py <path-to-db>")

conn = sqlite3.connect(sys.argv[1], isolation_level=None)
cur = conn.cursor()

has_column = any(row[1] == "matchup_id" for row in cur.execute("PRAGMA table_info(weekly_scores)"))
missing = 0 if not has_column else cur.execute(
    "SELECT COUNT(*) FROM weekly_scores WHERE matchup_id IS NULL").fetchone()[0]
if has_column and missing == 0:
    print("weekly_scores.matchup_id already filled in, nothing to do")
    sys.exit(0)

# ---------------------------------------------------------------------------
# Step 1: fetch matchup_ids from Sleeper (no DB writes yet)
# ---------------------------------------------------------------------------
# {(season, roster_id, week): matchup_id}. matchup_id can be None in
# Sleeper itself (a playoff bye, a team outside the bracket) and stays
# NULL here too: that's a real "no game", not missing data.
from_sleeper = {}
season_weeks = cur.execute("""
    SELECT DISTINCT w.season, l.league_id, w.week
    FROM weekly_scores w
    JOIN leagues l ON l.season = w.season
    ORDER BY w.season, w.week
""").fetchall()
for season, league_id, week in season_weeks:
    url = f"https://api.sleeper.app/v1/league/{league_id}/matchups/{week}"
    with urllib.request.urlopen(url, timeout=30) as response:
        for m in json.load(response) or []:
            from_sleeper[(season, m["roster_id"], week)] = m.get("matchup_id")
print(f"fetched {len(season_weeks)} weeks of matchups from Sleeper")

stored = cur.execute("SELECT season, roster_id, week FROM weekly_scores").fetchall()
not_found = [key for key in stored if key not in from_sleeper]
if not_found:
    sys.exit(f"{len(not_found)} stored rows have no Sleeper matchup, e.g. {not_found[:3]}. "
             "Stopping, nothing changed.")

# ---------------------------------------------------------------------------
# Step 2: add the column and fill it, in one transaction
# ---------------------------------------------------------------------------
cur.execute("BEGIN")
try:
    if not has_column:
        # ADD COLUMN is fine here: no key change, so no table rebuild needed.
        cur.execute("ALTER TABLE weekly_scores ADD COLUMN matchup_id INTEGER")

    # executemany runs the UPDATE once per tuple, like an UPDATE ... FROM
    # joined to a temp table of (season, roster_id, week, matchup_id).
    cur.executemany(
        "UPDATE weekly_scores SET matchup_id = ? WHERE season = ? AND roster_id = ? AND week = ?",
        [(from_sleeper[key], *key) for key in stored],
    )

    # Every game must have exactly 2 teams. A matchup_id with 1 or 3 rows
    # means something got matched wrong.
    bad_games = cur.execute("""
        SELECT season, week, matchup_id, COUNT(*) FROM weekly_scores
        WHERE matchup_id IS NOT NULL
        GROUP BY season, week, matchup_id
        HAVING COUNT(*) != 2
    """).fetchall()
    if bad_games:
        raise RuntimeError(f"games without exactly 2 teams: {bad_games[:5]}, rolling back")

    games, no_game = cur.execute("""
        SELECT COUNT(DISTINCT season * 10000 + week * 100 + matchup_id),
               SUM(matchup_id IS NULL)
        FROM weekly_scores
    """).fetchone()
    print(f"{len(stored)} rows: {games} games, {no_game} team-weeks with no game (byes / outside the bracket)")

    cur.execute("COMMIT")
    print("migration committed")
except Exception:
    cur.execute("ROLLBACK")
    print("migration rolled back, nothing changed")
    raise
finally:
    conn.close()
