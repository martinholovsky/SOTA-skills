# 24 — Post-Quantum Migration & Cryptographic Inventory

Scope: what to move off quantum-vulnerable algorithms, in which order, and the inventory that makes
the move possible. Split out of [rules/04](04-cryptography.md) §1.1 on 2026-12-21; algorithm choice
for new code stays in its §1. Maps to OWASP A04:2025 (Cryptographic Failures), CWE-327/326.

## 1. What to migrate, and when

- **Key exchange first, now.** Traffic recorded today is decrypted later, so the exposure starts
  the day the data is sent. Use a hybrid (X25519 + ML-KEM-768) wherever the protocol offers one:
  an attacker must break both halves. For data encrypted to a public key and stored or forwarded,
  the same choice is HPKE with X-Wing. X-Wing and HPKE's post-quantum suites are still
  Internet-Drafts (checked 2026-12-21), so version your ciphertexts before storing any.
- **Signatures: rank by how long the KEY stays trusted, not by how long the signature is used.**
  Whoever breaks the key signs new messages until it is retired, so a five-minute token under a
  ten-year key is a ten-year exposure. Order: firmware and burned-in roots, CA and root keys,
  release and package signing, SAML and SSH CA keys, API client and partner keys registered or
  pinned with a third party, then keys that already rotate.
  - **Trusted for years:** ML-DSA (FIPS 204) where every verifier supports it; until then ECDSA
    P-384 or RSA ≥ 3072. Never create a new one on Ed25519, P-256 or RSA-2048.
  - **Rotated within months** (token signing, webhooks): Ed25519 or P-256 stays acceptable, and
    the rotation is what makes it so. A key with no working rotation is a long-lived key.
- **A partner's registered key is as long-lived as its registration.** Request-signing keys,
  `private_key_jwt` client keys and pinned certificates often stay valid until someone removes
  them, while the tokens they obtain live minutes. Give each an expiry and a rehearsed rotation, or
  treat it as trusted for years. ML-DSA identifiers are registered for HTTP Message Signatures
  (`ml-dsa-44`, `-65`, `-87`: IANA registry, C2SP `httpsig-pq`) and for JOSE and COSE (RFC 9964); that says
  nothing about your library, gateway or HSM, so check each verifier.
- **P-384 and RSA-3072 are a stopgap, not the destination.** Both fall to a quantum computer.
  Do not spend a migration on them where the post-quantum option is already available.
- **Why the 256-bit curves lost their long-lived role (evidence as of 2026-12-21).** On
  2026-12-05 Anthropic and OpenAI said they had found weaknesses in the mathematics of "some of
  the cryptography that protects the internet"; they named no algorithm, called it no immediate
  public threat, and said NIST's post-quantum standards are unaffected. NSA's December 2026
  advisory lists EdDSA, and ECDSA/ECDH on any curve but P-384 and P-521, as algorithms to find
  and replace. BSI advises replacing 256-bit curves with at least 384-bit ones as a precaution
  where a prompt move to post-quantum is not possible, and says that recent papers claim
  faster attacks which, if confirmed, would weaken 384-bit curves too, but that they are not
  validated and unlikely to be practical in their current form. **No practical break of P-256,
  X25519 or Ed25519 has been published**: report their use on a long-lived key as migration debt, never as broken
  cryptography, and re-check these sources before quoting them.
- **The clock.** NIST IR 8547 (final, October 2026) deprecates every quantum-vulnerable RSA, ECDSA,
  EdDSA, DH and ECDH strength after 2030, P-256 and P-384 included, and disallows them under NIST
  standards after 2035. Deprecated means still allowed, with a risk the data owner must accept.
  US federal high value assets and high impact systems move sooner (EO 14412, OMB M-26-15):
  post-quantum key establishment by 2030-12-31, signatures by 2031-12-31. NIST said in December
  2026 that a "more aggressive" timeline will follow, so read the current one before writing a
  date into a plan. US national security systems have earlier dates: [`sota-security-compliance` rules/02](../../sota-security-compliance/rules/02-nist-800-53-171-cmmc-fedramp.md) §6.
- **Move a PKI by running a second one beside it.** Stand up a post-quantum root and chain, issue
  from it as clients gain support, and retire the old chain; NSA's CNSA 2.0 FAQ describes this
  and advises against several algorithms inside one certificate.
- Keep the swap a configuration change (crypto agility: [rules/04](04-cryptography.md) §9).

## 2. The cryptographic inventory

