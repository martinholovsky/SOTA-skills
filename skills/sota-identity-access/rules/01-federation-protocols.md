# 01 — Federation Protocols & Their Attack Catalog

Scope: the wire protocols of federated identity and how they fail — OIDC/OAuth 2.x
flows and token validation at the relying party (RP), OAuth 2.1 and FAPI 2.0, the
sender-constraining and request-integrity extensions (PKCE, PAR, RAR, JAR, DPoP, mTLS),
SAML 2.0 and its attack classes, and SCIM 2.0 as a provisioning protocol.

This file owns **protocol design and the IdP/RP token contract**. It does NOT own the
app-side JWT *signature-verification code path* or session cookie handling — that is
**[sota-code-security** rules/17](../../sota-code-security/rules/17-sessions-and-tokens.md). When the finding is "this Express middleware does not
pin the alg," route it there; when it is "the IdP allows the implicit flow" or "the RP
never checks `aud`," it is here.

## 1. OIDC / OAuth: only Authorization Code + PKCE for interactive flows

- **Authorization Code + PKCE (RFC 7636) is the only sanctioned interactive flow** — for
  confidential *and* public clients. PKCE binds the authorization request to the token
  request via a `code_verifier`/`code_challenge` (use `S256`, never `plain`).
- **Implicit flow is dead.** It returns tokens in the URL fragment (leak via history,
  referrer, logs) with no client authentication. OAuth 2.1 (`draft-ietf-oauth-v2-1` —
  still an Internet-Draft, *not* an RFC, as of 2026-09-26; check datatracker.ietf.org) removes it. Disable
  `response_type=token`/`id_token token` at the IdP.
- **ROPC / password grant is dead.** It hands the user's password to the client,
  defeats federation and MFA, and is removed in OAuth 2.1. Disable
  `grant_type=password`.
- **Client credentials** for machine-to-machine only (no end user present).
- **Device Authorization Grant (RFC 8628)** for input-constrained devices.
- Since January 2025 the security baseline is **OAuth 2.0 Security Best Current Practice,
  RFC 9700**: PKCE for all auth-code flows, exact redirect-URI matching, refresh
  rotation or sender-constraining, short-lived access tokens.

```
# GOOD: IdP client config — interactive web app
grant_types         = ["authorization_code", "refresh_token"]
response_types      = ["code"]
require_pkce        = true        # S256
token_endpoint_auth = "private_key_jwt"   # not client_secret_basic
# BAD
grant_types    = ["authorization_code", "implicit", "password"]   # implicit + ROPC live
require_pkce   = false
```

## 2. Token types: ID token vs access token vs userinfo

- **ID token** authenticates the *user to the client*. It is a JWT for the RP to
  consume. Never send it to a resource server as a credential.
- **Access token** authorizes the *client to a resource server*. Opaque or JWT; the RP
  treats it as bearer (or sender-constrained). The client must not parse/depend on its
  contents unless it is the audience.
- **UserInfo endpoint** returns fresh claims for the access token's subject. Use it when
  claims may have changed since token issuance; do not stuff every attribute into the ID
  token.
- A frequent confusion bug: the client validates the *access* token as if it were the ID
  token, or forwards the ID token as the API bearer. Keep the roles distinct.
- **Make the kind of token machine-checkable, and check it.** When one issuer signs several
  kinds of JWT with the same keys (ID token, access token, logout token, SET), a verifier
  that checks only signature and claims will accept one kind where another was meant.
  Explicit typing (RFC 8725 Sec. 3.11) closes this: an RS consuming RFC 9068 JWT access tokens
  MUST reject any `typ` other than `at+jwt`/`application/at+jwt`; an RP consuming OIDC
  Back-Channel Logout tokens should require `logout+jwt` (the spec RECOMMENDS the issuer set
  it). Pin the expected `typ` per endpoint, the same way you pin `alg`.
- **Issuer side: one audience per token.** If one issuer mints JWTs for more than one
  recipient, each token MUST carry an `aud` naming its recipient (RFC 8725 Sec. 3.9) — never a
  shared or empty audience that every service accepts. When audiences arrive dynamically
  (the RFC 8707 `resource` parameter, dynamically registered clients), check the requested
  value against the registered set and refuse unknown ones (`invalid_target`) instead of
  minting a token for whatever string was asked for.
  OWASP: ASVS 5.0 V9.2.2, V9.2.4.

