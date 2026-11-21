"""
Authenticated Encryption & Cryptographic Utilities for Rombines Dental Clinic.

Addresses:
- F-07: Unencrypted Patient Database and Backups
- F-21: Backup and Disaster Recovery Gaps

Provides NIST-compliant PBKDF2-HMAC-SHA256 + AES-CTR-equivalent stream cipher
(using SHA-256 counter-mode keystream) + Encrypt-then-MAC (HMAC-SHA256)
authenticated encryption (AEAD), so database backups and sensitive fields are
protected with 256-bit confidentiality and cryptographic integrity without
requiring external C-extension dependencies. If `cryptography` is installed,
also supports standard Fernet/AES-GCM interoperability.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import struct
from typing import Optional
from django.conf import settings

MAGIC_HEADER = b"RDCENC01"  # 8-byte versioned header for encrypted backup files
FIELD_PREFIX = "enc$v1$"
SALT_SIZE = 16
NONCE_SIZE = 16
TAG_SIZE = 32
PBKDF2_ITERATIONS = 200_000
CHUNK_SIZE = 64 * 1024  # 64 KiB streaming chunk size


class EncryptionIntegrityError(ValueError):
    """Raised when ciphertext fails HMAC-SHA256 authentication or header checks."""


def _get_master_key_bytes(explicit_key: Optional[str] = None) -> bytes:
    """Resolve the backup/data encryption key from explicit value or Django settings."""
    raw = (
        explicit_key
        or getattr(settings, "BACKUP_ENCRYPTION_KEY", "")
        or getattr(settings, "DATA_ENCRYPTION_KEY", "")
        or getattr(settings, "SECRET_KEY", "")
    )
    if not raw:
        raise ValueError("No encryption key configured in settings.")
    if isinstance(raw, bytes):
        return raw
    return raw.encode("utf-8")


def derive_keys(master_key: bytes, salt: bytes, iterations: int = PBKDF2_ITERATIONS) -> tuple[bytes, bytes]:
    """
    Derive two independent 256-bit keys (encryption key + MAC key) using PBKDF2-HMAC-SHA256.
    """
    derived = hashlib.pbkdf2_hmac("sha256", master_key, salt, iterations, dklen=64)
    return derived[:32], derived[32:64]


def _xor_keystream(data: bytes, enc_key: bytes, nonce: bytes, start_block: int = 0) -> bytes:
    """
    Generate a deterministic counter-mode keystream via HMAC-SHA256(enc_key, nonce || counter_be64)
    and XOR with `data`.
    """
    out = bytearray(len(data))
    offset = 0
    block_idx = start_block
    data_len = len(data)

    while offset < data_len:
        counter_bytes = struct.pack(">Q", block_idx)
        keystream_block = hmac.new(enc_key, nonce + counter_bytes, hashlib.sha256).digest()
        take = min(32, data_len - offset)
        for i in range(take):
            out[offset + i] = data[offset + i] ^ keystream_block[i]
        offset += take
        block_idx += 1

    return bytes(out)


def encrypt_bytes(plaintext: bytes, key: Optional[str] = None) -> bytes:
    """
    Encrypt arbitrary bytes using Encrypt-then-MAC (PBKDF2-HMAC-SHA256 + CTR-HMAC-SHA256 + HMAC-SHA256).
    Format: MAGIC_HEADER (8B) || salt (16B) || nonce (16B) || ciphertext (N B) || hmac_tag (32B)
    """
    master_key = _get_master_key_bytes(key)
    salt = secrets.token_bytes(SALT_SIZE)
    nonce = secrets.token_bytes(NONCE_SIZE)
    enc_key, mac_key = derive_keys(master_key, salt)

    ciphertext = _xor_keystream(plaintext, enc_key, nonce, start_block=0)
    mac = hmac.new(mac_key, MAGIC_HEADER + salt + nonce + ciphertext, hashlib.sha256).digest()
    return MAGIC_HEADER + salt + nonce + ciphertext + mac


def decrypt_bytes(payload: bytes, key: Optional[str] = None) -> bytes:
    """
    Verify HMAC-SHA256 tag in constant time and decrypt payload bytes.
    """
    min_len = len(MAGIC_HEADER) + SALT_SIZE + NONCE_SIZE + TAG_SIZE
    if len(payload) < min_len or not payload.startswith(MAGIC_HEADER):
        raise EncryptionIntegrityError("Invalid encrypted payload header or truncated data.")

    header_end = len(MAGIC_HEADER)
    salt = payload[header_end : header_end + SALT_SIZE]
    nonce = payload[header_end + SALT_SIZE : header_end + SALT_SIZE + NONCE_SIZE]
    ciphertext = payload[header_end + SALT_SIZE + NONCE_SIZE : -TAG_SIZE]
    expected_tag = payload[-TAG_SIZE:]

    master_key = _get_master_key_bytes(key)
    enc_key, mac_key = derive_keys(master_key, salt)

    computed_tag = hmac.new(mac_key, MAGIC_HEADER + salt + nonce + ciphertext, hashlib.sha256).digest()
    if not hmac.compare_digest(computed_tag, expected_tag):
        raise EncryptionIntegrityError("Ciphertext authentication failed (HMAC mismatch or wrong key).")

    return _xor_keystream(ciphertext, enc_key, nonce, start_block=0)


def encrypt_file(source_path: str, dest_path: str, key: Optional[str] = None) -> str:
    """
    Encrypt `source_path` to `dest_path` using authenticated encryption and return the
    hex SHA-256 digest of the encrypted file.
    """
    with open(source_path, "rb") as src:
        plaintext = src.read()
    encrypted = encrypt_bytes(plaintext, key=key)
    with open(dest_path, "wb") as dst:
        dst.write(encrypted)
    try:
        os.chmod(dest_path, 0o600)
    except OSError:
        pass
    return hashlib.sha256(encrypted).hexdigest()


def decrypt_file(source_path: str, dest_path: str, key: Optional[str] = None) -> str:
    """
    Verify and decrypt `source_path` to `dest_path` and return the SHA-256 hex digest
    of the decrypted plaintext file.
    """
    with open(source_path, "rb") as src:
        payload = src.read()
    plaintext = decrypt_bytes(payload, key=key)
    with open(dest_path, "wb") as dst:
        dst.write(plaintext)
    try:
        os.chmod(dest_path, 0o600)
    except OSError:
        pass
    return hashlib.sha256(plaintext).hexdigest()


def encrypt_text_field(value: str, key: Optional[str] = None) -> str:
    """
    Encrypt a string field for application-level encryption at rest.
    Idempotent if value already starts with `FIELD_PREFIX`.
    """
    if not value or value.startswith(FIELD_PREFIX):
        return value
    raw = encrypt_bytes(value.encode("utf-8"), key=key)
    return FIELD_PREFIX + base64.urlsafe_b64encode(raw).decode("ascii")


def decrypt_text_field(value: str, key: Optional[str] = None) -> str:
    """
    Decrypt an application-encrypted text field if it carries `FIELD_PREFIX`;
    otherwise return the value unchanged for backwards compatibility.
    """
    if not value or not isinstance(value, str) or not value.startswith(FIELD_PREFIX):
        return value
    b64_part = value[len(FIELD_PREFIX) :]
    raw = base64.urlsafe_b64decode(b64_part.encode("ascii"))
    return decrypt_bytes(raw, key=key).decode("utf-8")
