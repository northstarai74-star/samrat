# Portfolio Dashboard

Single-file dashboard (`index.html`): summary, highlights, portfolio map (size = value, colour = return),
sector breakdown, profit and loss by holding, and a filterable holdings table. Light and dark themes.
Open it in a browser; data stays in localStorage. It starts with **sample data** (marked by a badge).

## Load your INDmoney holdings

1. Connect the INDmoney MCP server and sign in (OAuth happens in your client):
   - Claude Code: `claude mcp add --transport http indmoney https://mcp.indmoney.com/mcp` (or use the included `.mcp.json`), then run `/mcp` to authenticate.
   - claude.ai: Settings → Connectors → Add custom connector → the same URL.
2. In that session ask: *"Fetch my INDmoney stock holdings and save them to `portfolio.json` as an array of
   `{symbol, name, sector, qty, avgPrice, ltp}`."*
3. In the dashboard click **Import JSON / CSV** and choose the file.

Field names are matched loosely (`quantity`, `averagePrice`, `lastPrice`, ... also work).
