# 05 — Security: the language-level surface

Swift-specific spellings of the classes [`sota-code-security`](../../sota-code-security/SKILL.md) owns. Every API default quoted here
was read from the library's source or docs on 2026-10-07; re-check before relying on one.

## 1. Input validation and untrusted data

- Validate at the boundary into typed values (a `struct` with a failable or throwing init), then
  pass the typed value inward — not raw `String`s re-checked three layers down.
- **Decoding has no size cap**: swift-foundation's `JSONDecoder` caps nesting depth (512) but not
  input size. Bound the body before decoding — Vapor's `defaultMaxBodySize` is `"16kb"` and can be
  raised per route; raise it deliberately, never to unlimited ([rules/06](06-server-side.md)).
- **Regex**: Swift's `Regex` engine backtracks (SE-0351: *"the regex engine backtracks by
  default"*); there is no linear-time guarantee, so ReDoS is possible on input. Validate with
  `wholeMatch(of:)` (anchored), not `firstMatch`; never compile `try Regex(userString)`; escape
  untrusted text with `NSRegularExpression.escapedPattern(for:)`; bound backtracking with
  `Local { }` (atomic) or possessive quantifiers; cap input length first.

## 2. Deserialization and unsafe parsing

- `NSKeyedUnarchiver`: use `unarchivedObject(ofClass:from:)` (secure coding). The deprecated
  `unarchiveObject(with:)` and `NSUnarchiver` instantiate arbitrary classes from the archive —
  Apple describes NSSecureCoding as *"robust against object substitution attacks"*. Never set
  `requiresSecureCoding = false` on untrusted data.
