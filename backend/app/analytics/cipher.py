"""Encrypts the sensitive cells before they go to the sheet (same format as softpay2030 SensitiveCipher.vb).

AES-256-CBC, then HMAC-SHA256 over the context (tab, column, row key), IV and cipher text, so a cell that is
edited or copied to another row or column is rejected. The key is 64 random bytes, base64, in secrets/.
Cell format: "enc1:" + base64(IV[16] + cipher text + MAC[32]).
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import os
import struct
from pathlib import Path

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

PREFIX = "enc1:"


class SensitiveCipher:
    def __init__(self, key: bytes):
        if len(key) != 64:
            raise ValueError("The encryption key must be 64 bytes.")
        self._enc_key, self._mac_key = key[:32], key[32:]

    @classmethod
    def load(cls, path: Path) -> "SensitiveCipher":
        return cls(base64.b64decode(path.read_text(encoding="ascii").strip()))

    @staticmethod
    def create_key_file(path: Path) -> None:
        """Creates a new key file. An existing file is never overwritten."""
        with open(path, "x", encoding="ascii") as f:
            f.write(base64.b64encode(os.urandom(64)).decode("ascii"))

    def _mac(self, context: str, body: bytes) -> bytes:
        head = context.encode("utf-8")
        return hmac.new(self._mac_key, struct.pack("<i", len(head)) + head + body, hashlib.sha256).digest()

    def encrypt(self, plain: str, context: str) -> str:
        iv = os.urandom(16)
        padder = padding.PKCS7(128).padder()
        data = padder.update(plain.encode("utf-8")) + padder.finalize()
        enc = Cipher(algorithms.AES(self._enc_key), modes.CBC(iv)).encryptor()
        body = iv + enc.update(data) + enc.finalize()
        return PREFIX + base64.b64encode(body + self._mac(context, body)).decode("ascii")

    def try_decrypt(self, text: str, context: str) -> str | None:
        """None when the text was not produced by this key for this context (edited, moved or plain text)."""
        if not isinstance(text, str) or not text.startswith(PREFIX):
            return None
        try:
            whole = base64.b64decode(text[len(PREFIX):], validate=True)
        except (binascii.Error, ValueError):
            return None
        if len(whole) < 16 + 16 + 32:
            return None
        body, given = whole[:-32], whole[-32:]
        if not hmac.compare_digest(given, self._mac(context, body)):
            return None
        try:
            dec = Cipher(algorithms.AES(self._enc_key), modes.CBC(body[:16])).decryptor()
            data = dec.update(body[16:]) + dec.finalize()
            unpadder = padding.PKCS7(128).unpadder()
            return (unpadder.update(data) + unpadder.finalize()).decode("utf-8")
        except ValueError:
            return None
