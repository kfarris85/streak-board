"""Real DraftKings player-prop lines, from the prop feed ESPN publishes with its game odds (no key, no account).

    python3 -I scripts/dk_props.py <repo_root>

Writes data/dk.json: {"updated", "games": {"<league>|<ESPN game id>": {"t": start, "upd": when read,
"p": {"<ESPN player id>|<our market>": [line, over price, under price, opening line]}}}}

NBA, NHL, MLB: today's and tomorrow's games. NFL: this week's. College games have no player props in this feed.
Once a game starts its last pre-game lines are kept as they were: the feed moves to in-game lines, which a streak
must never be measured against. A failed read keeps the old lines. Prices can be missing (NFL, early in the week).
"""
import sys, os, re, json, time, datetime as dt, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor

ROOT = sys.argv[1] if len(sys.argv) > 1 else "."
OUT = os.path.join(ROOT, "data", "dk.json")
NOW = dt.datetime.now(dt.timezone.utc)
CT = dt.timezone(dt.timedelta(hours=-6))
SITE = "https://site.api.espn.com/apis/site/v2/sports/"
CORE = "https://sports.core.api.espn.com/v2/sports/"
LG = {"nba": ("basketball/nba", "basketball/leagues/nba"), "nhl": ("hockey/nhl", "hockey/leagues/nhl"),
      "mlb": ("baseball/mlb", "baseball/leagues/mlb"), "nfl": ("football/nfl", "football/leagues/nfl")}
BOOK = 100   # DraftKings
# feed market name (without "(incl. overtime)") -> our market key
TYPES = {
    "nba": {"total points": "pts", "total rebounds": "reb", "total assists": "ast", "total 3-point field goals": "tpm",
            "total points, rebounds, and assists": "pra", "total points and rebounds": "pr", "total points and assists": "pa",
            "total assists and rebounds": "ra"},
    "nhl": {"total points": "pts", "total assists": "ast", "total shots on goal": "sog", "total saves": "saves"},
    "nfl": {"total passing yards": "pass_yds", "total pass completions": "cmp", "total passing touchdowns": "pass_td",
            "total rushing yards": "rush_yds", "total receptions": "rec", "total receiving yards": "rec_yds",
            "total rushing plus receiving yards": "rr_yds", "anytime touchdown scorer": "atd"},
    "mlb": {"total hits": "hits", "total hits, runs, and rbis": "hrr", "total rbis": "rbi", "total runs scored": "runs",
            "total runs": "runs", "total home runs": "hr", "total strikeouts": "ks", "total pitching outs": "outs",
            "total earned runs": "er", "total earned runs allowed": "er", "total hits allowed": "ha"},
}

def log(*a): print(*a, flush=True)
def get(url):
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 kfarris85-streak-board"})
            return json.loads(urllib.request.urlopen(req, timeout=25).read())
        except urllib.error.HTTPError as e:
            if e.code == 404: return None        # no props posted for this game
            if i == 2: raise
        except Exception:
            if i == 2: raise
        time.sleep(1 + 2 * i)

def slate():
    """[(league, game id, start, state)] for the games the board covers."""
    out, today = {}, NOW.astimezone(CT).date()
    for lg, (path, _) in LG.items():
        try:
            if lg == "nfl":
                sb = get(f"{SITE}{path}/scoreboard") or {}; evs = sb.get("events") or []
                if not any(((e.get("status") or {}).get("type") or {}).get("state") != "post" for e in evs):
                    st, wk = (sb.get("season") or {}).get("type") or 2, ((sb.get("week") or {}).get("number") or 0) + 1
                    if st == 2 and wk > 18: st, wk = 3, 1
                    evs = evs + ((get(f"{SITE}{path}/scoreboard?seasontype={st}&week={wk}") or {}).get("events") or [])
            else:
                evs = [e for k in (0, 1) for e in (get(f"{SITE}{path}/scoreboard?dates={(today + dt.timedelta(days=k)):%Y%m%d}") or {}).get("events") or []]
            for e in evs:
                out[(lg, str(e["id"]))] = (e["date"], ((e.get("status") or {}).get("type") or {}).get("state") or "pre")
        except Exception as ex: log(lg, "scoreboard failed:", repr(ex)[:120])
    return [(lg, gid, t, st) for (lg, gid), (t, st) in out.items()]

