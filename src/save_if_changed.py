"""Commit the report card only when results change, not every time the clock does.

Also commits weekly, because GitHub turns off schedules in public projects after 60 days with no activity.
"""
import json
import subprocess
import time


def run(*a, ok=True):
    r = subprocess.run(a, capture_output=True, text=True)
    if ok and r.returncode:
        raise SystemExit(f"{' '.join(a)} failed: {r.stderr.strip()}")
    return r.stdout


def core(text):
    d = json.loads(text)
    return {k: v for k, v in d.items() if k not in ("updated", "news_checked")}


old = run("git", "show", "HEAD:site/reportcard.json", ok=False)
changed = not old or core(old) != core(open("site/reportcard.json", encoding="utf-8").read())
changed = changed or bool(run("git", "status", "--porcelain", "data/reportcard/headlines.json", "data/reportcard/deals.json").strip())
age = time.time() - int(run("git", "log", "-1", "--format=%ct").strip() or 0)
if not changed and age < 7 * 86400:
    raise SystemExit(print("no new results to save"))
run("git", "config", "user.name", "github-actions[bot]")
run("git", "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
run("git", "add", "site/reportcard.json", "data/reportcard")
run("git", "commit", "-m", "Update report card" if changed else "Weekly check, no new results")
run("git", "push", "origin", "HEAD:main")
print("saved")
