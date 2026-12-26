from relaysill.cli import main
from relaysill.db import Database


def test_restore_from_cli_backup(populated, tmp_path):
    original = populated.path
    saved = tmp_path / "restorable.sqlite"
    args = ["--db", str(original), "backup", str(saved)]
    assert main(args) == 0
    before = saved.read_bytes()
    assert main(args) == 1
    assert saved.read_bytes() == before
    restored = Database(saved)
    restored.migrate()
    with restored.connect() as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("SELECT count(*) FROM observations").fetchone()[0] == 22
        assert conn.execute("SELECT count(*) FROM sources").fetchone()[0] == 3


def test_verified_restore_invalidates_sessions(populated, tmp_path):
    import secrets

    from relaysill import accounts

    password = secrets.token_urlsafe()
    accounts.add_user(populated, "analyst", "analyst", password)
    assert accounts.login(populated, "analyst", password)
    target = tmp_path / "restored"
    cmd = ["--db", str(target)]
    assert main([*cmd, "restore", str(populated.path)]) == 0
    assert main([*cmd, "restore", str(populated.path)]) == 1
    assert main([*cmd, "init"]) == 1
    assert main([*cmd, "doctor"]) == 0
    with Database(target).connect() as conn:
        assert conn.execute("select count(*) from sessions").fetchone()[0] == 0
        assert conn.execute("select count(*) from observations").fetchone()[0] == 22
    with populated.connect() as conn:
        assert conn.execute("select count(*) from sessions").fetchone()[0] == 1
