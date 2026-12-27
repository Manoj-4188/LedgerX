import time
from collections import OrderedDict
from threading import Lock
from redis import Redis, RedisError
from .config import settings


class RateLimiter:
    def __init__(self):
        self.local = OrderedDict()
        self.lock = Lock()
        self.redis = (
            Redis.from_url(settings().redis_url, socket_timeout=0.3, socket_connect_timeout=0.3)
            if settings().redis_url
            else None
        )

    def allow(self, key, limit):
        bucket = int(time.time() // 60)
        if self.redis:
            # Atomic increment+expiry avoids orphan counters if a process crashes.
            try:
                count = self.redis.eval(
                    """
                    local n=redis.call('INCR',KEYS[1])
                    if n==1 then redis.call('EXPIRE',KEYS[1],61) end
                    return n
                """,
                    1,
                    "ledgerx:rate:" + key + ":" + str(bucket),
                )
                return count <= limit
            except RedisError:
                # Shared limiter is required when configured.
                return None
        with self.lock:
            old_bucket, count = self.local.pop(key, (bucket, 0))
            count = count + 1 if old_bucket == bucket else 1
            self.local[key] = (bucket, count)
            if len(self.local) > 10000:
                self.local.popitem(last=False)
            return count <= limit
