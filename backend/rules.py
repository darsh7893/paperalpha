"""User nudges as enforceable rules.

Darsh types plain English — "don't trade TSLA", "cap trades at $1000",
"no buys after 2 losses in a row" — and the engine enforces it.
Parsing is deliberately simple and transparent: if we can't parse a
nudge into a rule, we store it as free text and show it in the review
instead of silently pretending to enforce it.
"""
import re, time
from . import db

def parse_nudge(text):
    """Return (kind, symbol, max_usd, note) for a plain-English nudge."""
    t = (text or "").strip()
    low = t.lower()
    # don't trade / avoid / skip SYMBOL
    m = re.search(r"(?:don'?t trade|avoid|skip|ban|no more|stop trading)\s+([A-Z]{1,5})\b", t, re.I)
    if m:
        return ("ban_symbol", m.group(1).upper(), 0.0, f"Blocked {m.group(1).upper()}")
    # cap (trades|buys|positions) at $N
    m = re.search(r"cap.*?\$?\s?([\d,]+)", low)
    if m and ("cap" in low or "max" in low):
        return ("max_usd", "", float(m.group(1).replace(",", "")), f"Max ${m.group(1)} per trade")
    # no buys after N losses / cool down after losses
    m = re.search(r"(?:after|following)\s+(\d+)\s+loss", low)
    if m:
        return ("loss_cooldown", "", float(m.group(1)), f"No new buys after {m.group(1)} losses in a row")
    # be more careful / conservative / slower
    if any(w in low for w in ("careful", "conservative", "slower", "less risk", "smaller")):
        return ("max_usd", "", 1000.0, "Conservative: cap trades at $1,000")
    return ("nudge", "", 0.0, "Noted — shown in weekly review, not auto-enforced")

def add_nudge(uid, text):
    kind, symbol, max_usd, note = parse_nudge(text)
    db.add_rule(uid, text, kind=kind, symbol=symbol, max_usd=max_usd)
    return {"kind": kind, "symbol": symbol, "max_usd": max_usd, "note": note}

def check_buy(uid, symbol, usd_amount):
    """Return (allowed: bool, reason: str). Called before every bot/manual buy."""
    rules = db.list_rules(uid)
    # banned symbols
    for r in rules:
        if r["kind"] == "ban_symbol" and r["symbol"] == symbol.upper():
            return False, f"Blocked by your rule: {r['text']}"
    # max trade size
    caps = [r["max_usd"] for r in rules if r["kind"] == "max_usd" and r["max_usd"] > 0]
    if caps and usd_amount > min(caps):
        return False, f"Over your cap of ${min(caps):,.0f} per trade — reduce size or remove the rule"
    # loss cooldown: N consecutive losing sells -> no new buys
    for r in rules:
        if r["kind"] == "loss_cooldown":
            n = int(r["max_usd"] or 2)
            recent = db.recent_trades(uid, 20)
            sells = [t for t in recent if t["side"] == "sell"]
            streak = 0
            for t in sells:
                if (t.get("pnl") or 0) < 0:
                    streak += 1
                else:
                    break
            if streak >= n:
                return False, f"Cooling off: {streak} losses in a row (your rule: pause after {n})"
    return True, ""
