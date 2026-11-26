"""Paper trading execution engine. No real orders — virtual cash only.

Realistic mode (default ON): every fill pays spread + slippage +
commission + FX, and big orders are capped at 1% of avg daily volume
(partial fills). Fantasy mode fills at mid-price for free — kept only
so you can compare what the old numbers looked like.
User nudges (rules) are enforced here, before any buy.
"""
import time
from . import db
from .data import get_price
from .realistic import simulate_fill, fantasy_fill
from .rules import check_buy

MAX_POSITION_PCT = 0.20   # max 20% of equity per symbol
MIN_CASH_RESERVE = 500.0

def equity(uid):
    cash = db.get_cash(uid)
    total = cash
    for p in db.get_positions(uid):
        px = get_price(p["symbol"]) or p["avg_price"]
        total += p["qty"] * px
    return total, cash

def _fill(uid, symbol, side, qty, usd_amount):
    mid = get_price(symbol)
    if not mid:
        return None, {"ok": False, "error": "no price"}
    if db.get_realistic_mode(uid):
        f = simulate_fill(symbol, side, qty, mid, usd_amount)
    else:
        f = fantasy_fill(symbol, side, qty, mid)
    return mid, f

def buy(uid, symbol, usd_amount, bot, reason):
    symbol = symbol.upper()
    allowed, why = check_buy(uid, symbol, usd_amount)
    if not allowed:
        return {"ok": False, "error": why}
    mid = get_price(symbol)
    if not mid:
        return {"ok": False, "error": "no price"}
    eq, cash = equity(uid)
    usd_amount = min(usd_amount, eq * MAX_POSITION_PCT, cash - MIN_CASH_RESERVE)
    if usd_amount < 10:
        return {"ok": False, "error": "insufficient cash / too small"}
    qty_wanted = round(usd_amount / mid, 4)
    _, f = _fill(uid, symbol, "buy", qty_wanted, usd_amount)
    if not f.get("ok"):
        return {"ok": False, "error": f.get("error", "fill failed")}
    qty = f["qty_filled"]
    cost = qty * f["fill_price"] + f["total_cost"]
    # total_cost already includes spread/slippage inside fill_price, so
    # charge only the cash costs (commission + FX) on top of the fill.
    cash_cost = f["commission"] + f["fx_cost"]
    cost = qty * f["fill_price"] + cash_cost
    if cost > cash - MIN_CASH_RESERVE and qty > 0:
        # shrink to what cash allows
        qty = max(0, round((cash - MIN_CASH_RESERVE - cash_cost) / f["fill_price"], 4))
        if qty <= 0:
            return {"ok": False, "error": "insufficient cash after realistic costs"}
        cost = qty * f["fill_price"] + cash_cost
        f = dict(f, qty_filled=qty, partial=True)
    pos = db.get_position(uid, symbol)
    new_qty = pos["qty"] + qty
    avg = (pos["qty"] * pos["avg_price"] + qty * f["fill_price"]) / new_qty if new_qty else 0
    db.set_cash(uid, cash - cost)
    db.upsert_position(uid, symbol, new_qty, avg)
    db.log_trade(uid, time.time(), symbol, "buy", qty, f["fill_price"], bot, reason,
                 pnl=-cash_cost, fill=f, gross_pnl=0)
    out = {"ok": True, "qty": qty, "price": f["fill_price"], "mid_price": mid,
           "mode": "realistic" if db.get_realistic_mode(uid) else "fantasy",
           "costs": {"spread+slippage": round(f["spread_cost"] + f["slippage_cost"], 2),
                     "commission": f["commission"], "fx": f["fx_cost"],
                     "total": f["total_cost"]},
           "partial_fill": f["partial"]}
    if f["partial"]:
        out["note"] = f"Partial fill: wanted {f['qty_requested']} shares, got {qty} (1% ADV cap)"
    return out

def sell(uid, symbol, qty=None, bot="manual", reason="manual sell"):
    symbol = symbol.upper()
    mid = get_price(symbol)
    if not mid:
        return {"ok": False, "error": "no price"}
    pos = db.get_position(uid, symbol)
    if pos["qty"] <= 0:
        return {"ok": False, "error": "no position"}
    qty_wanted = pos["qty"] if qty is None else min(qty, pos["qty"])
    _, f = _fill(uid, symbol, "sell", qty_wanted, qty_wanted * mid)
    if not f.get("ok"):
        return {"ok": False, "error": f.get("error", "fill failed")}
    qty = f["qty_filled"]
    gross_pnl = (f["fill_price"] - pos["avg_price"]) * qty
    cash_cost = f["commission"] + f["fx_cost"]
    # spread/slippage are already inside fill_price; net PnL = gross - cash costs
    net_pnl = gross_pnl - cash_cost
    proceeds = qty * f["fill_price"] - cash_cost
    cash = db.get_cash(uid)
    db.set_cash(uid, cash + proceeds)
    db.upsert_position(uid, symbol, pos["qty"] - qty, pos["avg_price"])
    db.log_trade(uid, time.time(), symbol, "sell", qty, f["fill_price"], bot, reason,
                 pnl=net_pnl, fill=f, gross_pnl=gross_pnl)
    db.update_bot_stats(bot, net_pnl > 0, net_pnl)
    return {"ok": True, "qty": qty, "price": f["fill_price"], "mid_price": mid,
            "pnl": round(net_pnl, 2), "gross_pnl": round(gross_pnl, 2),
            "mode": "realistic" if db.get_realistic_mode(uid) else "fantasy",
            "costs": {"spread+slippage": round(f["spread_cost"] + f["slippage_cost"], 2),
                      "commission": f["commission"], "fx": f["fx_cost"],
                      "total": f["total_cost"]},
            "partial_fill": f["partial"]}

def sell_all(uid, bot="manual", reason="sell all"):
    return [sell(uid, p["symbol"], bot=bot, reason=reason) for p in db.get_positions(uid)]
