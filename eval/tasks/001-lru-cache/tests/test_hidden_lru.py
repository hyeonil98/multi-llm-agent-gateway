import pytest
from lru_cache import LRUCache


def test_basic_eviction():
    c = LRUCache(2)
    c.put("a", 1)
    c.put("b", 2)
    assert c.get("a") == 1  # a 가 최근
    c.put("c", 3)  # b 제거
    assert c.get("b") is None
    assert c.get("a") == 1 and c.get("c") == 3
    assert len(c) == 2


def test_update_existing_moves_to_recent():
    c = LRUCache(2)
    c.put("a", 1)
    c.put("b", 2)
    c.put("a", 10)
    c.put("c", 3)  # b 제거
    assert c.get("a") == 10 and c.get("b") is None


def test_capacity_one():
    c = LRUCache(1)
    c.put(1, 1)
    c.put(2, 2)
    assert c.get(1) is None and c.get(2) == 2 and len(c) == 1


def test_none_value_and_missing():
    c = LRUCache(2)
    assert c.get("x") is None
    c.put("x", 0)
    assert c.get("x") == 0


@pytest.mark.parametrize("cap", [0, -1])
def test_invalid_capacity(cap):
    with pytest.raises(ValueError):
        LRUCache(cap)
