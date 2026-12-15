import sqlite3

import pytest

from gcc.context import AppContext
from gcc.db import legacy
from gcc.services import setup

CFG = setup.BranchSetup(business_name="GAMUZAS, CUERO & COLOR", branch_id=2, prefix="S2", pin="1234",
                        business={"phone": "3203198958"})


def test_detect(v1_db, ctx, tmp_path):
    assert legacy.detect(v1_db) == "v1"
    assert legacy.detect(ctx.paths.db) == "v2"
    junk = tmp_path / "j.db"
    junk.write_bytes(b"nada")
    assert legacy.detect(junk) == "desconocida"


def test_import_v1(ctx, v1_db, clock):
    rep = setup.migrate_v1(ctx.con, ctx.settings, CFG, v1_db, ctx.paths, clock())
    con = ctx.con
    assert rep.bills == 4 and rep.items == 6 and rep.total_billed == 98000
    assert rep.clients_missing_created == 1  # 3009999999 no estaba en Clients
    assert rep.by_status == {"PENDING": 2, "DELIVERED": 1, "PARTIAL": 1}
    assert rep.next_number == 2114
    # pagos: abonos en la fecha de creación y saldo en la fecha de entrega
    pays = con.execute("SELECT bill_id, amount, kind, created_at FROM payments ORDER BY id").fetchall()
    assert [tuple(p) for p in pays] == [
        (2110, 10000, "DEPOSIT", "2024-08-28 21:35:00"),
        (2111, 5000, "DEPOSIT", "2024-09-01 10:00:00"),
        (2111, 10000, "BALANCE", "2024-09-05 16:20:00"),
        (2112, 25000, "DEPOSIT", "2024-09-02 11:00:00"),
    ]
    assert rep.pending_balance == 20000 + 20000 + 8000
    assert not any("no cuadra" in w for w in rep.warnings)
    b = ctx.billing.get(2112)
    assert b.status == "PARTIAL" and [i.delivered_at is not None for i in b.items] == [True, False]
    assert ctx.billing.get(2111).delivered_at == "2024-09-05 16:20:00"
    assert ctx.billing.get(2113).client_name == legacy.NO_NAME
    assert ctx.billing.get(2110).client_name == "ANA PÉREZ"
    # la numeración continúa y la sede quedó configurada
    from gcc.core.rules import ItemInput

    nid = ctx.billing.create_bill("3001111111", "", [ItemInput(1, "Lavado", "", 1000)])
    assert nid == 2114 and ctx.billing.get(nid).number == "S2-2114"
    assert ctx.settings.configured and ctx.settings.get("business.phone") == "3203198958"
    # el original queda archivado, intacto
    assert list((ctx.paths.backups / "v1-original").glob("*migration_test.db"))


def test_migration_leaves_a_backup_to_return_to(ctx, v1_db, clock):
    """Tras migrar queda respaldos/eventos/…-tras-migrar-v1.db; restaurarlo borra las pruebas hechas después."""
    from gcc.core.rules import ItemInput

    rep = setup.migrate_v1(ctx.con, ctx.settings, CFG, v1_db, ctx.paths, clock())
    snap = ctx.paths.backups / "eventos" / "gcc-20261214-093000-tras-migrar-v1.db"
    assert rep.backup == str(snap) and snap.exists()
    assert "Restaurar respaldo" in rep.summary() and str(snap) in rep.summary()

    # pruebas después de migrar: una factura, un abono, otro PIN
    nid = ctx.billing.create_bill("3001111111", "PRUEBA", [ItemInput(1, "Lavado", "", 1000)])
    ctx.settings.set("business.phone", "000")
    assert nid == 2114

    saved = ctx.restore(snap)
    assert saved is not None and saved.exists()  # la base con las pruebas no se pierde
    assert ctx.con.execute("SELECT count(*) FROM bills").fetchone()[0] == 4
    assert ctx.settings.configured and ctx.settings.get("business.phone") == "3203198958"
    assert ctx.billing.create_bill("3001111111", "", [ItemInput(1, "Lavado", "", 1000)]) == 2114


def test_migration_still_succeeds_if_the_backup_fails(ctx, v1_db, clock, monkeypatch):
    from gcc.db import backup

    def full_disk(*a, **k):
        raise OSError("disco lleno")

    monkeypatch.setattr(backup, "labeled_backup", full_disk)
    rep = setup.migrate_v1(ctx.con, ctx.settings, CFG, v1_db, ctx.paths, clock())
    assert rep.bills == 4 and ctx.settings.configured and not rep.backup
    assert any("disco lleno" in w for w in rep.warnings)


def test_import_refuses_non_empty_and_wrong_files(ready, v1_db, ctx, tmp_path):
    from gcc.core.rules import ItemInput

    ready.billing.create_bill("1", "A", [ItemInput(1, "Lavado", "", 1)])
    with pytest.raises(legacy.ImportFailed, match="ya tiene datos"):
        legacy.import_v1(ready.con, v1_db, ready.clock())
    with pytest.raises(setup.SetupError):
        setup.migrate_v1(ready.con, ready.settings, CFG, ready.paths.db, ready.paths)


def test_import_rolls_back_on_validation_error(ctx, v1_db, monkeypatch):
    def broken(*a):
        raise legacy.ImportFailed("Validación simulada")

    monkeypatch.setattr(legacy, "set_next_number", broken)
    with pytest.raises(legacy.ImportFailed, match="Validación"):
        legacy.import_v1(ctx.con, v1_db, ctx.clock())
    assert ctx.con.execute("SELECT count(*) FROM bills").fetchone()[0] == 0
    assert ctx.con.execute("SELECT count(*) FROM clients").fetchone()[0] == 0


def test_new_branch_with_clients_and_consecutive(ctx, v1_db, clock):
    copied = setup.new_branch(ctx.con, ctx.settings, CFG, next_number=7001, clients_from=v1_db, now=clock())
    assert copied == 3
    assert ctx.con.execute("SELECT count(*) FROM bills").fetchone()[0] == 0
    from gcc.core.rules import ItemInput

    assert ctx.billing.create_bill("3001111111", "", [ItemInput(1, "Lavado", "", 1)]) == 7001


def test_restore_v2(tmp_path, ready):
    from gcc.core.rules import ItemInput
    from gcc.db import backup

    ready.billing.create_bill("1", "A", [ItemInput(1, "Lavado", "", 1)])
    snap = backup.labeled_backup(ready.con, ready.paths.backups, "x")
    ready.billing.create_bill("2", "B", [ItemInput(1, "Lavado", "", 1)])
    ready.con.close()
    saved = setup.restore_v2(ready.paths, snap)
    assert saved and saved.exists()
    again = AppContext.open(ready.paths.root)
    try:
        assert again.con.execute("SELECT count(*) FROM bills").fetchone()[0] == 1
        assert again.settings.configured
    finally:
        again.close()
    ready.con = sqlite3.connect(":memory:")  # el fixture cierra esta


def test_restore_rejects_v1_and_garbage(tmp_path, v1_db, ctx):
    with pytest.raises(setup.SetupError, match="v1"):
        setup.restore_v2(ctx.paths, v1_db)
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"x" * 5000)
    with pytest.raises(setup.SetupError, match="dañado"):
        setup.restore_v2(ctx.paths, bad)