## 3. Required claim validation at the RP (the highest-yield audit area)

Validate **every** ID token (OpenID Connect Core 1.0):

- `iss` — exact string match to the configured issuer. Mismatched/missing `iss` =
  accept-any-IdP.
- `aud` — must contain *this* client's `client_id`. Missing `aud` check = a token minted
  for client B is accepted by client A. If `aud` is an array or `azp` is present, verify
  `azp` equals your `client_id`.
- `exp` — reject expired; enforce small clock skew (≤60s). Also `nbf`/`iat` sanity.
- `nonce` — the RP sends a `nonce` in the auth request and verifies it echoes in the ID
  token (binds token to *this* login, anti-replay). REQUIRED for implicit/hybrid; send
  and check it for auth-code too.
- `acr` / `amr` / `auth_time` — **asking for a level is not getting it.** `acr_values` is a
  *voluntary* claim request (OIDC Core Sec. 3.1.2.1): the OP may authenticate at a lower level
  and say so in `acr`. When the RP sent `acr_values`, compare the returned `acr` (and `amr`,
  if policy names methods) with what it required and refuse or re-prompt on a shortfall.
  When it sent `max_age`, the ID token MUST carry `auth_time`; compute `now - auth_time`
  yourself and re-authenticate if it exceeds the limit. A missing claim is a failure, not a
  pass. The same applies to a **resource server** that gates an operation on
  authentication strength: read `acr`/`auth_time` from the access token (RFC 9068 Sec. 2.2.1)
  or introspection, and answer a shortfall with the RFC 9470 challenge
  (`error="insufficient_user_authentication"` plus `acr_values`/`max_age`).
- **The RP session must not outlive the authentication it rests on.** Derive the local
  session's absolute lifetime from `auth_time` and the IdP's re-authentication policy (and
  `SessionNotOnOrAfter` in SAML), not from a local default that silently extends it.
  OWASP: ASVS 5.0 V10.3.4, V6.8.4, V7.6.1; OWASP JSON Web Token cheat sheet.
- Signature — pin allowed `alg` to the IdP's actual signing alg(s) (e.g. `RS256`,
  `ES256`); fetch keys from the IdP `jwks_uri`; **reject `alg:none` and reject
  symmetric `alg` when an asymmetric key is expected** (the RS256→HS256 confusion
  attack: a verifier that trusts the header `alg` can be tricked into HMAC-verifying with
  the public key as the secret).

```
# BAD — accepts any issuer, no audience, trusts header alg
claims = jwt.decode(token, key, verify_aud=False)   # aud unchecked
# GOOD
claims = verify(token,
    issuer="https://idp.example.com",
    audience="web-app",
    algorithms=["ES256"],          # pinned; no 'none', no HS*
    require=["iss","aud","exp","iat","nonce"])
assert claims.get("azp", claims["aud"]) == "web-app"
```

- **Mix-up defense when the RP/broker talks to more than one AS** (e.g. an
  in-house IdP *plus* an upstream/social IdP): validate the `iss` **authorization-response** parameter
  (RFC 9207), not just the ID-token `iss`. Without it, an attacker who can make the
  user start a login at an honest AS can swap in a malicious AS's authorization
  response and have the code/token redeemed at the wrong endpoint. Single-AS
  deployments are unaffected, but wire it in before adding a second IdP. Store, per
  authorization request, which issuer it was sent to and compare on return. If an AS
  cannot send `iss`, the fallback (RFC 9700 Sec. 4.4.2.2) is a **distinct redirect URI per
  issuer**, checked against the URI the response actually arrived on — weaker, since an
  attacker who can register a client at the honest AS may reuse that URI, so use it only
  when issuer identification is unavailable.

- **Metadata issuer must equal the configured issuer.** The `issuer` in fetched discovery
  metadata MUST be identical to the issuer URL it was fetched from (OIDC Discovery Sec. 4.3,
  RFC 8414 Sec. 3.3) and to the ID-token `iss`; on mismatch discard the whole document. A
  client that reads `authorization_endpoint`/`token_endpoint`/`jwks_uri` from whatever
  metadata it received lets a mix-up attacker supply their own endpoints.
  OWASP: ASVS 5.0 V10.5.3; OWASP OAuth2 cheat sheet.

