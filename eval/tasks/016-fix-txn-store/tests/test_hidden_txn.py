import random

import pytest
from txnstore import ConflictError, Database, ReadOnlyError, TransactionClosed


def commit(db, deletes=(), **puts):
    t = db.begin()
    for k, v in puts.items():
        t.put(k, v)
    for k in deletes:
        t.delete(k)
    t.commit()


def test_none_is_a_value():
    db = Database()
    commit(db, a=None)
    t = db.begin()
    assert t.get("a", 1) is None and t.scan() == [("a", None)]
    t.put("b", None)
    assert t.get("b", 1) is None
    t.delete("a")
    assert t.get("a", 1) == 1
    t.commit()
    assert db.begin().scan() == [("b", None)]


def test_values_are_copies():
    db = Database()
    t = db.begin()
    v = {"x": [1]}
    t.put("a", v)
    v["x"].append(2)
    assert t.get("a") == {"x": [1]}
    t.get("a")["x"].append(3)
    t.scan()[0][1]["x"].append(4)
    t.savepoint("s")
    t.get("a")["x"].append(5)
    t.rollback_to("s")
    assert t.get("a") == {"x": [1]}
    t.commit()
    v["x"].append(6)
    r = db.begin()
    r.get("a")["x"].append(7)
    r.scan()[0][1]["x"].append(8)
    assert r.get("a") == {"x": [1]} and db.begin().get("a") == {"x": [1]}


def test_scan_limit_and_reverse():
    db = Database()
    commit(db, a=1, b=2, c=3, d=4, e=5)
    t = db.begin()
    t.delete("a")
    t.delete("e")
    t.put("bb", 9)
    assert t.scan(limit=2) == [("b", 2), ("bb", 9)]
    assert t.scan(limit=2, reverse=True) == [("d", 4), ("c", 3)]
    assert t.scan("b", "d", reverse=True) == [("c", 3), ("bb", 9), ("b", 2)]
    assert t.scan(limit=0) == []
    assert t.scan(limit=99) == t.scan()


def test_delete_counts_as_write():
    db = Database()
    commit(db, a=1)
    for key in ("a", "missing"):
        t = db.begin()
        t.delete(key)
        commit(db, **{key: 5})
        with pytest.raises(ConflictError):
            t.commit()
    # 반대 방향: 삭제가 먼저 커밋돼도 충돌
    t = db.begin()
    t.put("a", 7)
    commit(db, deletes=["a"])
    with pytest.raises(ConflictError):
        t.commit()
    # 없는 키의 삭제도 커밋되면 상대에게는 충돌이다
    t = db.begin()
    t.put("ghost", 1)
    commit(db, deletes=["ghost"])
    with pytest.raises(ConflictError):
        t.commit()


def test_delete_of_none_value():
    db = Database()
    commit(db, a=None)
    commit(db, deletes=["a"])
    assert db.begin().scan() == []


def test_reads_do_not_conflict():
    db = Database()
    commit(db, a=1)
    t = db.begin()
    t.get("a")
    t.scan()
    t.put("b", 1)
    commit(db, a=2)
    t.commit()
    assert db.begin().scan() == [("a", 2), ("b", 1)]


def test_conflict_applies_nothing_and_closes():
    db = Database()
    t = db.begin()
    t.put("a", 1)
    t.put("k", 1)
    commit(db, k=2)
    with pytest.raises(ConflictError):
        t.commit()
    assert db.begin().scan() == [("k", 2)]
    for call in (lambda: t.get("a"), t.commit, t.rollback, t.scan, lambda: t.put("a", 1), lambda: t.delete("a"),
                 lambda: t.savepoint("s"), lambda: t.rollback_to("s"), lambda: t.release("s")):
        with pytest.raises(TransactionClosed):
            call()


def test_read_only():
    db = Database()
    commit(db, a=1)
    t = db.begin(read_only=True)
    with pytest.raises(ReadOnlyError):
        t.put("a", 2)
    with pytest.raises(ReadOnlyError):
        t.delete("a")
    assert t.get("a") == 1
    t.commit()
    with pytest.raises(TransactionClosed):
        t.put("a", 2)


def test_rollback_to_can_repeat():
    db = Database()
    t = db.begin()
    t.put("a", 1)
    t.savepoint("s")
    for i in (2, 3):
        t.put("a", i)
        t.put("b", i)
        t.rollback_to("s")
        assert t.scan() == [("a", 1)]
    t.delete("a")
    t.rollback_to("s")
    t.commit()
    assert db.begin().scan() == [("a", 1)]


def test_rolled_back_writes_do_not_conflict():
    db = Database()
    commit(db, a=1, b=1)
    t = db.begin()
    t.put("b", 2)
    t.savepoint("s")
    t.put("a", 2)
    t.delete("c")
    t.rollback_to("s")
    commit(db, a=5, c=5)
    t.commit()
    assert db.begin().scan() == [("a", 5), ("b", 2), ("c", 5)]
    # 세이브포인트 전에 쓴 키는 여전히 충돌한다
    t = db.begin()
    t.put("a", 1)
    t.savepoint("s")
    t.put("a", 2)
    t.rollback_to("s")
    commit(db, a=9)
    with pytest.raises(ConflictError):
        t.commit()


