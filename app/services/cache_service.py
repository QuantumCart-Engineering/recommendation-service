import json
from typing import Any
import redis
from app.core.config import settings


class CacheService:
    def __init__(self):
        self.enabled = settings.redis_enabled
        self.prefix = settings.redis_key_prefix
        self.ttl = settings.redis_ttl_seconds
        self._client = None

    def _client_or_none(self):
        if not self.enabled:
            return None
        if self._client is not None:
            return self._client
        try:
            self._client = redis.Redis(
                host=settings.redis_host,
                port=settings.redis_port,
                password=settings.redis_password or None,
                db=settings.redis_db,
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=2,
            )
            self._client.ping()
            return self._client
        except Exception:
            self._client = None
            return None

    def get_json(self, key: str):
        client = self._client_or_none()
        if not client:
            return None
        try:
            value = client.get(self.prefix + key)
            return json.loads(value) if value else None
        except Exception:
            return None

    def set_json(self, key: str, value: Any, ttl: int | None = None):
        client = self._client_or_none()
        if not client:
            return
        try:
            client.set(self.prefix + key, json.dumps(value), ex=ttl or self.ttl)
        except Exception:
            return

    def delete_prefix(self, prefix: str):
        client = self._client_or_none()
        if not client:
            return
        try:
            pattern = self.prefix + prefix + "*"
            keys = list(client.scan_iter(match=pattern, count=100))
            if keys:
                client.delete(*keys)
        except Exception:
            return

    def close(self):
        try:
            if self._client:
                self._client.close()
        except Exception:
            pass
