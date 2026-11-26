"""Weekly self-review: Muse watches its own bots, with evidence.

Every review looks at closed trades (sells) in the period and answers:
  - which bot actually made money *after* realistic costs?
  - how much did friction (spread/slippage/commission/FX) eat?
  - what pattern kept losing? (news buys, momentum chases, one symbol?)
  - what 1-2 concrete changes should we test next?
Proposals are stored as pending — nothing changes until Darsh approves
one in the app (or says so in chat). Approving applies the param/rule.
"""
import time, json
from collections import defaultdict
from . import db
from .learner import params as learner_params

def _closed_trades(uid, since):
    trades = db.recent_trades(uid, 500)
    return [t for t in trades if t["side"] == "sell" and t["ts"] >= since]

def generate_review(uid=None, days=7):
    admin = db.admin_user()
    uid = uid or (admin["id"] if admin else 1)
    now = time.time()
    since = now - days * 86400
    sells = _closed_trades(uid, since)
    stats = db.get_bot_stats()
    friction = db.friction_totals(uid, since)
    # per-bot + per-symbol breakdown
    by_bot = defaultdict(lambda: {"trades": 0, "wins": 0, "pnl": 0.0, "gross": 0.0, "cost": 0.0})
    by_sym = defaultdict(lambda: {"trades": 0, "wins": 0, "pnl": 0.0})
    for t in sells:
        b = by_bot[t["bot"] or "manual"]
        b["trades"] += 1
        b["wins"] += 1 if (t.get("pnl") or 0) > 0 else 0
        b["pnl"] += t.get("pnl") or 0
        b["gross"] += t.get("gross_pnl") or t.get("pnl") or 0
        b["cost"] += t.get("total_cost") or 0
        s = by_sym[t["symbol"]]
        s["trades"] += 1
        s["wins"] += 1 if (t.get("pnl") or 0) > 0 else 0
        s["pnl"] += t.get("pnl") or 0
    # biggest losers / winners
    ranked = sorted(sells, key=lambda t: t.get("pnl") or 0)
    worst = [{"symbol": t["symbol"], "pnl": round(t.get("pnl") or 0, 2),
              "bot": t["bot"], "reason": (t.get("reason") or "")[:120]}
             for t in ranked[:3]]
    best = [{"symbol": t["symbol"], "pnl": round(t.get("pnl") or 0, 2),
             "bot": t["bot"], "reason": (t.get("reason") or "")[:120]}
            for t in ranked[-3:][::-1] if ranked]
    total_pnl = sum((t.get("pnl") or 0) for t in sells)
    total_gross = sum((t.get("gross_pnl") or t.get("pnl") or 0) for t in sells)
    total_cost = sum((t.get("total_cost") or 0) for t in sells)
    friction_pct = round(total_cost / abs(total_gross) * 100, 1) if total_gross else 0.0
    # worst symbol
    worst_sym = sorted(by_sym.items(), key=lambda kv: kv[1]["pnl"])[:1]
    summary = {
        "period_days": days, "trades_closed": len(sells),
        "net_pnl": round(total_pnl, 2), "gross_pnl": round(total_gross, 2),
        "friction_paid": round(total_cost, 2), "friction_pct_of_gross": friction_pct,
        "friction_breakdown": friction,
        "by_bot": {k: {"trades": v["trades"],
                       "win_rate": round(v["wins"] / v["trades"] * 100) if v["trades"] else 0,
                       "net_pnl": round(v["pnl"], 2), "gross_pnl": round(v["gross"], 2),
                       "cost": round(v["cost"], 2)} for k, v in by_bot.items()},
        "by_symbol": {k: {"trades": v["trades"], "win_rate": round(v["wins"] / v["trades"] * 100) if v["trades"] else 0,
                         "net_pnl": round(v["pnl"], 2)} for k, v in by_sym.items()},
        "worst_trades": worst, "best_trades": best,
        "weights": {b: s.get("weight") for b, s in stats.items()},
        "params": learner_params(),
        "rules_active": [r["text"] for r in db.list_rules(uid)],
        "note": "Paper only. No real money. Friction = spread + slippage + commission + FX.",
    }
    proposals = _propose(by_bot, by_sym, total_cost, total_gross, sells, learner_params())
    rid = db.save_review(since, now, summary, proposals)
    return {"id": rid, "summary": summary, "proposals": proposals, "status": "pending"}

