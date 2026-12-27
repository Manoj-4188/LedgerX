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
