from __future__ import annotations

import asyncio
import itertools
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Dict, Optional

from .logging_utils import get_logger
from .market_client import RollingWindow
from .paper_engine import PaperEngine
from .risk import RiskManager
from .types import EventInfo, Order, OrderStatus, OrderType, Quote, Side


@dataclass
class BotConfig:
    bot_id: str
    base_stake: float
    ladder_multipliers: list[float]
    max_win_streak: int
    lookback_seconds: int
    stddev_threshold: float
    min_prob: float
    max_prob: float
    cooldown_seconds: int


class EventBot:
    """
    Single-event strategy: stake ladder, win-streak cap, and
    volatility-based entry/exit.
    """

    def __init__(
        self,
        cfg: BotConfig,
        event: EventInfo,
        risk: RiskManager,
        paper: PaperEngine,
    ) -> None:
        self.cfg = cfg
        self.event = event
        self.risk = risk
        self.paper = paper

        self._log = get_logger("EventBot", bot_id=cfg.bot_id, event_id=event.event_id)
        self._rolling = RollingWindow(max_len=max(10, cfg.lookback_seconds // 5))

        self._ladder_index = 0
        self._win_streak = 0
        self._last_exit_time: Optional[datetime] = None

        self._position_open = False

    def _current_stake(self) -> float:
        multiplier = self.cfg.ladder_multipliers[self._ladder_index]
        return self.cfg.base_stake * multiplier

    def _advance_ladder_on_win(self) -> None:
        if self._win_streak + 1 >= self.cfg.max_win_streak:
            # reset cycle
            self._log.info(
                "Win cycle complete, resetting ladder",
                extra={"win_streak": self._win_streak + 1},
            )
            self._ladder_index = 0
            self._win_streak = 0
        else:
            self._win_streak += 1
            self._ladder_index = min(self._ladder_index + 1, len(self.cfg.ladder_multipliers) - 1)

    def _reset_on_loss(self) -> None:
        self._log.info("Resetting on loss", extra={"win_streak": self._win_streak})
        self._ladder_index = 0
        self._win_streak = 0

    def _cooldown_active(self, now: datetime) -> bool:
        if self._last_exit_time is None:
            return False
        return (now - self._last_exit_time).total_seconds() < self.cfg.cooldown_seconds

    async def on_quote(self, quote: Quote) -> None:
        now = quote.ts
        price = quote.yes_price if self.event.outcome_side == Side.YES else quote.no_price

        self._rolling.add(price)
        mean = self._rolling.mean()
        std = self._rolling.std()

        time_to_end = (self.event.end_time - now).total_seconds()
        if time_to_end <= 0:
            return

        if mean is None or std is None:
            return

        if not (self.cfg.min_prob <= price <= self.cfg.max_prob):
            return

        if self._cooldown_active(now):
            return

        z = (price - mean) / (std if std > 1e-6 else 1e-6)

        # Core asymmetry: look for negative deviations (cheap entries) and exit on mean reversion
        if not self._position_open:
            if z < -self.cfg.stddev_threshold and time_to_end > 30:
                await self._try_open_position(now, quote, price, z)
        else:
            # If price has reverted towards mean or overshot in the other direction, exit.
            if z > -0.3 or time_to_end < 20:
                await self._try_close_position(now, quote, price, z)

    async def _try_open_position(self, now: datetime, quote: Quote, price: float, z: float) -> None:
        stake = self._current_stake()
        if not self.risk.check_can_open(self.cfg.bot_id, stake):
            self._log.info(
                "Risk blocked new entry",
                extra={"stake": stake, "price": price, "z": z},
            )
            return

        order = Order(
            id=str(uuid.uuid4()),
            event_id=self.event.event_id,
            market_id=self.event.market_id,
            side=self.event.outcome_side,
            size=stake,
            price=None,
            order_type=OrderType.MARKET,
            ts=now,
        )

        status, fill, realized = self.paper.execute_order(order, quote)
        if status != OrderStatus.FILLED or fill is None:
            self._log.warning("Paper engine did not fill order", extra={"order_id": order.id})
            return

        self._position_open = True
        self.risk.register_fill(self.cfg.bot_id, stake)
        self._log.info(
            "Opened position",
            extra={
                "stake": stake,
                "price": price,
                "z": z,
                "ladder_index": self._ladder_index,
                "win_streak": self._win_streak,
            },
        )

    async def _try_close_position(self, now: datetime, quote: Quote, price: float, z: float) -> None:
        stake = self._current_stake()

        # Exit size equals current ladder stake for simplicity. In a real setup,
        # you would look up actual position size from PaperEngine.
        order = Order(
            id=str(uuid.uuid4()),
            event_id=self.event.event_id,
            market_id=self.event.market_id,
            side=Side.NO if self.event.outcome_side == Side.YES else Side.YES,
            size=stake,
            price=None,
            order_type=OrderType.MARKET,
            ts=now,
        )

        status, fill, realized = self.paper.execute_order(order, quote)
        if status != OrderStatus.FILLED or fill is None:
            self._log.warning("Paper engine did not fill exit", extra={"order_id": order.id})
            return

        self._position_open = False
        self._last_exit_time = now
        self.risk.register_close(self.cfg.bot_id, stake, realized)

        if realized > 0:
            self._advance_ladder_on_win()
        else:
            self._reset_on_loss()

        self._log.info(
            "Closed position",
            extra={
                "stake": stake,
                "price": price,
                "z": z,
                "realized": realized,
                "ladder_index": self._ladder_index,
                "win_streak": self._win_streak,
            },
        )


class BotSupervisor:
    """Distributes quote stream to runners by event."""

    def __init__(self, bots: Dict[str, EventBot]) -> None:
        self.bots = bots
        self._log = get_logger("BotSupervisor")

    async def handle_quotes_stream(self, quote_stream) -> None:
        async for quote in quote_stream:
            for bot in self.bots.values():
                if bot.event.event_id == quote.event_id:
                    await bot.on_quote(quote)

