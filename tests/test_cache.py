import time

from app.cache import TTLCache, make_cache_key


def test_cache_set_and_get():
    cache = TTLCache(max_size=10, ttl_seconds=60)
    cache.set("k1", "v1")
    assert cache.get("k1") == "v1"


def test_cache_miss_returns_none():
    cache = TTLCache(max_size=10, ttl_seconds=60)
    assert cache.get("missing") is None


def test_cache_expires_after_ttl():
    cache = TTLCache(max_size=10, ttl_seconds=0.05)
    cache.set("k1", "v1")
    time.sleep(0.1)
    assert cache.get("k1") is None


def test_cache_evicts_least_recently_used_when_full():
    cache = TTLCache(max_size=2, ttl_seconds=60)
    cache.set("a", 1)
    cache.set("b", 2)
    cache.set("c", 3)  # should evict "a"
    assert cache.get("a") is None
    assert cache.get("b") == 2
    assert cache.get("c") == 3


def test_cache_stats_tracks_hits_and_misses():
    cache = TTLCache(max_size=10, ttl_seconds=60)
    cache.set("a", 1)
    cache.get("a")  # hit
    cache.get("z")  # miss
    stats = cache.stats()
    assert stats["hits"] == 1
    assert stats["misses"] == 1


def test_make_cache_key_is_deterministic():
    payload = {"name": "A", "email": "a@example.com"}
    key1 = make_cache_key(payload, "v1", "model-x")
    key2 = make_cache_key(payload, "v1", "model-x")
    assert key1 == key2


def test_make_cache_key_changes_with_prompt_version():
    payload = {"name": "A", "email": "a@example.com"}
    key1 = make_cache_key(payload, "v1", "model-x")
    key2 = make_cache_key(payload, "v2", "model-x")
    assert key1 != key2


def test_make_cache_key_is_order_independent():
    key1 = make_cache_key({"a": 1, "b": 2}, "v1", "model-x")
    key2 = make_cache_key({"b": 2, "a": 1}, "v1", "model-x")
    assert key1 == key2