- **What that inventory holds**: every key, algorithm, parameter set and certificate; per
  key, which components and operations may use it and which must not, and which data
  classes it may and may not protect; and every place key material is generated, stored,
  cached or processed (HSM, KMS, keystores, config, CI secrets, backups). Rebuild it on a
  schedule and at each release by *discovery* — a sweep for every use of encryption,
  hashing, signing, MAC and key agreement ([rules/04](04-cryptography.md) §10, discovery row), not only the weak ones —
  and reconcile: a call site the inventory does not list is a finding. OWASP: ASVS 5.0
  V11.1.2, V11.1.3, Key Management cheat sheet.
- **Record two lifetimes per entry**: how long the protected data must stay secret, and how long
  the key stays trusted. They set the migration order (§1), and neither is visible in the code.

## 3. Budget for size before adopting ML-DSA

Speed is rarely the obstacle; bytes are. Measured 2026-12-21 with CryptoKit on macOS 26:

| | Public key | Signature or ciphertext |
|---|---|---|
| Ed25519 | 32 | 64 |
| ML-DSA-65 | 1,952 | 3,309 |
| ML-DSA-87 | 2,592 | 4,627 |
| X-Wing encapsulated key (HPKE) | — | 1,120 |
| ML-KEM-1024 | — | 1,568 |

- Check every limit the signature passes through: cookies and request headers (an ML-DSA-65
  signature is about 4,400 characters in base64url, before the token's own claims), QR codes,
  BLE and push payloads, database columns, UDP datagrams, and per-message signatures.
- Where it does not fit, do not shrink the parameters or drop the signature. Keep the token small
  and look the rest up by reference, or keep a short-rotation classical key (§1) and record it as
  debt with a date.

## 4. Two signatures on one message

An option for a format you own, when verifiers disagree on trusting ML-DSA alone. It is not the
default, and it does not replace the parallel PKI of §1.

- **Both must verify.** `pq_ok || classical_ok` is only as strong as the weaker algorithm.
- **Sign the algorithm list.** Put an identifier naming both algorithms inside the bytes that
  *both* signatures cover, and have the verifier require the pair from its own configuration.
  Otherwise an attacker strips one signature and presents the other as an ordinary message.
- A missing, empty or unknown second signature is a rejection, not a fallback. Test exactly that:
  drop each signature in turn and require failure.
- Prefer a standardised composite where your protocol has one (OpenSSH ships
  `ssh-mldsa44-ed25519`) over a construction of your own.

## Audit checklist

- [ ] Does traffic, and stored data encrypted to a public key, whose content must stay secret for years use a hybrid post-quantum key exchange (§1)? MEDIUM when it could and does not.
- [ ] **Is any key that stays trusted for years on Ed25519, P-256 or RSA-2048 (§1)? MEDIUM; HIGH for a root burned into hardware shipping now.** Read the inventory's key-trust column, then each CA, release, firmware, SAML and SSH CA key, and each API client or partner public key on file: one with no expiry counts as trusted for years. Is a "rotated" key's last rotation real? Findings say "migration debt", not "broken".
- [ ] Before ML-DSA was adopted, was each limit on the path (header, cookie, QR, payload, column) checked against its signature size (§3)?
- [ ] **Does a two-signature verifier accept either one (§4)? HIGH**:
      `grep -rnE '(verif[A-Za-z_]*|isValid[A-Za-z_]*|valid)\(.*\)[[:space:]]*(\|\||or)[[:space:]]+.*(verif[A-Za-z_]*|isValid[A-Za-z_]*|valid)\(' .`
      — read each hit: trying the current then the previous key of ONE algorithm is ordinary
      rotation. Then confirm the algorithm pair is inside the signed bytes and required by the verifier.
- [ ] **Does a cryptographic inventory list every key, its allowed uses, data classes, holders and
      both lifetimes, rebuilt by discovery (§2)? MEDIUM when absent** — reconcile every hit of
      `grep -rnE '(Cipher|MessageDigest|Signature|Mac|KeyAgreement|KeyGenerator|KeyPairGenerator)\.getInstance|create(Cipheriv|Decipheriv|Hash|Hmac|Sign|Verify)\(|crypto\.subtle\.|hashlib\.|hmac\.new|cryptography\.hazmat|from nacl|"crypto/(aes|cipher|hmac|sha[0-9]+|ecdsa|ed25519|rsa|ecdh)"|EVP_[A-Za-z0-9_]+\(|System\.Security\.Cryptography' .`
      against it; an unlisted call site is the finding.
