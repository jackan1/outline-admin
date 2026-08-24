from __future__ import annotations

import base64
import os
from functools import lru_cache

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.config import get_settings

NONCE_LEN = 12


@lru_cache
def _key() -> bytes:
    raw = base64.b64decode(get_settings().app_master_key)
    if len(raw) != 32:
        raise RuntimeError("APP_MASTER_KEY must decode to exactly 32 bytes")
    return raw


def encrypt(plaintext: str) -> bytes:
    aes = AESGCM(_key())
    nonce = os.urandom(NONCE_LEN)
    return nonce + aes.encrypt(nonce, plaintext.encode("utf-8"), None)


def decrypt(blob: bytes) -> str:
    if len(blob) < NONCE_LEN + 16:
        raise ValueError("ciphertext too short")
    aes = AESGCM(_key())
    return aes.decrypt(blob[:NONCE_LEN], blob[NONCE_LEN:], None).decode("utf-8")
