#!/usr/bin/env python3
"""Market watcher: fetches prices, applies the rules in portfolio.json, writes
data/state.js for us.html, and optionally sends Telegram alerts / an AI briefing.

It only alerts. It never places orders.
"""
import argparse
import datetime as dt
import json
import os
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

import server
import trades

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "portfolio.json"
STATE = ROOT / "data" / "state.js"
SENT = ROOT / "data" / "sent.json"
TRADES = ROOT / "data" / "trades.json"
LOCK = threading.RLock()
last_brief = None


def fetch_quote(symbol):
    """Price, previous close and 3-month high (Yahoo Finance, unofficial, may be delayed)."""
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}"
           "?range=3mo&interval=1d")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return parse_chart(json.load(r))


def parse_chart(payload):
    result = payload["chart"]["result"][0]
    price = result["meta"]["regularMarketPrice"]
    day = result["indicators"]["quote"][0]
    closes = [c for c in day["close"] if c is not None]
    highs = [h for h in day.get("high", []) if h is not None]
    # The last bar is the current session, so the previous close is the one before it.
    prev = closes[-2] if len(closes) > 1 else price
    return {"price": price, "prev_close": prev, "high": max(highs + closes + [price]),
            "time": result["meta"].get("regularMarketTime")}


def signals(position, quote, rules, budget_inr):
    """Return [(kind, message)] for one position."""
    sym, price = position["symbol"], quote["price"]
    held = position["qty"] > 0 and position["avg_usd"] > 0
    from_high = (price / quote["high"] - 1) * 100
    day = (price / quote["prev_close"] - 1) * 100
    out = []

    if held:
        pnl = (price / position["avg_usd"] - 1) * 100
        if pnl <= -rules["stop_loss_pct"]:
            out.append(("SELL", f"{sym}: stop-loss hit, {pnl:.1f}% below your average ${position['avg_usd']:.2f}"))
        elif pnl >= rules["take_profit_pct"]:
            out.append(("SELL", f"{sym}: up {pnl:.1f}% on your average, consider booking part"))
        elif from_high <= -rules["trailing_from_high_pct"]:
            out.append(("SELL", f"{sym}: {-from_high:.1f}% off its 3-month high, review the position"))

    room = budget_inr - position.get("invested_inr", 0)
    selling = any(k == "SELL" for k, _ in out)
    if not selling and room > 0 and from_high <= -rules["dip_buy_from_high_pct"]:
        out.append(("BUY", f"{sym}: {-from_high:.1f}% off its 3-month high, ₹{room:,.0f} of budget unused"))

    if abs(day) >= rules["big_daily_move_pct"]:
        out.append(("WATCH", f"{sym}: moved {day:+.1f}% today"))
    return out


def evaluate(config, quotes, fx):
    rows, alerts = [], []
    for p in config["positions"]:
        budget = config["capital_inr"] * p["target_pct"] / 100
        q = quotes.get(p["symbol"])
        row = {**p, "budget_inr": budget, "quote": q}
        if q:
            found = signals(p, q, config["rules"], budget)
            alerts += [{"kind": k, "symbol": p["symbol"], "message": m} for k, m in found]
            row["value_inr"] = p["qty"] * q["price"] * fx if fx else None
            row["buyable_qty"] = max(budget - p.get("invested_inr", 0), 0) / (q["price"] * fx) if fx else None
        rows.append(row)
    return rows, alerts


def send_telegram(text):
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not (token and chat):
        return False
    body = urllib.parse.urlencode({"chat_id": chat, "text": text}).encode()
    urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", body, timeout=20).close()
    return True


def notify_new(alerts):
    """Send each symbol+kind at most once a day."""
    today = dt.date.today().isoformat()
    try:
        sent = json.loads(SENT.read_text())
    except (OSError, ValueError):
        sent = {}
    new = [a for a in alerts if sent.get(f"{a['symbol']}:{a['kind']}") != today]
    if not new:
        return
    try:
        if send_telegram("\n".join(f"[{a['kind']}] {a['message']}" for a in new)):
            sent.update({f"{a['symbol']}:{a['kind']}": today for a in new})
            SENT.write_text(json.dumps(sent))
    except OSError as e:
        print(f"Telegram failed: {type(e).__name__}", file=sys.stderr)  # URL holds the token


