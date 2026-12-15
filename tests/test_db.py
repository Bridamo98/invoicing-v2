import json
import sqlite3
from datetime import date

import pytest

from gcc.context import AppContext
from gcc.db import backup
from gcc.db.connection import connect, user_version
from gcc.db.migrations import latest_version, migrate
from gcc.db.settings import apply_incoming


def test_fresh_db_is_migrated_with_pragmas(ctx):
    assert user_version(ctx.con) == latest_version() >= 1
    assert ctx.con.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert ctx.con.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert [r[0] for r in ctx.con.execute("SELECT name FROM services ORDER BY id")] == ["Lavado", "Tintura", "Arreglo"]
    assert migrate(ctx.con) == []  # idempotente


def test_foreign_keys_enforced(ctx):
    with pytest.raises(sqlite3.IntegrityError):
        ctx.con.execute("INSERT INTO bills(client_id, total, status, created_at) VALUES (999, 1, 'PENDING', 'x')")


def test_newer_schema_is_refused(tmp_path):
    con = connect(tmp_path / "x.db")
    con.execute(f"PRAGMA user_version = {latest_version() + 1}")
    with pytest.raises(RuntimeError, match="más nueva"):
        migrate(con)
    con.close()


def test_backup_before_migrating_existing_db(tmp_path, monkeypatch):
    from gcc.db import migrations

    ctx = AppContext.open(tmp_path / "d")
    ctx.close()
    extra = tmp_path / "sql"
    extra.mkdir()
    for f in migrations.MIGRATIONS_DIR.glob("*.sql"):
        (extra / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
    (extra / "0002_prueba.sql").write_text("ALTER TABLE clients ADD COLUMN email TEXT;", encoding="utf-8")
    monkeypatch.setattr(migrations, "MIGRATIONS_DIR", extra)
    ctx = AppContext.open(tmp_path / "d")
    try:
        assert user_version(ctx.con) == 2
        made = list((tmp_path / "d" / "respaldos" / "eventos").glob("*antes-v2.db"))
        assert len(made) == 1 and backup.check_db(made[0])[0]
    finally:
        ctx.close()


def test_failed_migration_rolls_back(tmp_path, monkeypatch):
    from gcc.db import migrations

    extra = tmp_path / "sql"
    extra.mkdir()
    (extra / "0001_ok.sql").write_text("CREATE TABLE a(x);", encoding="utf-8")
    (extra / "0002_mala.sql").write_text("CREATE TABLE b(x); SELECT * FROM no_existe;", encoding="utf-8")
    monkeypatch.setattr(migrations, "MIGRATIONS_DIR", extra)
    con = connect(tmp_path / "m.db")
    with pytest.raises(sqlite3.OperationalError):
        migrate(con)
    assert user_version(con) == 1
    assert "b" not in {r[0] for r in con.execute("SELECT name FROM sqlite_master")}
    con.close()


def test_settings_export_import_and_remote(ready, tmp_path):
    s = ready.settings
    s.set_many({"business.phone": "3203198958", "ticket.footer": "Gracias"})
    s.set_asset("logo", b"\x89PNG fake")
    out = tmp_path / "sede.gccconfig"
    s.export_file(out)
    data = json.loads(out.read_text(encoding="utf-8"))
    assert "admin.pin_hash" not in data["settings"] and data["logo_hex"]

    other = AppContext.open(tmp_path / "otra")
    try:
        changed = other.settings.import_file(out, allow_branch=False)
        assert other.settings.get("business.phone") == "3203198958"
        assert other.settings.get("branch.prefix") == ""  # no se copia la identidad de sede
        assert "logo" in changed and other.settings.get_asset("logo") == b"\x89PNG fake"

        # configuración remota: una para otra sede se ignora, la propia se aplica y se archiva
        inc = other.paths.incoming_config
        (inc / "a.gccconfig").write_text(json.dumps({"format": "gcc-config", "branch_id": 7,
                                                      "settings": {"ticket.footer": "NO"}}), encoding="utf-8")
        (inc / "b.gccconfig").write_text(json.dumps({"format": "gcc-config", "branch_id": 1,
                                                      "settings": {"ticket.footer": "SI"}}), encoding="utf-8")
        applied = apply_incoming(other.settings, inc, other.paths.applied_config)
        assert [p.name for p in applied] == ["b.gccconfig"]
        assert other.settings.get("ticket.footer") == "SI"
        assert (inc / "a.gccconfig").exists() and (other.paths.applied_config / "b.gccconfig").exists()
    finally:
        other.close()


def test_periodic_backup_and_retention(ctx):
    d = ctx.paths.backups
    for day in range(1, 20):
        backup.periodic_backup(ctx.con, d, date(2026, 11, day), keep_daily=14, keep_monthly=12)
    assert len(list((d / "diarios").glob("*.db"))) == 14
    assert sorted(p.name for p in (d / "mensuales").glob("*.db")) == ["gcc-2026-11.db"]
    assert backup.periodic_backup(ctx.con, d, date(2026, 11, 19)) == []


def test_check_db_rejects_garbage(tmp_path):
    bad = tmp_path / "x.db"
    bad.write_bytes(b"esto no es sqlite" * 100)
    assert backup.check_db(bad)[0] is False
    assert backup.check_db(tmp_path / "no.db")[0] is False
