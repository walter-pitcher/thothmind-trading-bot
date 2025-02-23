# Thomind Trading Bot

A small Python project for running multiple automated strategies on event-style prediction markets. It’s async-based, supports paper trading out of the box, and you can plug in your own market data and execution.

**What it does:** A set of independent runners watch live odds, look for short-term moves (e.g. mean reversion), and place small stakes with a simple ladder: win a few in a row and size steps up; lose and it resets. There’s a global daily risk cap and per-runner exposure limits so nothing goes haywire.

**Tech:** Python 3, asyncio, YAML config. Market client is abstracted—the default is a stub that returns fake events and quotes so you can run everything in paper mode without an API. Swap in your own client when you’re ready.

## Setup

```bash
python -m venv .venv
source .venv/Scripts/activate   # Windows Git Bash
# or: .venv\Scripts\activate   # Windows cmd
pip install -r requirements.txt
```

Tweak `config.yaml` if you want (number of runners, stakes, risk limits, etc.), then:

```bash
python main.py
```

You’ll see logs for the quote stream, runner decisions, and paper fills/PnL.

## Config overview

- **mode** – `paper` (default) or `live`
- **venue** – `base_url` and `websocket_url` for the market client (stub ignores these)
- **bots** – `count` (how many runners), `base_stake`
- **ladder** – stake multipliers per win (e.g. 1x → 1.5x → 2x → 3x), `max_win_streak` before reset
- **risk** – daily notional cap, max open per runner, hard drawdown stop
- **event_logic** – lookback window, probability bounds, volatility threshold, cooldown between trades

## Going live

Replace the stub in `core/market_client.py`: implement `EventMarketClient` with real HTTP/websocket calls for your venue, then set `mode: live` in config. Handle API keys and rate limits according to the venue’s docs. The rest of the code (risk, paper engine, bot logic) stays the same; only the client changes.

## Layout

- `main.py` – loads config, builds client + risk manager + runners, runs the quote stream
- `core/types.py` – events, quotes, orders, fills
- `core/market_client.py` – abstract client + `EventMarketClient` stub
- `core/bot.py` – per-event strategy and supervisor
- `core/risk.py` – daily and per-runner limits
- `core/paper_engine.py` – in-memory fill simulation
- `core/logging_utils.py` – logging setup

No warranty—use at your own risk. This is a starting point; adapt and test before putting real money through it.
