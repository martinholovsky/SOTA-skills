# 24 — Post-Quantum Migration & Cryptographic Inventory

Scope: what to move off quantum-vulnerable algorithms, in which order, and the inventory that makes
the move possible. Split out of [rules/04](04-cryptography.md) §1.1 on 2026-12-21; algorithm choice
for new code stays in its §1. Maps to OWASP A04:2025 (Cryptographic Failures), CWE-327/326.

## 1. What to migrate, and when

- Post-quantum: for long-lived confidentiality (data recorded now, decrypted
  later), prefer hybrid KEMs (X25519+ML-KEM-768) in TLS/protocol layers where
  the stack supports it; signatures can wait, harvest-now-decrypt-later can't.
  NIST IR 8547 (draft) sets the migration clock: 112-bit-security RSA/ECC
  (RSA-2048, P-256) deprecated after 2030 and all quantum-vulnerable
  RSA/ECDSA/ECDH/DSA disallowed after 2035 — maintain a cryptographic
  inventory (CBOM) now so the swap to ML-KEM/ML-DSA/SLH-DSA is a config
  change, not a rewrite (crypto agility: [rules/04](04-cryptography.md) §9).

## 2. The cryptographic inventory

- **What that inventory holds**: every key, algorithm, parameter set and certificate; per
  key, which components and operations may use it and which must not, and which data
  classes it may and may not protect; and every place key material is generated, stored,
  cached or processed (HSM, KMS, keystores, config, CI secrets, backups). Rebuild it on a
  schedule and at each release by *discovery* — a sweep for every use of encryption,
  hashing, signing, MAC and key agreement ([rules/04](04-cryptography.md) §10, discovery row), not only the weak ones —
  and reconcile: a call site the inventory does not list is a finding. OWASP: ASVS 5.0
  V11.1.2, V11.1.3, Key Management cheat sheet.

## Audit checklist

- [ ] Does traffic whose content must stay secret for years negotiate a hybrid post-quantum key exchange, and does every quantum-vulnerable key have a dated migration plan (§1)? MEDIUM when neither exists.
- [ ] **Does a cryptographic inventory list every key, its allowed uses, data classes and
      holders, rebuilt by discovery (§2)? MEDIUM when absent** — reconcile every hit of
      `grep -rnE '(Cipher|MessageDigest|Signature|Mac|KeyAgreement|KeyGenerator|KeyPairGenerator)\.getInstance|create(Cipheriv|Decipheriv|Hash|Hmac|Sign|Verify)\(|crypto\.subtle\.|hashlib\.|hmac\.new|cryptography\.hazmat|from nacl|"crypto/(aes|cipher|hmac|sha[0-9]+|ecdsa|ed25519|rsa|ecdh)"|EVP_[A-Za-z0-9_]+\(|System\.Security\.Cryptography' .`
      against it; an unlisted call site is the finding.
