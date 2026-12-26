"""Log today's Streak Board (workflow "Track record").

    python3 scripts/track_snapshot.py <out.json> [site_url]
    python3 scripts/track_snapshot.py --export <top_props.json> [site_url]

--export (workflow "Board export", every 2 hours): the top 5 players (lead prop, default filters)
for every game not yet final, keyed "<league>|<ESPN game id>", for the dashboard's game cards.
Also writes streaks.json next to it: every prop on the board (no filters) for games not yet final,
keyed "<league>|<player id>", for the dashboard's Player props page, Prop spotlight and Parlay builder.

Opens the live Streak Board in a headless browser with the default filters (Kalshi lines only
since Dec 24 2026, the ones Coinbase sells, hit L10 >= 70%, streak >= 3, heavy chalk hidden), and writes the top 25 players (his lead prop) for All leagues
and for each league, for games starting in the next 26 hours. ESPN blocks browser requests from
GitHub's servers, so ESPN calls are fetched server-side and handed to the page.
"""
import sys, json, urllib.request
from playwright.sync_api import sync_playwright

EXPORT = sys.argv[1] == "--export"
ARGS = sys.argv[2:] if EXPORT else sys.argv[1:]
OUT = ARGS[0]
SITE = ARGS[1] if len(ARGS) > 1 else "https://kfarris85.github.io/streak-board/"

def espn(route):
    try:
        req = urllib.request.Request(route.request.url, headers={"User-Agent": "Mozilla/5.0"})
        body, st = urllib.request.urlopen(req, timeout=30).read(), 200
    except Exception as e:
        body, st = str(e).encode(), getattr(e, "code", 502)
    route.fulfill(status=st, body=body, headers={"access-control-allow-origin": "*", "content-type": "application/json"})

PICK = """() => {
  const now = Date.now(), recs = {};
  Object.assign(S, {src: 'real', gameF: null, hit: 70, stk: 3, side: 'both', mkt: '', q: '', noChalk: true, sort: 'streak'});
  for (const lg of ['all', 'nba', 'nfl', 'nhl', 'mlb', 'cfb', 'cbb']) {
    S.lg = lg; const seen = new Set(), leads = [];
    for (const p of filtered()) { const k = p.lg + p.pid; if (seen.has(k)) continue; seen.add(k);
      if (p.game.state === 'pre' && p.game.date > now && p.game.date - now < 26 * 3600e3) leads.push(p); }
    leads.slice(0, 25).forEach((p, i) => {
      const k = [ymd(p.game.date), p.lg, p.game.id, p.pid, p.m.k, p.side].join('|');
      const r = recs[k] || (recs[k] = {k, d: ymd(p.game.date), t: p.game.date.toISOString(), lg: p.lg, gid: p.game.id, pid: p.pid,
        name: p.name, pos: p.pos, team: p.team, opp: p.oppName || p.opp, home: p.home, mk: p.m.k, mkl: p.m.lb, side: p.side, line: p.line,
        price: p.price, fair: p.fair, book: p.book, dkl: p.dkl, dkp: p.dkp == null ? null : +p.dkp.toFixed(3), alt: p.alt ? [p.alt.book, p.alt.line, p.alt.streak] : null, p: +p.p.toFixed(3), ps: +p.pStreak.toFixed(3), pr: p.pRaw == null ? null : +p.pRaw.toFixed(3), mp: p.mp == null ? null : +p.mp.toFixed(3), r10: +p.r10.toFixed(2), r5: +p.r5.toFixed(2), rs: +p.rs.toFixed(2),
        streak: p.streak, n: p.n, model: p.model ? (p.model.agree ? 1 : p.model.against ? -1 : 0) : null, score: +p.score.toFixed(1), proj: +p.proj.toFixed(2), drank: p.rank, bv: typeof SB_BUILD === 'undefined' ? null : SB_BUILD, ranks: {}});
      r.ranks[lg] = i + 1;
    });
  }
  return Object.values(recs);
}"""

