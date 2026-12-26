"""Release gate. Expected values are hand-calculated or from the unit-token oracle."""

import copy
import random

import pytest
from conftest import BASE
from relaysill.scenarios import compare, ledger
from test_allocator import stamp, unit_oracle

from relaysill.ingest import Source, sync
from relaysill.model import dump
from relaysill.risk import Observation, Snapshot, assess, snapshot


def fixture(orders, stock, lots):
    entities = {}
    sequence = 0

    def add(kind, identity, **data):
        nonlocal sequence
        sequence += 1
        entities.setdefault(kind, {})[identity] = Observation(
            sequence, "test", sequence, kind, identity, stamp(0), stamp(0), data
        )

    for vendor, status in (("a", "ready"), ("b", "disrupted")):
        add("supplier", vendor, name=vendor, status=status)
    add("inventory", "x/w", units=stock, sku="x", site="w")
    add("inventory", "x/e", units=900, sku="x", site="e")
    for due, key, units in orders:
        add(
            "order",
            key,
            sku="x",
            site="w",
            due=stamp(due),
            units=units,
            status="open",
            customer="c",
        )
    for i, (day, units, ready) in enumerate(lots):
        add(
            "inbound",
            f"s/{i}",
            sku="x",
            site="w",
            units=units,
            supplier="a" if ready else "b",
            status="confirmed",
            arrival=stamp(day),
        )
    return Snapshot(stamp(0), sequence, entities)


def short(lines):
    return {x["order"]: x["uncovered"] for x in lines}


def test_fresh_interacting_pools():
    rng = random.Random(313703)
    for _ in range(600):
        stock = rng.randrange(25)
        orders = [(rng.randrange(7), str(i), rng.randrange(1, 20)) for i in range(15)]
        lots = [
            (rng.randrange(7), rng.randrange(1, 18), rng.choice([True, False])) for _ in range(10)
        ]
        view = fixture(orders, stock, lots)
        assert short(ledger(view, "x/w")["lines"]) == unit_oracle(orders, stock, lots, False)
        day = rng.randrange(7)
        result = compare(view, "x/w", {"action": "add", "arrival": stamp(day), "units": 6})
        assert short(result["hypothetical"]["lines"]) == unit_oracle(
            orders, stock, [*lots, (day, 6, True)], False
        )


def test_receipts_backlog_and_isolation():
    orders = [(1, "b", 5), (1, "a", 7), (2, "c", 7)]
    lots = [(-1, 10, True), (1, 4, True), (1, 8, False), (2, 9, True)] + [(1, 50, True)] * 3
    view = fixture(orders, 2, lots)
    for i, state in enumerate(("received", "delayed", "cancelled"), 4):
        view.entities["inbound"][f"s/{i}"].data["status"] = state
    frozen = copy.deepcopy(view)
    baseline = ledger(view, "x/w")
    assert short(baseline["lines"]) == {"a": 1, "b": 5, "c": 4}
    assert baseline["lines"][1]["backlog"] == 1
    assert baseline["lines"][2]["allocated"] == 3
    assert baseline["lines"][2]["projected"] == -4
    for change, expected in [
        (dict(action="restore", lot="s/2"), [0, 0, 0]),
        (dict(action="exclude", lot="s/1"), [5, 5, 7]),
        (dict(action="move", lot="s/3", arrival=stamp(1)), [0, 0, 4]),
        (dict(action="add", arrival=stamp(2), units=2), [1, 5, 2]),
    ]:
        result = compare(view, "x/w", change)
        assert result["baseline"] == baseline
        assert list(short(result["hypothetical"]["lines"]).values()) == expected
        assert view == frozen
    for change in [
        dict(action="restore", lot="s/0"),
        dict(action="move", lot="s/4", arrival=stamp(1)),
        dict(action="add", units=True, arrival=stamp(2)),
    ]:
        with pytest.raises(ValueError):
            compare(view, "x/w", change)


def test_northline_frozen_corrections_and_rank(populated, tmp_path):
    def publish(name, rank, events):
        path = tmp_path / name
        path.write_text("".join(dump(e) + "\n" for e in events))
        return sync(
            populated,
            Source(
                name, "ndjson", str(path), frozenset({"inventory", "supplier", "order"}), rank, {}
            ),
        )

    def event(key, kind, entity, **data):
        return dict(event_id=key, kind=kind, entity=entity, effective_at=BASE, data=data)

    with populated.connect() as conn:
        frozen = snapshot(conn, BASE)
    assert ledger(frozen, "BRKT-N4/north-dc")["initial"] is None
    assert "inventory:HX90/north-dc" in {a.key for a in assess(frozen)}
    pool = "HX90/north-dc"
    assert short(ledger(frozen, pool)["lines"]) == {"SO-4812": 0, "SO-4817": 30, "SO-4826": 35}
    partial = dict(frozen.entities["order"]["SO-4817"].data, units=15)
    correction = event("partial", "order", "SO-4817", **partial)
    stock = event("first", "inventory", "stock", sku="HX90", site="north-dc", units=8)
    report = publish(
        "high",
        90,
        [
            correction,
            correction,
            stock,
            stock | {"event_id": "second", "data": stock["data"] | {"units": 20}},
        ],
    )
    assert report["duplicates"] == 1
    publish("low", 5, [stock])
    with populated.connect() as conn:
        revised = snapshot(conn, BASE)
    assert short(ledger(revised, pool)["lines"]) == {"SO-4812": 0, "SO-4817": 5, "SO-4826": 35}
    publish("recovery", 50, [event("restored", "supplier", "hazel", status="ready", name="Hazel")])
    with populated.connect() as conn:
        assert snapshot(conn, BASE, frozen.known) == frozen
        assert snapshot(conn, BASE, revised.known) == revised
        assert sum(short(ledger(snapshot(conn, BASE), pool)["lines"]).values()) == 0
    assert ledger(Snapshot(stamp(2), frozen.known, frozen.entities), pool)["stale"]