def test_savepoint_shadowing():
    db = Database()
    t = db.begin()
    t.put("a", 1)
    t.savepoint("s")
    t.put("a", 2)
    t.savepoint("mid")
    t.savepoint("s")
    t.put("a", 3)
    t.rollback_to("s")
    assert t.get("a") == 2
    t.release("s")
    t.rollback_to("mid")
    assert t.get("a") == 2
    t.rollback_to("s")
    assert t.get("a") == 1
    with pytest.raises(KeyError):
        t.rollback_to("mid")


def test_release_drops_later_savepoints_and_keeps_writes():
    db = Database()
    t = db.begin()
    t.savepoint("a")
    t.put("x", 1)
    t.savepoint("b")
    t.put("x", 2)
    t.savepoint("c")
    t.release("b")
    assert t.get("x") == 2
    for name in ("b", "c", "nope"):
        with pytest.raises(KeyError):
            t.rollback_to(name)
        with pytest.raises(KeyError):
            t.release(name)
    t.rollback_to("a")
    assert t.scan() == []


def test_vacuum_respects_oldest_active_snapshot():
    db = Database()
    commit(db, a=1)
    commit(db, z=0)
    old = db.begin()
    commit(db, a=2)
    mid = db.begin()
    commit(db, a=3)
    young = db.begin()
    assert db.vacuum() == 0
    assert [t.get("a") for t in (old, mid, young)] == [1, 2, 3]
    mid.rollback()
    assert db.vacuum() == 0
    old.commit()
    assert db.vacuum() == 2 and db.version_count("a") == 1
    assert young.get("a") == 3


def test_vacuum_tombstones():
    db = Database()
    commit(db, a=1)
    old = db.begin()
    commit(db, deletes=["a"])
    assert db.vacuum() == 0  # 삭제가 최신이어도 old 가 보고 있다
    assert old.get("a") == 1 and db.version_count("a") == 2
    old.put("a", 9)
    with pytest.raises(ConflictError):
        old.commit()
    assert db.vacuum() == 2 and db.version_count("a") == 0
    commit(db, b=1)
    commit(db, deletes=["b"])
    commit(db, b=2)
    old = db.begin()
    commit(db, b=3)
    assert db.vacuum() == 2 and old.get("b") == 2 and db.version_count("b") == 2


def test_vacuum_drops_old_tombstone_below_newer_versions():
    db = Database()
    commit(db, a=1)
    commit(db, deletes=["a"])
    t = db.begin()
    commit(db, a=2)
    assert db.vacuum() == 2
    assert t.get("a", "none") == "none" and db.version_count("a") == 1
    t.put("a", 3)
    with pytest.raises(ConflictError):
        t.commit()


def test_failed_transactions_do_not_hold_vacuum():
    db = Database()
    commit(db, a=1)
    t = db.begin()
    t.put("a", 2)
    commit(db, a=3)
    with pytest.raises(ConflictError):
        t.commit()
    assert db.vacuum() == 1 and db.version_count("a") == 1


def test_random_against_full_copies():
    """트랜잭션마다 dict 사본을 두는 단순한 모델과 비교한다."""
    for seed in range(60):
        rnd = random.Random(seed)
        db, committed, log = Database(), {}, []  # log: 커밋마다 쓴 키
        live = []
        for _ in range(120):
            roll = rnd.random()
            if roll < 0.12 or not live:
                live.append([db.begin(), dict(committed), {}, len(log), []])
                continue
            m = rnd.choice(live)
            t, view, writes, since, saves = m
            k = rnd.choice("abcd")
            if roll < 0.35:
                v = rnd.choice([None, rnd.randrange(9)])
                t.put(k, v)
                view[k] = writes[k] = v
            elif roll < 0.47:
                t.delete(k)
                view.pop(k, None)
                writes[k] = "del"
            elif roll < 0.57:
                name = rnd.choice("xy")
                t.savepoint(name)
                saves.append((name, dict(view), dict(writes)))
            elif roll < 0.69 and saves:
                name = rnd.choice(saves)[0]
                i = max(i for i, s in enumerate(saves) if s[0] == name)
                if roll < 0.63:
                    t.rollback_to(name)
                    m[1], m[2] = dict(saves[i][1]), dict(saves[i][2])
                    del saves[i + 1:]
                else:
                    t.release(name)
                    del saves[i:]
            elif roll < 0.77:
                db.vacuum()
            elif roll < 0.87:
                live.remove(m)
                if any(set(w) & set(writes) for w in log[since:]):
                    with pytest.raises(ConflictError):
                        t.commit()
                else:
                    t.commit()
                    log.append(writes)
                    for key, v in writes.items():
                        if v == "del":
                            committed.pop(key, None)
                        else:
                            committed[key] = v
            for t, view, *_ in live:
                assert t.scan() == sorted(view.items())
