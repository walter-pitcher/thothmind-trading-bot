from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Dict, Optional, Tuple

from .logging_utils import get_logger
from .types import Fill, Order, OrderStatus, Position, Quote, Side


@dataclass
class PaperState:
    cash: float = 0.0
    positions: Dict[str, Position] = None  # key: event_id

    def __post_init__(self) -> None:
        if self.positions is None:
            self.positions = {}


class PaperEngine:
    """
    Simple in-memory fill simulator.
    - Fills at mid price of best bid/ask (here just quote price).
    - Tracks per-event YES/NO position and cash PnL.
    """

    def __init__(self, starting_cash: float = 0.0) -> None:
        self._log = get_logger("PaperEngine")
        self.state = PaperState(cash=starting_cash)

    def mark_to_market(self, quotes: Dict[str, Quote]) -> float:
        """
        Returns total equity = cash + sum(mark-to-market of positions).
        """
        equity = self.state.cash
        for event_id, pos in self.state.positions.items():
            q = quotes.get(event_id)
            if not q:
                continue
            price = q.yes_price if pos.side == Side.YES else q.no_price
            equity += pos.size * (price - pos.avg_price)
        return equity

    def _get_price(self, side: Side, quote: Quote) -> float:
        return quote.yes_price if side == Side.YES else quote.no_price

    def execute_order(self, order: Order, quote: Quote) -> Tuple[OrderStatus, Optional[Fill], float]:
        """
        Execute a single order against a single quote.
        Returns (status, fill, realized_pnl_delta).
        """
        price = self._get_price(order.side, quote)
        notional = order.size

        pos = self.state.positions.get(order.event_id)
        realized = 0.0
        if pos is None:
            # Opening new position
            pos = Position(
                event_id=order.event_id,
                market_id=order.market_id,
                side=order.side,
                size=order.size,
                avg_price=price,
            )
            self.state.positions[order.event_id] = pos
        elif pos.side == order.side:
            # Increase existing position, recompute average
            total_size = pos.size + order.size
            new_avg = (pos.avg_price * pos.size + price * order.size) / total_size
            pos.size = total_size
            pos.avg_price = new_avg
        else:
            # Closing / flipping
            close_size = min(pos.size, order.size)
            pnl_per_unit = (pos.avg_price - price) if pos.side == Side.YES else (price - pos.avg_price)
            realized = close_size * pnl_per_unit
            pos.size -= close_size
            if pos.size <= 1e-9:
                del self.state.positions[order.event_id]

        self.state.cash += realized

        fill = Fill(
            order_id=order.id,
            event_id=order.event_id,
            market_id=order.market_id,
            side=order.side,
            size=order.size,
            price=price,
            ts=datetime.utcnow(),
        )

        self._log.debug(
            "Paper fill",
            extra={
                "order_id": order.id,
                "event_id": order.event_id,
                "side": order.side.value,
                "size": order.size,
                "price": price,
                "realized_delta": realized,
                "cash": self.state.cash,
            },
        )

        return OrderStatus.FILLED, fill, realized

