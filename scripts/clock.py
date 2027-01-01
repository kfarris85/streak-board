"""Streak Board Clock (copy of the dashboard's scripts/clock.py): starts the frequent jobs on time (GitHub Actions workflow "Streak Board Clock").

    python3 -I scripts/clock.py [--minutes 340] [--dry-run START_ISO]

GitHub skips or delays most cron runs of busy schedules (measured Dec 4 2026: "Live Lines & Alerts",
due 96 times a day, started 17 times; "Dashboard Data Publish", due 26 times, started 5). A job started
on demand (workflow_dispatch) is not dropped, so this one long job wakes every minute and starts:

  live.yml     at :04 :19 :34 :49 every hour           (same as its own schedule)
  publish.yml  at :07 :37, 15:00-03:59 UTC, mode=live   (same as its own schedule)

  every model workflow at the times in its own "# clock: '<cron>'" lines (UTC cron syntax).
  GitHub's schedule ran those 7-9 hours late on Dec 7-8 2026 (NBA picks made after tip-off),
  so they no longer have a schedule of their own; this clock is their only automatic start.

On start it looks back CATCHUP minutes and starts any model run that came due while no Clock was
running (the hand-off between Clock runs), unless that workflow already has a run since then.

It runs for --minutes (default 340, under GitHub's 6-hour limit), then starts the next Clock run.
The workflows keep their own schedules as a backup; duplicates are harmless (publish commits only
when something changed, alerts are sent once, both use concurrency groups).
--dry-run START_ISO prints what it would start over the period, without waiting or calling GitHub.
"""
import sys, os, re, glob, time, subprocess, datetime as dt

MINUTES = int(sys.argv[sys.argv.index("--minutes") + 1]) if "--minutes" in sys.argv else 340
DRY = sys.argv[sys.argv.index("--dry-run") + 1] if "--dry-run" in sys.argv else None
JOBS = []   # Streak Board: every job comes from the workflows' "# clock:" lines

CATCHUP = 20
REPO = os.environ.get("GITHUB_REPOSITORY", "kfarris85/streak-board")

def _field(v, lo, hi):
    out = set()
    for part in v.split(","):
        rng, step = (part.split("/") + ["1"])[:2]
        a, b = (lo, hi) if rng == "*" else (map(int, rng.split("-")) if "-" in rng else (int(rng), int(rng) if "/" not in part else hi))
        out.update(range(a, b + 1, int(step)))
    return out

def cron_due(expr):
    mi, hr, dom, mon, dow = expr.split()
    M, H, D, MO = _field(mi, 0, 59), _field(hr, 0, 23), _field(dom, 1, 31), _field(mon, 1, 12)
    W = {d % 7 for d in _field(dow, 0, 7)}
    def due(t):
        wd = (t.weekday() + 1) % 7   # cron: 0 = Sunday
        dom_ok, dow_ok = t.day in D, wd in W
        day_ok = (dom_ok or dow_ok) if (dom != "*" and dow != "*") else (dom_ok and dow_ok)
        return t.minute in M and t.hour in H and t.month in MO and day_ok
    return due

def model_jobs():
    jobs = []
    for f in sorted(glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".github", "workflows", "*.yml"))):
        crons = re.findall(r"^\s*#\s*clock:\s*'([^']+)'", open(f).read(), re.M)
        if crons:
            fns = [cron_due(c) for c in crons]
            jobs.append((os.path.basename(f), (lambda fns: lambda t: any(fn(t) for fn in fns))(fns), []))
    return jobs

def ran_since(wf, t):
    r = subprocess.run(["gh", "api", f"repos/{REPO}/actions/workflows/{wf}/runs?created=>={t:%Y-%m-%dT%H:%M:%SZ}&per_page=1", "-q", ".total_count"],
                       capture_output=True, text=True)
    return r.returncode != 0 or (r.stdout.strip() or "0") != "0"   # on an API error assume it ran (no double start)

def dispatch(wf, extra, now):
    """Start one workflow. GitHub's API throws the odd 500/503 (Dec 9-10 2026), so retry
    before calling it a failure: tries at +0s, +20s, +60s."""
    if DRY: print(f"{now:%a %H:%M} UTC  start {wf} {' '.join(extra)}".rstrip()); return True
    for i, wait in enumerate((0, 20, 40)):
        time.sleep(wait)
        r = subprocess.run(["gh", "workflow", "run", wf, "--ref", os.environ.get("GITHUB_REF_NAME", "main"), *extra], capture_output=True, text=True)
        if r.returncode == 0:
            print(f"{now:%H:%M:%S} UTC  start {wf}: ok" + (f" (try {i + 1})" if i else ""), flush=True); return True
        err = (r.stderr or r.stdout).strip()[:200]
        print(f"{now:%H:%M:%S} UTC  start {wf}: try {i + 1} failed - {err}", flush=True)
    print(f"{now:%H:%M:%S} UTC  start {wf}: FAILED after 3 tries", flush=True)
    return False

# ---- heartbeat (Dec 12 2026 stats review) ----
# A dead Clock can't report itself, and the 30-min restart rides the same GitHub scheduler that ran 7-9 h late on
# Dec 7-8. So each Clock watches the OTHER repo's Clock and this repo's Live Lines (dashboard only), every 30 min,
# and sends one email per problem per Clock run. Both repos are public, so the read needs no extra token.
OTHER = {"kfarris85/dashboard": "kfarris85/streak-board", "kfarris85/streak-board": "kfarris85/dashboard"}.get(REPO)
alerted = set()