- **Discovery & JWKS**: configure from `/.well-known/openid-configuration` (OpenID
  Connect Discovery 1.0), cache the `jwks_uri` keys, and honor key rotation by `kid`
  (re-fetch on unknown `kid`; do not pin a single key forever). Cache JWKS with a sane
  TTL; a hammering RP that re-fetches per request is a DoS on the IdP.

## 4. Redirect-URI discipline (Critical when loose)

- Register **exact, absolute** redirect URIs. **No wildcards** (`https://app/*`), no
  scheme downgrade (`http`), no trailing-slash/path looseness, no
  open-host patterns. The IdP must match the requested `redirect_uri` against the
  registered set by **exact string compare**.
- Loose matching is a token-theft primitive: an attacker who can satisfy a wildcard
  (`https://app.example.com.attacker.com/cb`, `https://app/.../@evil`, an open redirect
  on the registered host) receives the code/token.
- Per-client registration: each RP gets its own client with its own narrow redirect set.
  Never share one client across apps.
- **The one sanctioned port exception: native-app loopback.** For a desktop native app
  using `http://127.0.0.1:{port}/{path}` or `http://[::1]:{port}/{path}`, the AS **MUST allow
  any port** at request time (RFC 8252 Sec. 7.3) — compare scheme, loopback IP literal and
  path exactly, ignore only the port. `http://localhost` stays NOT RECOMMENDED (Sec. 8.3):
  the name can resolve off-loopback. This exception is for native clients only, never a
  web client.
- **AS side: never redirect a credential POST with 307 (or 308).** Both are
  method-preserving (RFC 9110 Sec. 15.4), so the browser re-POSTs the login form — password
  included — to the client's redirect URI. RFC 9700 Sec. 4.12: an AS MUST NOT use 307 there and
  SHOULD use **303 See Other**, the only code that unambiguously turns POST into GET. Check
  custom login pages and any framework helper whose default status you did not choose.

```
# BAD
redirect_uris = ["https://app.example.com/*", "http://localhost"]
# GOOD
redirect_uris = ["https://app.example.com/auth/callback"]   # exact, https, fixed path
```

## 5. Request integrity & sender-constraining extensions

Adopt these for high-value and high-assurance clients; required by FAPI 2.0.

- **PAR — Pushed Authorization Requests, RFC 9126**: the client POSTs the authorization
  request to the IdP back-channel and receives a `request_uri`; the front-channel URL
  carries only that reference. Removes request-tampering and parameter-injection on the
  redirect.
- **RAR — Rich Authorization Requests, RFC 9396**: `authorization_details` carries
  fine-grained, structured authorization (e.g. "transfer ≤€100 from account X") instead
  of coarse scopes. Use for transactional authorization.
- **JAR — JWT-Secured Authorization Request, RFC 9101**: the request parameters are a
  signed (optionally encrypted) JWT, giving request integrity/authenticity.
- **DPoP — Demonstrating Proof of Possession, RFC 9449**: sender-constrains access and
  refresh tokens by binding them to a client-held key proven per request via a `DPoP`
  header. A stolen DPoP-bound token is useless without the private key. The
  application-layer alternative to mTLS-bound tokens.
- **mTLS client auth & certificate-bound tokens — RFC 8705**: client authenticates with
  a TLS client cert; tokens are bound to the cert thumbprint. Strongest client auth /
  token binding where a PKI exists — coordinate with **[sota-network-security](../../sota-network-security/SKILL.md)** (mTLS).
- **PKCE downgrade**: if the IdP *supports* but does not *require* PKCE, a MITM can strip
  the `code_challenge`. Mitigation: the IdP rejects a token request with a
  `code_verifier` when no challenge was registered, and rejects an auth-code request
  without a challenge for clients configured to require PKCE. Enforce, don't merely
  offer.

### 5.1 At the resource server: verify the binding, then authorize from the token

Sender-constraining protects nothing unless the **resource server** checks the proof; an RS
that accepts a DPoP-bound token as a plain bearer token has turned it back into one.

