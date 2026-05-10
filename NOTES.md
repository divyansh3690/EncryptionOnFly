-project specifics:

v1 Scope
Date: 2026-04-30
Status: Accepted

-One-line definition
A Python library that lets a developer envelope-encrypt and decrypt bytes using HashiCorp Vault's Transit engine as the master key store, authenticated with a static token.

-In scope
Public API surface (everything a consumer touches):

1.EnvelopeClient(vault_addr, vault_token, key_name, mount_point="transit") — constructor
2.client.encrypt(plaintext: bytes) -> EnvelopedPackage
3.client.decrypt(package: EnvelopedPackage) -> bytes
4.EnvelopedPackage.to_bytes() -> bytes
5.EnvelopedPackage.from_bytes(data: bytes) -> EnvelopedPackage
6.Four exceptions: VaultSealError (base), AuthenticationError, EncryptionError, DecryptionError

Behavior:

Bytes-in, bytes-out. No file handling.
One encryption algorithm: AES-256-GCM.
One auth method: static token, passed at construction.
One Vault interaction pattern:

Encrypt → call transit/datakey/plaintext/{key_name} to get a fresh data key (plaintext + wrapped forms)
Decrypt → call transit/decrypt/{key_name} to unwrap the stored wrapped key


Package format: hybrid binary (magic + version + header length + JSON header + raw ciphertext). Ciphertext stays raw, never base64-encoded in v1's container.
The data key is destroyed after each operation. No caching.
Type hints on all public functions and methods.











Design Decision: 

101-
Package format is bytes, not JSONDate: 2026-04-30

Status: Accepted for v1
What we chose: The output of encrypt() is a binary package with this layout:[magic: "VSEAL"] [version: 0x01] [header_len: uint32] [JSON header] [raw ciphertext]The JSON header carries the metadata (algorithm, key name, wrapped key, nonce, timestamp). The ciphertext is appended as raw bytes after the header.Alternative we rejectedPure JSON, where the entire package — including the ciphertext — is one JSON document with the ciphertext base64-encoded into a string field.
Why bytes won: Size. Base64 inflates binary by ~33%. For v1 (bytes-only, small payloads) this is small in absolute terms, but when v2 adds file support, encrypting a 100 MB file would produce a 133 MB package. The cost compounds with payload size and we don't want to pay it. Streaming. Pure JSON forces the consumer to load the whole document into memory before parsing. The hybrid format lets a future v2 read the small header, then stream the ciphertext through AES-GCM in chunks without ever holding the full file in RAM. We're not implementing streaming in v1, but we don't want to box ourselves out of it.Format migration cost. If we ship v1 as pure JSON and switch to hybrid in v2, every package produced under v1 has to be re-encrypted or supported by a legacy parser forever. Choosing the right shape now means v1 packages decrypt cleanly under v2.Industry alignment. age, AWS Encryption SDK, GPG, ZIP, and almost every serious binary container format use the hybrid pattern (small structured header + raw payload). It's the well-trodden path; deviating from it would need a real reason.What we gave upDebuggability. You can't cat the package and read it. To inspect a package during development, we'll need a small dump helper that parses the header and prints it. Acceptable cost — text-editor debuggability isn't worth the format compromises.Forward compatibility note The version byte (0x01) is the lever for evolving the format. If v2 needs to change the header structure (add fields, change encoding), it bumps the version byte and the parser branches on it. v1 packages remain decryptable forever as long as the v1 parsing path is preserved.


Architecture V1:

ENCRYPTION:

┌─────────────┐         ┌──────────────────────────────┐         ┌───────────────────┐
│             │         │  Encryption-on-Fly library   │         │  HashiCorp Vault  │
│   Client    │         │       (config instance       │         │                   │
│    app      │ ──init──▶      initialized at          │         │   ┌───────────┐   │
│             │         │       construction)          │         │   │ master key│   │
│             │         │                              │         │   └───────────┘   │
│             │         │                              │         │                   │
│   data ─────┼────────▶│                              │         │                   │
│             │         │  ① make call to Vault ───────┼────────▶│  generate data    │
│             │         │                              │         │  key (B & B')     │
│             │         │  ② receive (B, B')   ◀───────┼─────────│                   │
│             │         │                              │         │                   │
│             │         │  ③ encrypt data with B       │         │                   │
│             │         │     (locally, AES-GCM)       │         │                   │
│             │         │                              │         │                   │
│             │         │  ④ remove B from memory      │         │                   │
│             │         │                              │         │                   │
│   ◀─────────┼─────────│  ⑤ send back (C_data, B')    │         │                   │
│             │         │                              │         │                   │
└─────────────┘         └──────────────────────────────┘         └───────────────────┘



DECRYPTION:

┌─────────────┐         ┌──────────────────────────────┐         ┌───────────────────┐
│   Client    │         │   Encryption-on-Fly library  │         │  HashiCorp Vault  │
│             │         │                              │         │   ┌───────────┐   │
│             │         │                              │         │   │ master key│   │
│             │         │                              │         │   └───────────┘   │
│ package ────┼────────▶│                              │         │                   │
│ (C_data,    │         │  ① extract B' from package   │         │                   │
│  B', nonce) │         │                              │         │                   │
│             │         │  ② send B' to Vault  ────────┼────────▶│  unwrap B' using  │
│             │         │                              │         │  master key       │
│             │         │  ③ receive B          ◀──────┼─────────│  return B         │
│             │         │                              │         │                   │
│             │         │  ④ decrypt C_data with B     │         │                   │
│             │         │     and stored nonce         │         │                   │
│             │         │     (locally, AES-GCM)       │         │                   │
│             │         │                              │         │                   │
│             │         │  ⑤ remove B from memory      │         │                   │
│             │         │                              │         │                   │
│   ◀─────────┼─────────│  ⑥ return raw data           │         │                   │
└─────────────┘         └──────────────────────────────┘         └───────────────────┘

---

Session Progress — 2026-05-10

What is built in client.py so far:

__init__(vault_addr, vault_token)
  Stores VAULT_ADDR, VAULT_TOKEN, MASTER_KEY (None until create_key is called).
  No network I/O at construction — lazy validation pattern.

verify_connection()
  Calls /v1/auth/token/lookup-self. Validates both reachability and token validity.
  Returns (status_code, response). Not called at init — caller invokes manually.

create_key(key_name)
  POSTs to /v1/transit/keys/{key_name} with {"type": "rsa-2048"}.
  On 200/201/204 sets self.MASTER_KEY = key_name and returns True. Else False.
  Guards against None key_name.

sign_key(key) — NOTE: misnamed, this is DEK wrapping not signing
  Calls verify_connection first, then POSTs to /v1/transit/encrypt/{MASTER_KEY}.
  key must be base64-encoded before passing (plaintext field requirement).
  Returns (ciphertext, status_code) where ciphertext is vault:v1:... format.

Open issues before next session:
- sign_key is misnamed — should be wrap_dek or encrypt_dek
- key param must be base64-encoded — not enforced inside the function yet
- Test/debug code at module level (lines 68-77) must be removed before committing
- Hardcoded Vault token in test code — must not be committed to git
- Divergence from spec: NOTES.md In-scope says to use transit/datakey/plaintext
  but current impl uses os.urandom + transit/encrypt. Needs a decision.