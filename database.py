# Database setup and write functions live here.
# app.py will eventually read FROM this database instead of calling the
# Sleeper API directly -- database.py is what fills it in the first place.

import logging
import os
import sqlite3

import requests

from sleeper import (
    get_league_users,
    get_league_rosters,
    get_league_info,
    get_league_matchups,
    get_league_transactions,
    get_player_names,
    LEAGUE_ID,
)
from calculations import (
    get_survivor_results,
    get_start_sit_percentages,
    get_effective_current_week,
    get_standings,
    get_pick_ownership,
    get_target_draft_season,
    get_draft_order,
)


# Locally this is just "dynasty.db" in the project folder. On Render,
# DB_PATH points at the persistent disk's mount path instead -- the
# container's own filesystem gets thrown away on every redeploy, so
# dynasty.db has to live somewhere that survives that. os.environ.get()
# with a default is the same idea as an optional stored proc parameter:
# no DB_PATH set (local dev) -> falls back to "dynasty.db".
DB_NAME = os.environ.get("DB_PATH", "dynasty.db")

# Configured here since database.py is the entry point for every data
# refresh (run manually today, on a schedule eventually). No filename --
# the default handler writes to stderr, which Render.com captures as
# platform logs on its own, no external logging service needed for v1.
logging.basicConfig(level=logging.ERROR, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def get_connection():
    """Open a connection to the SQLite database file.

    SQLite is just a single file on disk (dynasty.db) -- there's no server
    to log into like a real SQL Server instance. This connection is our
    "session" against that file, same idea as connecting to a database
    before you can run any queries.
    """
    return sqlite3.connect(DB_NAME)


def create_tables():
    """Create all tables if they don't already exist.

    Safe to run every time the app starts -- IF NOT EXISTS means it's a
    no-op if the tables are already there, instead of erroring out.
    """
    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS teams (
            roster_id INTEGER PRIMARY KEY,
            team_name TEXT,
            owner_name TEXT
        )
    """)

    # One row per season. Sleeper makes a brand-new league_id every year,
    # and previous_league_id links back to last year's (NULL for 2026, the
    # league's first season). Filled by insert_league() on every refresh.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS leagues (
            season INTEGER PRIMARY KEY,
            league_id TEXT NOT NULL,
            previous_league_id TEXT
        )
    """)

    # Every table below that's keyed by week (or by roster_id alone) has
    # `season` at the front of its key, so 2027 Week 1 gets its own rows
    # instead of INSERT OR REPLACE-ing right over 2026 Week 1.
    # NOTE: IF NOT EXISTS never changes a table that's already there, so
    # these shapes only apply to a brand-new database. An existing one
    # gets them from migrations/001_add_season.py.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS weekly_scores (
            season INTEGER NOT NULL,
            roster_id INTEGER,
            week INTEGER,
            points REAL,
            PRIMARY KEY (season, roster_id, week),
            FOREIGN KEY (roster_id) REFERENCES teams(roster_id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS survivor_status (
            season INTEGER NOT NULL,
            roster_id INTEGER,
            week_eliminated INTEGER,
            PRIMARY KEY (season, roster_id),
            FOREIGN KEY (roster_id) REFERENCES teams(roster_id)
        )
    """)

    # season is just a column here, not part of the key: Sleeper's
    # transaction_id is already unique across seasons.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS faab_transactions (
            season INTEGER NOT NULL,
            transaction_id TEXT,
            player TEXT,
            roster_id INTEGER,
            week INTEGER,
            amount_spent INTEGER,
            PRIMARY KEY (transaction_id, player),
            FOREIGN KEY (roster_id) REFERENCES teams(roster_id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS page_visits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            route TEXT,
            visited_at TEXT
        )
    """)

    # Single-row table: id is always 1, so every refresh overwrites that
    # same row instead of accumulating history. This holds "what's true
    # right now" (which week is currently being played), not something
    # that needs a week-by-week history the way weekly_scores does.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS league_status (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            current_week INTEGER,
            current_season INTEGER
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS start_sit (
            season INTEGER NOT NULL,
            roster_id INTEGER,
            week INTEGER,
            pf REAL,
            max_pf REAL,
            percentage REAL,
            PRIMARY KEY (season, roster_id, week),
            FOREIGN KEY (roster_id) REFERENCES teams(roster_id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS standings (
            season INTEGER NOT NULL,
            roster_id INTEGER,
            wins INTEGER,
            losses INTEGER,
            pf REAL,
            max_pf REAL,
            rank INTEGER,
            PRIMARY KEY (season, roster_id),
            FOREIGN KEY (roster_id) REFERENCES teams(roster_id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS draft_picks (
        original_roster_id INTEGER,
        owner_roster_id INTEGER,
        season INTEGER,
        round INTEGER,
        PRIMARY KEY (season, round, original_roster_id)
        )
    """)

    # One row per team per rookie draft: which slot (1-12) that team's
    # ORIGINAL picks land in. (season, roster_id) is the natural key since
    # a team gets exactly one slot per draft, and that slot is the same in
    # every round, so there's no need to repeat it per round the way
    # draft_picks does. Keying on season (not just roster_id) means next
    # year's order gets its own rows instead of overwriting this year's.
    # projected is stored as 0/1 because SQLite has no real BOOLEAN type,
    # same as a BIT column in SQL Server: 1 = still a projection (playoffs
    # not decided yet), 0 = locked in.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS draft_order (
        season INTEGER,
        roster_id INTEGER,
        slot INTEGER,
        projected INTEGER,
        PRIMARY KEY (season, roster_id)
        )
    """)

    # Nothing is actually saved to the file until you commit -- same idea
    # as COMMIT in SQL Server. Everything above happens inside one
    # transaction.
    connection.commit()
    connection.close()


def get_season(league_info):
    """The league's season as an int. Sleeper sends it as a string
    ("2026"), and every table stores it as an INTEGER, so this converts
    in exactly one place. Comparing "2026" to 2026 is never equal, in
    Python or in SQLite, so a missed conversion would quietly match nothing.
    """
    return int(league_info["season"])


def insert_league(league_id):
    """Record which league_id belongs to which season in `leagues`.

    Sleeper gives each season a new league_id, so this is the lookup
    table that ties every season's rows back to the league they came
    from (and, through previous_league_id, to the season before it).

    Wrapped in try/except like insert_teams.
    """
    connection = None
    try:
        league_info = get_league_info(league_id)

        connection = get_connection()
        connection.execute(
            """
            INSERT OR REPLACE INTO leagues (season, league_id, previous_league_id)
            VALUES (?, ?, ?)
            """,
            (get_season(league_info), league_id, league_info.get("previous_league_id")),
        )
        connection.commit()
    except requests.exceptions.RequestException:
        logging.error("insert_league: Sleeper API call failed, skipping this refresh")
        if connection:
            connection.rollback()
    finally:
        if connection:
            connection.close()


def insert_teams(league_id):
    """Pull team + owner info from Sleeper and write it into the teams table.

    Uses INSERT OR REPLACE so this is safe to re-run any time (e.g. once a
    week) -- each roster_id just gets overwritten with fresh data instead
    of erroring because the row already exists. Same idea as a SQL
    MERGE/upsert.

    Wrapped in try/except so a Sleeper API hiccup logs an error and skips
    this refresh instead of crashing whatever called this (a scheduled
    job today, potentially a Flask route later) with an unhandled
    exception -- the table just keeps whatever it already had until the
    next successful refresh.
    """
    connection = None
    try:
        users = get_league_users(league_id)
        rosters = get_league_rosters(league_id)

        # Same "chase the id through a lookup table" pattern as sleeper.py's
        # get_team_names_by_roster(), except we need TWO things off each user
        # (team name AND owner display name), so we build both dicts here
        # instead of reusing that function.
        team_name_by_owner = {}
        owner_name_by_owner = {}
        for user in users:
            owner_name_by_owner[user["user_id"]] = user["display_name"]
            team_name_by_owner[user["user_id"]] = user["metadata"].get(
                "team_name", user["display_name"]
            )

        connection = get_connection()
        cursor = connection.cursor()

        for roster in rosters:
            roster_id = roster["roster_id"]
            owner_id = roster["owner_id"]

            cursor.execute(
                """
                INSERT OR REPLACE INTO teams (roster_id, team_name, owner_name)
                VALUES (?, ?, ?)
                """,
                (roster_id, team_name_by_owner[owner_id], owner_name_by_owner[owner_id]),
            )

        connection.commit()
    except requests.exceptions.RequestException:
        logging.error("insert_teams: Sleeper API call failed, skipping this refresh")
        if connection:
            connection.rollback()
    finally:
        if connection:
            connection.close()


def insert_weekly_scores(league_id):
    """Pull every played week's matchup scores and write them into weekly_scores.

    Sleeper's matchups endpoint is per-week (get_league_matchups needs a
    week number), so unlike insert_teams this has to loop and make one API
    call per week instead of one call total.

    Wrapped in try/except like insert_teams -- if any week's fetch fails
    partway through the loop, rolls back rather than committing a partial
    season (e.g. weeks 1-9 written, week 10 silently missing).
    """
    connection = None
    try:
        league_info = get_league_info(league_id)

        # "leg" is Sleeper's field name for the most recent completed/current
        # week -- same field calculations.py uses for this.
        last_played_week = league_info["settings"]["leg"]
        season = get_season(league_info)

        connection = get_connection()
        cursor = connection.cursor()

        for week in range(1, last_played_week + 1):
            matchups = get_league_matchups(league_id, week)

            for matchup in matchups:
                cursor.execute(
                    """
                    INSERT OR REPLACE INTO weekly_scores (season, roster_id, week, points)
                    VALUES (?, ?, ?, ?)
                    """,
                    (season, matchup["roster_id"], week, matchup["points"]),
                )

        connection.commit()
    except requests.exceptions.RequestException:
        logging.error("insert_weekly_scores: Sleeper API call failed, skipping this refresh")
        if connection:
            connection.rollback()
    finally:
        if connection:
            connection.close()


def insert_league_status(league_id):
    """Pull the league's current week and store it.

    This is the one piece of state Flask needs in order to know "which
    week is still in progress" without calling the Sleeper API itself --
    app.py only ever reads dynasty.db (see its file header comment). Used
    to exclude the in-progress week's partial scores from things like
    Best Single Week until that week is actually decided.

    get_effective_current_week() rather than the raw "leg" setting --
    see its docstring in calculations.py. Keeping this one place in sync
    with the same logic get_survivor_results()/get_season_high_scores()
    use is what keeps the home page's cutoff and the survivor/high-score
    pages' cutoffs from silently drifting apart.

    Wrapped in try/except like insert_teams.
    """
    connection = None
    try:
        league_info = get_league_info(league_id)
        current_week = get_effective_current_week(league_info)

        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute(
            "INSERT OR REPLACE INTO league_status (id, current_week, current_season) VALUES (1, ?, ?)",
            (current_week, get_season(league_info)),
        )

        connection.commit()
    except requests.exceptions.RequestException:
        logging.error("insert_league_status: Sleeper API call failed, skipping this refresh")
        if connection:
            connection.rollback()
    finally:
        if connection:
            connection.close()


def insert_survivor_status(league_id):
    """Run the survivor pot simulation and write each team's status.

    Reuses get_survivor_results() from calculations.py instead of
    re-implementing the elimination/tie logic here -- that logic already
    has a subtle rule (ties eliminate everyone tied, not just one team),
    so it should only exist in one place.

    week_eliminated is left NULL for teams still alive, matching the
    schema comment in the table itself.

    Wrapped in try/except like insert_teams -- get_survivor_results()
    calls several sleeper.py functions internally (league info, matchups
    per week), and any of those failing raises the same
    requests.exceptions.RequestException caught here.
    """
    connection = None
    try:
        eliminations, survivors = get_survivor_results(league_id)
        season = get_season(get_league_info(league_id))

        connection = get_connection()
        cursor = connection.cursor()

        for week, roster_id, _team_name, _points in eliminations:
            cursor.execute(
                """
                INSERT OR REPLACE INTO survivor_status (season, roster_id, week_eliminated)
                VALUES (?, ?, ?)
                """,
                (season, roster_id, week),
            )

        for roster_id, _team_name in survivors:
            cursor.execute(
                """
                INSERT OR REPLACE INTO survivor_status (season, roster_id, week_eliminated)
                VALUES (?, ?, NULL)
                """,
                (season, roster_id),
            )

        connection.commit()
    except requests.exceptions.RequestException:
        logging.error("insert_survivor_status: Sleeper API call failed, skipping this refresh")
        if connection:
            connection.rollback()
    finally:
        if connection:
            connection.close()


def insert_faab_transactions(league_id):
    """Pull every completed waiver claim across the season and write one row
    per player added into faab_transactions.

    Only type == "waiver" AND status == "complete" transactions actually
    represent FAAB spent: free agent pickups cost $0, and a failed waiver
    claim never had its bid deducted. Trades that move FAAB budget between
    rosters are a different shape entirely (budget swapped between teams,
    not spent on a player) and aren't tracked in this table.

    Uses INSERT OR REPLACE keyed on (transaction_id, player) -- same
    "safe to re-run" pattern as every other insert function here, just
    keyed on Sleeper's own transaction_id instead of something we derive,
    since a plain autoincrement id would've made every re-run duplicate
    the whole season's rows instead of overwriting them.

    Wrapped in try/except like insert_weekly_scores -- rolls back rather
    than committing a partial season if any week's transactions (or the
    player name cache) fail to fetch partway through.
    """
    connection = None
    try:
        league_info = get_league_info(league_id)
        last_played_week = league_info["settings"]["leg"]
        season = get_season(league_info)

        player_names = get_player_names()

        connection = get_connection()
        cursor = connection.cursor()

        for week in range(1, last_played_week + 1):
            transactions = get_league_transactions(league_id, week)

            for transaction in transactions:
                if transaction["type"] != "waiver" or transaction["status"] != "complete":
                    continue

                amount_spent = transaction["settings"]["waiver_bid"]

                for player_id, roster_id in transaction["adds"].items():
                    player_name = player_names.get(player_id, "Unknown Player")

                    cursor.execute(
                        """
                        INSERT OR REPLACE INTO faab_transactions
                            (season, transaction_id, player, roster_id, week, amount_spent)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (season, transaction["transaction_id"], player_name, roster_id, week, amount_spent),
                    )

        connection.commit()
    except requests.exceptions.RequestException:
        logging.error("insert_faab_transactions: Sleeper API call failed, skipping this refresh")
        if connection:
            connection.rollback()
    finally:
        if connection:
            connection.close()


def insert_standings(league_id):
    """
    Write each team's current record, PF, max PF and bylaws rank into standings
    """

    connection = None
    try:
        standings = get_standings(league_id)
        season = get_season(get_league_info(league_id))

        connection = get_connection()
        cursor = connection.cursor()

        for rank, (roster_id, _team_name, wins, losses, pf, max_pf) in enumerate(standings, start=1):
            cursor.execute(
                """
                INSERT OR REPLACE INTO standings (season, roster_id, wins, losses, pf, max_pf, rank)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (season, roster_id, wins, losses, pf, max_pf, rank)
            )

        connection.commit()
    except requests.exceptions.RequestException:
        logging.error("insert_standings: Sleeper API call failed, skipping this refresh")
        if connection:
            connection.rollback()
    finally:
        if connection:
            connection.close()


def insert_draft_picks(league_id):
    """
    Write draft pick ownership for target draft season
    """

    connection = None
    try:
        target_season = get_target_draft_season(league_id)
        draft_picks = get_pick_ownership(league_id, target_season)

        connection = get_connection()
        cursor = connection.cursor()

        for season, round, original_roster_id, owner_roster_id in draft_picks:
            cursor.execute(
                """
                INSERT OR REPLACE INTO draft_picks (season, round, original_roster_id, owner_roster_id)
                VALUES (?, ?, ?, ?)
                """,
                (season, round, original_roster_id, owner_roster_id)
            )

        connection.commit()
    except requests.exceptions.RequestException:
        logging.error("insert_draft_picks: Sleeper API call failed, skipping this refresh")
        if connection:
            connection.rollback()
    finally:
        if connection:
            connection.close()


def insert_draft_order(league_id):
    """
    Write each team's draft slot for the target draft season into draft_order

    Same season as insert_draft_picks (get_target_draft_season), so the
    two tables always describe the same upcoming draft and can be JOINed
    on season + roster_id (draft_picks.original_roster_id = draft_order.roster_id).
    get_draft_order() hands back projected as a Python True/False, and
    int() turns that into the 1/0 SQLite actually stores.
    """

    connection = None
    try:
        target_season = get_target_draft_season(league_id)
        draft_order = get_draft_order(league_id)

        connection = get_connection()
        cursor = connection.cursor()

        for roster_id, slot, projected in draft_order:
            cursor.execute(
                """
                INSERT OR REPLACE INTO draft_order (season, roster_id, slot, projected)
                VALUES (?, ?, ?, ?)
                """,
                (target_season, roster_id, slot, int(projected))
            )

        connection.commit()
    except requests.exceptions.RequestException:
        logging.error("insert_draft_order: Sleeper API call failed, skipping this refresh")
        if connection:
            connection.rollback()
    finally:
        if connection:
            connection.close()

def insert_start_sit(league_id):
    """Snapshot each team's season-to-date PF / Max PF / start-sit % and
    write it into start_sit, tagged with the most recently played week.

    Sleeper only exposes PF/Max PF as running season totals, not a
    per-week history, so each call here writes ONE row per team for
    "as of this week." Since start_sit's primary key is (season, roster_id, week),
    re-running this every week (rather than overwriting the same row)
    naturally builds up a real week-by-week history over the season.

    Wrapped in try/except like insert_teams.
    """
    connection = None
    try:
        league_info = get_league_info(league_id)
        current_week = league_info["settings"]["leg"]
        season = get_season(league_info)

        start_sit_results = get_start_sit_percentages(league_id)

        connection = get_connection()
        cursor = connection.cursor()

        for roster_id, _team_name, percentage, pf, max_pf in start_sit_results:
            cursor.execute(
                """
                INSERT OR REPLACE INTO start_sit (season, roster_id, week, pf, max_pf, percentage)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (season, roster_id, current_week, pf, max_pf, percentage),
            )

        connection.commit()
    except requests.exceptions.RequestException:
        logging.error("insert_start_sit: Sleeper API call failed, skipping this refresh")
        if connection:
            connection.rollback()
    finally:
        if connection:
            connection.close()


def refresh_all_data(league_id=LEAGUE_ID):
    """Run every insert_* function once, same order as the manual sanity
    checks in the __main__ block below.

    This is the one function the scheduled refresh (APScheduler, wired up
    in app.py) calls on a timer -- same idea as a SQL Agent job running a
    stored proc on a schedule, except the "job" lives inside the Flask
    process itself instead of a separate scheduler service. Each insert_*
    function already handles its own Sleeper API failures (logs + rolls
    back), so one table failing to refresh doesn't stop the others from
    running.
    """
    create_tables()
    insert_league(league_id)
    insert_teams(league_id)
    insert_league_status(league_id)
    insert_weekly_scores(league_id)
    insert_start_sit(league_id)
    insert_faab_transactions(league_id)
    insert_survivor_status(league_id)
    insert_standings(league_id)
    insert_draft_picks(league_id)
    insert_draft_order(league_id)


if __name__ == "__main__":
    create_tables()
    print(f"Tables created in {DB_NAME}")

    insert_league(LEAGUE_ID)
    print("League inserted")

    insert_teams(LEAGUE_ID)
    print("Teams inserted")

    # Quick sanity check -- read back what actually landed in the table.
    connection = get_connection()
    cursor = connection.cursor()
    cursor.execute("SELECT roster_id, team_name, owner_name FROM teams")
    for row in cursor.fetchall():
        print(row)
    connection.close()

    insert_league_status(LEAGUE_ID)
    print("League status inserted")

    connection = get_connection()
    cursor = connection.cursor()
    cursor.execute("SELECT current_week FROM league_status")
    print(cursor.fetchone())
    connection.close()

    insert_weekly_scores(LEAGUE_ID)
    print("Weekly scores inserted")

    # Sanity check -- just week 1, so the output stays readable.
    connection = get_connection()
    cursor = connection.cursor()
    cursor.execute(
        "SELECT roster_id, week, points FROM weekly_scores WHERE week = 1"
    )
    for row in cursor.fetchall():
        print(row)
    connection.close()

    insert_start_sit(LEAGUE_ID)
    print("Start/sit % inserted")

    connection = get_connection()
    cursor = connection.cursor()
    cursor.execute("""
        SELECT teams.team_name, start_sit.week, start_sit.pf,
               start_sit.max_pf, start_sit.percentage
        FROM start_sit
        JOIN teams ON teams.roster_id = start_sit.roster_id
        ORDER BY start_sit.percentage DESC
    """)
    for row in cursor.fetchall():
        print(row)
    connection.close()

    insert_faab_transactions(LEAGUE_ID)
    print("FAAB transactions inserted")

    connection = get_connection()
    cursor = connection.cursor()
    cursor.execute("""
        SELECT teams.team_name, faab_transactions.week, faab_transactions.player,
               faab_transactions.amount_spent
        FROM faab_transactions
        JOIN teams ON teams.roster_id = faab_transactions.roster_id
        ORDER BY faab_transactions.amount_spent DESC
        LIMIT 10
    """)
    for row in cursor.fetchall():
        print(row)
    connection.close()

    insert_survivor_status(LEAGUE_ID)
    print("Survivor status inserted")

    # Sanity check -- JOIN back to teams so this prints team names instead
    # of raw roster_ids. "week_eliminated IS NULL" as a sort key sorts
    # False (0) before True (1), so eliminated teams show in elimination
    # order and the still-alive survivor(s) print last.
    connection = get_connection()
    cursor = connection.cursor()
    cursor.execute("""
        SELECT teams.team_name, survivor_status.week_eliminated
        FROM survivor_status
        JOIN teams ON teams.roster_id = survivor_status.roster_id
        ORDER BY survivor_status.week_eliminated IS NULL, survivor_status.week_eliminated
    """)
    for row in cursor.fetchall():
        print(row)
    connection.close()

    insert_draft_picks(LEAGUE_ID)
    print("Draft picks inserted")

    # Sanity check -- how many picks each team currently holds. Should
    # total 60 (12 teams x 5 rounds); anyone above 5 traded for extras.
    connection = get_connection()
    cursor = connection.cursor()
    cursor.execute("""
        SELECT teams.team_name, draft_picks.season, COUNT(*) AS picks_owned
        FROM draft_picks
        JOIN teams ON teams.roster_id = draft_picks.owner_roster_id
        GROUP BY teams.team_name, draft_picks.season
        ORDER BY picks_owned DESC
    """)
    for row in cursor.fetchall():
        print(row)
    connection.close()

    insert_draft_order(LEAGUE_ID)
    print("Draft order inserted")

    # Sanity check: should be 12 rows, slots 1-12 with no gaps or
    # repeats. projected = 1 until the playoffs settle slots 7-12.
    connection = get_connection()
    cursor = connection.cursor()
    cursor.execute("""
        SELECT draft_order.season, draft_order.slot, teams.team_name, draft_order.projected
        FROM draft_order
        JOIN teams ON teams.roster_id = draft_order.roster_id
        ORDER BY draft_order.season, draft_order.slot
    """)
    for row in cursor.fetchall():
        print(row)
    connection.close()
