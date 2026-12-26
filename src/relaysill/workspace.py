"""Local workspace supervision and verified restore."""

import json
import os
import secrets
import sqlite3
import threading
from contextlib import closing
from pathlib import Path
from tempfile import NamedTemporaryFile

from waitress import create_server

from .accounts import add_user
from .db import Database, utcnow
from .demo import feed, make_demo
from .ingest import load_config, sync
from .model import dump
from .web import app_for


def exclusive(path):
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    return os.fdopen(descriptor, "w", encoding="utf-8")


def initialize(path):
    with exclusive(path):
        pass
    db = Database(path)
    db.migrate()
    return db


def verify(conn):
    if (
        conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
        or conn.execute("PRAGMA foreign_key_check").fetchone()
    ):
        raise ValueError("Database integrity check failed.")
    if conn.execute("PRAGMA user_version").fetchone()[0] not in (1, 2):
        raise ValueError("Unsupported database version.")
    for sql in (
        "SELECT receipt,original FROM observations",
        "SELECT name,cursor FROM sources",
        "SELECT name,role FROM users",
        "SELECT id,pinned FROM cases",
        "SELECT version,actor FROM decisions",
        "SELECT digest FROM sessions",
        "SELECT position FROM quarantine",
    ):
        conn.execute(sql + " LIMIT 0")


def copy_database(source: Path, target: Path, *, restore=False):
    if (
        target.exists()
        or target.is_symlink()
        or any(Path(str(target) + suffix).exists() for suffix in ("-wal", "-shm", "-journal"))
    ):
        raise ValueError("Choose an unused destination for this copy.")
    with NamedTemporaryFile(dir=target.parent, prefix=".relaysill-copy-") as work:
        with (
            closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as existing,
            closing(sqlite3.connect(work.name)) as copy,
        ):
            existing.backup(copy)
            verify(copy)
            if restore:
                copy.execute("DELETE FROM sessions")
                copy.commit()
        if restore:
            Database(Path(work.name)).migrate()
            with Database(Path(work.name)).connect() as conn:
                verify(conn)
        os.link(work.name, target)


def diagnose(db, config):
    with closing(sqlite3.connect(db.path.as_uri() + "?mode=ro", uri=True)) as conn:
        verify(conn)
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        contracts = dict(conn.execute("SELECT name,contract FROM sources"))
    if db.path.stat().st_mode & 0o077:
        raise ValueError("Restrict the database to its owner before startup.")
    sources = load_config(config) if config else []
    for source in sources:
        if contracts.get(source.name, source.contract()) != source.contract():
            raise ValueError(
                f"{source.name} changed contract. Review mappings in an isolated workspace."
            )
        if source.adapter != "http" and (
            not Path(source.target).is_file() or Path(source.target) == db.path
        ):
            raise ValueError(f"{source.name} requires a separate readable source file.")
        if source.credential and not os.getenv(source.credential):
            raise ValueError(f"{source.name} needs its configured credential.")
    print(
        json.dumps(
            {
                "sqlite": sqlite3.sqlite_version,
                "schema": version,
                "integrity": "ok",
                "sources_checked": len(sources),
            }
        )
    )


def launch(root, port):
    # Bind before generating configuration so the feed port cannot be claimed by another process.
    state = {}
    api = create_server(
        lambda env, send: state["feed"](env, send),
        host="127.0.0.1",
        port=0,
        threads=2,
        max_request_body_size=8192,
        asyncore_loop_timeout=0.2,
    )
    thread = threading.Thread(target=api.run, daemon=True)
    desk = None
    try:
        make_demo(root, utcnow(), api.effective_port)
        state["feed"] = feed(root)
        thread.start()
        db = initialize(root / "training.sqlite")
        with exclusive(root / "local-accounts.json") as out:
            auth = {}
            for role in ("analyst", "approver", "admin"):
                auth[role] = secrets.token_urlsafe(18)
                add_user(db, role, role, auth[role])
            out.write(dump(auth) + "\n")
        for source in load_config(root / "sources.json"):
            if not sync(db, source)["caught_up"]:
                raise ValueError("Initial synchronization is incomplete.")
        desk = create_server(
            app_for(db),
            host="127.0.0.1",
            port=port,
            threads=4,
            max_request_body_size=8192,
            max_request_header_size=16384,
            connection_limit=64,
            channel_timeout=30,
        )
        print(
            f"Northline Spares · http://127.0.0.1:{desk.effective_port}/\n"
            "Open local-accounts.json in the new private training directory. Sign in as analyst.\n"
            "Select Hazel Toolworks, then SO-4817. Use Ctrl-C to stop both services.",
            flush=True,
        )
        desk.run()
    finally:
        for service in (api, desk):
            if service:
                service.task_dispatcher.shutdown()
                service.close()
        if thread.is_alive():
            thread.join(timeout=2)
