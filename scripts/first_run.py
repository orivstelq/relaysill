"""Measure local installation through opening an investigation with cached dependencies."""

import http.cookiejar
import json
import re
import signal
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, ProxyHandler, build_opener

from install_smoke import free_port


def run(folder, bundle):
    env = folder / "clean"
    web = free_port()
    base = f"http://127.0.0.1:{web}"
    client = build_opener(ProxyHandler({}), HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def load(path, form=None):
        with client.open(
            base + path, data=urlencode(form).encode() if form else None, timeout=6
        ) as r:
            return r.read().decode()

    def token(page):
        return re.search(r'name="csrf" value="([A-Za-z0-9_-]+)"', page)[1]

    start = time.perf_counter()
    subprocess.run(["uv", "venv", "--python", "3.12", env], check=True)
    pip = ["uv", "pip"]
    subprocess.run(
        [
            *pip,
            "sync",
            "--python",
            env / "bin/python",
            "--require-hashes",
            bundle / "relaysill-runtime.txt",
        ],
        check=True,
    )
    subprocess.run(
        [*pip, "install", "--python", env / "bin/python", "--no-deps", next(bundle.glob("*.whl"))],
        check=True,
    )
    installed = time.perf_counter()
    root = folder / "desk"
    with subprocess.Popen(
        [env / "bin/relaysill", "demo", root, "--port", str(web)], stdout=subprocess.PIPE
    ) as service:
        try:
            assert b"Northline Spares" in service.stdout.readline()
            ready = time.perf_counter()
            auth = root / "local-accounts.json"
            assert not auth.stat().st_mode & 0o077
            password = json.loads(auth.read_text())["analyst"]
            page = load(
                "/signin", dict(csrf=token(load("/signin")), name="analyst", password=password)
            )
            assert "Hazel Toolworks" in page
            view = json.loads(load("/api/alerts"))
            form = dict(
                key="order:SO-4817",
                known=view["known"],
                at=view["effective"],
                csrf=token(page),
                note="Confirm remaining stock",
            )
            assert "Case #1" in load("/cases", form)
            print(
                dict(
                    install=installed - start,
                    startup=ready - installed,
                    through_case=time.perf_counter() - start,
                )
            )
        finally:
            if service.poll() is None:
                service.send_signal(signal.SIGINT)
                service.wait(timeout=8)
                assert service.returncode == 0


if __name__ == "__main__":
    with TemporaryDirectory() as root:
        run(Path(root), Path(sys.argv[1]).absolute())
