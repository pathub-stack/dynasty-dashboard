"""After a season rollover, print everything the runbook asks to check.

Run on Render (Shell tab):
    python scripts/rollover_check.py /var/data/dynasty.db
or locally on a downloaded copy:
    python scripts/rollover_check.py backups/<file>.db

Read-only: never writes to the database. Only standard library (sqlite3,
urllib), so it runs with any Python. Also calls Sleeper's public
/traded_picks endpoint for the newest league and the one before it.
"""

import json
import sqlite3
import sys
import urllib.request

if len(sys.argv) != 2:
    sys.exit("usage: python scripts/rollover_check.py <path-to-db>")

# mode=ro opens the file read-only, so this script can't change anything
# even by accident. Like connecting with a db_datareader login.
conn = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)


def show(title, sql):
    print(f"\n-- {title}")
    try:
        for row in conn.execute(sql):
            print("  ", row)
    except sqlite3.OperationalError as error:  # e.g. a table no refresh has created yet
        print("   ", error)


show("leagues (expect one row per season, newest pointing at the one before)",
     "SELECT season, league_id, previous_league_id FROM leagues ORDER BY season")
show("league_status (current_season should be the new season)",
     "SELECT current_week, current_season FROM league_status")
for table in ["weekly_scores", "start_sit", "standings", "survivor_status", "faab_transactions"]:
    show(f"{table} rows per season (old seasons must keep their counts)",
         f"SELECT season, COUNT(*) FROM {table} GROUP BY season ORDER BY season")
show("team_seasons rows per season (old season = final team names)",
     "SELECT season, COUNT(*) FROM team_seasons GROUP BY season ORDER BY season")
show("season_results (the old season's champion / runner-up / 3rd place must be here)",
     "SELECT * FROM season_results ORDER BY season")
show("weekly_scores games per season (matchup_id filled = who played whom is known)",
     "SELECT season, COUNT(DISTINCT week * 100 + matchup_id), SUM(matchup_id IS NULL) FROM weekly_scores GROUP BY season")
show("draft_order per draft season (slots, how many still projected)",
     "SELECT season, COUNT(*), SUM(projected) FROM draft_order GROUP BY season ORDER BY season")
show("ownership changes so far (rows with an end_key)",
     "SELECT roster_id, user_id, start_key, end_key FROM team_owners WHERE end_key IS NOT NULL")

# ---- Did traded future picks carry over to the new league? ----
# Compare /traded_picks for the newest league and its previous league,
# counting only picks for seasons after the old league's season (picks
# already used in an old draft don't need to carry over).
leagues = conn.execute("SELECT season, league_id FROM leagues ORDER BY season DESC LIMIT 2").fetchall()
if len(leagues) < 2:
    print("\n-- traded picks: only one season in `leagues`, nothing to compare yet")
else:
    (new_season, new_id), (old_season, old_id) = leagues

    def future_picks(league_id):
        url = f"https://api.sleeper.app/v1/league/{league_id}/traded_picks"
        with urllib.request.urlopen(url, timeout=30) as response:
            picks = json.load(response) or []
        return {(int(p["season"]), p["round"], p["roster_id"], p["owner_id"])
                for p in picks if int(p["season"]) > old_season}

    try:
        old_picks = future_picks(old_id)
    except Exception as error:  # the old league may stop answering someday
        old_picks = None
        print(f"\n-- traded picks: old league {old_id} didn't answer ({error})")
    new_picks = future_picks(new_id)

    print(f"\n-- traded future picks: {old_season} league {len(old_picks) if old_picks is not None else '?'}, "
          f"{new_season} league {len(new_picks)}")
    if old_picks is not None:
        missing = old_picks - new_picks
        print("   every old trade carried over" if not missing else
              f"   MISSING in the new league (season, round, original roster, owner): {sorted(missing)}")
        print("   (the new league can have MORE, from trades made after the renewal)")
