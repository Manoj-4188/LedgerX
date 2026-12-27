"""Cache only dashboard counts. Financial reads always query PostgreSQL."""

import json
from redis import Redis, RedisError
from .config import settings


def overview_cached(compute):
    if not settings().redis_url:
        return compute()
    client = Redis.from_url(settings().redis_url, socket_timeout=0.3, socket_connect_timeout=0.3)
    try:
        value = client.get("ledgerx:overview:v1")
        if value:
            return json.loads(value)
        result = compute()
        client.setex("ledgerx:overview:v1", 10, json.dumps(result))
        return result
    except (RedisError, ValueError):
        return compute()
    finally:
        client.close()
