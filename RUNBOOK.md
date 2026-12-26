# Season Rollover Runbook (2026 -> 2027, and every year after)

**When:** after the championship week is final and the commissioner
has renewed the league in Sleeper. Switch soon after that, and
before the rookie draft.

Sleeper renews the league after the championship as a NEW league with a
new `league_id` (its `previous_league_id` points back at the old one).
The dashboard keeps every season in the same tables, keyed by `season`,
so rolling over is just pointing `LEAGUE_ID` at the new league. **Never
delete `dynasty.db`** (`start_sit` can't be rebuilt from Sleeper).

**The league MUST be renewed, not recreated.** The commissioner uses
Sleeper's "Renew League" once the season is over. A brand-new league
has no `previous_league_id`, so the dashboard can't find last season's
results: the upcoming draft order would never be built, and pick trades
wouldn't carry over.

**Switch soon after the renewal**, not just "before the rookie draft".
From the renewal on, pick trades happen in the new league, and the
Draft Picks board can't see them until `LEAGUE_ID` points there.

## Part 1: In Sleeper (commissioner)

The order matters: finish the season, renew, switch the dashboard
(Part 2) right away, then set up the offseason and the rookie draft.
Items marked ❓ come from Sleeper community posts and haven't been
checked in this league yet: confirm them in Sleeper the first time and
then drop the ❓.

**A. Before renewing**
- Championship week (Week 17) is final, and the dashboard's home page
  shows the champion and runner-up.
- Pay out per the bylaws (1st, 2nd, season high, weekly highs, survivor).
  The home page payout tiles show who won what.
- Confirm who is coming back for next season (and find replacements
  for anyone leaving) before renewing.
- Finish any trades or moves that should count for the old season.
  ❓ Renewing reportedly locks the old season's league, and moves made
  between the championship and the renewal may not carry over.

**B. Renew**
- Use Sleeper's **Renew League** in the commissioner's league settings.
  Renew, never create a new league (see above).
- Then go straight to **Part 2** below so the dashboard follows the new
  league before any pick trades happen.

**C. Rookie draft setup (bylaws: Rookie Draft, Compensatory Picks)**
- Format: 5 rounds, **linear** (not snake).
- Draft order: copy it from the dashboard's Draft Picks board once every
  slot is final (no "Projected" badge). It already applies the bylaws:
  1.01-1.06 = non-playoff teams by record (ties: lower Max PF picks
  first), 1.07-1.12 by playoff finish.
- Traded picks: ❓ Sleeper should move them to their new owners by
  itself. Check every gold (traded) tile on the Draft Picks board
  against Sleeper's draft board before draft day.
- Comp pick 1.13 (start/sit % leader, shown on the board's Comp
  column): the commissioner adds it manually during the draft. Sleeper
  has no comp pick feature; its workaround
  (support.sleeper.com, "How to add compensatory picks"):
  1. Before the draft, add one extra round (5 -> 6) in the league's
     general settings (supplemental draft rounds).
  2. During the draft, pause after 1.12, go to the bottom of the draft
     board, assign a pick to the comp pick team, then resume.
  3. After the draft, set the rounds back to 5.
  - ❓ Not tested yet: does that team pick right after 1.12, or only at
    the end of the draft? A throwaway test league didn't work (2026-12-26).
    To find out before draft day: ask Sleeper support, or try steps 1-2
    on the real draft board while it's still pre-draft and undo them
    (never press start).
  - While the extra round exists, the dashboard's Draft Picks board
    shows a 6th round too (it reads the league's round count). Harmless.
  - Fallback if the pick only lands at the end: pause after 1.12, the
    comp pick team announces its player, and the actual selection is
    made in the extra-round slot. A league process call, not a site one.
- Set the draft date, time, and pick timer, and tell the league.

**D. Offseason settings (re-check after every renewal)**
- ❓ Waivers: regular-season waiver rules don't run the offseason.
  Choose an offseason waiver type in Sleeper's settings:
  - FA (first come, first served)
  - Waivers (processed daily)
  - Waivers, then FA
  - Locked (no adds at all)
- ❓ **Allow moves pre-draft**: turn this on if teams should be able to
  trade and add players before the rookie draft.
- FAAB: check every team is back to the $200 budget for the new season
  (bylaws: $200 per season). ❓ Not yet confirmed whether renewing resets it.
- Bylaws Doc: update the dates (rookie draft, buy-in due date,
  "Last Updated") and add a Change Log line for any rule changes.
  Then ask Claude Code to re-sync `BYLAWS.md`.
- Collect buy-ins for the new season.

## Part 2: Switch the dashboard

**Before switching:**
1. Wait until the commissioner has renewed the league, and the old
   season is fully over (championship week final, old league status
   `complete`), and at least one hourly refresh has run after that, so
   `standings`, `start_sit`, `team_seasons`, `draft_order` and
   `season_results` hold final values for the old season.
2. Back up Render's DB (Render Shell):
   `python -c "import sqlite3; c = sqlite3.connect('/var/data/dynasty.db'); c.execute(\"VACUUM INTO '/var/data/dynasty-backup-pre2027.db'\"); c.close(); print('ok')"`
   then download it (PowerShell, from the project folder):
   `scp -s srv-da5gm5bncjis738sdsr0@ssh.virginia.render.com:/var/data/dynasty-backup-pre2027.db backups/`
   (if the first connect says "is unavailable", retry after ~20 seconds)
   Then run the check script on the backup and keep the output, as the
   "before" numbers to compare against in step 6:
   `python scripts/rollover_check.py backups/dynasty-backup-pre2027.db`
   It must already show the 2026 champion in `season_results`. If it
   doesn't, the title game isn't final yet or no refresh has run since:
   wait. (If you switch anyway, the next refresh still finds the 2026
   champion through `previous_league_id`.)

**Switch:**
3. Find the new league_id (the number in the Sleeper league URL) and
   open `https://api.sleeper.app/v1/league/<new id>` in a browser. It
   must show `"season": "2027"` and `"previous_league_id":` the old
   `LEAGUE_ID`. **If previous_league_id is null, STOP**: the league was
   recreated instead of renewed (see above). Sort that out in Sleeper
   before switching.
4. In `sleeper.py`, set `LEAGUE_ID` to the new id (the old one stays
   recorded in the `leagues` table). `analysis/draft_odds.py` follows
   automatically, it imports `LEAGUE_ID`.
5. Commit and push. Render redeploys and its startup refresh runs
   against the new league.

**Check:**
6. Once the deploy is live, in the Render Shell:
   `python scripts/rollover_check.py /var/data/dynasty.db`
   (read-only; works on a downloaded copy too). Expect:
   - `leagues`: 2 rows, 2027's `previous_league_id` = the 2026 id.
   - `league_status`: `current_season` = 2027.
   - Every 2026 row count, game count and the 2026 `season_results` row
     identical to the "before" output from step 2. (For scale: through
     Week 16, 2026 had 192 rows in `weekly_scores` and `start_sit`, 94
     games, 92 FAAB claims. Week 17 adds 12 rows to each.)
   - Traded future picks: "every old trade carried over". If it lists
     MISSING picks, check them against Sleeper's draft board before the
     rookie draft (the dashboard shows whatever the new league says).
7. Live site: home page shows the 2027 pre-season state (0-0 standings,
   everyone alive in survivor; 2026 data is still in the DB, just
   filtered out). Draft Picks still shows the 2027 board in the same
   order as before the switch, and 1.13 comes from 2026 start/sit %.
8. Optional, for local testing: copy the downloaded backup over your
   local `dynasty.db` (`copy backups\dynasty-backup-pre2027.db dynasty.db`),
   then run `python database.py` so it refreshes from the new league.

**If something looks wrong:**
- To undo the switch: `git revert` the `LEAGUE_ID` commit and push. The
  dashboard goes back to showing 2026. Any 2027 rows already written are
  harmless (they're in their own season) and get reused after the next
  switch.
- Only if 2026 data itself was damaged, restore the backup (Render
  Shell). SQLite's backup API copies it safely even while the app is
  running, like `RESTORE DATABASE` (copying the file over a live one
  could corrupt it):
  `python -c "import sqlite3; s = sqlite3.connect('/var/data/dynasty-backup-pre2027.db'); d = sqlite3.connect('/var/data/dynasty.db'); s.backup(d); d.close(); s.close(); print('restored')"`
  Then revert `LEAGUE_ID` too, or the next hourly refresh will write
  2027 rows again.

**What handles itself (no action needed):**
- Draft order: while the 2027 rookie draft isn't done, `insert_draft_order()`
  orders it from the PREVIOUS league's results, and never touches an
  order once every slot is final.
- Board rollover: once the 2027 rookie draft is `complete` in Sleeper,
  the board switches to 2028 picks (traded picks included). Until Week 1
  of 2027 is final, it shows "Order TBD" (no `draft_order` rows,
  alphabetical columns), then a projected order from 2027 standings.
- Owner changes: `insert_teams()` closes/opens `team_owners` rows on
  every refresh. An offseason change credits all of 2026 to the old
  owner and 2027 onward to the new one.
- ❓ Unverified until it happens: whether old league ids keep returning
  data. Nothing reads the old league after the switch except the draft
  order (only until it's final) and `rollover_check.py`.

**Schema changes** from now on: a new numbered script in `migrations/`
(copy `001`'s pattern: one transaction, row-count check, idempotent).
Test it on a copy of a Render backup, push the code, then run it in the
Render Shell right after the deploy goes live.