- `XMLParser.shouldResolveExternalEntities` defaults to `false` (Apple: setting it `true` *"may
  cause other I/O operations, either network-based or disk-based"*) — XXE. Keep it `false`.
  Measured on Linux (Swift 6.4.1, 2026-10-27): a declared internal entity delivered **no** characters
  to the delegate (`&a;` gave 0, while plain text and the predefined `&amp;` arrived), and a nested
  expansion parsed at 10^4 characters and failed with error 114 at 10^5 in 0.01 s, so libxml2 still
  expands internally and its own limit stopped it. Cap XML input size either way, and do not rely
  on entity text reaching the delegate.
- `XMLDocument` loads external entities unless told not to: Apple's loads the non-network ones,
  and swift-corelibs-foundation (Linux) sets libxml2 `XML_PARSE_NOENT`, which loads them all.
  Always pass `.nodeLoadExternalEntitiesNever` ([`sota-mobile` rules/04](../../sota-mobile/rules/04-security.md) §4, 4.12).
- `PropertyListDecoder`/`PropertyListSerialization` on untrusted data: decode into concrete
  `Codable` types, never into `NSObject` graphs.
- A parser of untrusted bytes: bounds-checked `Span` over `Unsafe*Pointer`, `.strictMemorySafety()`
  on that module ([rules/04](04-memory-and-unsafe.md) §3–§4), and a fuzz target ([rules/08](08-tooling-ci-testing.md) §4).

## 3. Cryptography and randomness

- Use **CryptoKit**, or **swift-crypto** off Apple platforms (it *"re-exports the API of
  CryptoKit"* on Apple platforms and uses BoringSSL elsewhere). `Insecure.MD5`/`Insecure.SHA1`:
  *"For new services, avoid these algorithms."* No `CC_MD5`/`CC_SHA1` from CommonCrypto.
- Randomness for keys, tokens and nonces: `SymmetricKey(size:)`, `SystemRandomNumberGenerator`
  (the default for `.random(in:)`). Never `arc4random`, `srand`/`rand`, `drand48` for secrets.
- Compare MACs with `HMAC.isValidAuthenticationCode` (constant time); never `==` on a MAC, token
  or digest. Primitive choice and protocol → [`sota-code-security` rules/04](../../sota-code-security/rules/04-cryptography.md).
- **Post-quantum names** (CryptoKit on iOS 26/macOS 26 and later; swift-crypto elsewhere). Policy — what
  to migrate, and when — is [`sota-code-security` rules/24](../../sota-code-security/rules/24-post-quantum-migration.md); these are the Swift spellings,
  compiled and run with Swift 6.3 on the macOS 26.5 SDK, 2026-12-21.
  - **Encrypt to a public key: HPKE with X-Wing** (X25519 + ML-KEM-768), not a bare `MLKEM768` call.
    Decryption fails if `info` or the authenticated data differ, so bind the context in both.

```swift
let suite = HPKE.Ciphersuite.XWingMLKEM768X25519_SHA256_AES_GCM_256
let recipientKey = try XWingMLKEM768X25519.PrivateKey()
var sender = try HPKE.Sender(recipientKey: recipientKey.publicKey, ciphersuite: suite, info: info)
let sealed = try sender.seal(message, authenticating: header)   // send with sender.encapsulatedKey
var recipient = try HPKE.Recipient(privateKey: recipientKey, ciphersuite: suite, info: info,
                                   encapsulatedKey: sender.encapsulatedKey)
let opened = try recipient.open(sealed, authenticating: header)
```

  - **Long-lived signatures:** `MLDSA65` / `MLDSA87`; verify with `publicKey.isValidSignature(sig, for: data)`.
    The first argument has no label: a widely read example writes `signature:` and does not compile.
  - **Raw ML-KEM** (`MLKEM768`, `MLKEM1024`) only inside a protocol that needs it: derive keys from the
    shared secret with HKDF. For one exchange, swift-crypto 5 (Swift 6.2+) declares
    `OneTimePrivateKey` with a `consuming` `decapsulate`, so reuse is a compile error by design. On
    Apple platforms swift-crypto re-exports the system CryptoKit, and the macOS 26.5 SDK has no such
    type: there, discard the `PrivateKey` after one use.

## 4. Secrets handling and logging

- No secrets in source or `Package.swift`; read them from the environment or a secret store at
  startup ([`sota-secrets-management`](../../sota-secrets-management/SKILL.md)). Vapor's docs: *"Dotenv files with sensitive information
  such as passwords should not be committed"* — ignore `.env*` in git.
- **swift-log has no built-in redaction**: its metadata attributes (SLG-0004) are, in its own
  words, *"classifications, not enforcement"*. Never pass tokens, passwords, `Authorization`
  headers or PII as message text or metadata; log identifiers, not values.
- Apple's `os.Logger` redacts dynamic strings by default; `privacy: .public` on a secret undoes
  that and is a finding.
- **A struct prints every stored property**, so a `String` secret leaks wherever the value is
  printed. Measured on Swift 6.3.2: `print`, string interpolation, `String(reflecting:)`, `dump` and
  `JSONEncoder` all wrote `password: "hunter2"`. A `Secret` type conforming to
  `CustomStringConvertible` and `CustomDebugStringConvertible` (both `"[REDACTED]"`), with an empty
  `customMirror` and an `encode(to:)` that writes `"[REDACTED]"`, printed `[REDACTED]` in all five.
  Read it through one named accessor (`reveal()`); encode the real value only at its destination.
- Query-string tokens end up in access and error logs (Vapor's error middleware logs the request
  URL): send credentials in headers.

## 5. Injection: SQL, commands, dynamic code

- **SQL**: SQLKit interpolation binds with `\(bind:)`; `\(unsafeRaw:)` — whose own doc says
  *"This interpolation is inherently unsafe. It provides no protection whatsoever against SQL
  injection attacks"* — and the deprecated `\(raw:)` concatenate. In PostgresNIO, plain `\(value)`
  in a `PostgresQuery` binds; `\(unescaped:)` and `PostgresQuery(unsafeSQL:)` do not. Fluent's
  raw-SQL paths are the same rule.
- **Commands**: `Process` with `executableURL` and an `arguments` array (`launchPath` is legacy);
  never `/bin/sh -c` with interpolated input. swift-subprocess (1.0 with Swift 6.4) — prefer an
  absolute `.path(...)` executable over a PATH lookup by name.
- **An `arguments` array stops shell parsing, not option parsing.** A value starting with `-` is
  argument injection (CWE-88): measured 2026-11-26, `Process` with `["-C", repo, "log", value]`
  let `value = "--output=…"` make `git` write a file. Put `--` before untrusted operands
  ([`sota-code-security` rules/01](../../sota-code-security/rules/01-input-injection.md) §3).
- **A failed child does not throw.** `Process.run()` throws only when the launch fails; after
  `waitUntilExit()` check `terminationReason == .exit` **and** `terminationStatus == 0` — on
  `.uncaughtSignal` the status holds the signal number (swift-corelibs-foundation
  `Process.swift`). swift-subprocess says it directly: *"A non-zero exit code is a normal
  result, not a thrown error"* — test `terminationStatus.isSuccess`.
- **Dynamic code evaluation**: Swift has no `eval`, but these evaluate strings: JavaScriptCore
  `JSContext.evaluateScript`, `NSExpression(format:)`, `NSPredicate(format:)` built by string
  interpolation (use `%@` arguments or `evaluate(with:substitutionVariables:)`), `dlopen`/`dlsym`
  and `NSClassFromString` fed by input.
- **HTML (XSS)**: Leaf escapes `#(value)`; `#unsafeHTML(value)` does not (leaf-kit
  `UnsafeUnescapedLeafTag`, read 2026-12-22). HTML built with Swift string interpolation, a response
  body or `WKWebView.loadHTMLString`, escapes nothing: render through a template
  ([`sota-code-security` rules/05](../../sota-code-security/rules/05-web-security.md)).

## 6. Files and paths

- Canonicalise and contain: swift-system's `FilePath.lexicallyResolving(_:)` *"returns `nil` if
  the result would "escape" from `self`"*, but *"does not consult the file system to resolve
  symlinks"* — so also resolve symlinks (`resolvingSymlinksInPath`/`realpath`) and re-check the
  prefix. `URL.standardized` alone is not a containment check; `appendingPathComponent(input)`
  with `../` in the input walks out of the base.

## 7. Outbound HTTP: SSRF and TLS verification

- **AsyncHTTPClient follows up to 5 redirects by default**: set `.disallow` or a deliberate
  `.follow(max:allowCycles:)`, and re-validate the target of each hop. Its configuration has no
  connect-time address filter (read at 1.36.2, 2026-10-27: its resolution knobs are `dnsOverride` and `dnsResolver`, whose
  `DNSResolver` has a private initializer and only `.system` and `.randomized`, so neither filters), so resolve and
  check the destination against private, loopback and metadata ranges yourself before dialling
  user-supplied URLs ([`sota-code-security` rules/01](../../sota-code-security/rules/01-input-injection.md)).
- **TLS verification stays on**: never `certificateVerification: .none` or
  `.noHostnameVerification` in NIOSSL. NIOSSL's `makeClientConfiguration()` defaults to
  `minimumTLSVersion: .tlsv1` — set `.tlsv12` explicitly. A `URLSession` delegate that answers
  `serverTrust` challenges with `.useCredential` without evaluating the trust disables
  verification. Transport policy → [`sota-network-security` rules/06](../../sota-network-security/rules/06-dns-tls-pki.md).

## Audit checklist

- [ ] **Is a secret a plain `String` stored property (§4)? MEDIUM, HIGH when the value is printed,
      logged, interpolated, dumped or encoded**:
      `grep -rnE '^[[:space:]]*(@[A-Za-z]+[[:space:]]+)*((public|private|internal|fileprivate|package|open|static|nonisolated|lazy)([(]set[)])?[[:space:]]+)*(let|var)[[:space:]]+[A-Za-z0-9_]*([Pp]assw|[Pp]wd|[Ss]ecret|[Tt]oken|[Aa][Pp][Ii][Kk]ey|[Pp]rivate[Kk]ey)[A-Za-z0-9_]*[[:space:]]*(:[[:space:]]*String[?!]?|=[[:space:]]*"[^"]*")([[:space:]]*[,=].*|[[:space:]].*)?$' --include='*.swift' .`
      — read each hit: a local `let` is fine, a stored property of a type that is printed is not.
- [ ] Input validation (§1): untrusted input becomes typed values at the boundary; request bodies are size-capped before decoding (no unlimited `maxSize`).
- [ ] Regex escaping, anchoring & engine (§1; CWE-20): input is validated with the anchored `wholeMatch` (not `firstMatch`): `grep -rnE '\.firstMatch\(of:.*[!=]=[[:space:]]*nil|if let _ = .*\.firstMatch\(of:|range\(of:.*\.regularExpression[^)]*\)[[:space:]]*[!=]=[[:space:]]*nil' --include='*.swift' .` — a hit that validates accepts `evil; ok.example.com`; one that only asks whether the text occurs is fine; no user-supplied pattern is compiled (grep `try +Regex\(`); interpolated text goes through `escapedPattern(for:)`; input length is capped because the engine backtracks and is not linear-time; patterns run on input bound backtracking with `Local { }` or possessive quantifiers.
- [ ] Deserialization (§2; CWE-502): no `unarchiveObject(with:`, `NSUnarchiver` or `requiresSecureCoding = false` on untrusted data; `shouldResolveExternalEntities` never `true`; `XMLDocument` always given `.nodeLoadExternalEntitiesNever`; XML input size-capped; `PropertyListDecoder`/`PropertyListSerialization` on untrusted data decode into concrete `Codable` types, never `NSObject` graphs. Run `grep -rnE 'unarchiveObject\(with|unarchiveTopLevelObjectWithData|NSUnarchiver|requiresSecureCoding[[:space:]]*=[[:space:]]*false' --include='*.swift' .`.
- [ ] Cryptography & randomness (§3): CryptoKit/swift-crypto only; no `Insecure.MD5`/`Insecure.SHA1`/`CC_MD5` for security; secrets from `SymmetricKey`/`SystemRandomNumberGenerator`, never `arc4random`/`srand`/`drand48`; MACs and tokens compared with `isValidAuthenticationCode`, never `==`; data encrypted to a public key uses HPKE with X-Wing where the platform has it, and no bare `MLKEM*` shared secret is used as a key.
- [ ] Secrets handling (§4): no credentials in source, `Package.swift` or committed `.env` files; `.env*` git-ignored.
- [ ] Logging hygiene (§4): no logging secrets, tokens, passwords, `Authorization` headers or PII in messages or metadata (swift-log does not redact) (grep `logger\.\w+\(.*(token|password|secret|apiKey|authorization)`); no `privacy: .public` on secrets; credentials never in query strings.
- [ ] SQL injection (§5; CWE-89): no `\(unsafeRaw:`, `\(raw:`, `\(unescaped:` or `unsafeSQL:` reachable by input — no raw query built by string interpolation: `grep -rnE '\\\((unsafeRaw|raw|unescaped):|unsafeSQL:' --include='*.swift' .`; queries are parameterized with `\(bind:)`/plain `PostgresQuery` interpolation. In a Swift macro, `\(raw:)` is SwiftSyntax inserting source text, not SQL.
- [ ] Command / subprocess injection (§5; CWE-78): `Process`/swift-subprocess use an argv array with an absolute executable; no `"/bin/sh"` + `"-c"` with interpolation: `grep -rnE '"(/usr)?/bin/(ba|z|da|k)?sh"' --include='*.swift' .`.
- [ ] Child exit status read (§5) (MEDIUM, HIGH when the output is trusted): `grep -rlE 'Process\(\)|import Subprocess' --include='*.swift' . | while IFS= read -r f; do grep -qE 'terminationStatus|isSuccess' "$f" || echo "$f"; done` — and every `terminationStatus` check also tests `terminationReason`.
- [ ] Dynamic code evaluation (§5; CWE-94): no `evaluateScript`, `NSExpression(format:`, interpolated `NSPredicate(format:`, `dlopen` or `NSClassFromString` fed by input: `grep -rnE '(evaluateScript\(|NS(Predicate|Expression)\(format:|dlopen\(|NSClassFromString\()[[:space:]]*([^"[:space:]]|"[^"]*\\\()' --include='*.swift' .` (a variable or interpolated argument; a literal is not printed).
- [ ] HTML output / XSS (§5; CWE-79) (HIGH when the value is a user's): `grep -rnE '#unsafeHTML\(|loadHTMLString\([[:space:]]*([^"[:space:]]|"[^"]*\\\()|"[^"]*<[a-z][a-z0-9]*[^"]*>[^"]*\\\(' --include='*.leaf' --include='*.swift' .` — each hit writes a value into HTML with no escaping.
- [ ] Path traversal (§6; CWE-22): file paths built from input are resolved (`lexicallyResolving` + symlink resolution) and contained under the base directory; `URL.standardized` alone is not accepted as a containment check, and no `appendingPathComponent` receives unresolved input. `grep --null -rlE '(appendingPathComponent\(|appending\((path|component|components):)[[:space:]]*([^"[:space:]]|"[^"]*\\\()' --include='*.swift' . | xargs -0 -r grep -LE 'resolvingSymlinksInPath|realpath'` lists files that append a variable path and never resolve symlinks; in a file it does not list, check that the resolved path is compared with the base.
- [ ] SSRF / outbound requests (§7; CWE-918): user-supplied URLs are validated against private/loopback/metadata addresses before connecting: `grep -rnE '(HTTPClientRequest\(url:|UR[IL]\(string:|\.(get|post|put|patch|delete|head)\(url:)[[:space:]]*(req|request|input|body|payload|form|dto|query|params)\.' --include='*.swift' .` prints a URL taken straight from the request (one passed through a local name is missed: read every client call); AsyncHTTPClient redirect policy is explicit and the target of each redirect hop is re-validated.
- [ ] TLS verification (§7): no `certificateVerification: .none`/`.noHostnameVerification`; NIOSSL clients set `minimumTLSVersion: .tlsv12`; no `URLSession` trust override that skips evaluation (grep `serverTrust`).
