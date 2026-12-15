"""Actualizaciones: un latest.json (en GitHub Releases, una carpeta compartida o una USB) apunta al instalador.

Sin conexión no pasa nada: la consulta falla en silencio en pocos segundos. El instalador se verifica con
SHA-256 antes de ejecutarlo y corre en modo silencioso; la carpeta de datos nunca se toca.
"""

from __future__ import annotations

import hashlib
import json
import logging
import subprocess
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin

log = logging.getLogger(__name__)

SILENT_ARGS = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"]


class UpdateError(Exception):
    pass


@dataclass(frozen=True)
class Release:
    version: str
    url: str
    sha256: str
    notes: str = ""


def parse_version(v: str) -> tuple[int, ...]:
    parts = []
    for p in v.strip().lstrip("vV").split("."):
        digits = "".join(ch for ch in p if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def is_newer(candidate: str, current: str) -> bool:
    return parse_version(candidate) > parse_version(current)


def fetch_release(manifest_url: str, timeout: float = 3.0) -> Release | None:
    """Lee latest.json. Devuelve None si no hay conexión o el archivo no es válido."""
    if not manifest_url:
        return None
    try:
        with urllib.request.urlopen(manifest_url, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return Release(
            version=str(data["version"]),
            url=urljoin(manifest_url, str(data["url"])),
            sha256=str(data["sha256"]).lower(),
            notes=str(data.get("notes", "")),
        )
    except Exception as e:  # sin internet, DNS, JSON roto: nunca debe molestar al usuario
        log.info("No se pudo consultar actualizaciones (%s): %s", manifest_url, e)
        return None


def check(manifest_url: str, current_version: str, timeout: float = 3.0) -> Release | None:
    rel = fetch_release(manifest_url, timeout)
    return rel if rel and is_newer(rel.version, current_version) else None


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def download(release: Release, dest_dir: Path, timeout: float = 60.0) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    name = release.url.rsplit("/", 1)[-1] or f"gcc-setup-{release.version}.exe"
    dest = dest_dir / name
    tmp = dest.with_name(dest.name + ".part")
    try:
        with urllib.request.urlopen(release.url, timeout=timeout) as resp, tmp.open("wb") as out:
            while chunk := resp.read(1024 * 256):
                out.write(chunk)
    except Exception as e:
        tmp.unlink(missing_ok=True)
        raise UpdateError(f"No se pudo descargar la actualización: {e}") from e
    digest = sha256_file(tmp)
    if digest != release.sha256:
        tmp.unlink(missing_ok=True)
        raise UpdateError("El archivo descargado no coincide con su firma SHA-256; no se instalará")
    tmp.replace(dest)
    return dest


def write_manifest(installer: Path, version: str, url: str | None = None, notes: str = "") -> Path:
    """Lo usa el script de compilación para publicar latest.json junto al instalador."""
    manifest = installer.with_name("latest.json")
    manifest.write_text(
        json.dumps(
            {"version": version, "url": url or installer.name, "sha256": sha256_file(installer), "notes": notes},
            indent=2,
        ),
        encoding="utf-8",
    )
    return manifest


def launch_installer(installer: Path, extra_args: list[str] | None = None) -> subprocess.Popen:
    """Lanza el instalador en silencio y desacoplado; quien llama debe cerrar el programa enseguida."""
    if sys.platform != "win32":
        raise UpdateError("La instalación automática solo funciona en Windows")
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
    return subprocess.Popen([str(installer), *SILENT_ARGS, *(extra_args or [])], creationflags=flags, close_fds=True)
