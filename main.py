from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Dict

import yaml

from core.bot import BotConfig, BotSupervisor, EventBot
from core.logging_utils import setup_logging
from core.market_client import EventMarketClient
from core.paper_engine import PaperEngine
from core.risk import RiskConfig, RiskManager
from core.types import DataMode, Side


async def run() -> None:
    cfg_path = Path("config.yaml")
    raw_cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))

    setup_logging(level=raw_cfg.get("logging", {}).get("level", "INFO"), json=raw_cfg.get("logging", {}).get("json", False))

    mode_str = raw_cfg.get("mode", "paper").lower()
    mode = DataMode.PAPER_SIM if mode_str == "paper" else DataMode.LIVE

    venue_cfg = raw_cfg.get("venue", {})
    bots_cfg = raw_cfg.get("bots", {})
    ladder_cfg = raw_cfg.get("ladder", {})
    risk_cfg_raw = raw_cfg.get("risk", {})
    event_logic = raw_cfg.get("event_logic", {})

    client = EventMarketClient(
        base_url=venue_cfg.get("base_url", ""),
        websocket_url=venue_cfg.get("websocket_url", ""),
    )

    risk_cfg = RiskConfig(
        daily_notional_cap=float(risk_cfg_raw.get("daily_notional_cap", 1400.0)),
        max_open_per_bot=float(risk_cfg_raw.get("max_open_per_bot", 40.0)),
        hard_drawdown_limit=float(risk_cfg_raw.get("hard_drawdown_limit", 300.0)),
    )
    risk = RiskManager(risk_cfg)

    paper = PaperEngine(starting_cash=0.0)

    events = await client.list_active_events()
    if not events:
        print("No active events returned by client.")
        return

    # Assign each runner to an event; we alternate outcome side for diversity.
    runners: Dict[str, EventBot] = {}
    num_runners = int(bots_cfg.get("count", 12))
    base_stake = float(bots_cfg.get("base_stake", 5.0))
    multipliers = list(map(float, ladder_cfg.get("multipliers", [1.0, 1.5, 2.0, 3.0])))
    max_win_streak = int(ladder_cfg.get("max_win_streak", 3))

    for i in range(num_runners):
        runner_id = f"runner-{i + 1}"
        event = events[0]
        outcome_side = Side.YES if i % 2 == 0 else Side.NO
        event = type(event)(
            event_id=event.event_id + (f"-{outcome_side.value.lower()}" if i > 0 else ""),
            market_id=event.market_id,
            description=event.description,
            outcome_side=outcome_side,
            start_time=event.start_time,
            end_time=event.end_time,
        )

        bot_cfg = BotConfig(
            bot_id=runner_id,
            base_stake=base_stake,
            ladder_multipliers=multipliers,
            max_win_streak=max_win_streak,
            lookback_seconds=int(event_logic.get("lookback_seconds", 120)),
            stddev_threshold=float(event_logic.get("stddev_threshold", 1.2)),
            min_prob=float(event_logic.get("min_prob", 0.25)),
            max_prob=float(event_logic.get("max_prob", 0.80)),
            cooldown_seconds=int(event_logic.get("cooldown_seconds", 30)),
        )

        runners[runner_id] = EventBot(bot_cfg, event, risk, paper)

    supervisor = BotSupervisor(runners)

    event_ids = list({b.event.event_id for b in runners.values()})
    quote_stream = client.stream_quotes(event_ids)

    try:
        await supervisor.handle_quotes_stream(quote_stream)
    finally:
        await client.aclose()


if __name__ == "__main__":
    asyncio.run(run())

