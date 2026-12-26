"""Read-only projections. All arithmetic goes through the same allocation pass."""

from dataclasses import replace
from datetime import datetime

from .model import bounded, dump, fields, fingerprint, timestamp
from .risk import RULE_VERSION, Observation, assess


def pool_of(record):
    return record.data["sku"] + "/" + record.data["site"]


def pools(view):
    return sorted(
        {
            pool_of(r)
            for kind in ("inventory", "count", "order", "inbound")
            for r in view.entities.get(kind, {}).values()
        }
    )


def stale(record, at):
    return (
        datetime.fromisoformat(at) - datetime.fromisoformat(record.effective)
    ).total_seconds() > 86400


def digest(view):
    rows = [
        (kind, name, r.receipt, r.source, r.rank, r.position, r.effective, r.recorded, r.data)
        for kind, items in view.entities.items()
        for name, r in items.items()
    ]
    return fingerprint(dump([RULE_VERSION, view.effective, view.known, sorted(rows)]).encode())


def eligibility(view, lot):
    if lot.data["status"] != "confirmed":
        return lot.data["status"]
    if lot.data["arrival"] < view.effective:
        return "overdue"
    supplier = view.entities.get("supplier", {}).get(lot.data["supplier"])
    if not supplier:
        return "unknown supplier"
    return "eligible" if supplier.data["status"] == "ready" else "disrupted"


def ledger(view, pool, *, lines=None):
    stock = view.entities.get("inventory", {}).get(pool)
    count = view.entities.get("count", {}).get(pool)
    if lines is None:
        lines = {}
        assess(view, lines=lines)
    lots = [
        dict(lot.data, lot=lot.entity, receipt=lot.receipt, reason=eligibility(view, lot))
        for lot in view.entities.get("inbound", {}).values()
        if pool_of(lot) == pool
    ]
    return {
        "pool": pool,
        "initial": stock.data["units"] if stock else None,
        "stock_receipt": stock.receipt if stock else None,
        "stock_time": stock.effective if stock else None,
        "stale": bool(stock and stale(stock, view.effective)),
        "count": count.data["units"] if count else None,
        "count_time": count.effective if count else None,
        "count_receipt": count.receipt if count else None,
        "lots": sorted(lots, key=lambda r: (r["arrival"], r["lot"])),
        "lines": [row for row in lines.values() if row["pool"] == pool],
    }


def compare(view, pool, change):
    if pool not in pools(view):
        raise ValueError("Select a known SKU and site.")
    lots = view.entities.get("inbound", {}).copy()
    vendors = view.entities.get("supplier", {}).copy()
    action = change.get("action")
    vendor = "@scenario"
    vendors[vendor] = Observation(
        0,
        vendor,
        0,
        "supplier",
        vendor,
        view.effective,
        view.effective,
        {"status": "ready", "name": "Hypothetical supply"},
    )
    if action in ("add", "move"):
        arrival = timestamp(change.get("arrival"))
        if arrival < view.effective:
            raise ValueError("Choose an arrival at or after the effective time.")
    if action == "add":
        fields(change, ("action", "arrival", "units"))
        units = bounded(change["units"], 1, 1_000_000)
        sku, site = pool.split("/")
        lots[vendor] = Observation(
            0,
            vendor,
            0,
            "inbound",
            vendor,
            view.effective,
            view.effective,
            dict(
                status="confirmed",
                supplier=vendor,
                units=units,
                arrival=arrival,
                sku=sku,
                site=site,
            ),
        )
    else:
        fields(change, ("action", "lot", "arrival") if action == "move" else ("action", "lot"))
        key = change["lot"]
        lot = lots.get(key) if isinstance(key, str) else None
        if (
            not lot
            or pool_of(lot) != pool
            or eligibility(view, lot) not in ("eligible", "disrupted")
        ):
            raise ValueError("Select a future confirmed lot with a known supplier in this pool.")
        if action == "restore" and eligibility(view, lot) == "disrupted":
            update = {"supplier": vendor}
        elif action == "move":
            update = {"arrival": arrival}
        elif action == "exclude":
            update = {"status": "excluded"}
        else:
            raise ValueError("Restoration requires a disrupted receipt.")
        lots[key] = replace(lot, data=lot.data | update)
    variant = replace(view, entities=view.entities | {"inbound": lots, "supplier": vendors})
    return {
        "effective": view.effective,
        "known": view.known,
        "rule_version": RULE_VERSION,
        "digest": digest(view),
        "change": dict(change),
        "baseline": ledger(view, pool),
        "hypothetical": ledger(variant, pool),
    }
