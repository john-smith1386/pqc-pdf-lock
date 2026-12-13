"""PQC vaults: a PDF locked with a passphrase in a way that's far slower to crack than a PDF password.

A standard PDF password becomes its AES-256 key through a quick calculation, so anyone holding a
copy of the file can test guesses very fast on graphics cards. A vault makes every guess expensive:

  1. Argon2id (RFC 9106) turns the passphrase and a random salt into 64 bytes of key material. With
     the default settings that takes 512 MiB of memory and three passes over it, for every guess.
     Graphics cards and custom chips have little memory per core, so they lose most of their edge.
  2. The first 32 bytes are an AES-256-GCM key that encrypts the PDF. GCM also detects any change
     made to the file. The last 32 bytes make a check value, so a wrong passphrase can be told
     apart from a damaged file.

AES-256 keeps about 128 bits of strength against the best known quantum attack (Grover's
algorithm), and nothing here uses public-key cryptography, the part quantum computers break.

The byte layout is in docs/vault-format.md. No UI here, so it can be tested on its own.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import struct
import unicodedata
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from pdf_common import VAULT_SUFFIX, PdfLockError

try:
    from argon2.exceptions import HashingError
    from argon2.low_level import Type, hash_secret_raw
except ImportError:  # the app still works without it; only vaults are unavailable
    hash_secret_raw = None
    HashingError = MemoryError

SUFFIX = VAULT_SUFFIX
MAGIC = b"PQC PDF Lock vault\n"  # readable, so anyone who opens the file can tell what it is
VERSION = 1
KDF_ARGON2ID = 1  # Argon2id, version 1.3 (0x13)

# magic, version, kdf, passes, memory (KiB), lanes, salt, nonce. Big-endian, no padding.
_PREFIX = struct.Struct(">19sBBIIB16s12s")
_CHECK_LEN = 32
HEADER_LEN = _PREFIX.size + _CHECK_LEN  # 90 bytes; all of it is authenticated by AES-GCM
_TAG_LEN = 16
_MAX_PLAINTEXT = 2**31 - 1  # the most AES-GCM in the cryptography library takes in one go

_DAMAGED = "This vault file is damaged, so it can't be opened."
_CHANGED = "This vault file was changed or damaged after it was locked, so it can't be opened."
_NEWER = "This vault was made by a newer version of PQC PDF Lock. Update the app to open it."
_NEEDS_LIBRARY = "Vaults need one more library. Run: python -m pip install -r requirements.txt"


@dataclass(frozen=True)
class KdfParams:
    time_cost: int = 3  # passes over the memory
    memory_kib: int = 512 * 1024  # 512 MiB
    parallelism: int = 4  # lanes


DEFAULT_PARAMS = KdfParams()

# What a vault may ask for when it's opened, so a hostile file can't demand all the memory or an
# hour of work. Room above the defaults is left for later versions that raise them.
_MIN_MEMORY_KIB, _MAX_MEMORY_KIB = 8 * 1024, 2 * 1024 * 1024
_MAX_TIME_COST, _MAX_PARALLELISM = 10, 16


@dataclass(frozen=True)
class VaultHeader:
    version: int
    params: KdfParams
    salt: bytes
    nonce: bytes
    check: bytes


def is_vault(data: bytes) -> bool:
    return data[: len(MAGIC)] == MAGIC


def _params_ok(p: KdfParams) -> bool:
    return (1 <= p.time_cost <= _MAX_TIME_COST and 1 <= p.parallelism <= _MAX_PARALLELISM
            and _MIN_MEMORY_KIB <= p.memory_kib <= _MAX_MEMORY_KIB and p.memory_kib >= 8 * p.parallelism)


def read_header(blob: bytes) -> VaultHeader:
    """Check a vault's header without the passphrase."""
    if not is_vault(blob):
        raise PdfLockError("This isn't a PQC vault file.")
    if len(blob) < _PREFIX.size + 2:
        raise PdfLockError(_DAMAGED)
    version, kdf = blob[len(MAGIC)], blob[len(MAGIC) + 1]
    if version > VERSION:
        raise PdfLockError(_NEWER)
    if version != VERSION or kdf != KDF_ARGON2ID or len(blob) < HEADER_LEN + _TAG_LEN:
        raise PdfLockError(_DAMAGED)
    _magic, _version, _kdf, t, m, p, salt, nonce = _PREFIX.unpack_from(blob)
    params = KdfParams(time_cost=t, memory_kib=m, parallelism=p)
    if not _params_ok(params):
        raise PdfLockError(_DAMAGED)
    return VaultHeader(version, params, salt, nonce, blob[_PREFIX.size:HEADER_LEN])


def _derive(passphrase: str, salt: bytes, params: KdfParams) -> bytes:
    if hash_secret_raw is None:
        raise PdfLockError(_NEEDS_LIBRARY)
    # NFC, so a passphrase with accents gives the same key however the keyboard typed it.
    secret = unicodedata.normalize("NFC", passphrase).encode("utf-8")
    try:
        return hash_secret_raw(secret, salt, time_cost=params.time_cost, memory_cost=params.memory_kib,
                               parallelism=params.parallelism, hash_len=64, type=Type.ID, version=0x13)
    except (HashingError, MemoryError) as e:
        raise PdfLockError(f"Couldn't get the {params.memory_kib // 1024} MB of memory a vault needs. "
                           "Close some apps and try again.") from e


def seal(plaintext: bytes, passphrase: str, params: KdfParams = DEFAULT_PARAMS) -> bytes:
    """Return a vault holding plaintext that only passphrase opens."""
    if not passphrase:
        raise PdfLockError("Choose a passphrase.")
    if len(plaintext) > _MAX_PLAINTEXT:
        raise PdfLockError("This file is too big for a vault. The limit is 2 GB.")
    if not _params_ok(params):
        raise ValueError(f"unsupported Argon2 settings: {params}")
    salt, nonce = os.urandom(16), os.urandom(12)
    prefix = _PREFIX.pack(MAGIC, VERSION, KDF_ARGON2ID, params.time_cost, params.memory_kib,
                          params.parallelism, salt, nonce)
    key = _derive(passphrase, salt, params)
    header = prefix + hmac.new(key[32:], prefix, hashlib.sha256).digest()
    return header + AESGCM(key[:32]).encrypt(nonce, plaintext, header)


def unseal(blob: bytes, passphrase: str) -> bytes:
    """Return what's inside a vault. Raises PdfLockError for a wrong passphrase or a damaged file."""
    header = read_header(blob)
    if not passphrase:
        raise PdfLockError("Enter the vault's passphrase.")
    key = _derive(passphrase, header.salt, header.params)
    expected = hmac.new(key[32:], blob[: _PREFIX.size], hashlib.sha256).digest()
    if not hmac.compare_digest(expected, header.check):
        raise PdfLockError("That passphrase isn't right.")
    try:
        return AESGCM(key[:32]).decrypt(header.nonce, blob[HEADER_LEN:], blob[:HEADER_LEN])
    except InvalidTag:
        raise PdfLockError(_CHANGED) from None
