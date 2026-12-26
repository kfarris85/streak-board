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

# ---- market test: every Kalshi-priced prop, logged once a day (data/mlog/<YYYY-MM>.json) ----
def stat_of(lg, mk, gid, pid):
    """(value, reason) from the box score; value None = not gradable yet / void."""
    games = caches.get(lg)
    if games is None:
        try: games = caches[lg] = get(DATA + f"{lg}_box_cache.json").get("games", {})
        except Exception as e: log(lg, "box cache failed:", e); games = caches[lg] = None
    if games is None: return None, None
    g = games.get(str(gid))
    if not g: return None, "no box"
    row = next((r for tm in g["t"].values() for r in tm.get("p", []) if str(r[0]) == str(pid)), None)
    if row is None or mk not in COLS[lg]: return None, "did not play"
    return sum(float(row[i] or 0) for i in COLS[lg][mk]), None

MDIR = os.path.join(ROOT, "data", "mlog"); os.makedirs(MDIR, exist_ok=True)   # one file per slate day (~700 props)
MNEW = NEW.replace(".json", "_market.json") if NEW else None
if MNEW and os.path.exists(MNEW):
    by = {}
    for r in json.load(open(MNEW)): by.setdefault(r["k"][:8], []).append(r)
    for d, rs in by.items():
        f = os.path.join(MDIR, d + ".json")
        M = json.load(open(f)) if os.path.exists(f) else {"rows": []}
        have = {x["k"] for x in M["rows"]}
        M["rows"] += [dict(r, o=None) for r in rs if r["k"] not in have]
        json.dump(M, open(f, "w"), separators=(",", ":"))
for f in sorted(x for x in os.listdir(MDIR) if x[:8].isdigit())[-5:]:   # grade the last five slates' open rows
    path = os.path.join(MDIR, f); M = json.load(open(path)); n = 0
    for r in M["rows"]:
        if r.get("o") is not None: continue
        t = dt.datetime.fromisoformat(r["t"].replace("Z", "+00:00"))
        if NOW - t < dt.timedelta(hours=6): continue
        v, why = stat_of(r["lg"], r["mk"], r["gid"], r["pid"])
        if v is None:
            if why == "did not play" or NOW - t > dt.timedelta(days=3): r["o"] = "void"; n += 1
            continue
        r["v"] = v; r["o"] = 1 if v > r["line"] else 0 if v < r["line"] else "push"; n += 1
    json.dump(M, open(path, "w"), separators=(",", ":"))
    log(f"market log {f}: graded {n}, {len(M['rows'])} rows")

def test_score(R, ll, dec):
    """Dec 26 2026: grade the test projection (tp = its over chance) on the same props as the model and the market.
    "proven" (per league, re-checked every day) needs 150+ graded bets (5+ pt edge, at the price with the fee) over 21+ days with the
    95% range (resampling whole days) above break-even, AND blending it in must beat the market's own number with 95% confidence.
    Only then does the page give it weight (use_w, pulled toward 0 on small samples). It drops back to 0 when it stops qualifying."""
    if not R: return None
    import random
    n = len(R); blend = lambda w: round(sum(ll(r["mo"] + w * (r["tp"] - r["mo"]), r["o"]) for r in R) / n, 5)
    ws = {w: blend(w) for w in (0, .05, .1, .2, .3, .5, 1)}
    e = {"n": n, "days": len({r["k"][:8] for r in R}), "test_ll": round(ws[1], 4), "market_ll": round(ws[0], 4),
         "model_ll": round(sum(ll(r["po"], r["o"]) for r in R) / n, 4), "best_w": min(ws, key=ws.get), "use_w": 0, "proven": False}
    w = e["best_w"]; gd = {}
    for r in R: gd.setdefault(r["k"][:8], []).append(ll(r["mo"], r["o"]) - ll(r["mo"] + w * (r["tp"] - r["mo"]), r["o"]))
    rg = random.Random(2); G = [(sum(v), len(v)) for v in gd.values()]; gs = []
    for _ in range(2000):
        q = rg.choices(G, k=len(G)); gs.append(sum(a for a, _ in q) / sum(c for _, c in q))
    gs.sort(); blend_ok = w > 0 and gs[50] > 0
    by = {}
    for r in R:
        for side, p, a, won in (("over", r["tp"] - r["mo"], r.get("ao"), r["o"] == 1), ("under", r["mo"] - r["tp"], r.get("au"), r["o"] == 0)):
            if p >= .05 and a is not None: by.setdefault(r["k"][:8], []).append(dec(a) - 1 if won else -1)
    B = [b for v in by.values() for b in v]
    if B:
        rng = random.Random(1); D = list(by.values()); sims = []
        for _ in range(2000):
            q = [b for d in rng.choices(D, k=len(D)) for b in d]; sims.append(sum(q) / len(q))
        sims.sort()
        e["edge5"] = {"n": len(B), "won": sum(b > 0 for b in B), "roi": round(100 * sum(B) / len(B), 1), "lo": round(100 * sims[50], 1), "hi": round(100 * sims[1949], 1)}
        e["proven"] = len(B) >= 150 and len(D) >= 21 and sims[50] > 0 and blend_ok
        if e["proven"]: e["use_w"] = round(min(.5, w * n / (n + 2000)), 3)
    return e

