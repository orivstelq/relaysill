import sqlite3

from . import review
from .db import utcnow
from .model import dump, short_text

CAPS = {
    "viewer": frozenset(),
    "analyst": frozenset({"create", "edit"}),
    "approver": frozenset({"create", "edit", "approve", "restricted"}),
    "admin": frozenset({"create", "edit", "approve", "restricted", "sources"}),
}


class Denied(ValueError):
    pass


class Conflict(ValueError):
    pass


def create(conn, pin, actor, note):
    if "create" not in CAPS[actor["role"]]:
        raise Denied("Your role cannot open cases.")
    now = utcnow()
    note = short_text(note, 900)
    try:
        case_id = conn.execute(
            """INSERT INTO cases
            (alert_key,title,owner,status,pinned,created_at,updated_at) VALUES (?,?,?,'open',?,?,?)""",
            (pin["key"], pin["title"], actor["name"], dump(pin), now, now),
        ).lastrowid
    except sqlite3.IntegrityError as exc:
        if exc.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_UNIQUE:
            raise Conflict("An active case already exists for this alert.") from exc
        raise
    conn.execute(
        "INSERT INTO decisions VALUES (?,1,?,'opened',?,?)", (case_id, actor["name"], note, now)
    )
    return case_id


def transition(conn, case_id, version, actor, action, note, *, receipt=None):
    row = conn.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone()
    if row is None:
        return False
    name, role = actor["name"], actor["role"]
    caps = CAPS[role]
    note = short_text(note, 900)
    if action in ("approve", "return"):
        if "approve" not in caps or row["proposed_by"] == name:
            raise Denied("A separate approver must review this proposal.")
    elif "edit" not in caps or (row["owner"] != name and role != "admin"):
        raise Denied("Only the case owner or an administrator can edit this case.")
    if row["version"] != version:
        raise Conflict("A newer case revision is available. Reload before applying a decision.")
    states = {
        ("open", "note"): "open",
        ("open", "evidence"): "open",
        ("resolved", "reopen"): "open",
        ("approved", "executed"): "approved",
        ("open", "submit"): "pending",
        ("pending", "approve"): "approved",
        ("pending", "return"): "open",
        ("approved", "resolve"): "resolved",
    }
    next_status = states.get((row["status"], action))
    if next_status is None:
        raise Conflict("That decision is unavailable in the current case state.")
    if action == "evidence":
        if not conn.execute(
            "SELECT 1 FROM observations WHERE receipt=? AND kind NOT IN ('support','finance')",
            (receipt,),
        ).fetchone():
            raise Denied("Choose an available operational receipt.")
    if (
        action == "reopen"
        and conn.execute(
            "SELECT 1 FROM cases WHERE alert_key=? AND status!='resolved'", (row["alert_key"],)
        ).fetchone()
    ):
        raise Conflict("Another active investigation exists for this exception.")
    if action == "approve" and review.differences(conn, row):
        raise Conflict("Review evidence changed. Return the proposal for reconsideration.")
    proposed_by = name if action == "submit" else row["proposed_by"]
    if action in ("return", "reopen"):
        proposed_by = None
    now = utcnow()
    conn.execute(
        """UPDATE cases SET status=?,version=?,updated_at=?,proposed_by=? WHERE id=?""",
        (next_status, version + 1, now, proposed_by, case_id),
    )
    conn.execute(
        "INSERT INTO decisions VALUES (?,?,?,?,?,?)",
        (case_id, version + 1, name, action, note, now),
    )
    if action == "submit":
        conn.execute(
            "INSERT INTO proposals VALUES (?,?,?)",
            (case_id, version + 1, dump(review.proposal(conn, row))),
        )
    if action == "evidence":
        conn.execute("INSERT INTO case_evidence VALUES (?,?,?)", (case_id, version + 1, receipt))
    return True
