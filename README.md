# Streak Board

Prop streak board for NBA and NFL: hit rates at the line (last 5 / last 10 / season), current streaks, matchup vs position, Kalshi lines with fair odds and edge, a line-move ticker, and the full slate with your model's side.

Live: https://kfarris85.github.io/streak-board/

**Data**
- Box scores, defense-vs-position, injuries, line history and model picks: read straight from the Game Center feed (`kfarris85.github.io/dashboard/data/`). Nothing new to maintain.
- Prop lines: `data/kalshi.json`, written by `scripts/kalshi_props.py` (workflow **Kalshi lines**, every 30 min 7am–6pm CT, hourly in the evening). Kalshi's public market data, no key. A "25+" contract = Over 24.5; the main line is the rung priced closest to 50¢; odds include Coinbase's fee, 2¢ a contract (`FEE` in the script).
- Price check: `data/dk.json`, DraftKings player props from ESPN's odds feed (`scripts/dk_props.py`, same workflow; NBA, NHL, NFL, MLB; frozen at game time). Kalshi's line is the main one (the owner bets through Coinbase, which routes to Kalshi); DraftKings' chance is shown at the same number, his streak at both when they differ. Props only DraftKings lists sit on the **DK only** tab.
- Props no book lists (all college props) sit on the **Estimated** tab at a line set from the player's own average: no odds, no picks, not in the record.
- Track record restarted Dec 23 2026 on Kalshi lines only (`REC_START`); the old one is still on the Record page.
- Self-learning: every day the board refits its chance on the graded picks, and re-measures on every priced prop (`data/mlog/`) how much to trust the model over the price. Right now that is 0%, so the chance is the market's. It rises by itself if the model starts winning.
- Test projection (Dec 26 2026): expected playing time x rate x defense x teammates out, shown as TEST on NBA, college basketball, NHL (not saves) and MLB (not outs) props. Logged (`tp` in `data/mlog/`) and graded daily on the Record page. It never changes a chance, the sort or a pick. NFL and college football tested no better, so they don't have it. Settings: `TP` in index.html.
- Slate: ESPN scoreboard (DraftKings odds).

Statistical info, not betting advice.
- Dark only since Dec 24 2026. Job failures email the owner through a GitHub issue (scripts/notify.py).
