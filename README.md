# Streak Board

Prop streak board for NBA and NFL: hit rates at the line (last 5 / last 10 / season), current streaks, matchup vs position, Kalshi lines with fair odds and edge, a line-move ticker, and the full slate with your model's side.

Live: https://kfarris85.github.io/streak-board/

**Data**
- Box scores, defense-vs-position, injuries, line history and model picks: read straight from the Game Center feed (`kfarris85.github.io/dashboard/data/`). Nothing new to maintain.
- Prop lines: `data/kalshi.json`, written by `scripts/kalshi_props.py` (workflow **Kalshi lines**, every 30 min 7am–6pm CT, hourly in the evening). Kalshi's public market data, no key. A "25+" contract = Over 24.5; the main line is the rung priced closest to 50¢; odds include Coinbase's fee, 2¢ a contract (`FEE` in the script).
- Main lines: `data/dk.json`, DraftKings player props from ESPN's odds feed (`scripts/dk_props.py`, same workflow; NBA, NHL, NFL, MLB; frozen at game time). Kalshi's line is used when DraftKings has none, and shown next to it when the numbers differ.
- Props no book lists (all college props) sit on the **Estimated** tab at a line set from the player's own average: no odds, no picks, not in the record.
- Track record restarted Dec 23 2026 on real lines only (`REC_START`); the old one is still on the Record page.
- Slate: ESPN scoreboard (DraftKings odds).

Statistical info, not betting advice.
