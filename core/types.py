from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum, auto
from typing import Optional


class Side(str, Enum):
    YES = "YES"
    NO = "NO"


class OrderType(str, Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"


class OrderStatus(str, Enum):
    NEW = "NEW"
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"


class DataMode(Enum):
    PAPER_SIM = auto()
    LIVE = auto()


@dataclass
class EventInfo:
    event_id: str
    market_id: str
    description: str
    outcome_side: Side  # which side this bot trades (YES/NO)
    start_time: datetime
    end_time: datetime


@dataclass
class Quote:
    event_id: str
    market_id: str
    ts: datetime
    yes_price: float  # 0..1
    no_price: float   # 0..1


@dataclass
class Order:
    id: str
    event_id: str
    market_id: str
    side: Side
    size: float
    price: Optional[float]
    order_type: OrderType
    ts: datetime


@dataclass
class Fill:
    order_id: str
    event_id: str
    market_id: str
    side: Side
    size: float
    price: float
    ts: datetime


@dataclass
class Position:
    event_id: str
    market_id: str
    side: Side
    size: float
    avg_price: float

