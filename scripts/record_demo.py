"""Record the public walkthrough from isolated source systems and the case journal."""

import json
import secrets
import threading
from dataclasses import asdict
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from relaysill import accounts, cases
from relaysill.db import Database, utcnow
from relaysill.demo import feed, make_demo
from relaysill.desk import health
from relaysill.ingest import SourceFailure, load_config, sync
from relaysill.model import dump
from relaysill.risk import assess, snapshot
from relaysill.scenarios import compare, ledger, pools
from scripts.loopback_fixture import fixture_server

POOL = "HX90/north-dc"


def capture(db, base):
    with db.connect() as c:
        view = snapshot(c, base)
        rows = [
            dict(row)
            for row in c.execute(
                """SELECT * FROM observations
              WHERE kind IN ('inventory','order','count','supplier','customer','inbound')
              AND receipt<=? ORDER BY receipt""",
                (view.known,),
            )
        ]
        for row in rows:
            for k in ("data", "original"):
                row[k] = json.loads(row[k])
        sources = health(c)
    changes = [
        dict(action="restore", lot="distributor/PO-7714"),
        dict(
            action="move",
            lot="distributor/PO-7722",
            arrival=(datetime.fromisoformat(base) + timedelta(hours=16)).isoformat(),
        ),
        dict(action="exclude", lot="distributor/PO-7714"),
        dict(action="add", arrival=base, units=15),
        dict(action="add", arrival=base, units=45),
    ]
    alerts = assess(view)
    return dict(
        effective=base,
        known=view.known,
        alerts=[asdict(a) for a in alerts],
        books=[ledger(view, pool) for pool in pools(view)],
        records=rows,
        sources=sources,
        variants=[compare(view, POOL, change) for change in changes],
    )


def record(folder):
    base = utcnow()
    root = folder / "northline"
    db = Database(folder / "synthetic.sqlite")
    db.migrate()
    state = {}
    api = fixture_server(lambda env, start: state["app"](env, start))
    make_demo(root, base, api.server_port)
    state["app"] = feed(root)
    file = root / "warehouse.ndjson"
    # Delay both copies of the existing correction. Do not invent another observation.
    events = file.read_text().splitlines(keepends=True)
    file.write_text("".join(line for i, line in enumerate(events) if i not in (1, 3)))
    sources = load_config(root / "sources.json")
    worker = threading.Thread(target=api.serve_forever, daemon=True)
    worker.start()
    try:
        for source in sources:
            assert sync(db, source)["caught_up"]
        earlier = capture(db, base)
        with file.open("a") as out:
            out.writelines([events[1], events[3]])
        assert sync(db, sources[0])["duplicates"] == 1
        current = capture(db, base)
    finally:
        api.shutdown()
        api.server_close()
        worker.join()
    try:
        sync(db, sources[-1])
    except SourceFailure:
        offline = capture(db, base)
    else:
        raise RuntimeError("Expected a disconnected synthetic source.")
    analyst = dict(name="Avery", role="analyst")
    reviewer = dict(name="Robin", role="approver")
    for person in (analyst, reviewer):
        accounts.add_user(db, person["name"], person["role"], secrets.token_urlsafe())
    with db.connect(write=True) as c:
        view = snapshot(c, base)
        item = next(a for a in assess(view) if a.key == "order:SO-4817")
        case = cases.create(
            c, item.pin(view), analyst, "Investigate the missing 30 units for Sterling Maintenance."
        )
        cases.transition(
            c,
            case,
            1,
            analyst,
            "submit",
            "Request a supplier update and hold the customer promise until the balance is verified.",
        )
        cases.transition(
            c,
            case,
            2,
            reviewer,
            "approve",
            "Approve the verification request. Do not count the disrupted receipt.",
        )
        cases.transition(
            c,
            case,
            3,
            analyst,
            "resolve",
            "Reported handoff to the account team. No shipment confirmed.",
        )
        history = [dict(r) for r in c.execute("SELECT * FROM decisions ORDER BY version")]
    return {
        "earlier": earlier,
        "current": current,
        "failure": next(r for r in offline["sources"] if r["failure"]),
        "history": history,
    }


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        fixture = record(Path(folder))
        target = Path("docs/demo/recording.json")
        target.write_text(dump(fixture) + "\n")
