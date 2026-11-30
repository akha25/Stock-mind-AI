from __future__ import annotations

import math
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

import httpx

from ...core.infra import hit_limit

INTERVALS = ("1min", "5min", "15min", "1h", "1day", "1week", "1month")


class ProviderError(Exception):
    """Provider failed; caller may fall back to the next provider."""


class ProviderNotConfigured(ProviderError):
    pass


class SymbolNotSupported(ProviderError):
    pass


class ProviderRateLimited(ProviderError):
    pass


@dataclass
class Instrument:
    id: int
    symbol: str
    exchange: str           # NSE, BSE, NASDAQ, NYSE
    currency: str
    timezone: str
    instrument_type: str
    provider_symbols: dict[str, Any] = field(default_factory=dict)

    @property
    def market(self) -> str:
        return "IN" if self.exchange in ("NSE", "BSE") else "US"


@dataclass
class Quote:
    price: float
    open: float | None
    day_high: float | None
    day_low: float | None
    prev_close: float | None
    change: float | None
    change_pct: float | None
    volume: int | None
    week52_high: float | None
    week52_low: float | None
    as_of: datetime
    provider: str
    data_type: str = "delayed"      # set by MarketDataService from timestamps
    market_open: bool | None = None

    def dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["as_of"] = self.as_of.isoformat()
        return d


@dataclass
class Bar:
    ts: datetime
    open: float
    high: float
    low: float
    close: float
    volume: int | None


@dataclass
class NewsItem:
    url: str
    headline: str
    summary: str | None
    source: str | None
    published_at: datetime
    symbols: list[str]
    provider: str
    external_id: str | None = None
    image_url: str | None = None
    sentiment_score: float | None = None   # provider sentiment in [-1, 1], if supplied


def fnum(v: Any) -> float | None:
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def validate_bars(bars: list[Bar]) -> list[Bar]:
    """Drop malformed bars, de-duplicate timestamps, sort ascending."""
    seen: dict[datetime, Bar] = {}
    for b in bars:
        vals = (b.open, b.high, b.low, b.close)
        if any(v is None or not math.isfinite(v) or v <= 0 for v in vals):
            continue
        if b.high < max(b.open, b.close, b.low) or b.low > min(b.open, b.close, b.high):
            continue
        if b.volume is not None and b.volume < 0:
            continue
        seen[b.ts] = b
    return [seen[k] for k in sorted(seen)]


class Provider:
    name = "base"
    base_url = ""
    rpm = 60

    def __init__(self, api_key: str, rpm: int | None = None, client: httpx.Client | None = None):
        self.api_key = api_key
        self.rpm = rpm or self.rpm
        self.client = client or httpx.Client(timeout=15.0, headers={"User-Agent": "StockMindAI/1.0"})

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def symbol_for(self, inst: Instrument) -> str:
        s = inst.provider_symbols.get(self.name)
        if not s:
            raise SymbolNotSupported(f"{self.name} has no mapping for {inst.exchange}:{inst.symbol}")
        return s

    def _get(self, path: str, params: dict[str, Any]) -> Any:
        if not self.configured:
            raise ProviderNotConfigured(f"{self.name} API key not set")
        limited, _ = hit_limit(f"provider:{self.name}", self.rpm)
        if limited:
            raise ProviderRateLimited(f"{self.name} local rate budget exhausted")
        last: Exception | None = None
        for attempt in range(3):
            try:
                resp = self.client.get(self.base_url + path, params=params)
                if resp.status_code == 429:
                    raise ProviderRateLimited(f"{self.name} returned 429")
                if resp.status_code >= 500:
                    raise ProviderError(f"{self.name} HTTP {resp.status_code}")
                if resp.status_code in (401, 403):
                    raise ProviderNotConfigured(f"{self.name} rejected the API key (HTTP {resp.status_code})")
                resp.raise_for_status()
                return resp.json()
            except (httpx.TransportError, ProviderError) as e:
                last = e
                if isinstance(e, (ProviderRateLimited, ProviderNotConfigured)):
                    raise
                time.sleep(0.5 * (2 ** attempt))
        raise ProviderError(str(last))

    # Interface
    def quote(self, inst: Instrument) -> Quote:  # pragma: no cover
        raise NotImplementedError

    def bars(self, inst: Instrument, interval: str, outputsize: int = 500) -> list[Bar]:  # pragma: no cover
        raise NotImplementedError

    def news(self, inst: Instrument, days: int = 7) -> list[NewsItem]:
        raise SymbolNotSupported(f"{self.name} news not implemented")


def utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