def market_summary():
    import math
    rows = [r for f in sorted(os.listdir(MDIR)) if f[:8].isdigit() for r in json.load(open(os.path.join(MDIR, f)))["rows"] if r.get("o") in (0, 1)]
    def ll(p, y): p = min(max(p, .01), .99); return -(y * math.log(p) + (1 - y) * math.log(1 - p))
    def dec(a): return 1 + (a / 100 if a > 0 else 100 / -a)
    out = {}
    for lg in sorted({r["lg"] for r in rows}) + ["all"]:
        R = [r for r in rows if lg == "all" or r["lg"] == lg]
        if not R: continue
        e = {"n": len(R), "model_ll": round(sum(ll(r["po"], r["o"]) for r in R) / len(R), 4),
             "market_ll": round(sum(ll(r["mo"], r["o"]) for r in R) / len(R), 4), "over_rate": round(sum(r["o"] for r in R) / len(R), 3)}
        best = min(((sum(ll(r["mo"] + w * (r["po"] - r["mo"]), r["o"]) for r in R) / len(R), w) for w in (0, .1, .2, .25, .3, .4, .5, .75, 1)))
        e["best_w"] = best[1]   # weight on the model that would have scored best (0 = market alone)
        for th in (.05, .10):   # bet the side the model likes when it's th above Kalshi, at Kalshi's price
            bets = []
            for r in R:
                if r["po"] - r["mo"] >= th and r.get("ao") is not None: bets.append(dec(r["ao"]) - 1 if r["o"] == 1 else -1)
                elif r["mo"] - r["po"] >= th and r.get("au") is not None: bets.append(dec(r["au"]) - 1 if r["o"] == 0 else -1)
            if bets: e[f"edge{int(th * 100)}"] = {"n": len(bets), "won": sum(b > 0 for b in bets), "roi": round(100 * sum(bets) / len(bets), 1)}
        t = test_score([r for r in R if r.get("tp") is not None], ll, dec)
        if t: e["test"] = t
        out[lg] = e
    return {"updated": NOW.isoformat(timespec="seconds"), "since": min((r["t"][:10] for r in rows), default=None), "leagues": out}
json.dump(market_summary(), open(os.path.join(MDIR, "summary.json"), "w"), indent=1)

picks.sort(key=lambda p: (p["t"], p["lg"], p.get("ranks", {}).get(p["lg"], 99)))
track["updated"] = NOW.isoformat(timespec="seconds")
done = [p for p in picks if p.get("res") in ("hit", "miss")]
pr = [p for p in done if p.get("price") is not None]
track["summary"] = {"picks": len(picks), "graded": len(done), "hits": sum(p["res"] == "hit" for p in done),
                    "priced": len(pr), "priced_hits": sum(p["res"] == "hit" for p in pr)}   # priced = on a real Kalshi line
json.dump(track, open(OUT, "w"), separators=(",", ":"))
log(f"graded {graded}; record {track['summary']['hits']}-{len(done) - track['summary']['hits']} over {len(done)} decided picks")
