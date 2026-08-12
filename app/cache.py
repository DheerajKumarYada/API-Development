"""
A small in-memory TTL + LRU cache.

Why not Redis? For an assignment/demo-scale service, an in-process cache
keeps the deliverable dependency-free and trivial to run. The interface is
narrow enough that swapping in Redis later is a one-file change.
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from collections import OrderedDict
from typing import Any, Optional


class TTLCache:
    def __init__(self, max_size: int = 1000, ttl_seconds: int = 3600):
        self._max_size = max_size
        self._ttl = ttl_seconds
        self._store: OrderedDict[str, tuple[float, Any]] = OrderedDict()
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    def get(self, key: str) -> Optional[Any]:
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                self.misses += 1
                return None
            inserted_at, value = entry
            if time.time() - inserted_at > self._ttl:
                del self._store[key]
                self.misses += 1
                return None
            # move to end -> mark as recently used
            self._store.move_to_end(key)
            self.hits += 1
            return value

    def set(self, key: str, value: Any) -> None:
        with self._lock:
            if key in self._store:
                self._store.move_to_end(key)
            self._store[key] = (time.time(), value)
            while len(self._store) > self._max_size:
                self._store.popitem(last=False)  # evict least-recently-used

    def stats(self) -> dict:
        with self._lock:
            total = self.hits + self.misses
            hit_rate = (self.hits / total) if total else 0.0
            return {
                "size": len(self._store),
                "hits": self.hits,
                "misses": self.misses,
                "hit_rate": round(hit_rate, 4),
            }


def make_cache_key(payload: dict, prompt_version: str, model: str) -> str:
    """Deterministic cache key for a lead payload + prompt/model version.

    Including prompt_version and model means a prompt tweak or model swap
    naturally invalidates old cached results instead of serving stale ones.
    """
    normalized = json.dumps(payload, sort_keys=True, default=str)
    raw = f"{prompt_version}:{model}:{normalized}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
