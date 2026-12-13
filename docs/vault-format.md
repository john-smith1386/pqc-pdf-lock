# PQC vault file format, version 1

A `.pqcvault` file holds one PDF, encrypted with AES-256-GCM under a key made from a passphrase with Argon2id. This page describes every byte. That way anyone can check the design, and a vault can be opened without PQC PDF Lock (see the script at the end).

## Layout

All numbers are unsigned and big-endian.

| Offset | Size | Field | Version 1 value |
| ---: | ---: | --- | --- |
| 0 | 19 | Magic | The ASCII text `PQC PDF Lock vault` and a newline (`0x0A`) |
| 19 | 1 | Format version | `1` |
| 20 | 1 | Key derivation | `1`: Argon2id, version 1.3 (`0x13`) |
| 21 | 4 | Argon2 passes (t) | `3` |
| 25 | 4 | Argon2 memory in KiB (m) | `524288` (512 MiB) |
| 29 | 1 | Argon2 lanes (p) | `4` |
| 30 | 16 | Salt | Random, new for every vault |
| 46 | 12 | Nonce | Random, new for every vault |
| 58 | 32 | Check | HMAC-SHA256 of bytes 0 to 57, keyed with the check key |
| 90 | rest | Ciphertext | The encrypted PDF, followed by the 16-byte GCM tag |

The first 90 bytes are the header.

## Locking

1. Normalize the passphrase to Unicode NFC and encode it as UTF-8.
2. Derive 64 bytes: `K = Argon2id(passphrase, salt, t, m, p, length 64)`.
3. The encryption key is `K[0:32]`. The check key is `K[32:64]`.
4. Write bytes 0 to 57, then the check: `HMAC-SHA256(check key, bytes 0 to 57)`.
5. Encrypt the PDF with AES-256-GCM, using the encryption key, the nonce, and the whole 90-byte header as associated data. Write the ciphertext and tag.

## Opening

1. Read the header. Refuse the file if the magic doesn't match, if the format version is newer than you support, or if the Argon2 settings are outside the limits below.
2. Derive `K` the same way. If the HMAC doesn't match the check, the passphrase is wrong (or the header was changed).
3. Decrypt with AES-256-GCM, using the header as associated data. If the tag doesn't verify, the file was changed or damaged after it was locked.

PQC PDF Lock refuses Argon2 settings outside these limits, so a hostile file can't demand huge amounts of memory or time: t from 1 to 10, m from 8 MiB to 2 GiB, and p from 1 to 16. The limits leave room for later versions to raise the defaults.

## Why it's built this way

- **Argon2id** is the variant of Argon2, winner of the Password Hashing Competition, that RFC 9106 recommends. Every guess at the passphrase needs 512 MiB of memory. A standard PDF password needs only a quick calculation per guess, which is why graphics cards crack weak ones fast. Graphics cards and custom chips have little memory per core, so against Argon2id they lose most of their advantage.
- **AES-256-GCM** encrypts and authenticates in one step, so any change to the header or the ciphertext is detected. AES-256 keeps about 128 bits of strength against Grover's algorithm, the best known quantum attack on it.
- **The check value** tells a wrong passphrase apart from a damaged file. It gives an attacker nothing new: testing a guess still costs one full Argon2id run, the same as trying to decrypt.
- **The salt and nonce are random for every vault**, so every vault has its own key, even when two use the same passphrase.
- **Only the passphrase is secret.** The label, settings, salt, nonce, check value and tag can all be public. Neither the passphrase nor the key is ever stored: the key is derived again each time a vault is opened, so a vault opens on any computer with just the file and the passphrase.
- **No public-key cryptography**, the part quantum computers threaten, and no lattice schemes such as ML-KEM, so research on those doesn't affect vaults.

## What a vault doesn't hide

- Its size, which is the PDF's size plus 106 bytes.
- Its file name, and when it was saved.

And no lock can protect a short or reused passphrase, or a computer with malware on it.

## Opening a vault without the app

This script needs Python 3 and `pip install argon2-cffi cryptography`. Save it as `open_vault.py` and run `python open_vault.py file.pqcvault file.pdf`.

```python
import getpass, hashlib, hmac, struct, sys, unicodedata

from argon2.low_level import Type, hash_secret_raw
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

with open(sys.argv[1], "rb") as f:
    blob = f.read()
magic, version, kdf, t, m, p, salt, nonce, check = struct.unpack(">19sBBIIB16s12s32s", blob[:90])
assert magic == b"PQC PDF Lock vault\n" and version == 1 and kdf == 1, "not a version 1 vault"
secret = unicodedata.normalize("NFC", getpass.getpass("Passphrase: ")).encode("utf-8")
key = hash_secret_raw(secret, salt, time_cost=t, memory_cost=m, parallelism=p, hash_len=64, type=Type.ID)
if not hmac.compare_digest(hmac.new(key[32:], blob[:58], hashlib.sha256).digest(), check):
    sys.exit("That passphrase isn't right.")
with open(sys.argv[2], "wb") as f:
    f.write(AESGCM(key[:32]).decrypt(nonce, blob[90:], blob[:90]))
```
