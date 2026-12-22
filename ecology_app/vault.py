"""Шифрование файлов на диске. Контрольная сумма считается по открытому тексту.

Одинаковый открытый текст даёт одинаковый шифртекст: nonce берётся из SHA-256
содержимого. Поэтому полные дубликаты остаются дубликатами и после шифрования.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

MAGIC = b"ED1"


def key_from_secret(secret: str) -> bytes:
    return hashlib.sha256(secret.encode("utf-8")).digest()


def encrypt(plain: bytes, key: bytes) -> bytes:
    nonce = hashlib.sha256(plain).digest()[:16]
    return MAGIC + nonce + _xor(plain, key, nonce)


def decrypt(blob: bytes, key: bytes) -> bytes:
    if not blob.startswith(MAGIC) or len(blob) < len(MAGIC) + 16:
        return blob
    nonce = blob[len(MAGIC):len(MAGIC) + 16]
    return _xor(blob[len(MAGIC) + 16:], key, nonce)


def read_plain(path: Path, key: bytes) -> bytes:
    return decrypt(path.read_bytes(), key)


def protect_tree(folder: Path, key: bytes) -> int:
    """Зашифровать ещё открытые файлы. Уже закрытые шифром файлы не трогает."""
    changed = 0
    for path in sorted(folder.rglob("*")):
        if not path.is_file():
            continue
        blob = path.read_bytes()
        if blob.startswith(MAGIC):
            continue
        path.write_bytes(encrypt(blob, key))
        changed += 1
    return changed


def _xor(data: bytes, key: bytes, nonce: bytes) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < len(data):
        block = hashlib.sha256(key + nonce + counter.to_bytes(4, "big")).digest()
        out.extend(block)
        counter += 1
    return bytes(left ^ right for left, right in zip(data, out))
