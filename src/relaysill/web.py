import hmac
import json
import secrets
import sqlite3
import threading
import time
from dataclasses import asdict

from flask import Flask, abort, g, jsonify, redirect, render_template, request, url_for
from werkzeug.exceptions import HTTPException, SecurityError

from . import accounts, cases, review
from .accounts import COOKIE, SESSION_SECONDS
from .db import utcnow
from .desk import FILTERS, degraded, health, investigate
from .model import MAX_POSITION, RESTRICTED, dump, fingerprint, timestamp
from .risk import SnapshotLimit, assess, snapshot
from .scenarios import compare, digest, eligibility, ledger, pool_of, pools

LOGIN_COOKIE = "relaysill_login"
PAGE_SIZE = 25
CATEGORIES = ("Supplier disruption", "Order risk", "Inventory variance", "Data quality")


def app_for(db, *, secure=False, hosts=("127.0.0.1",)):
    app = Flask(__name__)
    app.config.update(
        TRUSTED_HOSTS=list(hosts),
        MAX_CONTENT_LENGTH=8_192,
        MAX_FORM_MEMORY_SIZE=8_192,
        MAX_FORM_PARTS=12,
    )
    attempts = []
    attempt_lock = threading.Lock()

    def caps():
        return cases.CAPS[g.user["role"]]

    def number(value, minimum=0, maximum=MAX_POSITION):
        if not value or len(value) > 19 or not value.isascii() or not value.isdecimal():
            abort(400, "Enter a valid integer.")
        parsed = int(value)
        if not minimum <= parsed <= maximum:
            abort(400, "Number outside the supported range.")
        return parsed

    def find_snapshot(conn, params):
        when = params.get("at")
        known = params.get("known")
        return snapshot(
            conn, timestamp(when) if when else utcnow(), number(known) if known else None
        )

    def read_observations(conn, ids):
        if not ids:
            return []
        return conn.execute(
            """SELECT o.receipt,o.kind,o.entity,o.source,o.effective
               FROM json_each(?) requested JOIN observations o ON o.receipt=requested.value
               WHERE o.kind NOT IN ('finance','support') ORDER BY requested.key""",
            (dump(ids),),
        ).fetchall()

    def require(capability):
        if capability not in caps():
            abort(403, "Your role does not have access to this operation.")

    def actor_at(conn):
        actor = accounts.principal(conn, request.cookies.get(COOKIE, ""))
        if actor is None or not hmac.compare_digest(actor["csrf"], g.user["csrf"]):
            abort(403, "Your session changed. Sign in again.")
        return actor

    def login_token_match():
        value = request.form.get("csrf", "")
        cookie = request.cookies.get(LOGIN_COOKIE, "")
        return (
            len(cookie) == len(value) == 43
            and value.isascii()
            and cookie.isascii()
            and hmac.compare_digest(cookie, value)
        )

    @app.before_request
    def security():
        if request.method == "POST":
            origin = request.headers.get("Origin")
            expected = ("https" if secure else request.scheme) + "://" + request.host
            if (origin is not None and origin != expected) or request.headers.get(
                "Sec-Fetch-Site"
            ) in ("cross-site", "same-site"):
                abort(403, "Submit this form from the local desk.")
        if request.endpoint in (None, "static", "sign_in"):
            return
        with db.connect() as conn:
            g.user = accounts.principal(conn, request.cookies.get(COOKIE, ""))
        if not g.user:
            if request.path.startswith("/api/"):
                abort(401, "Sign in to access this endpoint.")
            return redirect(url_for("sign_in"), code=303)
        if request.method == "POST":
            supplied = request.form.get("csrf", "")
            if not supplied.isascii() or not hmac.compare_digest(g.user["csrf"], supplied):
                abort(403, "This form has expired. Reload the page and try again.")

    @app.after_request
    def response_headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'self'; img-src 'self'; "
            "form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
        )
        return response

    @app.errorhandler(SecurityError)
    def host_error(_exc):
        return app.response_class("Invalid request host.\n", status=400, mimetype="text/plain")

    @app.errorhandler(HTTPException)
    def http_error(exc):
        if request.path.startswith("/api/"):
            return jsonify(error=exc.name, detail=exc.description), exc.code
        return render_template("error.html", title=exc.name, message=exc.description), exc.code

    @app.errorhandler(ValueError)
    def value_error(exc):
        if isinstance(exc, cases.Denied):
            status = 403
        elif isinstance(exc, cases.Conflict):
            status = 409
        elif isinstance(exc, SnapshotLimit):
            status = 503
        else:
            status = 400
        if request.path.startswith("/api/"):
            return jsonify(error=str(exc)), status
        return render_template(
            "error.html", title="Unable to complete the request", message=str(exc)
        ), status

    @app.errorhandler(sqlite3.OperationalError)
    def database_error(exc):
        app.logger.error("Database operation failed (%s)", exc.sqlite_errorname)
        if request.path.startswith("/api/"):
            return jsonify(error="Data temporarily unavailable"), 503
        return render_template(
            "error.html",
            title="Data temporarily unavailable",
            message="Reload to retry the operation.",
        ), 503

    @app.route("/signin", methods=["GET", "POST"])
    def sign_in():
        if request.method == "GET":
            nonce = secrets.token_urlsafe(32)
            response = app.make_response(render_template("signin.html", csrf=nonce))
            response.set_cookie(
                LOGIN_COOKIE, nonce, httponly=True, samesite="Strict", secure=secure, max_age=600
            )
            return response
        if not login_token_match():
            abort(403, "Reload the sign-in form before retrying.")
        now = time.monotonic()
        with attempt_lock:
            attempts[:] = [stamp for stamp in attempts if now - stamp < 60]
            if len(attempts) >= 30:
                abort(429, "Too many sign-in attempts. Try again in a minute.")
            attempts.append(now)
        token = accounts.login(db, request.form.get("name", ""), request.form.get("password", ""))
        if token is None:
            return render_template(
                "signin.html", csrf=request.form["csrf"], error="Sign-in details were not accepted."
            ), 401
        with db.connect(write=True) as conn:
            previous = request.cookies.get(COOKIE, "")
            if len(previous) == 43 and previous.isascii():
                conn.execute(
                    "DELETE FROM sessions WHERE digest=?", (accounts.token_hash(previous),)
                )
        response = redirect(url_for("queue"), code=303)
        response.set_cookie(
            COOKIE, token, max_age=SESSION_SECONDS, httponly=True, secure=secure, samesite="Strict"
        )
        response.delete_cookie(LOGIN_COOKIE, samesite="Strict", secure=secure)
        return response

    @app.post("/signout")
    def sign_out():
        with db.connect(write=True) as conn:
            conn.execute(
                "DELETE FROM sessions WHERE digest=?",
                (accounts.token_hash(request.cookies[COOKIE]),),
            )
        response = redirect(url_for("sign_in"), code=303)
        response.delete_cookie(COOKIE, samesite="Strict", secure=secure)
        return response

    @app.get("/alerts/<path:key>")
    def alert(key):
        return queue(key)

    @app.get("/api/alerts")
    @app.get("/")
    def queue(key=None):
        page = number(request.args.get("page", "1"), 1, 20000)
        filters = {k: request.args[k].strip() for k in FILTERS if request.args.get(k)}
        for name, allowed in {
            "sort": ("priority", "due", "short"),
            "case": ("unassigned", "open", "approved", "pending"),
            "freshness": ("current", "uncertain"),
        }.items():
            if name in filters and filters[name] not in allowed:
                abort(400, "Invalid filter selection.")
        if any(len(v) > 100 for v in filters.values()) or filters.get("category", "") not in (
            "",
            *CATEGORIES,
        ):
            abort(400, "Filter parameters are out of range.")
        with db.connect() as conn:
            view = find_snapshot(conn, request.args)
            offline = degraded(conn)
            active = {
                r["alert_key"]: r
                for r in conn.execute(
                    "SELECT id,alert_key,status FROM cases WHERE status!='resolved'"
                )
            }
            matches, details, lines = investigate(view, filters, active, offline)
            start = (page - 1) * PAGE_SIZE
            selected = matches[start : start + PAGE_SIZE]
            if request.path.startswith("/api/"):
                return jsonify(
                    effective=view.effective,
                    known=view.known,
                    total=len(matches),
                    page=page,
                    alerts=[asdict(item) | details[item.key] for item in selected],
                )
            item = next((a for a in matches if a.key == key), None) if key else None
            if key and not item:
                abort(404, "This alert is unavailable in the selected snapshot or filters.")
            records = read_observations(conn, item.evidence) if item else []
            history = conn.execute(
                "SELECT id,status FROM cases WHERE alert_key=? ORDER BY id DESC LIMIT 20", (key,)
            ).fetchall()
        meta = details.get(key)
        line = meta["line"] if meta else None
        customer = view.entities.get("customer", {}).get(line["customer"]) if line else None
        params = dict(filters, at=view.effective, known=view.known)
        return render_template(
            "queue.html",
            title=item.title if item else "Exception queue",
            view=view,
            alerts=selected,
            details=details,
            categories=CATEGORIES,
            filters=filters,
            counts={c: sum(a.category == c for a in matches) for c in CATEGORIES},
            keys=active,
            page=page,
            total=len(matches),
            next_page=start + PAGE_SIZE < len(matches),
            degraded=offline,
            alert=item,
            records=records,
            history=history,
            current=active.get(key),
            can_create="create" in caps(),
            params=params,
            meta=meta,
            line=line,
            customer=customer,
            all_lines=lines,
            book=ledger(view, line["pool"], lines=lines) if line else None,
        )

    @app.get("/overview")
    def overview():
        with db.connect() as conn:
            view = find_snapshot(conn, request.args)
            lines = {}
            alerts = assess(view, lines=lines)
            recent = conn.execute(
                """SELECT receipt,kind,entity,recorded FROM observations
                WHERE kind NOT IN ('finance','support') AND effective<=? AND receipt<=?
                ORDER BY receipt DESC LIMIT 12""",
                (view.effective, view.known),
            ).fetchall()
            pending = conn.execute("SELECT count(*) FROM cases WHERE status='pending'").fetchone()[
                0
            ]
            offline = degraded(conn)
        totals = {}
        for line in lines.values():
            if line["uncovered"]:
                pool = line["pool"]
                totals[pool] = totals.get(pool, 0) + line["uncovered"]
        return render_template(
            "overview.html",
            title="Overview",
            view=view,
            total=len(alerts),
            affected=sum(a.category == "Order risk" for a in alerts),
            pending=pending,
            recent=recent,
            totals=totals,
            degraded=offline,
        )

    @app.get("/supply")
    @app.get("/scenarios")
    @app.get("/suppliers")
    @app.get("/api/scenarios")
    def supply():
        with db.connect() as conn:
            view = find_snapshot(conn, request.args)
            offline = degraded(conn)
        mode = request.path.split("/")[-1]
        options = pools(view)
        pool = request.args.get("pool", options[0] if options else "")
        if pool and pool not in options:
            abort(400, "Unknown SKU or site.")
        vendors = view.entities.get("supplier", {})
        vendor = request.args.get("supplier", next(iter(sorted(vendors)), ""))
        change = None
        result = None
        lots = []
        lines = {}
        if mode == "suppliers":
            assess(view, lines=lines)
            lots = [
                (lot, pool_of(lot), eligibility(view, lot))
                for lot in view.entities.get("inbound", {}).values()
                if lot.data["supplier"] == vendor
            ]
        elif mode == "scenarios" and request.args.get("action"):
            if not request.args.get("at") or not request.args.get("known"):
                abort(400, "Select a frozen snapshot first.")
            change = {
                k: request.args[k]
                for k in ("action", "lot", "arrival", "units")
                if request.args.get(k)
            }
            if "units" in change:
                change["units"] = number(change["units"], 1, 1000000)
            result = compare(view, pool, change)
        if request.path.startswith("/api/"):
            if not result:
                abort(400, "Specify a scenario change.")
            return jsonify(result)
        book = (
            result["baseline"]
            if result
            else ledger(view, pool)
            if pool and mode != "suppliers"
            else None
        )
        return render_template(
            "supply.html",
            title={
                "suppliers": "Suppliers",
                "scenarios": "Scenarios",
                "supply": "Supply and demand",
            }[mode],
            mode=mode,
            view=view,
            options=options,
            pool=pool,
            book=book,
            result=result,
            change=change,
            vendors=vendors,
            vendor=vendor,
            lots=lots,
            lines=lines,
            degraded=offline,
        )

    @app.get("/settings")
    def settings():
        with db.connect() as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
        return render_template(
            "settings.html", title="Settings", version=version, sqlite=sqlite3.sqlite_version
        )

    @app.get("/export/<path:key>")
    def export(key):
        with db.connect() as conn:
            view = find_snapshot(conn, request.args)
            item = next((a for a in assess(view) if a.key == key), None)
            if not item:
                abort(404)
            rows = conn.execute(
                """SELECT * FROM observations WHERE receipt IN (SELECT value FROM json_each(?))
                AND kind NOT IN ('support','finance') ORDER BY receipt""",
                (dump(item.evidence),),
            )
            bundle = {
                "alert": item.pin(view),
                "snapshot_sha256": digest(view),
                "records": [
                    dict(r) | {"data": json.loads(r["data"]), "original": json.loads(r["original"])}
                    for r in rows
                ],
            }
        response = jsonify(payload=bundle, sha256=fingerprint(dump(bundle).encode()))
        response.headers["Content-Disposition"] = "attachment; filename=relaysill-evidence.json"
        return response

    @app.get("/api/evidence/<int:receipt>")
    @app.get("/evidence/<int:receipt>")
    def evidence(receipt):
        if receipt > MAX_POSITION:
            abort(404)
        with db.connect() as conn:
            row = conn.execute("SELECT * FROM observations WHERE receipt=?", (receipt,)).fetchone()
        if row is None or (row["kind"] in RESTRICTED and "restricted" not in caps()):
            abort(404, "This evidence is unavailable.")
        item = dict(row) | {
            "data": json.loads(row["data"]),
            "original": json.loads(row["original"]),
        }
        if request.path.startswith("/api/"):
            return jsonify(item)
        return render_template("evidence.html", title=item["entity"], item=item)

    @app.get("/context")
    def context():
        require("restricted")
        order = request.args.get("order", "").strip()
        if len(order) > 80:
            abort(400, "Order ID is too long.")
        with db.connect() as conn:
            when = request.args.get("at")
            known = request.args.get("known")
            view = snapshot(
                conn,
                timestamp(when) if when else utcnow(),
                number(known) if known else None,
                restricted=True,
            )
        items = sorted(
            (
                item
                for kind in RESTRICTED
                for item in view.entities.get(kind, {}).values()
                if item.data["order"] == order
            ),
            key=lambda item: (item.effective, item.receipt),
            reverse=True,
        )
        page = number(request.args.get("page", "1"), 1, 20_000)
        start = (page - 1) * PAGE_SIZE
        return render_template(
            "context.html",
            title="Restricted context",
            items=items[start : start + PAGE_SIZE],
            order=order,
            view=view,
            page=page,
            next_page=start + PAGE_SIZE < len(items),
        )

    @app.get("/cases")
    def case_queue():
        page = number(request.args.get("page", "1"), 1, 20_000)
        status = request.args.get("status", "")
        if status not in ("", "open", "pending", "approved", "resolved"):
            abort(400, "Case state is invalid.")
        with db.connect() as conn:
            rows = conn.execute(
                """SELECT id,title,owner,status,updated_at FROM cases
                                    """
                + ("WHERE status=? " if status else "")
                + "ORDER BY id DESC LIMIT ? OFFSET ?",
                ((status,) if status else ()) + (PAGE_SIZE + 1, (page - 1) * PAGE_SIZE),
            ).fetchall()
        return render_template(
            "cases.html",
            title="Investigation cases",
            rows=rows[:PAGE_SIZE],
            status=status,
            page=page,
            next_page=len(rows) > PAGE_SIZE,
        )

    @app.post("/cases")
    def open_case():
        require("create")
        with db.connect() as conn:
            view = find_snapshot(conn, request.form)
            item = next((a for a in assess(view) if a.key == request.form.get("key")), None)
        if not item:
            abort(404, "This alert is unavailable in the selected snapshot.")
        with db.connect(write=True) as conn:
            case_id = cases.create(
                conn, item.pin(view), actor_at(conn), request.form.get("note", "")
            )
        return redirect(url_for("case_detail", case_id=case_id), code=303)

    @app.get("/cases/<int:case_id>")
    def case_detail(case_id):
        if case_id > MAX_POSITION:
            abort(404)
        with db.connect() as conn:
            row = conn.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone()
            if row is None:
                abort(404, "This case is unavailable.")
            decisions = conn.execute(
                "SELECT * FROM decisions WHERE case_id=? ORDER BY version DESC", (case_id,)
            ).fetchall()
            pin = json.loads(row["pinned"])
            attached = {
                r["version"]: r["receipt"]
                for r in conn.execute("SELECT * FROM case_evidence WHERE case_id=?", (case_id,))
            }
            proposals = {
                r["version"]: json.loads(r["snapshot"])
                for r in conn.execute("SELECT * FROM proposals WHERE case_id=?", (case_id,))
            }
            changes = review.differences(conn, row) if row["status"] == "pending" else []
            records = read_observations(
                conn, list(dict.fromkeys(pin["evidence"] + list(attached.values())))
            )
        actions = []
        owner = row["owner"] == g.user["name"] or g.user["role"] == "admin"
        if row["status"] == "open" and owner and "edit" in caps():
            actions = [
                ("note", "Add note"),
                ("evidence", "Attach receipt"),
                ("submit", "Request approval"),
            ]
        elif (
            row["status"] == "pending"
            and row["proposed_by"] != g.user["name"]
            and "approve" in caps()
        ):
            actions = [] if changes else [("approve", "Approve")]
            actions.append(("return", "Return for revision"))
        elif row["status"] == "approved" and owner and "edit" in caps():
            actions = [("resolve", "Report resolution"), ("executed", "Report external execution")]
        elif row["status"] == "resolved" and owner and "edit" in caps():
            actions = [("reopen", "Reopen investigation")]
        return render_template(
            "case.html",
            title=row["title"],
            case=row,
            decisions=decisions,
            pin=pin,
            records=records,
            actions=actions,
            attached=attached,
            proposals=proposals,
            changes=changes,
        )

    @app.post("/cases/<int:case_id>")
    def decide(case_id):
        if case_id > MAX_POSITION:
            abort(404)
        version = number(request.form.get("version"), 1)
        note = request.form.get("note", "")
        action = request.form.get("action", "")
        with db.connect(write=True) as conn:
            if not cases.transition(
                conn,
                case_id,
                version,
                actor_at(conn),
                action,
                note,
                receipt=number(request.form.get("receipt"), 1) if action == "evidence" else None,
            ):
                abort(404, "This case is unavailable.")
        return redirect(url_for("case_detail", case_id=case_id), code=303)

    @app.get("/sources")
    def sources():
        require("sources")
        with db.connect() as conn:
            rows = health(conn)
            issues = conn.execute("""SELECT source,position,reason,digest,recorded FROM quarantine
                                     ORDER BY recorded DESC,source,position DESC LIMIT 50""").fetchall()
        return render_template("sources.html", title="Source health", rows=rows, issues=issues)

    return app
