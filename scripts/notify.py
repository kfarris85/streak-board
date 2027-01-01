"""Email alerts (Dec 24 2026). Phone alerts are gone: a problem opens a GitHub issue assigned to the repo owner, and GitHub emails it.

GitHub's own "run failed" email only goes to whoever started a run, and the Clock starts nearly all of them, so those never reached anyone.
  python3 -I scripts/notify.py --run     workflow "Email alerts": reads the finished run from env. A failed or timed-out job opens (or adds to)
                                         one issue per job, at most every 12 hours; the next good run closes it.
  notify.email(title, body)              the same, from another script (model changes, ESPN feed down). Needs GH_TOKEN and issues: write.
Issues here are public, so nothing personal goes in them.
"""
import json, os, sys, urllib.request, datetime as dt

API, REPO, TOK = 'https://api.github.com/repos/', os.environ.get('GITHUB_REPOSITORY', ''), os.environ.get('GH_TOKEN', '')
NOW = dt.datetime.now(dt.timezone.utc); when = lambda s: dt.datetime.fromisoformat(s.replace('Z', '+00:00'))


def call(method, path, data=None):
    r = urllib.request.Request(API + REPO + path, method=method, data=None if data is None else json.dumps(data).encode(),
                               headers={'Authorization': 'Bearer ' + TOK, 'Accept': 'application/vnd.github+json', 'User-Agent': 'notify'})
    return json.loads(urllib.request.urlopen(r, timeout=30).read() or b'null')


def find(title):
    return next((i for i in call('GET', '/issues?state=open&per_page=100') if i['title'] == title and 'pull_request' not in i), None)


def email(title, body, repeat_h=12):
    """Never raises: an alert problem must not stop the job that sent it."""
    if not REPO or not TOK:
        print('email (not sent):', title, '|', body); return False
    owner = REPO.split('/')[0]; body = f'@{owner} {body}'
    try:
        i = find(title)
        if not i:
            call('POST', '/issues', dict(title=title, body=body, assignees=[owner]))
        elif (dt.datetime.now(dt.timezone.utc) - when(i['updated_at'])).total_seconds() >= repeat_h * 3600:
            call('POST', f"/issues/{i['number']}/comments", dict(body=body))
        else:
            print('already emailed in the last', repeat_h, 'hours:', title); return False
        print('emailed:', title); return True
    except Exception as e:
        print('email failed:', repr(e)[:200]); return False


def clear(title, why):
    try:
        i = find(title) if REPO and TOK else None
        if i:
            call('PATCH', f"/issues/{i['number']}", dict(state='closed')); print('closed:', title, '-', why)
    except Exception as e:
        print('close failed:', repr(e)[:200])


def verdict(concl, start, end, actor, owner):
    """'bad' / 'good' / '' (say nothing). A job that runs out of time ends as 'cancelled'; a quick cancel is just a newer run taking over."""
    mins = (when(end) - when(start)).total_seconds() / 60
    if concl in ('failure', 'timed_out', 'startup_failure') or (concl == 'cancelled' and mins >= 10):
        return '' if actor == owner and concl != 'cancelled' else 'bad'      # GitHub already emails runs the owner started
    return 'good' if concl == 'success' else ''


def from_run():
    e = os.environ; title = f"{e['RUN_NAME']} failed"; v = verdict(e['RUN_CONCL'], e['RUN_START'], e['RUN_END'], e['RUN_ACTOR'], REPO.split('/')[0])
    if v == 'bad':
        email(title, f"**{e['RUN_NAME']}** {'ran out of time' if e['RUN_CONCL'] == 'cancelled' else 'failed'}. The site keeps its last good data for this job.\n\nRun: {e['RUN_URL']}\n\nThis closes by itself when the job works again.")
    elif v == 'good':
        clear(title, 'latest run worked')
    else:
        print('nothing to send:', e['RUN_NAME'], e['RUN_CONCL'])


def sweep(done, first=12):
    """Jan 1 2027: GitHub never starts a "workflow_run" job for a run the Clock started, so "Email alerts" missed every automatic failure.
    Each Clock calls this once a minute instead. `done` is the set of run ids already seen (empty on the first call, which looks back `first` minutes).
    Emails the failures, closes an issue when its job works again, and returns the runs that just finished."""
    runs = [r for r in call('GET', '/actions/runs?status=completed&per_page=60')['workflow_runs'] if r['id'] not in done]
    new = not done; done.update(r['id'] for r in runs)
    if new: runs = [r for r in runs if (dt.datetime.now(dt.timezone.utc) - when(r['updated_at'])).total_seconds() <= first * 60]
    owner = REPO.split('/')[0]; last = {}
    runs = sorted((r for r in runs if r['triggering_actor']['login'] != owner), key=lambda r: r['updated_at'])      # the owner's own runs still start "Email alerts"
    for r in runs:
        v = verdict(r['conclusion'], r['run_started_at'], r['updated_at'], r['triggering_actor']['login'], owner)
        if v: last[r['name']] = (v, r)
    titles = {i['title'] for i in call('GET', '/issues?state=open&per_page=100')} if last else set()
    for name, (v, r) in last.items():
        if v == 'bad':
            email(f'{name} failed', f"**{name}** {'ran out of time' if r['conclusion'] == 'cancelled' else 'failed'}. The site keeps its last good data for this job.\n\nRun: {r['html_url']}\n\nThis closes by itself when the job works again.")
        elif f'{name} failed' in titles:
            clear(f'{name} failed', 'latest run worked')
    return runs


if __name__ == '__main__':
    if '--test' in sys.argv:
        a, b, c = '2026-12-22T16:30:00Z', '2026-12-22T16:50:00Z', '2026-12-22T16:31:00Z'
        assert verdict('cancelled', a, b, 'bot', 'me') == 'bad' and verdict('cancelled', a, c, 'bot', 'me') == '' and verdict('failure', a, c, 'bot', 'me') == 'bad'
        assert verdict('failure', a, c, 'me', 'me') == '' and verdict('success', a, c, 'bot', 'me') == 'good' and verdict('skipped', a, c, 'bot', 'me') == ''
        print('notify tests ok')
    elif '--hello' in sys.argv:
        sys.exit(0 if email('Test email from your sports sites', 'If this reached your inbox, email alerts work. You can close it.', 0) else 1)
    else:
        from_run()