def briefing(symbols, alerts):
    """Ask Claude, with web search, what happened to these stocks. Needs `pip install anthropic`."""
    import anthropic

    client = anthropic.Anthropic()
    messages = [{"role": "user", "content": (
        f"Today is {dt.date.today()}. Search recent news for {', '.join(symbols)} and the US market. "
        f"My rule-based signals: {[a['message'] for a in alerts] or 'none'}. "
        "In under 200 words, plain text: what moved them, upcoming events such as earnings, "
        "and whether the news supports or contradicts each signal. Give dates and say what you couldn't verify.")}]
    for _ in range(5):
        with client.beta.messages.stream(
            model="claude-opus-5-6",
            max_tokens=16000,
            output_config={"effort": "medium"},
            tools=[{"type": "web_search_20260318", "name": "web_search", "max_uses": 5}],
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=messages,
        ) as stream:
            response = stream.get_final_message()
        if response.stop_reason != "pause_turn":
            break
        messages.append({"role": "assistant", "content": response.content})
    if response.stop_reason != "end_turn":
        return f"Briefing unavailable (stop reason: {response.stop_reason})."
    return "".join(b.text for b in response.content if b.type == "text").strip()


def run(with_brief=False):
    with LOCK:
        return check(with_brief)


def check(with_brief):
    global last_brief
    saved = trades.load(TRADES)
    config, booked = trades.apply(json.loads(CONFIG.read_text()), saved)
    quotes, errors, fx = {}, [], None
    for sym in [p["symbol"] for p in config["positions"]] + ["INR=X"]:
        try:
            q = fetch_quote(sym)
        except (OSError, ValueError, KeyError, IndexError, TypeError) as e:
            errors.append(f"{sym}: {e}")
            continue
        if sym == "INR=X":
            fx = q["price"]
        else:
            quotes[sym] = q

    rows, alerts = evaluate(config, quotes, fx)
    brief = None
    if with_brief:
        try:
            brief = briefing([p["symbol"] for p in config["positions"]], alerts)
        except Exception as e:  # a failed briefing must not lose the price alerts
            errors.append(f"briefing: {e}")

    state = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "fx": fx,
             "config": config, "rows": rows, "alerts": alerts, "brief": brief or last_brief, "errors": errors,
             "trades": saved, "booked_inr": booked}
    last_brief = brief or last_brief
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text("window.AGENT_STATE = " + json.dumps(state, indent=1) + ";\n")

    notify_new(alerts)
    if brief:
        try:
            send_telegram(brief)
        except OSError as e:
            print(f"Telegram failed: {type(e).__name__}", file=sys.stderr)
    for a in alerts:
        print(f"[{a['kind']}] {a['message']}")
    for e in errors:
        print(f"error: {e}", file=sys.stderr)
    print(f"{len(quotes)} quotes, {len(alerts)} alerts -> {STATE}")
    return not errors


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--loop", type=int, metavar="MINUTES", help="keep checking every N minutes")
    ap.add_argument("--serve", action="store_true",
                    help="open the dashboard on a local address where you can add trades")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--brief", action="store_true", help="add an AI news briefing (first run only in --loop)")
    args = ap.parse_args()
    ok = run(args.brief)
    if args.serve:
        httpd = server.make(args.port, ROOT, CONFIG, TRADES, LOCK, run)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        print(f"Dashboard: http://localhost:{args.port}  (Ctrl+C to stop)")
        args.loop = args.loop or 15
    while args.loop:
        time.sleep(args.loop * 60)
        try:
            run()
        except Exception as e:  # keep watching if one check fails
            print(f"check failed: {e}", file=sys.stderr)
    sys.exit(0 if ok else 1)