- **DPoP (RFC 9449 Sec. 4.3 and 7)** — on every request: exactly one `DPoP` header holding one
  JWT; `typ` = `dpop+jwt`; an asymmetric, allowlisted `alg` (never `none`); signature
  valid under the header `jwk`, which must hold no private key; `htm` = this request's
  method and `htu` = this request's URI (query and fragment ignored); `iat` (or a
  server-issued `nonce`) inside a short window; **`ath` = the hash of the presented access
  token**; and the proof key's thumbprint = the token's `cnf.jkt`. Track `jti` per target
  URI for the acceptance window and refuse repeats (RFC 9449 Sec. 11.1) — the one check that needs
  shared state, so multi-instance RSs drop it first.
- **mTLS-bound tokens (RFC 8705 Sec. 3)** — take the client certificate from the TLS layer of
  *this* connection (not a header an upstream proxy could let a client set), hash it, and
  compare with the token's `cnf` `x5t#S256`; on mismatch reject with 401 `invalid_token`.
- **MCP servers are resource servers.** The MCP authorization spec (revision 2026-07-28,
  the current one as of 2026-09-26 — verify at modelcontextprotocol.io/specification)
  requires tokens audience-bound to the MCP server (RFC 8707 `resource`), and forbids
  passing a client's token through to upstream APIs; it does not itself require
  sender-constraining. For MCP clients it makes Client ID Metadata Documents the
  **SHOULD** registration path and **deprecates Dynamic Client Registration** (kept for
  backward compatibility; the AS side is [rules/02](02-idp-operations.md) §2), and requires clients to validate a
  present `iss` authorization-response parameter against the recorded issuer — the RFC 9207
  mix-up defense in §3 above. Treat MCP client→server tokens as FAPI-grade anyway when they grant
  tool access to sensitive systems: DPoP- or mTLS-bind them and verify as above.
- **Authorize each request from what the token grants, not from the token being valid.**
  After validation ([rules/03](03-authorization-models.md) for the model), decide on the token's `scope`, its RFC 9396
  `authorization_details` (type, actions, locations, amounts), and its subject — every
  request, not once per session. A structurally valid token for another operation is a
  deny.
- **Key the user on `iss` + `sub`, never `sub` alone.** `sub` is only unique within one
  issuer (OIDC Core Sec. 5.7); an RS that trusts two issuers and looks users up by `sub` lets
  one issuer's subject act as another's. Also keep resource-owner tokens apart from
  client-credentials tokens whose `sub` is a client id (RFC 9700 Sec. 4.15).
  OWASP: ASVS 5.0 V10.3.2, V10.3.3; AISVS 10.3.5; OWASP OAuth2 cheat sheet.

## 6. OAuth 2.1 and FAPI 2.0 posture

- **OAuth 2.1**: a consolidation draft (obsoletes RFC 6749 and 6750; folds in the native-app
  BCP RFC 8252, PKCE and RFC 9700 without obsoleting them). It
  is not yet an RFC — treat its *mandates* (PKCE everywhere, no implicit, no ROPC, exact
  redirect URIs) as today's baseline regardless, because they are independently in force.
- **FAPI 2.0 Security Profile** is **Final (22 February 2025)**; FAPI 2.0 Message Signing
  finalized later in 2025. For high-assurance (open banking, health, government) profiles
  require: PAR (RFC 9126) and reject non-PAR requests; **sender-constrained tokens via
  DPoP (9449) or mTLS (8705)**; PKCE S256; exact redirect URIs; tight token lifetimes.
  Reach for FAPI 2.0 when the blast radius of a stolen token is financial or regulated.

## 7. SAML 2.0 and its attack classes

SAML 2.0 (OASIS, 2005) remains common for enterprise SSO; new development should prefer
OIDC. When you run or consume SAML, the failure modes are signature-handling bugs:

- **XML Signature Wrapping (XSW)**: the attacker wraps a forged assertion so the
  signature-validation logic and the business logic resolve *different* elements
  ("validate this signed node, but read that injected node"). Defense: validate the
  signature over the element you actually consume; resolve assertions by the same
  reference the signature covers; use a hardened SAML library, schema-validate, and
  reject documents with multiple/extra assertions.
- **Comment-injection / canonicalization truncation** (Duo, 2018): canonicalization
  drops a comment node before signature check, but naive text extraction reads only the
  first text node — `admin@corp.com<!---->.evil.com` authenticates as `admin@corp.com`.
  Defense: extract the *full* node text (concatenate text nodes) or use a library patched
  for this; don't `getFirstChild().getNodeValue()`.
