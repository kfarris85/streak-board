"""Pull NBA, NFL, NHL, MLB, college football and college basketball player-prop lines from Kalshi's public market data (no account or key needed)
and write data/kalshi.json for the Streak Board.

    python3 -I scripts/kalshi_props.py <repo_root>

Kalshi lists player props as a ladder of yes/no contracts per player ("Jayson Tatum: 25+").
"25+" is the same bet as Over 24.5. For each player and stat we keep every rung with its prices, and
mark as the main line the rung whose yes price is closest to 50 cents (where a book would hang it).
Prices are turned into American odds after Coinbase's fee of 2 cents a contract (FEE below),
so they compare honestly with sportsbook odds. Never blanks an existing file on a failed run.
"""
import sys, os, re, json, time, math, unicodedata, urllib.request, datetime as dt

ROOT = sys.argv[1] if len(sys.argv) > 1 else "."
OUT = os.path.join(ROOT, "data", "kalshi.json")
HOSTS = ["https://api.elections.kalshi.com/trade-api/v2", "https://external-api.kalshi.com/trade-api/v2"]
NOW = dt.datetime.now(dt.timezone.utc)

# series title -> (league, our market key). Order matters: combos before singles.
MARKETS = [
    (r"points?\W*\+?\W*rebounds?\W*\+?\W*assists?|\bpra\b", "pra"), (r"points?\W*\+?\W*rebounds?", "pr"),
    (r"points?\W*\+?\W*assists?", "pa"), (r"rebounds?\W*\+?\W*assists?", "ra"),
    (r"three|3[\s-]*p", "tpm"), (r"rebounds?", "reb"), (r"assists?", "ast"), (r"points?", "pts"),
    (r"rush\w*\W*(\+|and|&)\W*rec\w*\W*y", "rr_yds"), (r"pass\w*\W*(td|touchdown)", "pass_td"), (r"pass\w*\W*y", "pass_yds"),
    (r"complet", "cmp"), (r"rush\w*\W*y", "rush_yds"), (r"rec\w*\W*y", "rec_yds"), (r"receptions?|catches", "rec"),
    (r"anytime|touchdown|\btd\b", "atd"),
]
SKIP = re.compile(r"protected|series|season|finals|first round|playoff|quarter|half|1st|2nd|3rd|4th|leader|mvp|most|combo|parlay|futures", re.I)
PER_GAME = re.compile(r"^KX(MLB(HIT|HITS|HR|HRR|KS|RBI|OUTS|TB|RUNS|HA|ER)|NHL(PTS|AST|SAVES?)|(NBA|NCAAMB|NCAAB|CBB)(PTS|REB|AST|3PT|PRA|PR|PA|RA)|(NFL|NCAAF|CFB)(PASSYDS|PASSTDS|CMP|COMP|RSHYDS|RUSHYDS|RECYDS|REC|RRYDS|TD|ANYTD))$")
LEAGUE = [("KXNHL", "nhl"), ("KXMLB", "mlb"), ("KXNCAAMB", "cbb"), ("KXNCAAB", "cbb"), ("KXCBB", "cbb"), ("KXNCAAF", "cfb"), ("KXCFB", "cfb"), ("KXNBA", "nba"), ("KXNFL", "nfl")]
# MLB series are matched by ticker (their titles are short and vary)
BY_TICKER = {"KXNHLSAVES": "saves", "KXNHLSAVE": "saves", "KXNHLPTS": "pts", "KXNHLAST": "ast", "KXMLBHIT": "hits", "KXMLBHITS": "hits", "KXMLBHR": "hr", "KXMLBHRR": "hrr", "KXMLBKS": "ks", "KXMLBRBI": "rbi", "KXMLBOUTS": "outs", "KXMLBRUNS": "runs", "KXMLBHA": "ha", "KXMLBER": "er"}
def league_of(tk): return next((lg for pre, lg in LEAGUE if tk.upper().startswith(pre)), None)
GUESS = ["KXNBAPTS", "KXNBAREB", "KXNBAAST", "KXNBA3PT", "KXNBAPRA", "KXNFLPASSYDS", "KXNFLPASSTDS", "KXNFLRSHYDS", "KXNFLRECYDS", "KXNFLREC", "KXNFLRRYDS", "KXNFLTD"]

def log(*a): print(*a, flush=True)
def get(path):
    last = None
    for host in HOSTS:
        for i in range(3):
            try:
                req = urllib.request.Request(host + path, headers={"User-Agent": "kfarris85-streak-board", "Accept": "application/json"})
                return json.loads(urllib.request.urlopen(req, timeout=25).read())
            except urllib.error.HTTPError as e:
                last = e
                if e.code in (400, 401, 403, 404): break
                time.sleep(2 + 3 * i)
            except Exception as e:
                last = e; time.sleep(2 + 3 * i)
    raise last

