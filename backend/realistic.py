"""Realistic execution simulator — makes paper trading behave like live.

Why: plain paper fills at the mid/last price instantly, for free, in any
size. Live you pay (1) bid-ask spread, (2) slippage, (3) commission,
(4) CAD->USD FX, and (5) you can't buy more than the market will sell you.

Defaults are honest for large-cap US stocks from Canada (IBKR-style):
  spread 0.04% (4 bps), slippage 0.08% (8 bps, grows with size),
  commission $0.005/share, min $1/trade, FX 0.20% on the USD value.
These are *estimates* — the point is to stop the bot learning from
fantasy fills, not to predict the exact live fill to the cent.
Toggle off (Fantasy mode) any time to see what the old numbers looked like.
"""
import math

# --- defaults (bps = 1/100th of 1%) ---
SPREAD_BPS = 4.0
SLIPPAGE_BPS = 8.0
SLIPPAGE_PER_1000_BPS = 2.0   # extra slippage per $1,000 above $2,000 trade
COMMISSION_PER_SHARE = 0.005
COMMISSION_MIN = 1.00
FX_BPS = 20.0                 # CAD->USD, charged on buys (and modelled on sells)
MAX_ADV_PCT = 0.01            # never fill more than 1% of avg daily volume

# Rough 20-day avg daily volume (shares) for the watchlist, used when the
# live ADV fetch fails. Large caps only — this is a guardrail, not a quote.
ADV_FALLBACK = {
    "AAPL": 55_000_000, "MSFT": 20_000_000, "NVDA": 180_000_000,
    "TSLA": 90_000_000, "AMZN": 35_000_000, "META": 12_000_000,
    "AMD": 45_000_000, "COIN": 12_000_000, "SPY": 70_000_000,
    "QQQ": 45_000_000,
}

def get_adv(symbol):
    """20-day average daily volume, live if possible, fallback otherwise."""
    try:
        import requests
        r = requests.get(
            f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}",
            params={"range": "1mo", "interval": "1d"}, timeout=8,
            headers={"User-Agent": "Mozilla/5.0"})
        res = r.json()["chart"]["result"][0]
        vols = [v for v in res["indicators"]["quote"][0].get("volume") or [] if v]
        if vols:
            return sum(vols) / len(vols)
    except Exception:
        pass
    return ADV_FALLBACK.get(symbol.upper(), 5_000_000)

def simulate_fill(symbol, side, qty, mid_price, usd_amount=0.0):
    """Return a realistic fill for a paper order.

    side: 'buy' | 'sell'. mid_price: the quoted/last price.
    Returns dict with fill_price, qty_filled, qty_requested, spread_cost,
    slippage_cost, commission, fx_cost, total_cost, partial (bool),
    fantasy_price (what old paper would have used).
    """
    qty = float(qty or 0)
    mid = float(mid_price or 0)
    if qty <= 0 or mid <= 0:
        return {"ok": False, "error": "bad qty/price"}
    # --- size-based slippage ---
    extra = max(0.0, (float(usd_amount or qty * mid) - 2000.0) / 1000.0) * SLIPPAGE_PER_1000_BPS
    slip_bps = SLIPPAGE_BPS + extra
    spread_half = mid * (SPREAD_BPS / 2 / 10000)
    slip = mid * (slip_bps / 10000)
    if side == "buy":
        fill_price = mid + spread_half + slip
    else:
        fill_price = mid - spread_half - slip
    fill_price = max(0.01, round(fill_price, 4))
    # --- liquidity cap: 1% of ADV ---
    adv = get_adv(symbol)
    max_qty = max(1.0, adv * MAX_ADV_PCT)
    qty_filled = min(qty, max_qty)
    partial = qty_filled < qty - 1e-9
    # --- costs (on filled qty only) ---
    gross = qty_filled * mid
    spread_cost = qty_filled * spread_half
    slippage_cost = qty_filled * slip
    commission = max(COMMISSION_MIN, qty_filled * COMMISSION_PER_SHARE)
    fx_cost = gross * (FX_BPS / 10000)
    total_cost = spread_cost + slippage_cost + commission + fx_cost
    return {
        "ok": True, "symbol": symbol.upper(), "side": side,
        "fantasy_price": round(mid, 4), "fill_price": fill_price,
        "qty_requested": round(qty, 4), "qty_filled": round(qty_filled, 4),
        "partial": partial, "adv": int(adv), "max_qty": round(max_qty, 2),
        "spread_cost": round(spread_cost, 2), "slippage_cost": round(slippage_cost, 2),
        "commission": round(commission, 2), "fx_cost": round(fx_cost, 2),
        "total_cost": round(total_cost, 2),
        "slippage_bps": round(slip_bps, 1),
    }

def fantasy_fill(symbol, side, qty, mid_price):
    """Old behaviour, kept for comparison: fill at mid, no costs."""
    return {"ok": True, "symbol": symbol.upper(), "side": side,
            "fantasy_price": round(float(mid_price), 4), "fill_price": round(float(mid_price), 4),
            "qty_requested": round(float(qty), 4), "qty_filled": round(float(qty), 4),
            "partial": False, "adv": 0, "max_qty": 0,
            "spread_cost": 0.0, "slippage_cost": 0.0, "commission": 0.0,
            "fx_cost": 0.0, "total_cost": 0.0, "slippage_bps": 0.0}
