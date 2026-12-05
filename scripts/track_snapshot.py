"""Log today's Streak Board (workflow "Track record").

    python3 scripts/track_snapshot.py <out.json> [site_url]

Opens the live Streak Board in a headless browser with the default filters (hit L10 >= 70%,
streak >= 3, heavy chalk hidden), and writes the top 25 players (his lead prop) for All leagues
and for each league, for games starting in the next 26 hours. ESPN blocks browser requests from
GitHub's servers, so ESPN calls are fetched server-side and handed to the page.
"""
import sys, json, urllib.request
from playwright.sync_api import sync_playwright

OUT = sys.argv[1]
SITE = sys.argv[2] if len(sys.argv) > 2 else "https://kfarris85.github.io/streak-board/"

def espn(route):
    try:
        req = urllib.request.Request(route.request.url, headers={"User-Agent": "Mozilla/5.0"})
        body, st = urllib.request.urlopen(req, timeout=30).read(), 200
    except Exception as e:
        body, st = str(e).encode(), getattr(e, "code", 502)
    route.fulfill(status=st, body=body, headers={"access-control-allow-origin": "*", "content-type": "application/json"})

PICK = """() => {
  const now = Date.now(), recs = {};
  Object.assign(S, {hit: 70, stk: 3, side: 'both', mkt: '', q: '', noChalk: true});
  for (const lg of ['all', 'nba', 'nfl', 'cfb', 'cbb']) {
    S.lg = lg; const seen = new Set(), leads = [];
    for (const p of filtered()) { const k = p.lg + p.pid; if (seen.has(k)) continue; seen.add(k);
      if (p.game.state === 'pre' && p.game.date > now && p.game.date - now < 26 * 3600e3) leads.push(p); }
    leads.slice(0, 25).forEach((p, i) => {
      const k = [ymd(p.game.date), p.lg, p.game.id, p.pid, p.m.k, p.side].join('|');
      const r = recs[k] || (recs[k] = {k, d: ymd(p.game.date), t: p.game.date.toISOString(), lg: p.lg, gid: p.game.id, pid: p.pid,
        name: p.name, pos: p.pos, team: p.team, opp: p.oppName || p.opp, home: p.home, mk: p.m.k, mkl: p.m.lb, side: p.side, line: p.line,
        price: p.price, fair: p.fair, book: p.book, p: +p.p.toFixed(3), r10: +p.r10.toFixed(2), r5: +p.r5.toFixed(2), rs: +p.rs.toFixed(2),
        streak: p.streak, n: p.n, score: +p.score.toFixed(1), proj: +p.proj.toFixed(2), drank: p.rank, ranks: {}});
      r.ranks[lg] = i + 1;
    });
  }
  return Object.values(recs);
}"""

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 400, "height": 900}, service_workers="block")
    pg.route("https://site.api.espn.com/**", espn)
    pg.goto(SITE + ("&" if "?" in SITE else "?") + "track=1")
    pg.wait_for_function("typeof S!=='undefined' && S.loadedAt && (typeof BX==='undefined' || BX.cbb || !S.slate.some(g=>g.lg==='cbb'&&g.state==='pre'))", timeout=90000)
    pg.wait_for_timeout(1500)
    picks = pg.evaluate(PICK)
    b.close()
json.dump(picks, open(OUT, "w"))
print(f"{len(picks)} picks logged:", {lg: sum(1 for x in picks if x['lg'] == lg) for lg in ('nba', 'nfl', 'cfb', 'cbb')})
