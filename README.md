# Streak Board

Prop streak board for NBA and NFL: hit rates at the line (last 5 / last 10 / season), current streaks, matchup vs position, Kalshi lines with fair odds and edge, a line-move ticker, and the full slate with your model's side.

Live: https://kfarris85.github.io/streak-board/

**Data**
- Box scores, defense-vs-position, injuries, line history and model picks: read straight from the Game Center feed (`kfarris85.github.io/dashboard/data/`). Nothing new to maintain.
- Prop lines: `data/kalshi.json`, written by `scripts/kalshi_props.py` (workflow **Kalshi lines**, every 30 min 7am–6pm CT, hourly in the evening). Kalshi's public market data, no key. A "25+" contract = Over 24.5; the main line is the rung priced closest to 50¢; odds include Kalshi's fee.
- Players Kalshi doesn't list get an **est. line** at their projection.
- Slate: ESPN scoreboard (DraftKings odds).

Statistical info, not betting advice.
