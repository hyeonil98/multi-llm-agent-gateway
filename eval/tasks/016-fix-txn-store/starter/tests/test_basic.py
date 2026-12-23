import pytest
from txnstore import ConflictError, Database, TransactionClosed


def test_put_get_commit():
    db = Database()
    t = db.begin()
    t.put("a", 1)
    assert t.get("a") == 1
    t.commit()
    assert db.begin().get("a") == 1
    with pytest.raises(TransactionClosed):
        t.get("a")


def test_snapshot():
    db = Database()
    old = db.begin()
    new = db.begin()
    new.put("a", 1)
    new.commit()
    assert old.get("a", "none") == "none"


def test_conflict():
    db = Database()
    a, b = db.begin(), db.begin()
    a.put("k", 1)
    b.put("k", 2)
    a.commit()
    with pytest.raises(ConflictError):
        b.commit()


def test_scan_and_delete():
    db = Database()
    t = db.begin()
    for k in "abc":
        t.put(k, k.upper())
    t.delete("b")
    assert t.scan() == [("a", "A"), ("c", "C")]
    assert t.scan("a", "c") == [("a", "A")]


def test_savepoint():
    db = Database()
    t = db.begin()
    t.put("a", 1)
    t.savepoint("s")
    t.put("a", 2)
    t.rollback_to("s")
    assert t.get("a") == 1


def test_vacuum():
    db = Database()
    for i in range(3):
        t = db.begin()
        t.put("a", i)
        t.commit()
    assert db.vacuum() == 2
    assert db.begin().get("a") == 2
