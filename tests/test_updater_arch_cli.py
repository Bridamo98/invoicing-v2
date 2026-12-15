import ast
import functools
import hashlib
import http.server
import json
import threading
import time
from pathlib import Path

import pytest

from gcc import cli
from gcc.services import updater

SRC = Path(__file__).resolve().parents[1] / "src" / "gcc"


@pytest.fixture
def server(tmp_path):
    root = tmp_path / "www"
    root.mkdir()
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    yield root, f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def test_versions():
    assert updater.is_newer("0.1.10", "0.1.9") and not updater.is_newer("v0.1.0", "0.1.0")


def test_check_and_download(server, tmp_path):
    root, base = server
    payload = b"instalador falso" * 1000
    (root / "gcc-setup-0.2.0.exe").write_bytes(payload)
    (root / "latest.json").write_text(json.dumps({
        "version": "0.2.0", "url": "gcc-setup-0.2.0.exe", "sha256": hashlib.sha256(payload).hexdigest()}),
        encoding="utf-8")
    rel = updater.check(f"{base}/latest.json", "0.1.0")
    assert rel and rel.url == f"{base}/gcc-setup-0.2.0.exe"
    assert updater.check(f"{base}/latest.json", "0.2.0") is None
    out = updater.download(rel, tmp_path / "dl")
    assert out.read_bytes() == payload

    bad = updater.Release("0.2.0", rel.url, "0" * 64)
    with pytest.raises(updater.UpdateError, match="SHA-256"):
        updater.download(bad, tmp_path / "dl2")
    assert not list((tmp_path / "dl2").iterdir())


def test_offline_is_silent_and_fast():
    t0 = time.monotonic()
    assert updater.check("http://127.0.0.1:9/latest.json", "0.1.0", timeout=2) is None
    assert updater.check("", "0.1.0") is None
    assert time.monotonic() - t0 < 5


def test_write_manifest(tmp_path):
    inst = tmp_path / "gcc-setup-1.0.0.exe"
    inst.write_bytes(b"abc")
    data = json.loads(updater.write_manifest(inst, "1.0.0").read_text(encoding="utf-8"))
    assert data["sha256"] == hashlib.sha256(b"abc").hexdigest() and data["url"] == inst.name


def test_absolute_url_for_github_releases(tmp_path, server):
    """El CI publica latest.json con la URL fija de la etiqueta: aunque salga otra versión entre la
    consulta y la descarga, el instalador y su SHA-256 siempre corresponden."""
    root, base = server
    inst = root / "gcc-setup-1.0.0.exe"
    inst.write_bytes(b"abc")
    fixed = f"{base}/descarga/v1.0.0/gcc-setup-1.0.0.exe"
    updater.write_manifest(inst, "1.0.0", fixed)
    rel = updater.check(f"{base}/latest.json", "0.2.0")
    assert rel and rel.url == fixed


def test_default_channel_is_public_github_releases(ctx):
    url = ctx.settings.get("update.url")
    assert url == "https://github.com/Bridamo98/invoicing-v2/releases/latest/download/latest.json"


FORBIDDEN = ("PySide6", "win32print", "win32api", "win32con", "gcc.ui", "gcc.printing.render",
             "gcc.printing.printer", "gcc.platform")


@pytest.mark.parametrize("layer", ["core", "db", "services"])
def test_layers_do_not_import_qt_or_windows(layer):
    for f in (SRC / layer).rglob("*.py"):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for n in names:
                assert not n.startswith(FORBIDDEN), f"{f.relative_to(SRC)} importa {n}"
    if layer == "core":
        for f in (SRC / "core").rglob("*.py"):
            assert "sqlite3" not in f.read_text(encoding="utf-8")


def test_cli_autoprueba(tmp_path, capsys):
    assert cli.main(["autoprueba", "--salida", str(tmp_path / "ap")]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] and out["recibo_px"][0] == 576
    assert (tmp_path / "ap" / "recibo.pdf").exists()


def test_cli_import_and_info(tmp_path, v1_db, capsys):
    datos = str(tmp_path / "d")
    assert cli.main(["--datos", datos, "importar-v1", str(v1_db), "--negocio", "GC&C", "--sede", "3",
                     "--prefijo", "S3", "--modo-impresora", "file"]) == 0
    capsys.readouterr()
    assert cli.main(["--datos", datos, "info"]) == 0
    info = json.loads(capsys.readouterr().out)
    assert info["facturas"] == 4 and info["siguiente_factura"] == 2114 and info["configurada"]
    assert cli.main(["--datos", datos, "importar-v1", str(v1_db), "--negocio", "X"]) == 2
