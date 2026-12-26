"""Synthetic, bounded single-process profiling. Use Python 3.12 on macOS or Linux."""

import json
import platform
import resource
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from relaysill.db import Database
from relaysill.desk import investigate
from relaysill.ingest import Source, sync
from relaysill.model import dump
from relaysill.risk import assess, snapshot
from relaysill.web import app_for
from scripts.benchmark import BASE, LATER, quantile


def timed(call):
    start = perf_counter_ns()
    call()
    return (perf_counter_ns() - start) / 1e6


def measure(call):
    call()
    samples = [round(timed(call), 4) for _ in range(10)]
    return dict(ms=samples, p50=quantile(samples, 0.5), p95=quantile(samples, 0.95))


def run(root):
    db = Database(root / "state.sqlite")
    file = root / "input.ndjson"
    result = {
        "platform": platform.platform(),
        "sqlite": sqlite3.sqlite_version,
        "python": sys.version.split()[0],
    }
    result["initialize_app_ms"] = timed(lambda: (db.migrate(), app_for(db)))
    source = Source(
        "history",
        "ndjson",
        str(file),
        frozenset({"supplier", "order", "inventory", "inbound"}),
        50,
        {},
    )

    def emit(stream, kind, key, seq, **data):
        stream.write(
            dump(
                dict(
                    kind=kind,
                    entity=key,
                    event_id=f"{kind}-{key}-{seq}",
                    effective_at=BASE,
                    data=data,
                )
            )
            + "\n"
        )

    def drain():
        while not sync(db, source)["caught_up"]:
            pass

    def reconstruct():
        with db.connect() as c:
            return snapshot(c, BASE)

    for seq in range(3):
        with file.open("a") as stream:
            for i in range(1000):
                sku = f"sku-{i}"
                common = dict(sku=sku, site="factory")
                emit(
                    stream, "supplier", sku, seq, status="disrupted" if i % 2 else "ready", name=sku
                )
                emit(stream, "inventory", sku, seq, **common, units=20 + seq)
                for j in range(3):
                    emit(
                        stream,
                        "inbound",
                        f"{sku}-{j}",
                        seq,
                        **common,
                        supplier=sku,
                        status="confirmed",
                        arrival=LATER,
                        units=15,
                    )
                for j in range(25):
                    emit(
                        stream,
                        "order",
                        f"{sku}-{j:02}",
                        seq,
                        **common,
                        customer="buyer",
                        status="open",
                        due=LATER,
                        units=4,
                    )
        result[f"ingest_{seq + 1}_ms"] = timed(drain)
        result[f"rebuild_{(seq + 1) * 30000}"] = measure(reconstruct)
    view = reconstruct()
    assert sum(map(len, view.entities.values())) == 30000
    result["assess"] = measure(lambda: assess(view))
    result["filtered"] = measure(
        lambda: investigate(reconstruct(), {"sku": "sku-77", "case": "unassigned"}, {}, False)
    )
    result["empty_poll"] = measure(lambda: sync(db, source))

    def transaction():
        with db.connect(write=True) as c:
            c.execute("UPDATE sources SET complete=1")

    result["write_tx"] = measure(transaction)
    with db.connect(write=True) as c:
        c.execute(
            "INSERT INTO users(name,role,salt,password,active) VALUES('test','viewer',x'',x'',0)"
        )
        c.executemany(
            "INSERT INTO cases(alert_key,title,owner,status,pinned,created_at,updated_at) VALUES(?,?,'test',?,'{}',?,?)",
            [
                (str(i), str(i), "pending" if i % 3 == 0 else "resolved", BASE, BASE)
                for i in range(20000)
            ],
        )
    sql = "SELECT id,title,owner,status,updated_at FROM cases WHERE status=? ORDER BY id DESC LIMIT 25 OFFSET 2500"

    def register():
        with db.connect() as c:
            assert len(c.execute(sql, ("pending",)).fetchall()) == 25

    result["case_page"] = measure(register)
    with ThreadPoolExecutor(2) as executor:

        def concurrent():
            poll = executor.submit(sync, db, source)
            register()
            assert poll.result()["caught_up"]

        result["concurrent_poll_read"] = measure(concurrent)
    with closing(sqlite3.connect(db.path)) as c:
        result["case_plan"] = [r[-1] for r in c.execute("EXPLAIN QUERY PLAN " + sql, ("pending",))]
        c.row_factory = sqlite3.Row
        queries = []
        c.set_trace_callback(queries.append)
        snapshot(c, BASE)
        result["snapshot_plan"] = [r[-1] for r in c.execute("EXPLAIN QUERY PLAN " + queries[-1])]
    result["db_bytes"] = db.path.stat().st_size
    result["peak_rss_bytes"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (
        1 if sys.platform == "darwin" else 1024
    )
    return result


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        print(json.dumps(run(Path(folder)), indent=2))
