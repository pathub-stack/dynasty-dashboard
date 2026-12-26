"""Migration 002: key faab_transactions on player_id instead of the
player's name.

The old key was (transaction_id, player NAME). When Sleeper renamed a
player ("Efton Chism" -> "Efton Chism III"), the next refresh saw a
"new" key for the same claim and inserted a second row, so the FAAB card
counted that bid twice. Keying on Sleeper's player_id (which never
changes) fixes it, and the duplicate rows collapse into one.

Run it against a COPY first, never the real file:
    copy backups\\dynasty-render-2026-12-26.db backups\\test-migration.db
    python migrations/002_faab_player_id.py backups/test-migration.db

Needs migration 001 first (reads the `leagues` table). Calls Sleeper's
public /transactions/{week} endpoint (read-only) to find each claim's
player_id, BEFORE touching the database, so a Sleeper outage just stops
the script with nothing changed. Uses only Python's standard library
(urllib instead of requests) so it runs with any Python, venv or not.

All-or-nothing, and safe to run twice (skips if player_id already exists).
"""

import json
import sqlite3
import sys
import urllib.request

if len(sys.argv) != 2:
    sys.exit("usage: python migrations/002_faab_player_id.py <path-to-db>")
db_path = sys.argv[1]

conn = sqlite3.connect(db_path, isolation_level=None)
cur = conn.cursor()

columns = [row[1] for row in cur.execute("PRAGMA table_info(faab_transactions)")]
if "player_id" in columns:
    print("faab_transactions already has player_id, nothing to do")
    sys.exit(0)

# ---------------------------------------------------------------------------
# Step 1: look up each claim's player_id from Sleeper (no DB writes yet)
# ---------------------------------------------------------------------------
# One API call per (league, week) that has FAAB rows. adds_by_txn ends up
# as {transaction_id: {player_id: roster_id}}, Sleeper's own "adds" field.
adds_by_txn = {}
league_weeks = cur.execute("""
    SELECT DISTINCT l.league_id, f.week
    FROM faab_transactions f
    JOIN leagues l ON l.season = f.season
""").fetchall()
for league_id, week in league_weeks:
    url = f"https://api.sleeper.app/v1/league/{league_id}/transactions/{week}"
    with urllib.request.urlopen(url, timeout=30) as response:
        for txn in json.load(response):
            adds_by_txn[txn["transaction_id"]] = txn.get("adds") or {}
print(f"fetched {len(league_weeks)} weeks of transactions from Sleeper")

# Match every existing row to a player_id: the player this claim added to
# this row's roster. A waiver claim adds one player, so exactly one match
# is expected. Anything else stops the migration rather than guessing.
#
# ORDER BY rowid DESC = newest row first, so when two rows are the same
# claim, the one kept below (INSERT OR IGNORE keeps the first) has the
# newest spelling of the name. The next refresh rewrites names anyway.
rows = cur.execute("""
    SELECT season, transaction_id, player, roster_id, week, amount_spent
    FROM faab_transactions
    ORDER BY rowid DESC
""").fetchall()

matched = []
for season, txn_id, player, roster_id, week, amount in rows:
    adds = adds_by_txn.get(txn_id)
    if adds is None:
        sys.exit(f"transaction {txn_id} ({player}) not found in Sleeper, stopping, nothing changed")
    candidates = [pid for pid, rid in adds.items() if rid == roster_id]
    if len(candidates) != 1:
        sys.exit(f"transaction {txn_id} ({player}) matched {candidates}, stopping, nothing changed")
    matched.append((season, txn_id, candidates[0], player, roster_id, week, amount))

# What the table SHOULD hold afterward: one row per (claim, player).
expected = {(m[1], m[2]) for m in matched}
duplicates = len(matched) - len(expected)
print(f"{len(matched)} rows -> {len(expected)} claims ({duplicates} duplicate rows to drop)")

# ---------------------------------------------------------------------------
# Step 2: rebuild the table with the new key (same pattern as migration 001)
# ---------------------------------------------------------------------------
cur.execute("BEGIN")
try:
    cur.execute("""
        CREATE TABLE faab_transactions_new (
            season INTEGER NOT NULL,
            transaction_id TEXT,
            player_id TEXT NOT NULL,
            player TEXT,
            roster_id INTEGER,
            week INTEGER,
            amount_spent INTEGER,
            PRIMARY KEY (transaction_id, player_id),
            FOREIGN KEY (roster_id) REFERENCES teams(roster_id)
        )
    """)
    # executemany = run the same INSERT once per tuple in the list, like
    # INSERT ... SELECT from a table variable. OR IGNORE drops the older
    # duplicate of a renamed player's claim (the newer one went in first).
    cur.executemany(
        """
        INSERT OR IGNORE INTO faab_transactions_new
            (season, transaction_id, player_id, player, roster_id, week, amount_spent)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        matched,
    )
    cur.execute("DROP TABLE faab_transactions")
    cur.execute("ALTER TABLE faab_transactions_new RENAME TO faab_transactions")

    after = cur.execute("SELECT COUNT(*) FROM faab_transactions").fetchone()[0]
    print(f"after: {after} rows")
    if after != len(expected):
        raise RuntimeError(f"expected {len(expected)} rows, got {after}, rolling back")

    cur.execute("COMMIT")
    print("migration committed")
except Exception:
    cur.execute("ROLLBACK")
    print("migration rolled back, nothing changed")
    raise
finally:
    conn.close()
