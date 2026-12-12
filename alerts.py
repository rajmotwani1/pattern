"""Alert event helpers for dashboard and browser-sound integrations."""
from __future__ import annotations
from dataclasses import asdict, dataclass
from hashlib import sha256
from typing import Literal


@dataclass(frozen=True)
class AlertEvent:
    symbol: str
    market: str
    timeframe: str
    direction: Literal["BULLISH", "BEARISH"]
    status: Literal["EARLY", "CONFIRMED", "CANCELLED"]
    event_time: str
    price: float
    signal_id: str

    @classmethod
    def create(cls, *, symbol: str, market: str, timeframe: str,
               direction: Literal["BULLISH", "BEARISH"],
               status: Literal["EARLY", "CONFIRMED", "CANCELLED"],
               event_time: str, price: float) -> "AlertEvent":
        raw = "|".join([symbol, market, timeframe, direction, status, str(event_time)])
        signal_id = sha256(raw.encode("utf-8")).hexdigest()[:20]
        return cls(symbol, market, timeframe, direction, status,
                   event_time, float(price), signal_id)

    def to_dict(self) -> dict:
        return asdict(self)


class AlertDeduplicator:
    """In-memory de-duplicator; persist IDs in the app database for restarts."""
    def __init__(self) -> None:
        self._seen: set[str] = set()

    def is_new(self, event: AlertEvent) -> bool:
        if event.signal_id in self._seen:
            return False
        self._seen.add(event.signal_id)
        return True
