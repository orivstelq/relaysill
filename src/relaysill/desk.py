"""Read models shared by the local console and the recorded fixture generator."""

from collections import defaultdict
from datetime import datetime

from .db import utcnow
from .risk import assess
from .scenarios import pool_of, stale

FILTERS = (
    "q",
    "category",
    "sku",
    "site",
    "customer",
    "supplier",
    "order",
    "due",
    "case",
    "freshness",
    "sort",
)


def health(conn):
    now = datetime.fromisoformat(utcnow())
    rows = []
    for row in conn.execute("""SELECT name,adapter,cursor,checked_at,success_at,failure,complete,observed_at,
        duplicates,(SELECT COUNT(*) FROM observations o WHERE o.source=s.name) AS accepted,
        (SELECT COUNT(*) FROM quarantine q WHERE q.source=s.name) AS quarantined
        FROM sources s ORDER BY name"""):
        if row["failure"]:
            status = "Failed"
        elif not row["complete"]:
            status = "Incomplete"
        elif (now - datetime.fromisoformat(row["success_at"])).total_seconds() > 3600:
            status = "Stale poll"
        elif not row["cursor"]:
            status = "Empty"
        else:
            status = "Caught up"
        rows.append(dict(row) | {"status": status})
    return rows


def degraded(conn):
    return any(r["status"] not in ("Caught up", "Empty") for r in health(conn))


def investigate(view, filters, active, unavailable):
    lines = {}
    alerts = assess(view, lines=lines)
    stock = view.entities.get("inventory", {})
    by_pool = defaultdict(list)
    vendors = defaultdict(set)
    destinations = defaultdict(set)
    for lot in view.entities.get("inbound", {}).values():
        pool = pool_of(lot)
        vendor = lot.data["supplier"]
        vendors[pool].add(vendor)
        destinations[vendor].add(pool)
    for line in lines.values():
        by_pool[line["pool"]].append(line)
    matches = []
    details = {}
    for item in alerts:
        kind, key = item.key.split(":", 1)
        line = lines.get(key) if kind == "order" else None
        vendor = key if kind in ("supplier", "missing-supplier") else None
        pools = destinations[key] if vendor else {line["pool"] if line else key}
        if filters.get("category") and item.category != filters["category"]:
            continue
        if filters.get("q", "").casefold() not in (item.key + " " + item.title).casefold():
            continue
        state = active[item.key]["status"] if item.key in active else "unassigned"
        if filters.get("case") and state != filters["case"]:
            continue

        def related(pool, *, current=line, source=vendor):
            sku, site = pool.split("/")
            if (
                filters.get("sku")
                and sku != filters["sku"]
                or filters.get("site")
                and site != filters["site"]
            ):
                return False
            if filters.get("supplier") and (
                source != filters["supplier"]
                if source
                else filters["supplier"] not in vendors[pool]
            ):
                return False
            if any(filters.get(f) for f in ("order", "customer", "due")):
                return any(
                    all(not filters.get(f) or filters[f] == row[f] for f in ("order", "customer"))
                    and (not filters.get("due") or filters["due"] == row["due"][:10])
                    for row in ([current] if current else by_pool[pool])
                )
            return True

        if any(filters.get(f) for f in ("order", "customer", "due", "supplier", "sku", "site")):
            if not any(related(pool) for pool in pools) and not (
                not pools
                and vendor == filters.get("supplier")
                and vendor
                and not any(filters.get(f) for f in ("order", "customer", "due", "sku", "site"))
            ):
                continue
        freshness = (
            "uncertain"
            if unavailable or any(p not in stock or stale(stock[p], view.effective) for p in pools)
            else "current"
        )
        if filters.get("freshness") and freshness != filters["freshness"]:
            continue
        details[item.key] = {
            "line": line,
            "pools": sorted(pools),
            "vendor": vendor,
            "freshness": freshness,
            "case": state,
        }
        matches.append(item)

    def priority(item):
        line = details[item.key]["line"] or {}
        due = line.get("due", "~")
        short = line.get("uncovered", 0)
        if filters.get("sort") == "due":
            return (due, item.key)
        if filters.get("sort") == "short":
            return (-short, due, item.key)
        return ({"Critical": 0, "High": 1, "Medium": 2}[item.severity], due, -short, item.key)

    return sorted(matches, key=priority), details, lines