def latest_run(repo, wf, look=1):
    """The newest run; with look > 1, one in progress among the last `look` runs wins."""
    r = subprocess.run(["gh", "api", f"repos/{repo}/actions/workflows/{wf}/runs?per_page={look}",
                        "-q", "((.workflow_runs | map(select(.status == \"in_progress\")) | .[0]) // .workflow_runs[0]) | [.status, .conclusion, .created_at, .updated_at] | @tsv"], capture_output=True, text=True)
    if r.returncode != 0 or not r.stdout.strip():
        return None
    st, concl, created, updated = (r.stdout.strip().split("\t") + ["", "", "", ""])[:4]
    parse = lambda x: dt.datetime.fromisoformat(x.replace("Z", "+00:00")) if x else None
    return dict(status=st, concl=concl, created=parse(created), updated=parse(updated))

def alert(key, title, body):
    if key in alerted or DRY:
        return
    alerted.add(key)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import notify
    notify.email(title, body)
    print(f"heartbeat alert: {title}", flush=True)

def heartbeat(now):
    if OTHER:
        r = latest_run(OTHER, "clock.yml", 6)   # Dec 23 2026: the newest run can be a 10-second duplicate while the real one is still going
        # a healthy Clock is always in progress, or its last run ended in the last few minutes (hand-off)
        if r and r["status"] != "in_progress" and r["updated"] and now - r["updated"] > dt.timedelta(minutes=40):
            alert("other_clock", f"{OTHER.split('/')[1]} Clock is not running",
                  f"Last Clock run ended {int((now - r['updated']).total_seconds() // 60)} min ago ({r['concl'] or r['status']}). "
                  f"Its jobs won't start until it does. Restart: https://github.com/{OTHER}/actions/workflows/clock.yml (Run workflow).")
    if REPO == "kfarris85/dashboard":
        r = latest_run(REPO, "live.yml")
        if r and r["created"] and now - r["created"] > dt.timedelta(minutes=45):
            alert("live", "Live Lines hasn't started in 45+ min",
                  f"Last run started {int((now - r['created']).total_seconds() // 60)} min ago. Lines, injuries and the job status file are going stale.")

# ---- after a run ends (Jan 1 2027) ----
# GitHub never starts a "workflow_run" job for a run started with the job token, and the Clock starts nearly everything: a failed job
# sent no email, and new picks waited up to 30 minutes for the next publish (the 5:47 PM NBA lock went live after 6:00 tip-offs).
seen = set()
def after_runs(now):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import notify
    runs = notify.sweep(seen)

def main():
    start = dt.datetime.fromisoformat(DRY).replace(tzinfo=dt.timezone.utc) if DRY else dt.datetime.now(dt.timezone.utc)
    end = start + dt.timedelta(minutes=MINUTES); fired = set(); fails = 0
    MODELS = model_jobs(); JOBS.extend(MODELS)
    print("model jobs: " + ", ".join(w for w, _, _ in MODELS), flush=True)
    # catch-up for the hand-off gap between Clock runs
    s0 = start.replace(second=0, microsecond=0)
    for i in range(CATCHUP, 0, -1):
        slot = s0 - dt.timedelta(minutes=i)
        for wf, due, extra in MODELS:
            if due(slot) and (wf, slot) not in fired:
                fired.add((wf, slot))
                if DRY: print(f"{slot:%a %H:%M} UTC  catch-up check {wf}"); continue
                if not ran_since(wf, slot) and not dispatch(wf, extra, slot): fails += 1
    last = start.replace(second=0, microsecond=0) - dt.timedelta(minutes=1)
    t = start
    while t < end:
        # walk every minute since the last pass, so a slow retry never skips a slot
        slot = last + dt.timedelta(minutes=1)
        now_slot = t.replace(second=0, microsecond=0)
        while slot <= now_slot:
            for wf, due, extra in JOBS:
                k = (wf, slot)
                if due(slot) and k not in fired:
                    fired.add(k)
                    if not dispatch(wf, extra, slot): fails += 1
            last = slot; slot += dt.timedelta(minutes=1)
        if not DRY:
            try:
                after_runs(now_slot)
            except Exception as e:   # the follow-up must never stop the Clock
                print(f"follow-up failed: {e!r}"[:300], flush=True)
        if not DRY and now_slot.minute in (12, 42):
            try:
                heartbeat(now_slot)
            except Exception as e:   # the heartbeat must never stop the Clock
                print(f"heartbeat check failed: {e}", flush=True)
        if DRY: t += dt.timedelta(minutes=1)
        else:
            time.sleep(max(1.0, 60 - dt.datetime.now(dt.timezone.utc).second + 0.5))   # wake just after each minute
            t = dt.datetime.now(dt.timezone.utc)
    # hand off to the next Clock run so the chain keeps going
    dispatch("clock.yml", [], end if DRY else dt.datetime.now(dt.timezone.utc))
    if fails: print(f"{fails} starts failed"); sys.exit(1)

if __name__ == "__main__":
    main()
