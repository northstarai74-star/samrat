# Portfolio Dashboard

Single-file dashboard (`index.html`): KPIs, sector allocation, gainers/losers, sortable holdings table.
Open it in a browser; data stays in localStorage. It starts with **sample data** (marked by a badge).

## Load your INDmoney holdings

1. Connect the INDmoney MCP server and sign in (OAuth happens in your client):
   - Claude Code: `claude mcp add --transport http indmoney https://mcp.indmoney.com/mcp` (or use the included `.mcp.json`), then run `/mcp` to authenticate.
   - claude.ai: Settings → Connectors → Add custom connector → the same URL.
2. In that session ask: *"Fetch my INDmoney stock holdings and save them to `holdings.json` as an array of
   `{symbol, name, sector, qty, avgPrice, ltp}`."*
3. In the dashboard click **Import JSON / CSV** and choose the file.

Field names are matched loosely (`quantity`, `averagePrice`, `lastPrice`, ... also work).

## US market tracker

`us.html` shows the plan against what you hold; `agent/watch.py` checks prices and raises SELL / BUY / WATCH
signals. **It only alerts. You place orders yourself in your broker app.**

```bash
python3 agent/watch.py --serve      # dashboard at http://localhost:8000, checks every 15 minutes
python3 agent/watch.py              # check once, then open us.html (view only)
python3 agent/watch.py --loop 15    # keep checking every 15 minutes
```

**After each buy or sell**, add it under **Add a trade** in the dashboard (needs `--serve`). Trades are saved in
`data/trades.json` on your computer only and are not committed, so back that file up.
Leave `qty`, `avg_usd` and `invested_inr` in `portfolio.json` at 0 unless you held shares before using the form.
Change `rules` there to make signals tighter or looser; the defaults are placeholders, not recommendations.

Optional:
- **Phone alerts:** set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` (create a bot with @BotFather).
- **AI news briefing:** `pip install anthropic`, set `ANTHROPIC_API_KEY`, add `--brief`. API use is billed.
  Only tickers and signal text are sent, not your quantities (signal text can include average price and unused budget).

Prices come from Yahoo Finance's unofficial endpoint: they can be delayed or stop working.
Tests: `python3 -m unittest discover tests`