def _propose(by_bot, by_sym, total_cost, total_gross, sells, params):
    props = []
    pid = 0
    def add(title, why, change, risk):
        nonlocal pid
        pid += 1
        props.append({"id": pid, "title": title, "why": why, "change": change,
                      "risk": risk, "status": "pending"})
    # 1. News bot losing -> raise its bar
    news = by_bot.get("news")
    if news and news["trades"] >= 3:
        wr = news["wins"] / news["trades"] if news["trades"] else 0
        if news["pnl"] < 0 or wr < 0.4:
            cur = (params.get("news") or {}).get("buy_th", 0.25)
            add("News bot: raise the buy bar",
                f"News bot closed {news['trades']} trades, {round(wr*100)}% win, net ${news['pnl']:.2f}. "
                "It's buying headlines that are already priced in.",
                {"type": "param", "bot": "news", "key": "buy_th",
                 "old": cur, "new": round(min(0.5, cur + 0.05), 2)},
                "Fewer news trades; may miss a real mover.")
    # 2. Momentum losing -> tighten RSI / slow down
    mom = by_bot.get("momentum")
    if mom and mom["trades"] >= 3 and (mom["pnl"] < 0 or (mom["wins"] / mom["trades"] < 0.4)):
        cur_fast = (params.get("momentum") or {}).get("fast", 5)
        add("Momentum bot: slow the crossover",
            f"Momentum closed {mom['trades']} trades, net ${mom['pnl']:.2f}. "
            "Fast crossovers are whipsawing — buying tops, selling bottoms.",
            {"type": "param", "bot": "momentum", "key": "fast",
             "old": cur_fast, "new": cur_fast + 2},
            "Slower entries; may enter trends later.")
    # 3. Friction eating profits -> smaller trades
    if total_gross > 0 and total_cost > 0.25 * abs(total_gross):
        add("Friction is eating the win — shrink trade size",
            f"Friction paid ${total_cost:.2f} vs gross ${total_gross:.2f} "
            f"({round(total_cost/abs(total_gross)*100)}%). Small, frequent trades lose most to costs.",
            {"type": "rule", "text": "Cap trades at $1,000 until friction falls below 15% of gross"},
            "Less exposure per trade; slower compounding.")
    # 4. One symbol keeps losing -> ban it for now
    for sym, s in sorted(by_sym.items(), key=lambda kv: kv[1]["pnl"]):
        if s["trades"] >= 2 and s["pnl"] < -100:
            add(f"Pause {sym} — it keeps losing",
                f"{sym}: {s['trades']} closed trades, net ${s['pnl']:.2f}. "
                "The bots keep re-entering the same loser.",
                {"type": "rule", "text": f"Don't trade {sym}"},
                f"No {sym} trades until you lift the rule.")
            break
    # 5. Not enough data yet
    if not props:
        if len(sells) < 3:
            add("Not enough closed trades yet — keep paper trading",
                f"Only {len(sells)} closed trades in this period. The learner needs 10+ "
                "closed trades before a change is evidence, not noise.",
                {"type": "none"},
                "No change. Just more data.")
        else:
            add("No change this week — bots are behaving",
                f"{len(sells)} closed trades, net ${sum((t.get('pnl') or 0) for t in sells):.2f}, "
                "no bot or symbol is clearly broken. Keep the current settings.",
                {"type": "none"},
                "No change.")
    return props

def apply_proposal(review_id, proposal_id, uid=None):
    """Approve a proposal: apply its param change or add its rule."""
    rev = None
    for r in db.list_reviews(50):
        if r["id"] == review_id:
            rev = r; break
    if not rev:
        return {"ok": False, "error": "review not found"}
    props = rev["proposals"]
    target = next((p for p in props if p["id"] == proposal_id), None)
    if not target:
        return {"ok": False, "error": "proposal not found"}
    ch = target.get("change") or {}
    applied = ""
    if ch.get("type") == "param":
        # update bot_stats params via learner's setter path
        from . import db as _db
        stats = _db.get_bot_stats()
        cur = {}
        try:
            cur = json.loads((stats.get(ch["bot"]) or {}).get("params") or "{}")
        except Exception:
            cur = {}
        cur[ch["key"]] = ch["new"]
        _db.set_bot_params(ch["bot"], cur)
        applied = f"{ch['bot']}.{ch['key']}: {ch['old']} → {ch['new']}"
    elif ch.get("type") == "rule":
        admin = db.admin_user()
        who = uid or (admin["id"] if admin else 1)
        from .rules import add_nudge
        add_nudge(who, ch["text"])
        applied = f"Rule added: {ch['text']}"
    else:
        applied = "No change (observation only)"
    target["status"] = "approved"
    target["applied"] = applied
    db.update_review_proposals(review_id, props, status="reviewed")
    return {"ok": True, "applied": applied}

def reject_proposal(review_id, proposal_id):
    for r in db.list_reviews(50):
        if r["id"] == review_id:
            props = r["proposals"]
            t = next((p for p in props if p["id"] == proposal_id), None)
            if not t:
                return {"ok": False, "error": "proposal not found"}
            t["status"] = "rejected"
            db.update_review_proposals(review_id, props, status="reviewed")
            return {"ok": True}
    return {"ok": False, "error": "review not found"}
