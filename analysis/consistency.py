"""Consistency / boom-bust: which teams score steadily, and which swing
between huge weeks and disasters?

Run from the project root:
    python analysis/consistency.py

Only reads dynasty.db (weekly_scores + teams). No API calls, never writes.

Work one step at a time: write a step, run the file, look at the debug
print, then move on. Delete or comment out the debug prints once a step
looks right.
"""

import os
import sqlite3

import pandas as pd

# dynasty.db lives one folder up from this file (the project root).
# This builds that path no matter which folder you run the script from.
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(PROJECT_ROOT, "dynasty.db")

# Makes pandas print every column instead of hiding some behind "..."
pd.set_option("display.width", 200)


# ---------------------------------------------------------------------------
# Step 1: load the data into a DataFrame
# ---------------------------------------------------------------------------
# Goal: one DataFrame with one row per (team, week): team_name, week, points.
#
# 1a. Open a connection to DB_PATH (same as database.py does).
# 1b. Write a SQL query that joins weekly_scores to teams on roster_id and
#     returns team_name, week, points. Plain SQL, nothing new here.
# 1c. Run it with pd.read_sql(query, conn). That returns a DataFrame,
#     which is basically the result set, but it stays in memory so you
#     can keep querying it in Python.
# 1d. Close the connection.
#
# Debug print ideas:
#     print("STEP 1 shape:", df.shape)   # (rows, columns), expect (120, 3)
#     print(df.head())                   # first 5 rows, like SELECT TOP 5




# ---------------------------------------------------------------------------
# Step 2: per-team summary stats
# ---------------------------------------------------------------------------
# Goal: one row per team with: average, median, std dev, min, max, weeks.
#
# SQL version of the idea:
#     SELECT team_name, AVG(points), MIN(points), MAX(points), COUNT(*)
#     FROM df GROUP BY team_name
#
# 2a. Look up df.groupby("...").agg(...) with "named aggregation":
#         new_column_name=("source_column", "function_name")
#     Function names you'll want: "mean", "median", "std", "min", "max", "count"
# 2b. Save the result as a new DataFrame (e.g. summary).
#
# ❓ Std dev = how far a team's weekly scores typically land from its own
#    average. Small = consistent, big = swingy. SQLite has no STDEV(),
#    which is one reason pandas is handy here.
#
# Debug print:
#     print("STEP 2:\n", summary)




# ---------------------------------------------------------------------------
# Step 3: boom and bust weeks
# ---------------------------------------------------------------------------
# Goal: count how many times each team was top 3 in a week (boom) and
# bottom 3 in a week (bust).
#
# SQL version of the idea:
#     RANK() OVER (PARTITION BY week ORDER BY points DESC) AS week_rank
#
# 3a. Add a week_rank column to df (the per-week DataFrame from Step 1, not
#     summary). pandas version of the window function:
#         df.groupby("week")["points"].rank(ascending=False)
#     PARTITION BY week = groupby("week"); ORDER BY points DESC = ascending=False
# 3b. Add a boolean column: is_boom = week_rank <= 3.
#     Add another: is_bust = week_rank >= 10  (12 teams, so 10-12 = bottom 3)
#     Hint: in pandas, df["a"] <= 3 compares the whole column at once and
#     gives back a column of True/False. No loop needed.
# 3c. Group by team and SUM those boolean columns (True counts as 1).
#     Same trick as SUM(CASE WHEN ... THEN 1 ELSE 0 END) in SQL.
# 3d. Merge those counts into summary on team_name.
#     summary.merge(other, on="team_name") is a JOIN.
#
# Debug print:
#     print("STEP 3:\n", df.head(12))   # check week_rank looks right for week 1
#     print(summary)




# ---------------------------------------------------------------------------
# Step 4: sort and read the results
# ---------------------------------------------------------------------------
# 4a. Sort summary by average points, highest first. (ORDER BY ... DESC)
#     Look up sort_values(..., ascending=False).
# 4b. Round the numbers to 1 decimal so it's readable. Look up .round(1).
# 4c. Print it.
#
# Then answer these in LEARNING_NOTES.md (no code, just look at the table):
#   - Who's the most consistent team (lowest std dev)? The swingiest?
#   - Is Poop Island low and steady, or low and swingy?
#   - Does any team have a decent average but a lot of bust weeks?
#   - ❓ Why might median and average differ a lot for one team?




# ---------------------------------------------------------------------------
# Step 5 (optional): one chart
# ---------------------------------------------------------------------------
# Scatter plot: x = average points, y = std dev, one dot per team, labeled.
# Top-right = high scoring but swingy. Bottom-right = high scoring and steady.
# Needs matplotlib (pip install matplotlib, then add it to
# analysis/requirements.txt). We'll walk through this one together when
# you get here.