- **Unsigned-assertion / signature-exclusion**: the RP accepts a response/assertion with
  no signature, or validates only the *first* assertion while consuming a second.
  Defense: require a valid signature on the response **or** the assertion you consume,
  fail closed when absent, and reject extra assertions.
- **IdP-initiated SSO risks**: no `InResponseTo` binding → login CSRF and assertion
  replay. Prefer SP-initiated flows; if IdP-initiated is required, enforce single-use
  assertion IDs, tight `NotOnOrAfter`, audience restriction, and RelayState validation.
- **Golden SAML — forging tokens with a stolen signing key (ATT&CK T1606.002)**: every
  defense above protects the *assertion*; this defeats all of them at once. An attacker
  holding the IdP's **token-signing private key** mints valid assertions for any user, with
  any claims and any lifetime, so **MFA, password policy and account lockout are all
  bypassed** — the federation server never authenticates anyone and logs nothing, while the
  SP receives a correctly signed token. Seen in the SolarWinds compromise (APT29) and
  automated by public tooling (AADInternals). Defenses: keep the signing key
  **non-exportable in an HSM/TPM**; treat the federation server as **Tier 0** and administer
  it only from privileged access workstations; minimise which SPs trust the IdP; and on
  suspected compromise **rotate the token-signing certificate twice in succession** — a
  single rotation leaves the previous certificate valid and every forged token still working.
  Detecting it is a *join between two logs* and lives in [`sota-detection-engineering`
  rules/07](../../sota-detection-engineering/rules/07-ad-attack-detection.md); the hybrid/Entra blast radius is [rules/07](07-active-directory.md) §5 here.
- Always enforce: `Destination`/`Recipient` checks, `AudienceRestriction`, assertion
  replay cache, signed metadata, and a rotation plan for IdP signing certs.
- **Verify with the IdP's pinned key, never the document's own.** SAML Core Sec. 5.4.5 puts no
  restriction on `<ds:KeyInfo>`, so a certificate inside the response proves only that
  *someone* signed it. Load the IdP's signing certificate(s) from its metadata at
  onboarding, keyed by entity ID, and verify against those; ignore embedded `KeyInfo` /
  `X509Certificate` except to select among already-trusted keys. Check the response and
  assertion `<Issuer>` equal the expected IdP entity ID *before* choosing the key. A
  validator that trusts the certificate the response carries accepts anyone's self-signed
  assertion. Allowlist `SignatureMethod` and `DigestMethod` (RSA-SHA256 or stronger) and
  reject the SHA-1 family: `xmldsig#rsa-sha1`, `#dsa-sha1`, `#hmac-sha1` and `#sha1`.
- **Run the profile's processing rules and the binding's rules.** Walk Web SSO Profile
  Sec. 4.1.4.3 in full (verify signatures, `Recipient` = your ACS URL, bearer
  `NotOnOrAfter`, `InResponseTo` = your request ID or absent for unsolicited, discard any
  invalid assertion). HTTP-POST (Profile Sec. 4.1.4.5): assertions MUST be signed and bearer
  assertion IDs kept in a replay cache until `NotOnOrAfter`. HTTP-Redirect carries its
  signature in the `Signature`/`SigAlg` query parameters over the URL-encoded
  `SAMLRequest`/`SAMLResponse`, `RelayState` and `SigAlg` (Bindings Sec. 3.4.4.1) — verify
  that octet string as received, and never accept an SSO `<Response>` on Redirect (the
  profile forbids it). Use the OASIS *Security and Privacy Considerations* document as the
  audit walk-through. OWASP: OWASP SAML Security cheat sheet.

### 7.1 SAML certificates, metadata exchange, and what an assertion carries

- **Profile the signing certificate for one job.** KeyUsage `digitalSignature` and
  nothing else; `basicConstraints CA:FALSE` on a self-signed one. There is no
  established SAML EKU; RFC 9336's `id-kp-documentSigning` (1.3.6.1.5.5.7.3.36) is the
  closest fit if you want one. Never reuse the IdP's TLS server certificate or key for
  SAML signing. Partners pin this key for years, so use RSA ≥ 3072 or ECDSA P-384
  ([`sota-code-security` rules/24](../../sota-code-security/rules/24-post-quantum-migration.md) §1; RSA-2048 or P-256 only until the next rollover), and a SHA-256-or-stronger
  signature on both the certificate and the XML. Confirm every SP accepts EC keys before
  switching, because not all products do. The SP's encryption certificate is a separate
  key pair from its signing one.
