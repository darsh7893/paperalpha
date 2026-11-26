# PaperAlpha — AI Paper Trading Platform

Mobile-first paper trading platform with learning AI bots. **No real money. Virtual $100,000.**

## What it does
- 📱 Mobile-friendly web app (installable PWA — use from your phone browser)
- 🔐 Login + multi-user: everyone who signs up gets their own virtual $100,000. First signup is admin.
- 🤖 3 bots that paper-trade automatically (per user, toggleable in the app):
  - **News Sentiment Bot** — reads headlines, scores sentiment, bets on momentum
  - **Momentum Bot** — SMA crossover + RSI strategy
  - **Ensemble Learner** — tracks which bot/params win, shifts capital to winners over time (it *learns*)
- 📊 Live-ish prices (free Yahoo Finance), portfolio dashboard, trade history
- 🧪 100% paper trading — no broker, no real orders

## What "AI" is actually in here (no API keys needed)
- **News bot:** VADER, a small NLP sentiment model running locally — scores headlines −1…+1. No LLM, no API.
- **Momentum bot:** not AI at all — pure math (moving averages + RSI).
- **Learner:** genuine online machine learning — an epsilon-greedy multi-armed bandit that reallocates
  capital toward whichever bot actually makes money, plus tiny evolutionary mutations of the loser's
  parameters. It learns from experience, not from pretraining.
- Not in here (yet): LLM reasoning / deep-learning price prediction. A Groq free-tier "analyst agent"
  that writes a rationale per trade would be the natural next upgrade — the engine is already modular for it.

## Free alternatives in the market
| Tool | Free? | What it is |
|---|---|---|
| **Alpaca** | Yes (paper trading free) | Commission-free API brokerage, unlimited virtual cash. Best if you later go live. You bring the AI. |
| **Freqtrade** | 100% open source | Python crypto bot, backtesting + paper + ML hyperopt. Steep learning curve. |
| **Hummingbot** | 100% open source | Market-making / arbitrage framework, 50+ exchanges. |
| **OctoBot** | 100% open source | Community AI trading bot with web UI. |
| **QuantConnect** | Free tier | Cloud backtesting + Alpaca integration. |

None of them does "news sentiment + self-improving ensemble" out of the box for free — that's what PaperAlpha adds.

## Quick start (local)
```bash
pip install -r requirements.txt
python -m backend.app
# open http://localhost:8000
```

## Run bots
```bash
python bot_runner.py --once      # single cycle (test)
python bot_runner.py              # loop every 15 min
```

## Deploy live (free)
- **Render:** connect repo → New Web Service → `render.yaml` handles it
- **Railway / Fly.io:** `Dockerfile` included
- Then open the URL on your phone → Add to Home Screen → it behaves like an app

## Persistence (important!)
Render's free tier wipes the local filesystem on every redeploy — without this,
every account, trade, and the bots' learning would be deleted on each deploy.
Set `DATABASE_URL` (Render dashboard → service → Environment) to use a free
Neon Postgres database instead — accounts then survive redeploys forever:

1. Sign up at neon.tech (GitHub login), create a project + database
2. Copy the connection string from the dashboard (starts with `postgresql://`)
3. In Render: add `DATABASE_URL` = the connection string
4. Save (triggers a redeploy). Sign up fresh once in the app — that account now persists.

Without this var the app falls back to a local SQLite file (fine for local dev).

## Realistic mode — paper that behaves like live (Nov 26, 2026)
Plain paper fills at mid-price, instantly, for free, in any size — live
never does that. Realistic mode (default ON, toggle in the app) charges
every fill: spread 4bps + slippage 8bps (grows with size) + $0.005/share
commission (min $1) + 0.20% CAD→USD FX, and caps fills at 1% of avg
daily volume (partial fills). Every trade logs its fantasy price, fill
price, and cost breakdown, so you can see gross P&L vs net P&L and total
friction paid. Fantasy mode is kept for comparison only.

## Nudges + weekly self-review — you steer, I watch myself
- **Nudge the bot** (in the app): type plain English — "don't trade
  TSLA", "cap trades at $1000", "no buys after 2 losses" — and the
  engine enforces it on every buy. Unparseable nudges are stored and
  shown in the review instead of silently ignored.
- **Weekly self-review** (in the app, or `python bot_runner.py --review`):
  Muse looks at closed trades, per-bot win rate *after* costs, friction
  as % of gross, and losing symbols, then proposes 1–2 concrete changes
  (e.g. raise news buy threshold 0.25 → 0.30, pause NVDA). Nothing
  changes until you tap Approve — approving applies the param change
  or adds the rule. Rejecting leaves settings untouched.

## How the learning works
1. Every bot decision + outcome is logged to SQLite (`trades.db`)
2. `learner.py` scores each strategy on rolling 7-day Sharpe / win-rate
3. Capital allocation rebalances toward winners (epsilon-greedy bandit)
4. Losing params get mutated slightly (tiny evolutionary step)
5. Over weeks, the ensemble drifts toward what actually worked *in your paper market*
6. DB schema v3 migrates in place (no data loss) — trade cost fields,
   `user_rules`, and `reviews` tables added Nov 26, 2026. Also fixed:
   manual sells crashed (`update_bot_stats` on a missing "manual" row).

## Disclaimer
Educational project. Not financial advice. Paper trading only — this app cannot place real orders.