def when(s): return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
def price(it):
    v = str((((it.get("odds") or {}).get("american") or {}).get("value")) or "").replace("EVEN", "+100")
    return int(v) if re.fullmatch(r"[+-]\d{3,5}", v) else None
def target(it, k):
    v = ((it.get(k) or {}).get("target") or {}).get("value")
    return float(v) if v is not None else None

UNKNOWN = {}
def parse(lg, items):
    """Rows come in pairs per player and market: the over first, then the under. Yes/no markets have one row."""
    rows = {}
    for it in items:
        a = re.search(r"/athletes/(\d+)", ((it.get("athlete") or {}).get("$ref")) or "")
        name = re.sub(r"\s*\(incl\..*?\)", "", ((it.get("type") or {}).get("name")) or "").strip().lower()
        if not a: continue
        mk = TYPES[lg].get(name)
        if not mk:
            if name.startswith("total"): UNKNOWN[(lg, name)] = UNKNOWN.get((lg, name), 0) + 1
            continue
        rows.setdefault(f"{a.group(1)}|{mk}", []).append(it)
    out = {}
    for k, rs in rows.items():
        if k.endswith("|atd"):
            out[k] = [0.5, price(rs[0]), None, 0.5]; continue
        by = {}
        for r in rs:
            t = target(r, "current")
            if t is not None: by.setdefault(t, []).append(r)
        pairs = [(t, v) for t, v in by.items() if len(v) == 2]
        if len(pairs) != 1: continue              # half a pair, or several lines at once: can't tell which is the main one
        t, (o, u) = pairs[0]
        out[k] = [t, price(o), price(u), target(o, "open")]
    return out

def read(job):
    lg, gid, t, st = job; items, page = [], 1
    while True:
        js = get(f"{CORE}{LG[lg][1]}/events/{gid}/competitions/{gid}/odds/{BOOK}/propBets?lang=en&region=us&limit=1000&page={page}")
        if not js: break
        items += js.get("items") or []
        if page >= (js.get("pageCount") or 1) or page >= 5: break
        page += 1
    return parse(lg, items)

def main():
    old = json.load(open(OUT)) if os.path.exists(OUT) else {"games": {}}
    games = {k: g for k, g in (old.get("games") or {}).items() if NOW - when(g["t"]) < dt.timedelta(hours=30)}
    jobs = [j for j in slate() if j[3] == "pre" and dt.timedelta(0) < when(j[2]) - NOW < dt.timedelta(days=8)]
    ok = fail = 0
    def one(j):
        try: return j, read(j)
        except Exception as ex: log(j[0], j[1], "failed:", repr(ex)[:120]); return j, None
    with ThreadPoolExecutor(6) as ex:
        for (lg, gid, t, st), p in ex.map(one, jobs):
            if p is None: fail += 1; continue
            if not p: continue                    # nothing posted yet (or pulled for a moment): keep what we had
            games[f"{lg}|{gid}"] = {"t": t, "upd": NOW.isoformat(timespec="seconds"), "p": p}; ok += 1
    if jobs and fail == len(jobs): sys.exit("every game failed; keeping the old file")
    json.dump({"updated": NOW.isoformat(timespec="seconds"), "source": "DraftKings via ESPN", "games": games}, open(OUT, "w"), separators=(",", ":"), sort_keys=True)
    for lg in LG:
        G = [g for k, g in games.items() if k.startswith(lg + "|")]; P = [v for g in G for v in g["p"].values()]
        log(f"{lg}: {sum(j[0] == lg for j in jobs)} upcoming games, {len(G)} with props, {len(P)} lines, {sum(v[1] is not None for v in P)} priced")
    if UNKNOWN: log("player totals we don't use:", UNKNOWN)
    log(f"{ok} games read, {fail} failed")

if __name__ == "__main__":
    main()
