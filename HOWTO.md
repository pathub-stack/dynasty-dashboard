# How To: running the dashboard yourself

The everyday jobs, as numbered steps. For the once-a-year season switch
and draft day, use `RUNBOOK.md` instead (job 10).

Where things are:
- **Live site:** https://dynasty-dashboard-ijio.onrender.com
- **Render dashboard:** dashboard.render.com → the `dynasty-dashboard` service.
  It has tabs for **Logs** (what the app printed), **Shell** (a terminal on
  the server) and **Manual Deploy**.
- **Code:** `C:\Users\patri\Desktop\Folders\code-projects\dynasty-dashboard`,
  on GitHub as `pathub-stack/dynasty-dashboard`. Pushing to `main` deploys
  automatically, usually live within 1-3 minutes.
- **The real data** is Render's database, `/var/data/dynasty.db`. Your local
  `dynasty.db` is only a practice copy.

---

## 1. Check the site is healthy (2 minutes)
1. Open the live site and click through: home, Scoreboard, Survivor,
   Start/Sit, Draft Picks. Every page should load.
2. During the season, the scoreboard's week should match the NFL week.
3. If the numbers look stuck, open Render → **Logs** and search for:
   - `skipping this refresh`: a call to Sleeper failed (e.g.
     `insert_teams: Sleeper API call failed, skipping this refresh`).
     A one-off Sleeper hiccup fixes itself on the next hourly run.
   - `Traceback` (or `raised an exception`): the refresh code itself
     crashed, e.g. a database column missing after a deploy.
   - The same error every hour = something is really broken. See job 9.

## 2. Run the site on your own computer
In VS Code's terminal (``Ctrl+` ``), from the project folder:
1. `.\venv\Scripts\activate` (you should see `(venv)`)
2. Optional, to get fresh data into your local copy: `python database.py`
3. `python app.py`
4. Open http://127.0.0.1:5000. `Ctrl+C` in the terminal stops it.

## 3. Change a number or some text on the site
Example: a payout amount on the home page.
1. `Ctrl+Shift+F` in VS Code and search for the text you see on the page
   (e.g. `$1,005`). Page text lives in `templates/*.html`.
2. Change it, save.
3. Check it locally (job 2), then publish it (job 4).
- Rule numbers that the code calculates with (like
  `REGULAR_SEASON_END_WEEK = 14` in `app.py`) are constants near the top
  of `app.py` / `calculations.py`. Change those only if you understand what
  uses them (search the name with `Ctrl+Shift+F`).

## 4. Publish a change (the git loop)
1. `git status`: shows what you changed. Make sure it's only what you meant.
2. `git diff`: shows the exact lines (`q` to exit).
3. `git add <file>` (or `git add -A` for everything shown in status)
4. `git commit -m "Short description of the change"`
5. `git push`
6. Wait 1-3 minutes, then check the live site (job 1).

## 5. Undo a change that broke the site
1. `git log --oneline -5` to find the bad commit's id (e.g. `0aadf67`).
2. `git revert <id>`: makes a NEW commit that undoes it (history stays
   intact, like a compensating transaction instead of deleting rows).
   Save and close the message editor if one opens.
3. `git push`. Render deploys the undo in a few minutes.

## 6. Sync BYLAWS.md after changing the bylaws Doc
The Google Doc is the official version; `BYLAWS.md` is a copy (mostly so
Claude can read the rules).
1. Make the same edit in `BYLAWS.md`.
2. Update the date in its top note ("Synced from the Doc on ...").
3. If the change affects anything the site shows (payouts, weeks, draft
   order), search for it (job 3) and change the site too.
4. Publish (job 4).

## 7. Refresh the data right now (instead of waiting for the hourly run)
Render → **Shell**:
```
python database.py
```
Every step should print `... inserted`. A `skipping this refresh` line or
a `Traceback` means a step failed (see job 1 and job 9). Safe to run any
time.

## 8. Back up the database
Render → **Shell** (change the date in the file name):
```
python -c "import sqlite3; c = sqlite3.connect('/var/data/dynasty.db'); c.execute(\"VACUUM INTO '/var/data/dynasty-backup-2027-01-05.db'\"); c.close(); print('ok')"
```
To also keep a copy on your computer, in your local terminal:
```
scp -s srv-da5gm5bncjis738sdsr0@ssh.virginia.render.com:/var/data/dynasty-backup-2027-01-05.db backups/
```
(If it says "unavailable", wait 20 seconds and retry.) Do this before any
risky change. To restore a backup, see "If something looks wrong" in
`RUNBOOK.md`.

## 9. Something is broken and job 5 isn't enough
1. Copy the error from Render → **Logs** (the lines around `Traceback` or
   `skipping this refresh`).
2. Note what changed recently: your last push, a Sleeper change, the
   season rollover.
3. The site keeps showing the last good data while the refresh fails, so
   there's no rush. Bring the error to a Claude Code session.

## 10. Once a year and draft day
`RUNBOOK.md`: Part 1 is what to do in Sleeper (renew, rookie draft, comp
pick, offseason settings), Part 2 switches the dashboard to the new season.

---

## Never do these
- **Never delete `dynasty.db`** (local or on Render). Start/sit history
  can't be rebuilt from Sleeper.
- **Never `pip freeze > requirements.txt`.** Add new packages by hand; freeze
  drops `gunicorn` and breaks the deploy.
- **Never change a table's columns by hand.** Schema changes go in a new
  numbered script in `migrations/`, tested on a copy of a backup first.
- **Never edit the official bylaws from code.** The Doc wins; the site
  follows it.
