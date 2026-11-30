"""Concrete provider adapters: Twelve Data, Alpha Vantage, Finnhub."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .base import (Bar, Instrument, NewsItem, Provider, ProviderError, Quote, SymbolNotSupported, fnum,
                   validate_bars)


class TwelveData(Provider):
    name = "twelvedata"
    base_url = "https://api.twelvedata.com"
    rpm = 8
    _iv = {"1min": "1min", "5min": "5min", "15min": "15min", "1h": "1h",
           "1day": "1day", "1week": "1week", "1month": "1month"}

    def _sym(self, inst: Instrument) -> dict[str, str]:
        s = self.symbol_for(inst)
        if ":" in s:
            sym, ex = s.rsplit(":", 1)
            return {"symbol": sym, "exchange": ex}
        return {"symbol": s}

    @staticmethod
    def _check(data: dict) -> dict:
        if isinstance(data, dict) and data.get("status") == "error":
            msg = data.get("message", "error")
            if data.get("code") == 429:
                from .base import ProviderRateLimited
                raise ProviderRateLimited(msg)
            if data.get("code") in (400, 404) or "symbol" in msg.lower() or "plan" in msg.lower():
                raise SymbolNotSupported(f"twelvedata: {msg}")
            raise ProviderError(f"twelvedata: {msg}")
        return data

    def quote(self, inst: Instrument) -> Quote:
        d = self._check(self._get("/quote", {**self._sym(inst), "apikey": self.api_key}))
        ts = d.get("last_quote_at") or d.get("timestamp")
        as_of = datetime.fromtimestamp(int(ts), tz=timezone.utc) if ts else datetime.now(timezone.utc)
        ftw = d.get("fifty_two_week") or {}
        price = fnum(d.get("close"))
        if price is None:
            raise ProviderError("twelvedata: quote without price")
        return Quote(price=price, open=fnum(d.get("open")), day_high=fnum(d.get("high")), day_low=fnum(d.get("low")),
                     prev_close=fnum(d.get("previous_close")), change=fnum(d.get("change")),
                     change_pct=fnum(d.get("percent_change")),
                     volume=int(fnum(d.get("volume")) or 0) if d.get("volume") else None,
                     week52_high=fnum(ftw.get("high")), week52_low=fnum(ftw.get("low")),
                     as_of=as_of, provider=self.name, market_open=d.get("is_market_open"))

    def bars(self, inst: Instrument, interval: str, outputsize: int = 500) -> list[Bar]:
        d = self._check(self._get("/time_series", {**self._sym(inst), "interval": self._iv[interval],
                                                   "outputsize": min(outputsize, 5000), "apikey": self.api_key,
                                                   "timezone": "UTC", "order": "ASC"}))
        out = []
        for v in d.get("values", []):
            raw = v["datetime"]
            ts = datetime.fromisoformat(raw if len(raw) > 10 else raw + "T00:00:00").replace(tzinfo=timezone.utc)
            out.append(Bar(ts, fnum(v["open"]), fnum(v["high"]), fnum(v["low"]), fnum(v["close"]),
                           int(float(v["volume"])) if v.get("volume") not in (None, "") else None))
        return validate_bars(out)


class AlphaVantage(Provider):
    name = "alphavantage"
    base_url = "https://www.alphavantage.co"
    rpm = 5

    @staticmethod
    def _check(d: dict) -> dict:
        if not isinstance(d, dict):
            raise ProviderError("alphavantage: bad payload")
        if "Error Message" in d:
            raise SymbolNotSupported(f"alphavantage: {d['Error Message'][:120]}")
        for k in ("Note", "Information"):
            if k in d:
                from .base import ProviderRateLimited
                raise ProviderRateLimited(f"alphavantage: {d[k][:160]}")
        return d

    def quote(self, inst: Instrument) -> Quote:
        d = self._check(self._get("/query", {"function": "GLOBAL_QUOTE", "symbol": self.symbol_for(inst),
                                             "apikey": self.api_key})).get("Global Quote") or {}
        if not d.get("05. price"):
            raise SymbolNotSupported("alphavantage: empty quote")
        day = datetime.fromisoformat(d["07. latest trading day"]).replace(tzinfo=ZoneInfo(inst.timezone))
        return Quote(price=fnum(d["05. price"]), open=fnum(d.get("02. open")), day_high=fnum(d.get("03. high")),
                     day_low=fnum(d.get("04. low")), prev_close=fnum(d.get("08. previous close")),
                     change=fnum(d.get("09. change")), change_pct=fnum(str(d.get("10. change percent", "")).rstrip("%")),
                     volume=int(fnum(d.get("06. volume")) or 0), week52_high=None, week52_low=None,
                     as_of=day.astimezone(timezone.utc), provider=self.name)

    def bars(self, inst: Instrument, interval: str, outputsize: int = 500) -> list[Bar]:
        sym = self.symbol_for(inst)
        if interval in ("1min", "5min", "15min", "1h"):
            iv = "60min" if interval == "1h" else interval
            params = {"function": "TIME_SERIES_INTRADAY", "interval": iv, "outputsize": "full"}
            key = f"Time Series ({iv})"
        else:
            fn = {"1day": "TIME_SERIES_DAILY", "1week": "TIME_SERIES_WEEKLY", "1month": "TIME_SERIES_MONTHLY"}[interval]
            params = {"function": fn, "outputsize": "full" if outputsize > 100 else "compact"}
            key = {"1day": "Time Series (Daily)", "1week": "Weekly Time Series", "1month": "Monthly Time Series"}[interval]
        d = self._check(self._get("/query", {**params, "symbol": sym, "apikey": self.api_key}))
        series = d.get(key) or {}
        out = []
        for k, v in series.items():
            ts = datetime.fromisoformat(k if len(k) > 10 else k + "T00:00:00").replace(tzinfo=timezone.utc)
            out.append(Bar(ts, fnum(v["1. open"]), fnum(v["2. high"]), fnum(v["3. low"]), fnum(v["4. close"]),
                           int(fnum(v.get("5. volume")) or 0)))
        return validate_bars(out)[-outputsize:]

    def news(self, inst: Instrument, days: int = 7) -> list[NewsItem]:
        sym = self.symbol_for(inst)
        since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y%m%dT%H%M")
        d = self._check(self._get("/query", {"function": "NEWS_SENTIMENT", "tickers": sym, "time_from": since,
                                             "limit": 50, "apikey": self.api_key}))
        out = []
        for a in d.get("feed", []):
            score = None
            for ts in a.get("ticker_sentiment", []):
                if ts.get("ticker") == sym:
                    score = fnum(ts.get("ticker_sentiment_score"))
            out.append(NewsItem(url=a["url"], headline=a["title"], summary=a.get("summary"), source=a.get("source"),
                                published_at=datetime.strptime(a["time_published"], "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc),
                                symbols=[inst.symbol], provider=self.name, image_url=a.get("banner_image"),
                                sentiment_score=max(-1.0, min(1.0, score)) if score is not None else None))
        return out


class Finnhub(Provider):
    name = "finnhub"
    base_url = "https://finnhub.io/api/v1"
    rpm = 60

    def quote(self, inst: Instrument) -> Quote:
        d = self._get("/quote", {"symbol": self.symbol_for(inst), "token": self.api_key})
        if not d or not d.get("c"):
            raise SymbolNotSupported("finnhub: empty quote (symbol may need a paid plan)")
        return Quote(price=fnum(d["c"]), open=fnum(d.get("o")), day_high=fnum(d.get("h")), day_low=fnum(d.get("l")),
                     prev_close=fnum(d.get("pc")), change=fnum(d.get("d")), change_pct=fnum(d.get("dp")), volume=None,
                     week52_high=None, week52_low=None,
                     as_of=datetime.fromtimestamp(int(d.get("t") or 0), tz=timezone.utc), provider=self.name)

    def bars(self, inst: Instrument, interval: str, outputsize: int = 500) -> list[Bar]:
        res = {"1min": "1", "5min": "5", "15min": "15", "1h": "60", "1day": "D", "1week": "W", "1month": "M"}[interval]
        secs = {"1": 60, "5": 300, "15": 900, "60": 3600, "D": 86400 * 1.5, "W": 86400 * 8, "M": 86400 * 32}[res]
        now = int(datetime.now(timezone.utc).timestamp())
        d = self._get("/stock/candle", {"symbol": self.symbol_for(inst), "resolution": res,
                                        "from": int(now - secs * outputsize), "to": now, "token": self.api_key})
        if not d or d.get("s") != "ok":
            raise SymbolNotSupported(f"finnhub candles unavailable: {d.get('error') if d else 'empty'}")
        out = [Bar(datetime.fromtimestamp(t, tz=timezone.utc), o, h, l, c, int(v))
               for t, o, h, l, c, v in zip(d["t"], d["o"], d["h"], d["l"], d["c"], d["v"])]
        return validate_bars(out)

    def news(self, inst: Instrument, days: int = 7) -> list[NewsItem]:
        today = datetime.now(timezone.utc).date()
        d = self._get("/company-news", {"symbol": self.symbol_for(inst), "from": str(today - timedelta(days=days)),
                                        "to": str(today), "token": self.api_key})
        return [NewsItem(url=a["url"], headline=a["headline"], summary=a.get("summary"), source=a.get("source"),
                         published_at=datetime.fromtimestamp(a["datetime"], tz=timezone.utc), symbols=[inst.symbol],
                         provider=self.name, external_id=str(a.get("id")), image_url=a.get("image") or None)
                for a in (d or []) if a.get("url") and a.get("headline")]