- **Choose the issuer on purpose.** SAML trust is explicit: the SP pins the IdP's
  certificate (§7), so a self-signed certificate delivered over an authenticated channel
  is usually the right choice, and its lifetime and rotation stay under your control. A
  public-CA certificate adds revocation checking, but nothing else if the exchange itself
  was not authenticated. Trust a private or partner CA only after reviewing how it is run
  (WebTrust, ETSI or SOC 2 Type II audited), and only for validating that IdP's
  signatures. Never add it to the system or TLS trust store. When a chain exists, check
  revocation (CRL or OCSP) at every level. For a self-signed certificate, revoking it
  means removing it from metadata, so keep that rotation runbook ready.
- **Metadata travels over TLS, never by email.** Consume the partner's metadata from its
  metadata URL over TLS with a WebPKI-trusted server certificate, and refresh it
  automatically so rotations land. A certificate sent by email, pasted into a ticket, or
  uploaded by whoever asks is how an SP ends up trusting the attacker's key. Keep a
  current security contact for every federation partner so a key compromise can be
  announced and both sides can rotate the same day.
- **Send each SP only what it needs.** Release attributes per SP through an explicit
  release policy, not the IdP's full profile. Identify the subject with an opaque,
  per-SP identifier: a persistent NameID is defined as a non-public pair-wise pseudonym
  (SAML Core Sec. 8.3.7), a transient one when the SP needs no continuity, and OIDC's
  `subject_type=pairwise` is the equivalent (OIDC Core Sec. 8.1). Use email or employee
  number only where the SP truly needs it. An assertion carrying sensitive attributes
  (PII, health, financial, entitlements an eavesdropper could reuse) travels as
  `<EncryptedAssertion>` (SAML Core Sec. 2.3.4) to the SP's encryption certificate.
  Otherwise it is readable in the browser, in proxies, and in any HAR file or log that
  captured the POST. OWASP: SAML Security cheat sheet.

## 8. SCIM 2.0 as a protocol

- **SCIM 2.0** = RFC 7642 (requirements), RFC 7643 (core schema: User, Group), RFC 7644
  (protocol — REST CRUD + PATCH + bulk + filtering). It is the standard for
  cross-domain user provisioning/deprovisioning; lifecycle *usage* is [rules/04](04-lifecycle-provisioning.md).
- Protocol-level hardening: authenticate the SCIM endpoint (bearer/OAuth, not a static
  shared secret in a header), authorize per-tenant, validate filters to avoid injection,
  rate-limit, and treat `active=false` / DELETE as the deprovisioning trigger (don't
  leave a "soft-deleted but still-authenticating" account).
- **SCIM Security Events — RFC 9967 (May 2026)**: the SCIM Profile for Security Event
  Tokens (SETs; updates RFC 7643/7644) is now the standard mechanism for asynchronous,
  event-driven provisioning signals — prefer it over ad-hoc webhooks or polling for
  propagating lifecycle changes across domains.

## 9. Legacy protocols

- **WS-Federation** is a legacy WS-* protocol; vendors (Microsoft Entra/ADFS) treat OIDC
  and SAML 2.0 as the strategic protocols and keep WS-Fed only for backward
  compatibility. New integrations: do not adopt WS-Fed; migrate existing ones to OIDC.
- **OpenID 2.0 is obsolete**, a different protocol from OpenID Connect despite the name.
  Do not implement it. Retire any relying party or library still speaking it; the OpenID
  Foundation's *OpenID 2.0 to OpenID Connect Migration 1.0* (Final, 2015) covers moving
  existing users across.
- **Turn off every sign-in path that cannot carry MFA.** HTTP Basic, password-based IMAP,
  POP and SMTP AUTH, app passwords, user-facing LDAP simple bind, and NTLM reachable from
  outside all take the password alone. Attackers pick them because the IdP's MFA and
  conditional access never see them. Disable them at the IdP, directory and mail tier.
  Where one must stay, keep it as a written, owned exception with a compensating control
  (network restriction, per-app credential, monitoring). The app-side inventory of
  authentication routes is **[sota-code-security** rules/02](../../sota-code-security/rules/02-authentication.md) §5.
