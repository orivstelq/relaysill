"""Run outside the repository with two installed release environments and an unused directory."""

import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

from install_smoke import free_port, service


def records(file):
    with closing(sqlite3.connect(file)) as c:
        return [
            c.execute(f"SELECT {columns} FROM {name} ORDER BY rowid").fetchall()
            for name, columns in (
                ("observations", "*"),
                ("sources", "name,contract,cursor,duplicates"),
                ("users", "*"),
                ("cases", "*"),
                ("decisions", "*"),
                ("quarantine", "*"),
            )
        ]


def main(old, new, folder):
    root = Path(folder).absolute()
    root.mkdir(mode=0o700)
    db = root / "legacy.sqlite"
    config = root / "training"
    backup = root / "before.sqlite"
    restored = root / "restored.sqlite"
    original = [old, "--db", str(db)]
    port = free_port()
    subprocess.run([old, "demo-init", str(config), "--port", str(port)], check=True)
    subprocess.run([*original, "init"], check=True)
    with service(
        [old, "demo-feed", str(config), "--port", str(port)], f"http://127.0.0.1:{port}/events"
    ):
        subprocess.run([*original, "sync", str(config / "sources.json")], check=True)
        subprocess.run([str(Path(old).with_name("python")), "-c", LEGACY, str(db)], check=True)
        subprocess.run([*original, "backup", str(backup)], check=True)
        before = records(db)
        assert list(map(len, before)) == [22, 3, 2, 1, 3, 0]
        subprocess.run([new, "--db", str(db), "migrate"], check=True)
        assert records(db) == before
        subprocess.run([new, "--db", str(restored), "restore", str(backup)], check=True)
        assert records(restored) == before == records(backup)
        subprocess.run([new, "--db", str(db), "sync", str(config / "sources.json")], check=True)
        assert records(db) == before
    print(
        "Verified observations, checkpoints, accounts, cases, journal, backup, restore and idempotent resync."
    )


LEGACY = """
from pathlib import Path
import sys,secrets
from relaysill import accounts,cases
from relaysill.db import Database,utcnow
from relaysill.risk import snapshot,assess
db=Database(Path(sys.argv[1]))
actors=[dict(name="avery",role="analyst"),dict(name="robin",role="approver")]
for actor in actors:
    accounts.add_user(db,actor["name"],actor["role"],secrets.token_urlsafe())
with db.connect(write=True) as c:
    assert c.execute("PRAGMA user_version").fetchone()[0]==1
    view=snapshot(c,utcnow())
    pin=next(a.pin(view) for a in assess(view) if a.key=="order:SO-4817")
    case=cases.create(c,pin,actors[0],"Check stock")
    cases.transition(c,case,1,actors[0],"submit","Request recount")
    cases.transition(c,case,2,actors[1],"approve","Approved")
"""

if __name__ == "__main__":
    main(*sys.argv[1:])
