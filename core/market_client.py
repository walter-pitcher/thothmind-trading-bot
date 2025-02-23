from __future__ import annotations

import abc
import asyncio
from datetime import datetime, timedelta, timezone
from typing import AsyncIterator, Dict, List, Optional

import httpx

from .logging_utils import get_logger
from .types import EventInfo, Order, OrderStatus, Quote, Side


class MarketClient(abc.ABC):
    @abc.abstractmethod
    async def list_active_events(self) -> List[EventInfo]:
        ...

    @abc.abstractmethod
    async def stream_quotes(self, event_ids: List[str]) -> AsyncIterator[Quote]:
        ...

    @abc.abstractmethod
    async def submit_order(self, order: Order) -> OrderStatus:
        ...


class EventMarketClient(MarketClient):
    """
    Generic client for event-style prediction markets.
    Replace the stub methods with real HTTP/websocket calls for your venue.
    """

    def __init__(self, base_url: str, websocket_url: str, api_key: Optional[str] = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.websocket_url = websocket_url
        self.api_key = api_key
        self._http = httpx.AsyncClient(timeout=10)
        self._log = get_logger("EventMarketClient")

    async def list_active_events(self) -> List[EventInfo]:
        # Stub: replace with real venue API call.
        now = datetime.now(timezone.utc)
        events = [
            EventInfo(
                event_id="event-1",
                market_id="market-1",
                description="Sample event",
                outcome_side=Side.YES,
                start_time=now,
                end_time=now + timedelta(minutes=5),
            )
        ]
        self._log.info("Returning stub events", extra={"count": len(events)})
        return events

    async def stream_quotes(self, event_ids: List[str]) -> AsyncIterator[Quote]:
        # Stub: replace with real websocket or polling.
        import random

        self._log.info("Starting stub quote stream", extra={"events": event_ids})
        while True:
            now = datetime.now(timezone.utc)
            base_price = 0.5 + 0.1 * (random.random() - 0.5)
            base_price = max(0.1, min(0.9, base_price))
            yes = base_price
            no = 1.0 - base_price
            for eid in event_ids:
                yield Quote(
                    event_id=eid,
                    market_id="market-1",
                    ts=now,
                    yes_price=yes,
                    no_price=no,
                )
            await asyncio.sleep(1.0)

    async def submit_order(self, order: Order) -> OrderStatus:
        # In paper mode the engine handles fills; for live, call venue API here.
        self._log.info(
            "Stub submit_order (no-op)",
            extra={
                "order_id": order.id,
                "event_id": order.event_id,
                "side": order.side.value,
                "size": order.size,
            },
        )
        return OrderStatus.FILLED

    async def aclose(self) -> None:
        await self._http.aclose()


class RollingWindow:
    """
    Small helper to track rolling mean/std for quotes in memory.
    """

    def __init__(self, max_len: int) -> None:
        self.max_len = max_len
        self.values: List[float] = []

    def add(self, v: float) -> None:
        self.values.append(v)
        if len(self.values) > self.max_len:
            self.values.pop(0)

    def mean(self) -> Optional[float]:
        if not self.values:
            return None
        return sum(self.values) / len(self.values)

    def std(self) -> Optional[float]:
        if len(self.values) < 2:
            return None
        m = self.mean()
        assert m is not None
        var = sum((x - m) ** 2 for x in self.values) / (len(self.values) - 1)
        return var**0.5

