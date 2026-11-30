"""Redis cache, rate limiting and structured logging."""
import json
import logging
import sys
import time
from typing import Any

import redis

from .config import get_settings

_redis: redis.Redis | None = None
_memory: dict[str, tuple[float, str]] = {}   # fallback when Redis is down


def r() -> redis.Redis:
    global _redis
    if _redis is None:
        _redis = redis.Redis.from_url(get_settings().redis_url, decode_responses=True,
                                      socket_timeout=1.5, socket_connect_timeout=1.5)
    return _redis


def redis_ok() -> bool:
    try:
        return bool(r().ping())
    except redis.RedisError:
        return False


def cache_get(key: str) -> Any | None:
    try:
        v = r().get(key)
    except redis.RedisError:
        item = _memory.get(key)
        v = item[1] if item and item[0] > time.time() else None
    return json.loads(v) if v else None


def cache_set(key: str, value: Any, ttl: int) -> None:
    payload = json.dumps(value, default=str)
    try:
        r().setex(key, ttl, payload)
    except redis.RedisError:
        _memory[key] = (time.time() + ttl, payload)


def hit_limit(bucket: str, limit: int, window_s: int = 60) -> tuple[bool, int]:
    """Fixed-window counter. Returns (limited, remaining)."""
    key = f"rl:{bucket}:{int(time.time() // window_s)}"
    try:
        p = r().pipeline()
        p.incr(key)
        p.expire(key, window_s + 1)
        count = p.execute()[0]
    except redis.RedisError:
        exp, raw = _memory.get(key, (time.time() + window_s, "0"))
        count = int(raw) + 1
        _memory[key] = (exp, str(count))
    return count > limit, max(0, limit - count)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        base = {"ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"), "level": record.levelname,
                "logger": record.name, "msg": record.getMessage()}
        for k in ("request_id", "path", "status", "duration_ms", "user_id", "provider", "job"):
            if hasattr(record, k):
                base[k] = getattr(record, k)
        if record.exc_info:
            base["exc"] = self.formatException(record.exc_info)
        return json.dumps(base)


def setup_logging(level: str) -> None:
    h = logging.StreamHandler(sys.stdout)
    h.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [h]
    root.setLevel(level)
    logging.getLogger("uvicorn.access").disabled = True
