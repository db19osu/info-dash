from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

SourceType = Literal["substack", "twitter", "telegram"]


@dataclass(slots=True)
class NormalizedItem:
    source: SourceType
    external_id: str
    author: str
    title: str | None
    text: str
    url: str | None
    created_at: datetime
    metadata: dict[str, Any] = field(default_factory=dict)

    def normalized_created_at(self) -> datetime:
        dt = self.created_at
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)


@dataclass(slots=True)
class ConnectorResult:
    source: str
    items: list[NormalizedItem]
    error: str | None = None


@dataclass(slots=True)
class PriceSnapshot:
    market: str
    reference: str
    price: float
    raw: dict[str, Any] = field(default_factory=dict)