def norm(s):
    s = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(jr|sr|ii|iii|iv)\b\.?", "", s)
    return re.sub(r"[^a-z]", "", s)

def dollars(m, key):
    v = m.get(key + "_dollars")
    if v is not None:
        try: return float(v)
        except Exception: return None
    v = m.get(key)  # older field in cents
    return v / 100.0 if isinstance(v, (int, float)) else None

FEE = 0.02   # Dec 23 2026: the owner bets these through Coinbase, which charged 2c a contract on all three receipts he sent (26c, 30c, 38c)
def with_fee(p):  # cost of one contract incl. the fee, as a probability
    if p is None or not (0 < p < 1): return None
    return min(0.99, p + FEE)

def american(q):
    if q is None or not (0 < q < 1): return None
    return -round(100 * q / (1 - q)) if q >= 0.5 else round(100 * (1 - q) / q)

def market_key(title):
    t = title or ""
    for rx, k in MARKETS:
        if re.search(rx, t, re.I): return k
    return None

def series_list():
    found, college_seen = [], []
    try:
        js = get("/series?category=Sports")
        for s in js.get("series") or []:
            tk, title = s.get("ticker") or "", s.get("title") or ""
            lg = league_of(tk)
            if lg in ("cbb", "cfb") and not PER_GAME.match(tk.upper()): college_seen.append(tk)
            # single-game player props only: no season/career/ladder/escalator/first-TD/team/fantasy series
            if not lg or not PER_GAME.match(tk.upper()) or SKIP.search(title): continue
            k = BY_TICKER.get(tk.upper()) or market_key(title)
            if k: found.append((tk, lg, k, title))
        log("college series on Kalshi (not single-game player props):", " ".join(t for t in sorted(college_seen) if re.search(r"YDS|PTS|REB|AST|TD|REC|3PT|PASS|RUSH|PLAYER|PROP", t[6:])) or "none")
    except Exception as e:
        log("series lookup failed:", e)
    if not found:
        for tk in GUESS:
            lg = "nba" if "NBA" in tk else "nfl"
            found.append((tk, lg, market_key({"PTS": "points", "REB": "rebounds", "AST": "assists", "3PT": "three", "PRA": "points rebounds assists",
                         "PASSYDS": "pass yds", "PASSTDS": "pass td", "RSHYDS": "rush yds", "RECYDS": "rec yds", "REC": "receptions", "RRYDS": "rush and rec yds", "TD": "anytime"}[tk[5:]]), tk))
    return found

def markets(series):
    out, cursor = [], ""
    for _ in range(20):
        js = get(f"/markets?series_ticker={series}&status=open&limit=1000" + (f"&cursor={cursor}" if cursor else ""))
        out += js.get("markets") or []
        cursor = js.get("cursor") or ""
        if not cursor: break
    return out

# ---- lock the lines at game time (Dec 23 2026) ----
# Kalshi keeps trading during the game, so its "main" line follows the score (Under 34.5 for a man with 30 points). A streak must be
# measured against the pregame line, so once a game starts its last pregame rungs are kept. Starts come from ESPN's scoreboards,
# matched on the team codes in the event ticker (KXNBAPTS-26DEC23CHAORL).
ESPN = {"nba": "basketball/nba", "nfl": "football/nfl", "nhl": "hockey/nhl", "mlb": "baseball/mlb"}
CODES = {"GS": "GSW", "SA": "SAS", "NO": "NOP", "NY": "NYK", "UTAH": "UTA", "WSH": "WAS", "LAR": "LA", "LA": "LAK", "NJ": "NJD", "SJ": "SJS", "TB": "TBL", "JAX": "JAC", "CHW": "CWS", "ATH": "OAK", "ARI": "AZ"}
MON = {m: i + 1 for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split())}
EV = re.compile(r"-(\d\d)([A-Z]{3})(\d\d)(?:\d{4})?([A-Z]+)")

def ev_parts(ev):
    m = EV.search(ev or "")
    return (dt.date(2000 + int(m[1]), MON[m[2]], int(m[3])), m[4]) if m and m[2] in MON else (None, None)

