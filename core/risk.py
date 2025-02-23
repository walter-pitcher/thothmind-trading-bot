from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Dict

from .logging_utils import get_logger


@dataclass
class RiskConfig:
    daily_notional_cap: float
    max_open_per_bot: float
    hard_drawdown_limit: float


class RiskManager:
    def __init__(self, cfg: RiskConfig) -> None:
        self.cfg = cfg
        self._log = get_logger("RiskManager")
        self._day = date.today()
        self._day_notional: float = 0.0
        self._open_exposure_by_bot: Dict[str, float] = {}
        self._realized_pnl: float = 0.0

    def _roll_day_if_needed(self) -> None:
        today = date.today()
        if today != self._day:
            self._log.info("Rolling risk day", extra={"prev_day": str(self._day), "new_day": str(today)})
            self._day = today
            self._day_notional = 0.0
            self._open_exposure_by_bot.clear()

    def register_fill(self, bot_id: str, notional: float) -> None:
        self._roll_day_if_needed()
        self._day_notional += abs(notional)
        self._open_exposure_by_bot[bot_id] = self._open_exposure_by_bot.get(bot_id, 0.0) + abs(notional)
        self._log.debug(
            "Registered fill",
            extra={
                "bot_id": bot_id,
                "notional": notional,
                "day_notional": self._day_notional,
                "open_exposure": self._open_exposure_by_bot[bot_id],
            },
        )

    def register_close(self, bot_id: str, notional_delta: float, realized_pnl: float) -> None:
        self._roll_day_if_needed()
        self._open_exposure_by_bot[bot_id] = max(
            0.0, self._open_exposure_by_bot.get(bot_id, 0.0) - abs(notional_delta)
        )
        self._realized_pnl += realized_pnl
        self._log.debug(
            "Registered close",
            extra={
                "bot_id": bot_id,
                "notional_delta": notional_delta,
                "realized_pnl": realized_pnl,
                "cum_pnl": self._realized_pnl,
            },
        )

    def check_can_open(self, bot_id: str, notional: float) -> bool:
        self._roll_day_if_needed()

        if self._realized_pnl <= -self.cfg.hard_drawdown_limit:
            self._log.warning(
                "Hard drawdown breached, blocking new risk",
                extra={"realized_pnl": self._realized_pnl},
            )
            return False

        projected_day = self._day_notional + abs(notional)
        if projected_day > self.cfg.daily_notional_cap:
            self._log.warning(
                "Daily notional cap breached",
                extra={
                    "projected_day": projected_day,
                    "cap": self.cfg.daily_notional_cap,
                },
            )
            return False

        projected_open = self._open_exposure_by_bot.get(bot_id, 0.0) + abs(notional)
        if projected_open > self.cfg.max_open_per_bot:
            self._log.info(
                "Per-bot exposure cap hit",
                extra={
                    "bot_id": bot_id,
                    "projected_open": projected_open,
                    "cap": self.cfg.max_open_per_bot,
                },
            )
            return False

        return True

