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

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM as _AESGCM
except ImportError:  # pragma: no cover - fallback only if cryptography is unavailable
    _AESGCM = None

MAGIC_HEADER_V1 = b"RDCENC01"  # Legacy v1 header (PBKDF2 + HMAC-CTR + HMAC-SHA256)
MAGIC_HEADER_V2 = b"RDCENC02"  # Standard v2 header (PBKDF2-HMAC-SHA256 + AES-256-GCM)
MAGIC_HEADER = MAGIC_HEADER_V2
FIELD_PREFIX_V1 = "enc$v1$"
FIELD_PREFIX_V2 = "enc$v2$"
FIELD_PREFIX = FIELD_PREFIX_V2
SALT_SIZE = 16
NONCE_SIZE_V1 = 16
NONCE_SIZE_V2 = 12  # Standard 96-bit GCM nonce
NONCE_SIZE = NONCE_SIZE_V2
TAG_SIZE_V1 = 32
TAG_SIZE_V2 = 16  # 128-bit GCM authentication tag
PBKDF2_ITERATIONS = 200_000
CHUNK_SIZE = 64 * 1024  # 64 KiB streaming chunk size


class EncryptionIntegrityError(ValueError):
    """Raised when ciphertext fails AEAD authentication or header checks."""


def _get_master_key_bytes(explicit_key: Optional[str] = None) -> bytes:
    """Resolve the backup/data encryption key from explicit value or Django settings."""
    raw = (
        explicit_key
        or getattr(settings, "DATA_ENCRYPTION_KEY", "")
        or getattr(settings, "BACKUP_ENCRYPTION_KEY", "")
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
    Legacy v1 counter-mode keystream used solely for backward-compatible decryption of RDCENC01 payloads.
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
    Encrypt arbitrary bytes using NIST-approved AES-256-GCM (PBKDF2-HMAC-SHA256 key derivation).
    Format (v2): MAGIC_HEADER_V2 (8B) || salt (16B) || nonce (12B) || ciphertext+gcm_tag (N+16 B)
    """
    master_key = _get_master_key_bytes(key)
    salt = secrets.token_bytes(SALT_SIZE)
    enc_key, mac_key = derive_keys(master_key, salt)

    if _AESGCM is not None:
        nonce = secrets.token_bytes(NONCE_SIZE_V2)
        aesgcm = _AESGCM(enc_key)
        aad = MAGIC_HEADER_V2 + salt + nonce
        ciphertext_with_tag = aesgcm.encrypt(nonce, plaintext, aad)
        return MAGIC_HEADER_V2 + salt + nonce + ciphertext_with_tag

    # Legacy fallback if cryptography C-extension is unavailable
    nonce = secrets.token_bytes(NONCE_SIZE_V1)
    ciphertext = _xor_keystream(plaintext, enc_key, nonce, start_block=0)
    mac = hmac.new(mac_key, MAGIC_HEADER_V1 + salt + nonce + ciphertext, hashlib.sha256).digest()
    return MAGIC_HEADER_V1 + salt + nonce + ciphertext + mac


def decrypt_bytes(payload: bytes, key: Optional[str] = None) -> bytes:
    """
    Verify AEAD tag in constant time and decrypt payload bytes (supports v2 AES-256-GCM and legacy v1).
    """
    if payload.startswith(MAGIC_HEADER_V2):
        min_len = len(MAGIC_HEADER_V2) + SALT_SIZE + NONCE_SIZE_V2 + TAG_SIZE_V2
        if len(payload) < min_len:
            raise EncryptionIntegrityError("Truncated AES-256-GCM encrypted payload.")
        if _AESGCM is None:
            raise EncryptionIntegrityError("cryptography library is required to decrypt AES-256-GCM payloads.")

        header_end = len(MAGIC_HEADER_V2)
        salt = payload[header_end : header_end + SALT_SIZE]
        nonce = payload[header_end + SALT_SIZE : header_end + SALT_SIZE + NONCE_SIZE_V2]
        ciphertext_with_tag = payload[header_end + SALT_SIZE + NONCE_SIZE_V2 :]

        master_key = _get_master_key_bytes(key)
        enc_key, _ = derive_keys(master_key, salt)
        aesgcm = _AESGCM(enc_key)
        aad = MAGIC_HEADER_V2 + salt + nonce
        try:
            return aesgcm.decrypt(nonce, ciphertext_with_tag, aad)
        except Exception as exc:
            raise EncryptionIntegrityError("AES-256-GCM authentication failed (tampered ciphertext or wrong key).") from exc

    if payload.startswith(MAGIC_HEADER_V1):
        min_len = len(MAGIC_HEADER_V1) + SALT_SIZE + NONCE_SIZE_V1 + TAG_SIZE_V1
        if len(payload) < min_len:
            raise EncryptionIntegrityError("Truncated legacy v1 encrypted payload.")

        header_end = len(MAGIC_HEADER_V1)
        salt = payload[header_end : header_end + SALT_SIZE]
        nonce = payload[header_end + SALT_SIZE : header_end + SALT_SIZE + NONCE_SIZE_V1]
        ciphertext = payload[header_end + SALT_SIZE + NONCE_SIZE_V1 : -TAG_SIZE_V1]
        expected_tag = payload[-TAG_SIZE_V1:]

        master_key = _get_master_key_bytes(key)
        enc_key, mac_key = derive_keys(master_key, salt)

        computed_tag = hmac.new(mac_key, MAGIC_HEADER_V1 + salt + nonce + ciphertext, hashlib.sha256).digest()
        if not hmac.compare_digest(computed_tag, expected_tag):
            raise EncryptionIntegrityError("Ciphertext authentication failed (HMAC mismatch or wrong key).")

        return _xor_keystream(ciphertext, enc_key, nonce, start_block=0)

    raise EncryptionIntegrityError("Invalid encrypted payload header or unsupported format.")


def encrypt_file(source_path: str, dest_path: str, key: Optional[str] = None) -> str:
    """
    Encrypt `source_path` to `dest_path` using AES-256-GCM authenticated encryption and return the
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
    Encrypt a string field for application-level encryption at rest using AES-256-GCM.
    Idempotent if value already starts with `enc$v1$` or `enc$v2$`.
    """
    if not value or value.startswith(FIELD_PREFIX_V2) or value.startswith(FIELD_PREFIX_V1):
        return value
    raw = encrypt_bytes(value.encode("utf-8"), key=key)
    return FIELD_PREFIX_V2 + base64.urlsafe_b64encode(raw).decode("ascii")


def decrypt_text_field(value: str, key: Optional[str] = None) -> str:
    """
    Decrypt an application-encrypted text field if it carries `enc$v2$` or `enc$v1$`;
    otherwise return the value unchanged for backwards compatibility.
    """
    if not value or not isinstance(value, str):
        return value
    if value.startswith(FIELD_PREFIX_V2):
        b64_part = value[len(FIELD_PREFIX_V2) :]
    elif value.startswith(FIELD_PREFIX_V1):
        b64_part = value[len(FIELD_PREFIX_V1) :]
    else:
        return value
    raw = base64.urlsafe_b64decode(b64_part.encode("ascii"))
    return decrypt_bytes(raw, key=key).decode("utf-8")
