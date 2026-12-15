"""PIN de administrador con PBKDF2 (biblioteca estándar)."""

from __future__ import annotations

import hashlib
import hmac
import os

ITERATIONS = 200_000


def hash_pin(pin: str) -> str:
    if len(pin) < 4 or not pin.isdigit():
        raise ValueError("El PIN debe tener al menos 4 dígitos")
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_pin(pin: str, stored: str) -> bool:
    if not stored:
        return True  # sin PIN configurado
    try:
        _algo, iters, salt_hex, digest_hex = stored.split("$")
        digest = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), bytes.fromhex(salt_hex), int(iters))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest.hex(), digest_hex)
