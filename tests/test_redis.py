import os
from uuid import uuid4
import pytest
from app.limiter import RateLimiter
from app.config import settings


def test_configured_redis_failure_is_unavailable(monkeypatch):
    from redis import RedisError

    limiter = RateLimiter()

    class Broken:
        def eval(self, *args):
            raise RedisError("offline")

    limiter.redis = Broken()
    assert limiter.allow("test", 10) is None


@pytest.mark.skipif(not os.getenv("REDIS_TEST_URL"), reason="Requires a live Redis test service")
def test_redis_shared_limit(monkeypatch):
    monkeypatch.setattr(settings(), "redis_url", os.environ["REDIS_TEST_URL"])
    first, second = RateLimiter(), RateLimiter()
    key = str(uuid4())
    assert first.allow(key, 2)
    assert second.allow(key, 2)
    assert not first.allow(key, 2)
    first.redis.close()
    second.redis.close()


@pytest.mark.skipif(not os.getenv("REDIS_TEST_URL"), reason="Requires a live Redis test service")
def test_redis_admin_cache_and_expiry(monkeypatch):
    from redis import Redis
    from app.cache import overview_cached

    monkeypatch.setattr(settings(), "redis_url", os.environ["REDIS_TEST_URL"])
    client = Redis.from_url(os.environ["REDIS_TEST_URL"])
    cache_key = "ledgerx:overview:v1"
    client.delete(cache_key)
    calls = []

    def compute():
        calls.append(1)
        return {"users": 7, "transactions": 12}

    try:
        assert overview_cached(compute) == {"users": 7, "transactions": 12}
        assert overview_cached(compute) == {"users": 7, "transactions": 12}
        assert len(calls) == 1
        assert 0 < client.ttl(cache_key) <= 10
    finally:
        client.delete(cache_key)
        client.close()
