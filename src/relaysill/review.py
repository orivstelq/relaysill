"""Review current operational evidence separately from the immutable opening pin."""

import json

from .db import utcnow
from .model import dump, fingerprint
from .risk import RULE_VERSION, snapshot
from .scenarios import eligibility, pool_of, stale


def scope(view, key, include=()):
    kind, name = key.split(":", 1)
    items = view.entities
    pools = set(include)
    suppliers = set()
    if kind == "order":
        order = items.get("order", {}).get(name)
        if order:
            pools.add(pool_of(order))
    elif kind in ("supplier", "missing-supplier"):
        suppliers.add(name)
        pools.update(
            pool_of(lot)
            for lot in items.get("inbound", {}).values()
            if lot.data["supplier"] == name
        )
    else:
        pools.add(name)
    customers = set()
    facts = {}
    for group in ("inventory", "count", "order", "inbound"):
        for row in items.get(group, {}).values():
            if pool_of(row) not in pools:
                continue
            state = ""
            if group == "order":
                customers.add(row.data["customer"])
                state = "overdue" if row.data["due"] < view.effective else "scheduled"
            if group == "inbound":
                suppliers.add(row.data["supplier"])
                state = eligibility(view, row)
            if group == "inventory":
                state = "aging" if stale(row, view.effective) else "recent"
            facts[group + ":" + row.entity] = [row.receipt, state]
    for group, keys in (("supplier", suppliers), ("customer", customers)):
        for identity in keys:
            row = items.get(group, {}).get(identity)
            facts[group + ":" + identity] = [row.receipt if row else None, ""]
    return {
        "effective": view.effective,
        "known": view.known,
        "rule": RULE_VERSION,
        "pools": sorted(pools),
        "facts": facts,
        "digest": fingerprint(dump([RULE_VERSION, facts]).encode()),
    }


def proposal(conn, case):
    pin = json.loads(case["pinned"])
    opening = snapshot(conn, pin["effective"], pin["known"])
    original = scope(opening, case["alert_key"])
    return scope(snapshot(conn, utcnow()), case["alert_key"], original["pools"])


def differences(conn, case):
    row = conn.execute(
        "SELECT snapshot FROM proposals WHERE case_id=? AND version=?",
        (case["id"], case["version"]),
    ).fetchone()
    if not row:
        return ["Legacy proposal has no review snapshot. Return for resubmission."]
    before = json.loads(row[0])
    after = scope(snapshot(conn, utcnow()), case["alert_key"], before["pools"])
    if before["rule"] != after["rule"]:
        return ["Allocation rules changed."]
    a, b = before["facts"], after["facts"]
    return [
        f"{key} · {a.get(key, 'absent')} → {b.get(key, 'absent')}"
        for key in sorted(a.keys() | b.keys())
        if a.get(key) != b.get(key)
    ]
