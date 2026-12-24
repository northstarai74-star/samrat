"""Trades typed into the dashboard. Kept in data/trades.json (not committed);
holdings are portfolio.json plus these trades replayed in order."""
import datetime as dt
import json
import math
import os


def load(path):
    # A damaged file must raise, not be silently replaced by an empty list.
    return json.loads(path.read_text()) if path.exists() else []


def save(path, trades):
    path.parent.mkdir(exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(trades, indent=1))
    os.replace(tmp, path)


def validate(raw, symbols):
    """Return a clean trade dict or raise ValueError with a message for the user."""
    if not isinstance(raw, dict):
        raise ValueError("Invalid trade")
    if raw.get("side") not in ("buy", "sell"):
        raise ValueError("Choose buy or sell")
    if raw.get("symbol") not in symbols:
        raise ValueError("Unknown stock")
    try:
        date = dt.date.fromisoformat(raw.get("date"))
        qty, price, amount = (float(raw.get(k)) for k in ("qty", "price_usd", "amount_inr"))
    except (TypeError, ValueError):
        raise ValueError("Fill in the date, quantity, price and rupee amount") from None
    if not all(math.isfinite(n) and n > 0 for n in (qty, price, amount)):
        raise ValueError("Quantity, price and amount must be more than zero")
    return {"date": date.isoformat(), "side": raw["side"], "symbol": raw["symbol"],
            "qty": qty, "price_usd": price, "amount_inr": amount}


def apply(config, trades):
    """Return (config with updated positions, booked profit in rupees). Raises on overselling."""
    positions = {p["symbol"]: dict(p) for p in config["positions"]}
    booked = 0.0
    for t in trades:
        p = positions.get(t["symbol"])
        if p is None:
            raise ValueError(f"{t['symbol']} has trades but is not in portfolio.json")
        if t["side"] == "buy":
            total = p["qty"] + t["qty"]
            p["avg_usd"] = (p["qty"] * p["avg_usd"] + t["qty"] * t["price_usd"]) / total
            p["qty"] = total
            p["invested_inr"] += t["amount_inr"]
        else:
            if t["qty"] > p["qty"] + 1e-6:
                raise ValueError(f"You only hold {p['qty']:g} {t['symbol']}")
            share = min(t["qty"] / p["qty"], 1)
            cost = p["invested_inr"] * share
            booked += t["amount_inr"] - cost
            p["invested_inr"] -= cost
            p["qty"] -= t["qty"]
            if p["qty"] < 1e-6:
                p.update(qty=0, avg_usd=0, invested_inr=0)
    return {**config, "positions": list(positions.values())}, booked
