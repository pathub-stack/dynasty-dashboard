"""Save each finished week's full lineups from Sleeper to a local file.

Run from the project root:
    python scripts/backup_lineups.py

dynasty.db only keeps each team's weekly TOTAL. These files keep the
detail rows underneath: who was on each roster, who started, and what
each player scored. Safe to re-run: weeks already saved are skipped.
Run it before switching LEAGUE_ID to a new season (see RUNBOOK.md).
"""

import json
import os
import sys

# sleeper.py lives one folder up, so add the project root to the places
# Python looks for imports.
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

import sleeper  # noqa: E402

LAST_WEEK = 17  # championship week


def find_problems(teams, expected_teams):
    """Return a list of problems with one week's data (empty = all good)."""
    problems = []
    if len({team["roster_id"] for team in teams}) != expected_teams:
        problems.append(f"expected {expected_teams} teams, got {len(teams)}")
    for team in teams:
        # Like checking SUM(detail rows) against the stored total.
        starter_total = sum(team["starters_points"] or [])
        if abs(starter_total - team["points"]) > 0.05:
            problems.append(
                f"roster {team['roster_id']}: starters add up to "
                f"{starter_total:.2f}, team score is {team['points']:.2f}"
            )
    return problems


def main():
    league = sleeper.get_league_info(sleeper.LEAGUE_ID)
    # last_scored_leg = the last week Sleeper has finished scoring, so a
    # week still being played never gets saved half done.
    last_final = min(league["settings"].get("last_scored_leg") or 0, LAST_WEEK)
    folder = os.path.join(PROJECT_ROOT, "backups", f"lineups-{league['season']}")
    os.makedirs(folder, exist_ok=True)

    failed = False
    for week in range(1, last_final + 1):
        path = os.path.join(folder, f"week_{week:02d}.json")
        if os.path.exists(path):
            print(f"Week {week}: already saved")
            continue
        teams = sleeper.get_league_matchups(sleeper.LEAGUE_ID, week)
        problems = find_problems(teams, league["total_rosters"])
        if problems:
            failed = True
            print(f"Week {week}: NOT saved")
            for problem in problems:
                print("   ", problem)
            continue
        with open(path, "w", encoding="utf-8") as f:
            json.dump(teams, f)
        print(f"Week {week}: saved, {len(teams)} teams, starters match team scores")

    print(f"\nFinished weeks: {last_final}. Folder: {folder}")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
