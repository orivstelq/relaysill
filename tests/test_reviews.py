import json
import secrets
from concurrent.futures import ThreadPoolExecutor

import pytest
from conftest import BASE, csrf

from relaysill import accounts, cases, review
from relaysill.ingest import Source, sync
from relaysill.model import dump
from relaysill.risk import assess, snapshot
from relaysill.web import app_for


def test_proposal_recheck_and_race(populated, tmp_path):
    db = populated
    maker = dict(name="maker", role="analyst")
    checker = dict(name="checker", role="approver")
    for person in (maker, checker):
        accounts.add_user(db, person["name"], person["role"], secrets.token_urlsafe())
    with db.connect(write=True) as c:
        view = snapshot(c, BASE)
        pin = next(a.pin(view) for a in assess(view) if a.key == "order:SO-4817")
        key = cases.create(c, pin, maker, "Check supply")
        private = c.execute("select receipt from observations where kind='support'").fetchone()[0]
        with pytest.raises(cases.Denied):
            cases.transition(c, key, 1, maker, "evidence", "private", receipt=private)
        cases.transition(c, key, 1, maker, "evidence", "public", receipt=1)
        cases.transition(c, key, 2, maker, "submit", "Propose")
    file = tmp_path / "data"
    file.write_text(
        dump(
            dict(
                kind="inventory",
                entity="bin",
                effective_at=BASE,
                event_id="correction",
                data=dict(sku="HX90", site="north-dc", units=20),
            )
        )
        + "\n"
    )
    sync(db, Source("audit", "ndjson", str(file), frozenset({"inventory"}), 90, {}))
    with db.connect(write=True) as c:
        assert "HX90" in review.differences(c, c.execute("select * from cases").fetchone())[0]
        with pytest.raises(cases.Conflict):
            cases.transition(c, key, 3, checker, "approve", "Changed")
        cases.transition(c, key, 3, checker, "return", "Review current balance")
        cases.transition(c, key, 4, maker, "submit", "Revised")

    def decide(_):
        try:
            with db.connect(write=True) as c:
                return cases.transition(c, key, 5, checker, "approve", "Reviewed")
        except cases.Conflict:
            return False

    with ThreadPoolExecutor(2) as executor:
        assert sum(executor.map(decide, range(2))) == 1
    with db.connect(write=True) as c:
        cases.transition(c, key, 6, maker, "executed", "External update reported")
        cases.transition(c, key, 7, maker, "resolve", "Closed")
        cases.transition(c, key, 8, maker, "reopen", "Recheck")
        assert json.loads(c.execute("select pinned from cases").fetchone()[0]) == json.loads(
            dump(pin)
        )
        assert c.execute("select count(*) from decisions").fetchone()[0] == 9


def test_cross_origin_signin_and_session_expiry(populated):
    client = app_for(populated, hosts=("localhost",)).test_client()
    assert (
        client.post(
            "/signin",
            headers={"Origin": "https://wrong.invalid"},
            data={"csrf": csrf(client, "/signin")},
        ).status_code
        == 403
    )
    password = secrets.token_urlsafe()
    accounts.add_user(populated, "ops", "analyst", password)
    token = accounts.login(populated, "ops", password)
    client.set_cookie(accounts.COOKIE, token)
    assert client.get("/api/alerts").status_code == 200
    with populated.connect(write=True) as c:
        c.execute("update sessions set expires=0")
    assert client.get("/api/alerts").status_code == 401
