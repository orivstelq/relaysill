import json
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import pytest

from relaysill.ingest import ConcurrentSync, Source, SourceFailure, sync
from scripts.loopback_fixture import fixture_server


def test_position_reuse_and_partial(database, demo_sources, tmp_path):
    source = demo_sources[1][0]
    line = Path(source.target).read_bytes().splitlines(keepends=True)[0]
    file = tmp_path / "events"
    source = replace(source, target=str(file))
    file.write_bytes(b"")
    assert sync(database, source)["caught_up"]
    file.write_bytes(line + b"{")
    assert not sync(database, source)["caught_up"]
    with database.connect() as c:
        row = c.execute("select * from sources").fetchone()
        assert row["success_at"] and not row["failure"] and not row["complete"]
    file.write_bytes(line.replace(b"50", b"51") + line)
    with pytest.raises(SourceFailure, match="checkpoint"):
        sync(database, source)
    upstream = tmp_path / "input.sqlite"
    upstream.write_bytes(Path(demo_sources[1][1].target).read_bytes())
    source = replace(demo_sources[1][1], target=str(upstream))
    assert sync(database, source)["accepted"] == 9
    with sqlite3.connect(upstream) as c:
        c.execute("delete from source_events")
    c.close()
    with pytest.raises(SourceFailure, match="reset"):
        sync(database, source)


def test_real_concurrent_sync(database, demo_sources):
    barrier = threading.Barrier(2)

    def run(_):
        barrier.wait()
        try:
            return sync(database, demo_sources[1][0])["accepted"]
        except ConcurrentSync:
            return 0

    with ThreadPoolExecutor(2) as executor:
        assert sum(executor.map(run, range(2))) == 6
    with database.connect() as c:
        assert c.execute("select duplicates from sources").fetchone()[0] == 1
        assert c.execute("select count(*) from observations").fetchone()[0] == 6


def test_http_backpressure_and_contract(database):
    calls = []
    responses = []

    def app(env, start):
        calls.append(env["QUERY_STRING"])
        code, payload = responses.pop(0)
        start(code, [("Content-Type", "application/json")])
        return [json.dumps(payload).encode()]

    server = fixture_server(app)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    source = Source(
        "api", "http", f"http://127.0.0.1:{server.server_port}/events", frozenset({"order"}), 10, {}
    )
    try:
        item = {"sequence": 1, "event": {}}
        responses.extend([("503 Unavailable", {})] * 2 + [("200 OK", {"items": [item]})])
        assert sync(database, source, page_budget=1)["quarantined"] == 1
        assert len(calls) == 3 and len(set(calls)) == 1
        for data in [
            {"items": [item]},
            {"items": [], "high_water": 0},
            {"items": [], "high_water": 10},
            {"items": [item] * 101},
        ]:
            responses.append(("200 OK", data))
            with pytest.raises(SourceFailure):
                sync(database, source)
        responses.extend([("503 Busy", {})] * 3)
        with pytest.raises(SourceFailure):
            sync(database, source)
        assert len(calls) == 10
        with database.connect() as c:
            assert c.execute("select cursor from sources").fetchone()[0] == 1
            assert c.execute("select count(*) from quarantine").fetchone()[0] == 1
        responses.append(("200 OK", {"items": [], "high_water": 1}))
        assert sync(database, source)["caught_up"]
    finally:
        server.shutdown()
        server.server_close()
        worker.join()


def test_interrupted_body_timeout_and_no_redirect(database, monkeypatch):
    import time
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    from relaysill import ingest

    monkeypatch.setattr(ingest, "HTTP_TIMEOUT", 0.2)
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            if self.path.startswith("/sleep"):
                time.sleep(0.5)
                return
            if self.path.startswith("/redirect"):
                self.send_response(302)
                self.send_header("Location", "/forbidden")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", "1024")
            self.end_headers()
            self.wfile.write(b'{"items":[]}')

    class Server(ThreadingHTTPServer):
        def server_bind(self):
            from socketserver import TCPServer

            TCPServer.server_bind(self)
            self.server_name, self.server_port = self.server_address

    with Server(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            for path in ("redirect", "partial", "sleep"):
                source = Source(
                    path,
                    "http",
                    f"http://127.0.0.1:{server.server_port}/{path}",
                    frozenset({"order"}),
                    50,
                    {},
                )
                with pytest.raises(SourceFailure):
                    sync(database, source)
            assert not any("/forbidden" in p for p in requests)
            assert sum("/sleep" in p for p in requests) == 3
            with database.connect() as c:
                assert (
                    c.execute(
                        "select count(*) from sources where failure is not null and cursor=0 and success_at is null"
                    ).fetchone()[0]
                    == 3
                )
        finally:
            server.shutdown()
            worker.join()
