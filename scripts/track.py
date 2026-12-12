"""Track record for the Streak Board (workflow "Track record").

    python3 -I scripts/track.py <repo_root> [new_picks.json]

1. Adds the morning's logged picks to data/track.json (first log of a pick wins; later logs only add ranks).
2. Grades every open pick against the Game Center box scores (data/<lg>_box_cache.json on the dashboard
   site): hit, miss, push, or void (didn't play / no box score 3 days after the game).
Never blanks the file on a failed fetch. Statistical info, not betting advice.
"""
import sys, os, json, urllib.request, datetime as dt

ROOT = sys.argv[1]; OUT = os.path.join(ROOT, "data", "track.json")
NEW = sys.argv[2] if len(sys.argv) > 2 else None
DATA = os.environ.get("TRACK_DATA", "https://kfarris85.github.io/dashboard/data/")
NOW = dt.datetime.now(dt.timezone.utc)

BB = {"pts": [3], "reb": [4], "ast": [5], "tpm": [6], "pra": [3, 4, 5], "pr": [3, 4], "pa": [3, 5], "ra": [4, 5]}
FB = {"pass_yds": [3], "cmp": [2], "pass_td": [4], "rush_yds": [6], "rec": [8], "rec_yds": [9], "rr_yds": [6, 9], "atd": [7, 10]}
NHL = {"sog": [5], "pts": [3, 4], "ast": [4], "saves": [6]}
MLB = {"hits": [3], "hrr": [3, 4, 5], "rbi": [5], "runs": [4], "hr": [6], "ks": [10], "outs": [9], "er": [11], "ha": [12]}
COLS = {"nba": BB, "cbb": BB, "nfl": FB, "cfb": FB, "nhl": NHL, "mlb": MLB}

def log(*a): print(*a, flush=True)
def get(url):
    if not url.startswith("http"): return json.load(open(url))
    req = urllib.request.Request(url, headers={"User-Agent": "kfarris85-streak-board"})
    return json.loads(urllib.request.urlopen(req, timeout=60).read())

track = {"picks": []}
if os.path.exists(OUT):
    track = json.load(open(OUT))
picks = track.setdefault("picks", [])
ix = {p["k"]: p for p in picks}

if NEW and os.path.exists(NEW):
    added = 0
    for r in json.load(open(NEW)):
        if r["k"] in ix:
            ix[r["k"]].setdefault("ranks", {}).update({k: v for k, v in r["ranks"].items() if k not in ix[r["k"]].get("ranks", {})})
            continue
        r["res"] = None; r["logged"] = NOW.isoformat(timespec="seconds")
        picks.append(r); ix[r["k"]] = r; added += 1
    log(f"logged {added} new picks")

caches = {}
graded = 0
for p in picks:
    if p.get("res"): continue
    lg = p["lg"]
    if lg not in caches:
        try: caches[lg] = get(DATA + f"{lg}_box_cache.json").get("games", {})
        except Exception as e: log(lg, "box cache failed:", e); caches[lg] = None
    games = caches[lg]
    if games is None: continue
    g = games.get(str(p["gid"]))
    t = dt.datetime.fromisoformat(p["t"].replace("Z", "+00:00"))
    if not g:
        if NOW - t > dt.timedelta(days=3): p["res"] = "void"; p["why"] = "no box score"; graded += 1
        continue
    row = next((r for tm in g["t"].values() for r in tm.get("p", []) if str(r[0]) == str(p["pid"])), None)
    if row is None:
        p["res"] = "void"; p["why"] = "did not play"; graded += 1; continue
    v = sum(float(row[i] or 0) for i in COLS[lg][p["mk"]])
    p["val"] = v
    line = p["line"]
    if v == line: p["res"] = "push"
    elif (v > line) == (p["side"] == "over"): p["res"] = "hit"
    else: p["res"] = "miss"
    graded += 1

picks.sort(key=lambda p: (p["t"], p["lg"], p.get("ranks", {}).get(p["lg"], 99)))
track["updated"] = NOW.isoformat(timespec="seconds")
done = [p for p in picks if p.get("res") in ("hit", "miss")]
pr = [p for p in done if p.get("price") is not None]
track["summary"] = {"picks": len(picks), "graded": len(done), "hits": sum(p["res"] == "hit" for p in done),
                    "priced": len(pr), "priced_hits": sum(p["res"] == "hit" for p in pr)}   # priced = on a real Kalshi line
json.dump(track, open(OUT, "w"), separators=(",", ":"))
log(f"graded {graded}; record {track['summary']['hits']}-{len(done) - track['summary']['hits']} over {len(done)} decided picks")