# Every prop with a live Kalshi price on today's slate (not just the top 25), logged once a day as the over side:
# model chance before it's blended with the market (po; blended until Dec 22 2026), the book's no-vig chance (mo) and both prices. Graded by track.py into data/mlog/, so the
# model can be tested against the market on thousands of props instead of the handful the board picks.
MARKET_JS = """() => {
  const now = Date.now(), rows = {};
  for (const p of S.props) {
    if (p.price == null || p.mp == null || p.live || p.game.state !== 'pre') continue;
    if (!(p.game.date > now && p.game.date - now < 26 * 3600e3)) continue;
    const k = [ymd(p.game.date), p.lg, p.game.id, p.pid, p.m.k, p.line].join('|'), ov = p.side === 'over';
    const r = rows[k] || (rows[k] = {k, t: p.game.date.toISOString(), lg: p.lg, gid: p.game.id, pid: p.pid, name: p.name, mk: p.m.k, bk: p.book,
      line: p.line, po: +(ov ? (p.pOwn ?? p.pStreak) : 1 - (p.pOwn ?? p.pStreak)).toFixed(3), mo: +(ov ? p.mp : 1 - p.mp).toFixed(3),
      mu: p.mu == null ? null : +p.mu.toFixed(2), proj: +p.proj.toFixed(2),
      tmu: p.tmu == null ? null : +p.tmu.toFixed(2), tp: p.tp == null ? null : +(ov ? p.tp : 1 - p.tp).toFixed(3), ao: null, au: null});
    r[ov ? 'ao' : 'au'] = p.price;
  }
  return Object.values(rows);
}"""

EXPORT_JS = """() => {
  Object.assign(S, {src: 'real', gameF: null, hit: 70, stk: 3, side: 'both', mkt: '', q: '', noChalk: true, mAgree: false, sort: 'streak'});
  const games = {};
  for (const lg of ['nba', 'nfl', 'nhl', 'mlb', 'cfb', 'cbb']) {
    S.lg = lg; const seen = new Set();
    for (const p of filtered()) {
      if (p.game.state === 'post') continue;
      const pk = p.lg + p.pid; if (seen.has(pk)) continue; seen.add(pk);
      const k = p.lg + '|' + p.game.id, arr = games[k] || (games[k] = []);
      if (arr.length >= 5) continue;
      arr.push({name: p.name, team: p.team, mk: p.m.lb, side: p.side, line: p.line, r10: +p.r10.toFixed(2), streak: p.streak,
        book: p.book, price: p.price, fair: p.fair, model: p.model ? (p.model.agree ? 1 : p.model.against ? -1 : 0) : null});
    }
  }
  // every prop on the board, for the dashboard (player page, spotlight, parlay legs)
  const players = {}, r2 = v => v == null ? null : Math.round(v * 100) / 100;
  for (const p of S.props) {
    if (p.game.state === 'post') continue;
    const k = p.lg + '|' + p.pid, P = players[k] || (players[k] = {n: p.name, tm: p.team, g: String(p.game.id), t: p.game.date.toISOString(),
      a: p.game.away.abbr, h: p.game.home.abbr, P: []});
    P.P.push([p.m.k, p.m.lb, p.side, p.line, r2(p.r10), p.streak, r2(p.pStreak), p.price ?? null, p.book || '', p.book ? p.fair ?? null : null]);
  }
  return {updated: new Date().toISOString(), games, streaks: {updated: new Date().toISOString(),
    cols: ['mk', 'label', 'side', 'line', 'r10', 'streak', 'chance', 'price', 'book', 'fair'], players}};
}"""

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 400, "height": 900}, service_workers="block")
    pg.route("https://site.api.espn.com/**", espn)
    pg.goto(SITE + ("&" if "?" in SITE else "?") + "track=1")
    pg.wait_for_function("typeof S!=='undefined' && S.loadedAt && ['cbb','nhl','mlb'].every(lg=>BX[lg] || !S.slate.some(g=>g.lg===lg&&g.state!=='post'))", timeout=90000)
    pg.wait_for_timeout(1500)
    if EXPORT:
        top = pg.evaluate(EXPORT_JS)
        b.close()
        streaks = top.pop("streaks")
        json.dump(top, open(OUT, "w"), separators=(",", ":"))
        json.dump(streaks, open(OUT.replace("top_props.json", "streaks.json"), "w"), separators=(",", ":"))
        print(f"exported {len(streaks['players'])} players to streaks.json")
        print(f"exported top props for {len(top['games'])} games")
        sys.exit(0)
    picks = pg.evaluate(PICK)
    market = pg.evaluate(MARKET_JS)
    b.close()
json.dump(picks, open(OUT, "w"))
json.dump(market, open(OUT.replace(".json", "_market.json"), "w"))
print(f"{len(market)} Kalshi-priced props logged for the market test")
print(f"{len(picks)} picks logged:", {lg: sum(1 for x in picks if x['lg'] == lg) for lg in ('nba', 'nfl', 'nhl', 'mlb', 'cfb', 'cbb')})
