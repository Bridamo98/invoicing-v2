from datetime import date

from gcc.core import dates
from gcc.core.rules import ItemInput
from gcc.printing import escpos, receipt, render
from gcc.printing.printer import ReceiptPrinter, sample_bill
from gcc.services import reports


def test_pack_and_raster():
    width, height = 16, 3
    gray = bytes([0] * 8 + [255] * 8) * height  # mitad negra, mitad blanca
    packed = escpos.pack_gray(gray, width, height, width)
    assert packed == b"\xff\x00" * height
    data = escpos.raster(packed, width, height, band_rows=2)
    assert data.count(b"\x1d\x76\x30\x00") == 2
    assert data[4:8] == bytes([2, 0, 2, 0])


def test_text_job_encoding_and_barcode():
    lines = [("title", "LAVANDERÍA Ñ"), ("normal", "hola"), ("barcode", "S2-10")]
    data = escpos.text_job(lines)
    assert data.startswith(escpos.INIT + escpos.CODEPAGE_850)
    assert "LAVANDERÍA Ñ".encode("cp850") in data
    assert b"{BS2-10" in data and data.endswith(escpos.CUT)


def test_text_receipt_fits_columns():
    bill = sample_bill("S2")
    ctx = receipt.bill_context(bill, {"business.name": "GC&C", "ticket.footer": "Gracias " * 20}, "RECIBO")
    for style, text in receipt.bill_lines(ctx, 48):
        if style not in ("title", "barcode"):
            assert len(text) <= 48, text


def test_receipt_image(ready, qapp):
    bid = ready.billing.create_bill("3001112233", "Cliente <b>raro</b> & Cía", [
        ItemInput(1, "Lavado", "Chaqueta", 30000)], deposit=5000)
    ready.settings.set_many({"business.name": "GAMUZAS, CUERO & COLOR", "business.phone": "3203198958"})
    printer = ReceiptPrinter(ready.settings, ready.paths)
    img = printer.bill_image(ready.billing.get(bid))
    assert img.width() == 576 and 400 < img.height() < 3000
    data, w, h, bpl = render.gray_bytes(img)
    dark = sum(1 for v in data if v < 128)
    assert dark > 2000  # hay texto y código de barras
    # la configuración se lee en cada impresión
    ready.settings.set("printer.width_dots", "384")
    assert printer.bill_image(ready.billing.get(bid)).width() == 384


def test_logo_and_file_output(ready, qapp, tmp_path):
    from PySide6.QtGui import QColor, QImage

    logo = QImage(400, 120, QImage.Format.Format_RGB32)
    logo.fill(QColor("gray"))
    path = tmp_path / "logo.png"
    logo.save(str(path))
    ready.settings.set_asset("logo", path.read_bytes())
    ready.settings.set("printer.mode", "file")
    printer = ReceiptPrinter(ready.settings, ready.paths)
    msg = printer.print_test()
    assert "Guardado" in msg
    files = sorted(p.suffix for p in ready.paths.prints.iterdir())
    assert files == [".escpos", ".png"]


def test_report_image_and_pdf(ready, qapp, tmp_path):
    rep = reports.period(ready.con, dates.date_range("hoy", date(2026, 12, 14)))
    printer = ReceiptPrinter(ready.settings, ready.paths)
    img = printer.report_image(rep, reports.current_state(ready.con, date(2026, 12, 14)))
    assert img.width() == 576
    pdf = render.save_pdf(img, tmp_path / "c.pdf")
    assert pdf.read_bytes().startswith(b"%PDF")


def test_text_mode_uses_platform(ready, qapp, monkeypatch):
    sent = []
    from gcc.printing import printer as mod

    monkeypatch.setattr(mod.platform, "send_raw", lambda name, data, job: sent.append((name, data)))
    ready.settings.set_many({"printer.mode": "text", "printer.name": "POS-80"})
    ReceiptPrinter(ready.settings, ready.paths).print_bill(sample_bill(), copies=2)
    assert [s[0] for s in sent] == ["POS-80", "POS-80"]
    assert b"RECIBO" in sent[0][1] and b"COPIA" in sent[1][1]
    ready.settings.set("printer.mode", "image")
    ReceiptPrinter(ready.settings, ready.paths).print_bill(sample_bill(), copies=1)
    assert b"\x1d\x76\x30\x00" in sent[-1][1]
