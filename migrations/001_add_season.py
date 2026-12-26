"""Migration 001: add `season` to every table that's keyed by week or by
roster_id alone, so 2027 data can sit next to 2026 instead of overwriting it.

Run it against a COPY first, never the real file:
    copy backups\\dynasty-render-2026-12-26.db backups\\test-migration.db
    python migrations/001_add_season.py backups/test-migration.db

It's all-or-nothing: if any statement fails, nothing is changed.

It's also safe to run twice (idempotent): every step checks whether it
was already done first. That matters on Render, where the new app code
starts (and its create_tables() makes an empty `leagues` table) before
there's a chance to run this in the Shell.

Why rebuild tables instead of ALTER TABLE?
SQLite's ALTER TABLE can ADD COLUMN, but it can't change a primary key.
In SQL Server you'd drop the PK constraint and add a new one. SQLite has
no way to do that, so the standard approach is: create the new table
shape, copy the rows in, drop the old one, rename the new one.
"""

import sqlite3
import sys

SEASON = 2026  # every existing row is from the league's first season

if len(sys.argv) != 2:
    sys.exit("usage: python migrations/001_add_season.py <path-to-db>")
db_path = sys.argv[1]

# isolation_level=None turns off Python's automatic transaction handling,
# so the explicit BEGIN / COMMIT below control everything. Without it,
# Python's sqlite3 module decides on its own when transactions start, and
# a CREATE TABLE might not be part of the same all-or-nothing unit as the
# INSERTs. It's like SET IMPLICIT_TRANSACTIONS OFF plus your own
# BEGIN TRAN / COMMIT TRAN.
conn = sqlite3.connect(db_path, isolation_level=None)
cur = conn.cursor()


def row_count(table):
    return cur.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def has_column(table, column):
    """True if <table> already has <column>. PRAGMA table_info is SQLite's
    version of querying INFORMATION_SCHEMA.COLUMNS; row[1] is the name."""
    return any(row[1] == column for row in cur.execute(f"PRAGMA table_info({table})"))


# Row counts BEFORE, to compare against at the end.
TABLES = ["weekly_scores", "start_sit", "standings", "survivor_status", "faab_transactions"]
before = {t: row_count(t) for t in TABLES}
print("before:", before)

cur.execute("BEGIN")
try:
    # -----------------------------------------------------------------------
    # Step 1: the `leagues` table
    # -----------------------------------------------------------------------
    # One row per season. Sleeper makes a new league_id every year, and
    # previous_league_id chains them together (NULL for 2026, the first
    # season). The id is copied in rather than imported from sleeper.py:
    # a migration is a frozen snapshot, it shouldn't change meaning if
    # sleeper.py's LEAGUE_ID gets updated for 2027.
    # IF NOT EXISTS / OR IGNORE: the new create_tables() may have already
    # made an empty leagues table, see the docstring.
    cur.execute("""
        CREATE TABLE IF NOT EXISTS leagues (
            season INTEGER PRIMARY KEY,
            league_id TEXT NOT NULL,
            previous_league_id TEXT
        )
    """)
    cur.execute(
        "INSERT OR IGNORE INTO leagues (season, league_id, previous_league_id) VALUES (?, ?, NULL)",
        (SEASON, "1364983086189649920"),
    )

    # league_status is a single row ("what's true right now"), so it just
    # needs a new column, not a new key. ADD COLUMN is the one kind of
    # ALTER TABLE SQLite handles fine, no rebuild needed.
    if not has_column("league_status", "current_season"):
        cur.execute("ALTER TABLE league_status ADD COLUMN current_season INTEGER")
        cur.execute("UPDATE league_status SET current_season = ?", (SEASON,))

    # -----------------------------------------------------------------------
    # Steps 2-3: rebuild each table with `season` added
    # -----------------------------------------------------------------------
    def rebuild(table, columns, create_body):
        """Create <table>_new, copy every row in tagged with SEASON, drop
        the old table, rename the new one into its place.

        columns:     the existing columns, in order (season gets added in front)
        create_body: everything inside CREATE TABLE ( ... ) for the new shape

        Like a stored procedure taking a table name: same four statements
        for every table, only the names and shape change.
        """
        if has_column(table, "season"):
            print(f"{table}: already has season, skipping")
            return
        col_list = ", ".join(columns)
        cur.execute(f"CREATE TABLE {table}_new ({create_body})")
        # SELECT ? puts the same constant (2026) on every row, like
        # SELECT 2026, roster_id, ... in SQL Server. (SEASON,) has a
        # trailing comma because execute() wants a tuple, and (SEASON)
        # without it is just the number 2026 in parentheses.
        cur.execute(
            f"INSERT INTO {table}_new (season, {col_list}) SELECT ?, {col_list} FROM {table}",
            (SEASON,),
        )
        cur.execute(f"DROP TABLE {table}")
        cur.execute(f"ALTER TABLE {table}_new RENAME TO {table}")

    rebuild("weekly_scores", ["roster_id", "week", "points"], """
        season INTEGER NOT NULL,
        roster_id INTEGER,
        week INTEGER,
        points REAL,
        PRIMARY KEY (season, roster_id, week),
        FOREIGN KEY (roster_id) REFERENCES teams(roster_id)
    """)

    rebuild("start_sit", ["roster_id", "week", "pf", "max_pf", "percentage"], """
        season INTEGER NOT NULL,
        roster_id INTEGER,
        week INTEGER,
        pf REAL,
        max_pf REAL,
        percentage REAL,
        PRIMARY KEY (season, roster_id, week),
        FOREIGN KEY (roster_id) REFERENCES teams(roster_id)
    """)

    rebuild("standings", ["roster_id", "wins", "losses", "pf", "max_pf", "rank"], """
        season INTEGER NOT NULL,
        roster_id INTEGER,
        wins INTEGER,
        losses INTEGER,
        pf REAL,
        max_pf REAL,
        rank INTEGER,
        PRIMARY KEY (season, roster_id),
        FOREIGN KEY (roster_id) REFERENCES teams(roster_id)
    """)

    # Used to be an inline "roster_id INTEGER PRIMARY KEY". A composite key
    # has to go on its own PRIMARY KEY (...) line.
    rebuild("survivor_status", ["roster_id", "week_eliminated"], """
        season INTEGER NOT NULL,
        roster_id INTEGER,
        week_eliminated INTEGER,
        PRIMARY KEY (season, roster_id),
        FOREIGN KEY (roster_id) REFERENCES teams(roster_id)
    """)

    # Gets a season column, but the key stays (transaction_id, player):
    # Sleeper's transaction_id is already unique across seasons.
    rebuild("faab_transactions", ["transaction_id", "player", "roster_id", "week", "amount_spent"], """
        season INTEGER NOT NULL,
        transaction_id TEXT,
        player TEXT,
        roster_id INTEGER,
        week INTEGER,
        amount_spent INTEGER,
        PRIMARY KEY (transaction_id, player),
        FOREIGN KEY (roster_id) REFERENCES teams(roster_id)
    """)

    # draft_order / draft_picks are untouched: they already have a season
    # column (the DRAFT's season, which is a different thing).

    # -----------------------------------------------------------------------
    # Step 4: check that no rows were lost, before committing
    # -----------------------------------------------------------------------
    after = {t: row_count(t) for t in TABLES}
    print("after: ", after)
    if after != before:
        raise RuntimeError("row counts changed, rolling back")

    cur.execute("COMMIT")
    print("migration committed")
except Exception:
    cur.execute("ROLLBACK")
    print("migration rolled back, nothing changed")
    raise
finally:
    conn.close()