- **A protocol-translation gateway holds the legacy app's keys.** When a gateway or
  identity-aware proxy turns a SAML or OIDC login into Kerberos, HTTP Basic or a trusted
  header for a backend that cannot speak federation:
  - the backend accepts traffic only from the gateway (network isolation plus mTLS or an
    equivalent), so nobody can skip the gateway and send the header themselves;
  - the gateway strips any client-supplied copy of the identity headers it injects;
  - the gateway's backend credential is vaulted and scoped to that one backend. Kerberos
    constrained delegation with protocol transition is limited to that backend's SPNs
    ([rules/07](07-active-directory.md) §2);
  - the gateway enforces MFA and session policy, and it is administered and patched as
    part of the backend's own tier;
  - both sides log with a shared correlation id, so a backend action traces to the
    federated user.
  OWASP: Authentication, Multifactor Authentication, Zero Trust Architecture cheat sheets.

## Audit checklist

- [ ] Is the implicit flow (`response_type=token`/`id_token token`) disabled at the IdP for every client? (§1)
- [ ] Is ROPC / `grant_type=password` disabled? (§1)
- [ ] Is PKCE (S256) required — not merely supported — for all authorization-code clients? `grep -rniE '(require_?pkce|pkce_?required)["'\'']?[[:space:]]*[:=][[:space:]]*["'\'']?(false|off|no)|code_challenge_method[a-z_]*["'\'']?[[:space:]]*[:=].*plain' . ; grep -rqiE 'require_?pkce|pkce_?required' . || echo 'no PKCE requirement configured anywhere'` prints a disabled requirement, an allowed `plain` method, or a line when no requirement is configured at all (§1, §5)
- [ ] Are all `redirect_uri`s exact, absolute, HTTPS, with no wildcards? Hunt config for `redirect_uri.*\*` or `://\*`. (§4)
- [ ] Does every RP validate `iss`, `aud` (and `azp` when present), `exp`, and `nonce` on the ID token? Grep RP code for `verify_aud`, `audience`, `nonce`. (§3)
- [ ] Are token-verification algorithms pinned, with `alg:none` and asymmetric→symmetric confusion rejected? (§3)
- [ ] Does the RP fetch keys from `jwks_uri` and rotate by `kid` (re-fetch on unknown kid), with a sane JWKS cache TTL? (§3)
- [ ] Are high-value/regulated clients on PAR + DPoP/mTLS (FAPI 2.0) rather than bare bearer tokens? (§5, §6)
- [ ] For SAML RPs: is a signature required and validated over the consumed assertion, with XSW and comment-injection defenses, audience restriction, replay cache, and extra-assertion rejection? (§7)
- [ ] Is the IdP's token-signing key non-exportable (HSM/TPM), the federation server Tier 0, and is there a **rotate-twice** runbook for suspected key compromise (Golden SAML, T1606.002)? (§7)
- [ ] Is IdP-initiated SAML avoided or hardened (single-use IDs, tight NotOnOrAfter, RelayState validation)? (§7)
- [ ] Is the SCIM endpoint authenticated/authorized per-tenant, with DELETE/`active=false` actually terminating authentication? (§8)
- [ ] Is any WS-Federation usage documented as legacy with a migration plan to OIDC? (§9)
- [ ] **High** — When the RP sends `acr_values`/`max_age`, does it check the returned `acr`/`amr`/`auth_time` and fail on a shortfall or a missing claim (and does an RS gating on strength do the same)? Files that request a level but never read it: `grep --null -rlE 'acr_values|max_age' . | xargs -0 -r grep -LE 'auth_time|["'\'']acr["'\'']|\.acr([^A-Za-z_]|$)'` (§3)
- [ ] **Medium** — Does every JWT consumer pin the expected `typ` (`at+jwt` at an RS, `logout+jwt` for back-channel logout), and does the issuer give each recipient its own `aud` and refuse unknown `resource` values? Verifiers with no `typ` check: `grep --null -rlE 'jwtVerify|jwt\.(decode|verify)|JwtDecoder|ValidateToken' . | xargs -0 -r grep -LE '[+]jwt|["'\'']typ["'\'']'` (§2)
- [ ] **High** — Does the RS authorize every request from the token's `scope`/`authorization_details`/subject, and key users on `iss`+`sub`? User lookups on `sub` alone: `grep -rniE '[({][[:space:]]*["'\'']?sub["'\'']?[[:space:]]*[:=]|by_?sub[[:space:]]*\(|where[[:space:]]+sub[[:space:]]*=' . | grep -vi iss` (§5.1)
- [ ] **High** — Does the RS verify DPoP proofs fully (`typ`, `alg`, signature, `htm`, `htu`, `iat`/`nonce`, `ath`, `cnf.jkt`, `jti` replay) and match mTLS-bound tokens' `cnf` `x5t#S256` against the connection's client certificate — including MCP servers? DPoP handlers that never check `ath`: `grep --null -rlE 'dpop\+jwt|DPoP' . | xargs -0 -r grep -LE '["'\'']ath["'\'']|\.ath([^A-Za-z_]|$)'` (§5.1)
- [ ] **Medium** — With more than one AS: is the issuer stored per request and compared on return (`iss` parameter, or a distinct redirect URI per issuer as fallback), and is fetched metadata discarded when its `issuer` differs from the configured one? Discovery fetches with no issuer comparison: `grep --null -rlE 'well-known/(openid-configuration|oauth-authorization-server)' . | xargs -0 -r grep -LE '\[["'\'']issuer["'\'']\][[:space:]]*(!=|==)|\.issuer[[:space:]]*(!=|==|!==|===)'` (§3)
- [ ] **High** — Does the AS redirect after a credential POST with 303, never 307/308? `grep -rnE 'code=30[78]|redirect\(30[78]|StatusTemporaryRedirect|StatusPermanentRedirect|TEMPORARY_REDIRECT|PERMANENT_REDIRECT' .` (§4)
- [ ] **Critical** — Does the SAML SP verify only against IdP keys pinned from metadata (never a certificate taken from the message's `KeyInfo`), check `<Issuer>`, and apply the Web SSO profile and binding rules (signed assertions + replay cache on POST, query-string signature on Redirect, no `<Response>` on Redirect)? Keys read out of the document: `grep -rnE '(find|findtext|xpath|select|getElementsByTagName[A-Za-z]*)\(.*(KeyInfo|X509Certificate)' .` (§7)
- [ ] **High** — Is the SAML signing certificate single-purpose (`digitalSignature` only, not the TLS certificate, CA:FALSE if self-signed) with RSA ≥ 3072/ECDSA P-384 (an existing RSA-2048 or P-256 key has a dated rollover) and SHA-256+, is partner metadata consumed from its URL over WebPKI TLS (never a certificate from email), is any private-CA trust scoped to SAML signature validation, and is there a partner contact list for compromise? SHA-1 or DSA XML-signature algorithms still configured: `grep -rniE 'xmldsig#(rsa-sha1|dsa-sha1|sha1)|(signature|digest)_?(algorithm|alg|method)["'\'']?[[:space:]]*[:=][[:space:]]*["'\'']?(rsa-?)?sha-?1["'\'']?' .` (§7.1)
- [ ] **Medium** — Does each SP receive only the attributes it needs, under an opaque per-SP subject (persistent/transient NameID, OIDC `pairwise`), with assertions carrying sensitive attributes sent as `<EncryptedAssertion>`? Assertion encryption switched off, or email as the default subject (review each hit): `grep -rniE 'want_?assertions_?encrypted["'\'']?[[:space:]]*[:=][[:space:]]*["'\'']?false|saml[._]encrypt["'\'']?[[:space:]]*[:=][[:space:]]*["'\'']?false|nameid-format:emailAddress' .` (§7.1)
- [ ] **High** — Are OpenID 2.0 and every sign-in path that cannot carry MFA (HTTP Basic, password IMAP/POP/SMTP AUTH, app passwords, user-facing LDAP bind, external NTLM) disabled or held as owned exceptions, and does every protocol-translation gateway own its backend (backend reachable only from it, injected headers stripped, scoped vaulted credential, correlated logs)? OpenID 2.0 or Basic auth still wired in: `grep -rniE 'specs\.openid\.net/auth/2\.0|openid\.mode|openid4java|LightOpenID|python-openid|(allow|enable)_?basic_?auth(entication)?["'\'']?[[:space:]]*[:=][[:space:]]*["'\'']?(true|on|yes|enabled)' .` (§9)