def game_starts(events):
    """{(league, event date, codes): start} for the (league, event ticker) pairs given. Unmatched games are logged and never locked."""
    want, out = {}, {}
    for lg, ev in events:
        d, pair = ev_parts(ev)
        if d and lg in ESPN and abs((d - (NOW - dt.timedelta(hours=5)).date()).days) <= 1: want.setdefault((lg, d), set()).add(pair)
    for (lg, d), pairs in want.items():
        try:
            req = urllib.request.Request(f"https://site.api.espn.com/apis/site/v2/sports/{ESPN[lg]}/scoreboard?dates={d:%Y%m%d}", headers={"User-Agent": "kfarris85-streak-board"})
            evs = json.loads(urllib.request.urlopen(req, timeout=25).read()).get("events") or []
        except Exception as e:
            log(f"{lg} {d}: ESPN start times failed ({e})"); continue
        for e in evs:
            ab = [c["team"].get("abbreviation", "") for c in e["competitions"][0]["competitors"]]
            v = [{a, CODES.get(a, a)} for a in ab]
            for x in v[0]:
                for y in v[1]:
                    for k in (x + y, y + x):
                        if k in pairs: out[(lg, d, k)] = dt.datetime.fromisoformat(e["date"].replace("Z", "+00:00"))
        miss = [k for k in pairs if (lg, d, k) not in out]
        if miss: log(f"{lg} {d}: no ESPN match for", " ".join(sorted(miss)))
    return out

def lock_started(props):
    try: old = json.load(open(OUT)).get("props") or {}
    except Exception: old = {}
    evs = {(r["lg"], x.get("event")) for P in (props, old) for r in P.values() for x in r["rungs"]}
    st = game_starts(evs)
    def start(lg, ev):
        d, pair = ev_parts(ev); return st.get((lg, d, pair))
    began = lambda lg, ev: (t := start(lg, ev)) is not None and t <= NOW
    kept = 0
    for k, o in old.items():
        keep = [x for x in o["rungs"] if began(o["lg"], x.get("event")) and NOW - start(o["lg"], x.get("event")) < dt.timedelta(hours=14)]
        if not keep: continue
        gone = {x.get("event") for x in keep}
        rec = props.setdefault(k, {"name": o["name"], "lg": o["lg"], "mk": o["mk"], "rungs": []})
        rec["rungs"] = [x for x in rec["rungs"] if x.get("event") not in gone] + keep; kept += 1
    log(f"{sum(t <= NOW for t in st.values())} started games; {kept} player lines kept at their pregame numbers")

RUNG = re.compile(r"^\s*(.+?)\s*:\s*(\d+(?:\.\d+)?)\s*\+")
def main():
    props, series_used, n_mk = {}, [], 0
    for tk, lg, key, title in series_list():
        try: mks = markets(tk)
        except Exception as e:
            log("markets failed", tk, e); continue
        if not mks: continue
        series_used.append({"ticker": tk, "league": lg, "market": key, "title": title, "open": len(mks)})
        for m in mks:
            label = m.get("yes_sub_title") or m.get("subtitle") or m.get("title") or ""
            mm = RUNG.search(label) or RUNG.search(m.get("title") or "")
            if not mm:
                continue
            name, thr = mm.group(1), float(mm.group(2))
            bid, ask, lastp = dollars(m, "yes_bid"), dollars(m, "yes_ask"), dollars(m, "last_price")
            if ask is None and bid is None: continue
            line = thr - 0.5  # "25+" == over 24.5
            over = american(with_fee(ask)) if ask and ask < 1 else None
            under = american(with_fee(1 - bid)) if bid and bid > 0 else None
            mid = (bid + ask) / 2 if (bid and ask) else (lastp or ask or bid)
            rec = props.setdefault(f"{norm(name)}|{key}", {"name": name, "lg": lg, "mk": key, "rungs": []})
            rec["rungs"].append({"line": line, "over": over, "under": under, "p": round(mid, 3) if mid else None,
                                 "ticker": m.get("ticker"), "event": m.get("event_ticker"), "close": m.get("close_time") or m.get("expected_expiration_time")})
            n_mk += 1
    if props: lock_started(props)
    for rec in props.values():
        rec["rungs"].sort(key=lambda r: r["line"])
        live = [r for r in rec["rungs"] if r["p"] is not None]
        main = min(live, key=lambda r: abs(r["p"] - 0.5)) if live else rec["rungs"][0]
        if rec["mk"] == "atd":  # anytime TD = the "1+" rung
            main = next((r for r in rec["rungs"] if r["line"] == 0.5), main)
        rec["line"], rec["over"], rec["under"] = main["line"], main["over"], main["under"]
    if not props and os.path.exists(OUT):
        log("no Kalshi props found this run; keeping the old file's lines but marking it stale")
        old = json.load(open(OUT)); old["checked"] = NOW.isoformat(timespec="seconds"); old["series"] = series_used
        json.dump(old, open(OUT, "w"), separators=(",", ":")); return
    json.dump({"updated": NOW.isoformat(timespec="seconds"), "checked": NOW.isoformat(timespec="seconds"), "source": "Kalshi",
               "series": series_used, "props": props}, open(OUT, "w"), separators=(",", ":"))
    log(f"{len(props)} player/stat lines from {n_mk} Kalshi markets in {len(series_used)} series")

if __name__ == "__main__":
    main()
