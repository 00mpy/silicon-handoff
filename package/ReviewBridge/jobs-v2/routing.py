"""Measure completed jobs, grouped by size, action, runtime signature and warm state."""
import statistics
import sqlite3
from pathlib import Path

PLANS = ("serial", "parallel")
DB = Path(__file__).with_name("timings.sqlite3")
MIN = 3
EXPLORE_EVERY = 8

def db():
    cx = sqlite3.connect(DB, timeout=5)
    cx.execute("""CREATE TABLE IF NOT EXISTS perf(
        id INTEGER PRIMARY KEY, bucket TEXT NOT NULL, plan TEXT NOT NULL,
        seconds REAL NOT NULL, passed INTEGER NOT NULL, automatic INTEGER NOT NULL)""")
    return cx

def history(bucket):
    with db() as c:
        return c.execute("SELECT plan,seconds,passed,automatic FROM perf WHERE bucket=? ORDER BY id DESC LIMIT 60",
                         (bucket,)).fetchall()

def choose(rows, safe_to_explore, default):
    trials = {p: [float(r[1]) for r in rows if r[0] == p and r[2]] for p in PLANS}
    failures = {p: sum(r[0] == p and not r[2] for r in rows[:20]) for p in PLANS}
    counts = [sum(r[0] == p for r in rows) for p in PLANS]
    if safe_to_explore and sum(bool(r[3]) for r in rows) % EXPLORE_EVERY == EXPLORE_EVERY - 1:
        best_tried = min(PLANS, key=lambda p: (failures[p], statistics.median(trials[p]) if trials[p] else float("inf")))
        other = PLANS[1 - PLANS.index(best_tried)] if min(counts) >= MIN else PLANS[counts.index(min(counts))]
        if failures[other] < 2:
            return other, "bounded sampling on a read-only job"
    eligible = [p for p in PLANS if len(trials[p]) >= MIN and not failures[p]]
    if len(eligible) == 2:
        first, second = sorted(eligible, key=lambda p: statistics.median(trials[p][:15]))
        a, b = (statistics.median(trials[p][:15]) for p in (first, second))
        if a <= b * 0.92:
            return first, "faster median of passing comparable jobs"
    if failures[default] >= 2:
        other = PLANS[1 - PLANS.index(default)]
        if other in eligible:
            return other, "more reliable recent jobs"
    return default, "default; insufficient reliable timing difference"

def record(bucket, plan, seconds, passed, automatic):
    with db() as c:
        c.execute("INSERT INTO perf(bucket,plan,seconds,passed,automatic) VALUES(?,?,?,?,?)",
                  (bucket,plan,seconds,int(passed),int(automatic)))
        c.execute("DELETE FROM perf WHERE id <= (SELECT MAX(id) - 3000 FROM perf)")
