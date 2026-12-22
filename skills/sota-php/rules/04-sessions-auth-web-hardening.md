# 04 — Sessions, auth, crypto, and web hardening

Framework-neutral: whether sessions come from raw `session_start()` or a
framework layer (e.g. Laravel, Symfony), the same properties must hold — verify
them in *effective* config, not defaults you assume.

## 1. Session hardening

Required ini/effective settings (OWASP Session Management + PHP Configuration
Cheat Sheets; php.net session security manual):

```ini
session.use_strict_mode  = 1       ; reject attacker-supplied (uninitialized) IDs
session.cookie_secure    = 1       ; HTTPS-only cookie
session.cookie_httponly  = 1       ; no JS access
session.cookie_samesite  = Lax     ; Strict where UX allows
session.use_cookies      = 1       ; the cookie is the only carrier (built-in default)
session.auto_start       = 0       ; the app, or its framework, starts the session
session.name             = app_sid ; not PHPSESSID, which names the stack
session.save_path        = /var/lib/app-sessions  ; this pool's own dir, mode 0700
; PHP 8.3 only -- deprecated on 8.4+, see the next bullet:
; session.use_only_cookies = 1     ; never accept IDs from URLs
; session.use_trans_sid    = 0     ; no ID rewritten into URLs/forms
```

- **PHP 8.4 deprecated the session tunables** (php-src PHP-8.4 UPGRADING): changing
  `sid_length` or `sid_bits_per_character` at all, and `use_only_cookies`, `use_trans_sid`,
  `trans_sid_tags`, `trans_sid_hosts` and `referer_check`. Measured on 8.5.9 with
  `display_startup_errors=1`: `sid_length=48`, `sid_bits_per_character=5` and any
  `referer_check` value print `Deprecated: PHP Startup`, and so do `use_only_cookies=0` and
  `use_trans_sid=1`; the secure values `1` and `0` stay silent. So on 8.4+ delete these lines
  and keep the built-in defaults (a 32-character ID, cookie-only). A `sid_length` or
  `sid_bits_per_character` pin on 8.4+ is LOW (a deprecation heading for removal); turning
  `use_only_cookies` off or `use_trans_sid` on is a finding on every version. On the 8.3
  floor, pin the two commented lines; `sid_length` needs no change there.
- `use_cookies`, `use_trans_sid` and `auto_start` already default to `1`, `0`, `0` (read with
  `php -n` on 8.5.9; `php.ini-production` sets the same); pin `use_cookies` and `auto_start`
  anyway, because a hosting profile or a per-directory override can flip them.
  `use_trans_sid=1` puts the ID in URLs,
  where logs and `Referer` headers carry it. `auto_start=1` starts a session at request startup,
  before any application code runs, so a framework that manages sessions itself (e.g. Symfony)
  no longer controls how, or whether, that session is created.
- The default name `PHPSESSID` tells a scanner the stack; rename it. A cheap hardening step,
  not a control.
- `save_path` defaults to empty, so the files handler falls back to the system temp directory,
  shared with every other process on the host. Give each application its own directory, owned by
  its FPM user and closed to everyone else; a store shared between applications lets one read or
  plant another's sessions ([`sota-code-security` rules/17](../../sota-code-security/rules/17-sessions-and-tokens.md) §2).
- `session.referer_check` (empty by default) only rejects a request whose `Referer` lacks a
  substring. Clients omit or strip that header, so it was never a fixation defence, and on 8.4+
  setting it is deprecated: leave it empty.
- `use_strict_mode=1` is the **session fixation** kill switch — without it, PHP
  happily adopts any ID the attacker planted. Default is 0; always set it.
- **Regenerate on privilege change:** `session_regenerate_id(true)` immediately
  after login, logout, and role elevation. The `true` deletes the old session
  file; without regeneration, a pre-login ID stays valid post-login (fixation).
- Logout destroys server state: `$_SESSION = []; session_destroy();` plus
  expiring the cookie — not just a client-side redirect.
- Implement **idle timeout and absolute lifetime** in app logic (timestamps in
  the session); `gc_maxlifetime` is garbage collection, not access control.
- Bind sessions loosely to context (IP /24 or UA family) only if your users
  tolerate it; log mismatches either way.
- Never put secrets, roles, or prices in cookies/hidden fields; the session ID
  is the only client-held session artifact. Custom session storage (e.g. Redis)
  keeps the same rules.
- OWASP (`use_cookies`, `auto_start`, `name`, `save_path`): PHP Configuration cheat sheet,
  Symfony cheat sheet.

## 1a. Cookies the app sets itself: `setcookie()` has none of §1's defaults

The `session.cookie_*` directives govern **the session cookie only**. Every `setcookie()` or
`setrawcookie()` call carries its own attributes. The positional form defaults to
`secure = false` and `httponly = false`, and has **no SameSite parameter at all** (read by
reflection on PHP 8.5.9).

```php
// BAD — measured: sent `Set-Cookie: remember=tok123`, with no Secure, HttpOnly or SameSite,
// in a request that had session.cookie_secure/httponly/samesite all set
setcookie('remember', $token);

// GOOD — the options array (7.3+); host-only, so no 'domain'; __Host- prefix
setcookie('__Host-remember', $token, [
    'expires'  => time() + 60 * 60 * 24 * 30,
    'path'     => '/',
    'secure'   => true,
    'httponly' => true,
    'samesite' => 'Lax',
]);
```

- Leave `domain` unset unless subdomains must read the cookie. Setting it widens the cookie
  from this host to every subdomain (RFC 6265 section 5.3: no Domain attribute means a host-only
  cookie).
- Request data never chooses a cookie's **name**. A request value copied into an auth-bearing
  cookie is session fixation (§1). This is Psalm's `TaintedCookie`.
- Framework cookie settings (e.g. a session config's `secure` / `http_only` / `same_site`) are
  the same attributes. Check the effective values, as for §1.

## 2. Passwords: password_hash, nothing homemade

```php
$hash = password_hash($password, PASSWORD_DEFAULT);      // bcrypt today
// or, when compiled with Argon2 (or via libsodium):
$hash = password_hash($password, PASSWORD_ARGON2ID);

if (!password_verify($password, $hash)) fail();
if (password_needs_rehash($hash, PASSWORD_DEFAULT)) {
    // transparently upgrade cost/algorithm at successful login
    store(password_hash($password, PASSWORD_DEFAULT));
}
```

Verified against php.net password_hash (2026-07):

- `PASSWORD_DEFAULT` = bcrypt; **default bcrypt cost rose 10 → 12 in PHP 8.4**.
  The constant is designed to change — store hashes in the self-describing
  `$2y$`/`$argon2id$` format (password_hash does) and rely on
  `password_needs_rehash` for migrations.
- `PASSWORD_ARGON2ID` exists since 7.3 and requires Argon2 support compiled in
  (libargon2, or the sodium implementation since 7.4). OWASP Password Storage
  Cheat Sheet ranks argon2id first, bcrypt as the solid default; both are fine —
  `md5`/`sha1`/`sha256(+salt)`/`crypt()` for passwords are HIGH findings.
- **bcrypt silently reads only the first 72 bytes, on every supported version.** Measured on
  8.3.33, 8.4.26 and 8.5.9: `password_verify(str_repeat('a', 72) . 'Y', $h)` returned `true`
  for `$h = password_hash(str_repeat('a', 72) . 'X', PASSWORD_BCRYPT)`, and a 100-byte input
  hashed with no error or warning. So a long passphrase loses its tail and two passwords that
  share a 72-byte prefix are equal. Reject input over 72 **bytes** (`strlen`, not
  `mb_strlen`: a multibyte password reaches the limit sooner) at validation, or use argon2id,
  which reads the whole input.
- Reset/verification tokens: `bin2hex(random_bytes(32))`, stored **hashed**
  (`hash('sha256', $token)`), single-use, short TTL.
- Compare any secret (tokens, HMACs, API keys) with **`hash_equals($known,
  $user)`** — `==`/`===` are timing-unsafe and `==` also has magic-hash
  juggling traps ([`rules/01`](01-language-baseline.md) §4).
- Rate-limit and lock out at the auth boundary; log failures. MFA/passkey and
  IdP architecture → [sota-identity-access](../../sota-identity-access/SKILL.md); app-level flows → [sota-code-security](../../sota-code-security/SKILL.md).

## 3. General crypto: sodium first, random_bytes always

- **CSPRNG:** `random_bytes()` / `random_int()` only. `rand`, `mt_rand`,
  `array_rand`, `str_shuffle`, `uniqid()` (timestamp-based, even with
  `more_entropy`) are predictable — HIGH wherever the value gates anything.
  8.2+ `Random\Randomizer` with `Random\Engine\Secure` is fine (same source).
- **Never re-encode a token with `base_convert()`.** It converts through a float (php.net
  warns it *"may lose precision on large numbers"*), so only the leading ~53 bits survive.
  Measured on 8.5.9: 1,000 `random_bytes`-derived tokens that shared their top 64 bits gave
  **one** distinct base-36 output. Use `bin2hex()` or `sodium_bin2base64()`, or GMP
  (`gmp_strval(gmp_init($hex, 16), 36)`) when you need a particular alphabet.
- **Authenticated encryption:** libsodium is in core since PHP 7.2 —
  `sodium_crypto_secretbox` (symmetric), `sodium_crypto_aead_xchacha20poly1305_ietf_*`,
  `sodium_crypto_box`/`sign` (asymmetric). New nonce per message
  (`random_bytes(SODIUM_CRYPTO_SECRETBOX_NONCEBYTES)`), keys from a secret
  manager, `sodium_memzero()` after use.
- If constrained to OpenSSL: AEAD only (`openssl_encrypt` with `aes-256-gcm`,
  checking/passing `$tag`); CBC without an HMAC is a padding-oracle finding.
  `mcrypt` was removed in 7.2 — its presence means abandoned code.
- Key derivation from passwords: `sodium_crypto_pwhash` or argon2id — never a
  bare hash of the password as key material.
- JWTs and OAuth flows: use a maintained library (e.g. lcobucci/jwt,
  web-token) — alg allowlist, `none` rejected; details in [sota-code-security](../../sota-code-security/SKILL.md).
- **The framework application key is a production secret.** One value keys most of the
  framework's integrity checks, so whoever holds it can forge or decrypt most of them. Read in
  source: Laravel 12's `APP_KEY` builds the encrypter behind encrypted cookies, keys signed URLs,
  and is the HMAC key that mints password-reset tokens; Symfony 7.3's `APP_SECRET`
  (`kernel.secret`) keys the URI signer, remember-me cookies and login links. Generate it per
  environment from a CSPRNG (Laravel: `php artisan key:generate`), inject it from a secret
  store, never commit it or share it between environments, and rotate through the framework's
  mechanism (Laravel: `APP_PREVIOUS_KEYS`). Neither framework refuses to boot without
  it: the skeletons ship it empty (`.env.example` `APP_KEY=`; the Symfony recipe's `.env`
  `APP_SECRET=`), and the error (`MissingAppKeyException`, or Symfony's non-empty-parameter
  check) fires only when something first uses it. Assert it at boot beside the debug check in §5b.
  See [sota-secrets-management `rules/03`](../../sota-secrets-management/rules/03-application-patterns.md) §2 and §6. OWASP: Laravel cheat sheet.
- **A leaked Laravel key can be code execution, not only forgery.** `Encrypter::decrypt($payload,
  $unserialize = true)` and the `decrypt()` helper **unserialize** the plaintext by default (read
  in the 12.x source), so whoever holds the key can encrypt a gadget chain ([`rules/03`](03-files-deserialization-ssrf.md) §3) for any
  code path that decrypts attacker-supplied data. That was CVE-2018-15133 (Laravel ≤ 5.5.40 and
  5.6.x ≤ 5.6.29 decrypted and unserialized the `X-XSRF-TOKEN` header; in CISA KEV). Current
  `EncryptCookies` and the CSRF middleware pass `$serialize = false`, unless an app sets
  `EncryptCookies::$serialize = true`. Use `encryptString()`/`decryptString()` in new code, and
  treat a leaked production key as a CRITICAL incident: rotate it, and review every `decrypt(`
  call that sees request data.

## 4. CSRF

State-changing requests need a CSRF defense; `SameSite` cookies are strong but
not sufficient alone (subdomain and same-site-scripting caveats — OWASP CSRF
Prevention Cheat Sheet recommends token + SameSite).

- Use the framework mechanism where present (e.g. Symfony form tokens, Laravel
  `@csrf`) — audit for routes excluded from verification.
- Hand-rolled: synchronizer token — `bin2hex(random_bytes(32))` in the session,
  embedded per-form, compared with `hash_equals`, rotated on login. Verify on
  every non-GET route, centrally (middleware), not per-handler.
- GET must never mutate state (also a CSRF hole via `<img src>`).

## 5. Production php.ini hardening

Per the OWASP PHP Configuration Cheat Sheet:

```ini
display_errors = Off               ; stack traces/paths leak internals
display_startup_errors = Off
log_errors = On
error_reporting = E_ALL            ; report everything, display nothing
html_errors = Off                  ; no HTML-formatted messages or doc links
error_log = /var/log/app/php_error.log  ; outside the docroot; or syslog/stderr
ignore_repeated_errors = Off       ; a repeating error is a signal, keep each
expose_php = Off                   ; drop X-Powered-By
allow_url_include = Off
allow_url_fopen = Off              ; unless remote fetch is a real requirement
open_basedir = /srv/app            ; coarse containment fence
doc_root = /srv/app/public
include_path = "/srv/app/lib"
extension_dir = /usr/lib/php/modules  ; root-owned, not writable by the FPM user
enable_dl = Off                    ; or add dl to disable_functions
variables_order = "GPCS"           ; no $_ENV superglobal
file_uploads = Off                 ; only when the app accepts no uploads
upload_tmp_dir = /var/lib/app/upload-tmp  ; when it does: private, not the docroot
disable_functions = exec,passthru,shell_exec,system,proc_open,popen,pcntl_exec,phpinfo
                                   ; tailor to what the app truly needs
```

- **Errors: keep reporting, stop displaying, and read the log.** The built-in `error_reporting`
  default is `E_ALL`, but `php.ini-production` ships `E_ALL & ~E_DEPRECATED`; set `E_ALL` so
  deprecations reach the log before an upgrade turns them into breakage. `html_errors` is On
  by default outside the CLI (read on 8.5.9 under `php-cgi -n`). With `error_log` unset,
  messages go to the SAPI error logger (php.net: e.g. Apache's error log, or stderr in
  the CLI), which is often nobody's dashboard. Name a destination, then
  ship it to the log pipeline and alert on it ([sota-observability](../../sota-observability/SKILL.md)). A log that is written and
  never read is not a control. `ignore_repeated_errors` defaults to Off; leave it Off, because
  deduplicating hides the rate of an attack that repeats one error.
- **The rest of the surface.** `enable_dl` defaults to On (read on 8.5.9); `dl()` only works in
  the CLI, embed and command-line CGI SAPIs (php.net `dl`), so this closes the CLI and worker
  side. `variables_order` defaults to `EGPCS`; `GPCS` stops populating `$_ENV` (checked on 8.5.9), so environment
  secrets do not sit in a superglobal that a debug dump prints (`getenv()` still works).
  `include_path`, `extension_dir` and `doc_root` belong beside `open_basedir`: set them to
  explicit, root-owned paths so an include or extension load cannot resolve somewhere the app
  user can write. `file_uploads = Off` removes multipart parsing from an app that takes no
  files; one that does gets its own `upload_tmp_dir` ([`rules/03`](03-files-deserialization-ssrf.md) §1).
- `allow_webdav_methods` is not a PHP directive now: `ini_get()` returns `false` for it on
  8.5.9. Older checklists still list it. Do not set it, and do not count its absence as a gap.
- **PHP 8.5: `disable_classes` is removed, `max_memory_limit` is new** (php-src PHP-8.5
  UPGRADING). `ini_get('disable_classes')` returns `false` on 8.5.9, so a hardening profile that
  relied on it silently stops restricting anything after the upgrade; move that intent to
  `disable_functions` or code review. `max_memory_limit` is startup-only and caps every later
  `memory_limit`, including a runtime `ini_set()`: measured on 8.5.9 with `max_memory_limit=256M`,
  `ini_set('memory_limit', '-1')` warned and left `256M`. Set it in the pool or `php.ini` so a
  code path cannot lift its own memory cap (default `-1`, no cap).
- OWASP: PHP Configuration cheat sheet.

- `disable_functions` is defense in depth against webshells/RCE pivots — build
  the list from what the app *doesn't* use, and keep CLI workers on a separate
  ini if they need more.
- Run PHP-FPM as a dedicated non-root user; app files not writable by that
  user (a writable webroot turns any file-write bug into RCE); secrets in env/
  secret manager, not in webroot files (`.env` must be denied by the webserver
  — better, outside the docroot entirely).
- Uncaught exceptions must map to a generic 500 page; the chain goes to logs
  only ([`rules/01`](01-language-baseline.md) §5).
- **Per-request resource caps** are the outer DoS guard: `memory_limit`,
  `max_execution_time`, `max_input_vars`, `post_max_size`, `upload_max_filesize`. **The CPU
  limit is not a wall-clock limit.** php.net `set_time_limit`: time spent outside the script,
  such as system calls, stream operations and database queries, is not counted, except on
  Windows. Measured on 8.5.9, macOS and Linux: `sleep(3)` completed under
  `max_execution_time=1`, while a 3-second busy loop was killed. So a request-controlled
  `sleep()`/`usleep()` duration (Psalm's `TaintedSleep`) or a slow upstream holds an FPM
  worker for as long as it likes. The wall-clock bound is the pool's
  `request_terminate_timeout`, which defaults to `0` (off) (php.net FPM configuration). Set it,
  and clamp any duration taken from input.

## 5a. Secrets that reach output: stack-trace arguments and `phpinfo()`

A stack trace records **every argument** of every frame, and logs keep it.

```php
function connect(string $dsn, string $user, #[\SensitiveParameter] string $password): PDO
```

- Measured on 8.5.9 with `zend.exception_ignore_args=0`: `getTraceAsString()` printed
  `login2('bob', 'hunter2')`. With `#[\SensitiveParameter]` (8.2+) the same frame printed
  `Object(SensitiveParameterValue)`. Mark every password, key and token parameter.
- **The attribute protects the trace, not the object.** Measured on 8.5.9: `print_r`, `var_dump`,
  `var_export` and `serialize` all printed a **private** `$password`, and only `json_encode` hid it.
  Hold a secret in a class with `__debugInfo`, `jsonSerialize` and `__toString` returning
  `'[REDACTED]'`, a `__serialize` that throws, and one named reader. That redacts the first three
  of those and JSON, but **`var_export` ignores `__debugInfo`** and still printed the value, as did
  an `(array)` cast: never `var_export` an object, or log one cast to an array.
- `zend.exception_ignore_args = On` drops arguments from traces entirely. Its **built-in default
  is Off** and only `php.ini-production` sets it On, along with
  `zend.exception_string_param_max_len = 0`.
- **The official PHP container image loads no `php.ini`.** Measured: `php --ini` reports
  `Loaded Configuration File: (none)`, and there `zend.exception_ignore_args` and
  `display_errors` read `0` and `1`. So neither §5's settings nor these apply until a deploy
  step copies `php.ini-production` or sets them. Check the effective values, never the file.
- `phpinfo()` prints the whole environment. Measured: a value set only in an environment
  variable appeared in its output, and the environment is where §5 tells you to keep secrets. It
  belongs on no reachable route: add it to `disable_functions` in production. A framework debug
  page is the same class ([`sota-code-security` rules/07](../../sota-code-security/rules/07-data-exposure.md) §6).

## 5b. Debug mode and the development server

The framework's debug switch outranks `display_errors`: its error page renders the trace and the
configuration itself. The defaults point the wrong way for anyone who copies the dev setup.

- **Laravel:** `config/app.php` reads `'debug' => (bool) env('APP_DEBUG', false)`, but the
  skeleton's `.env.example`, which the installer copies to `.env`, ships `APP_ENV=local` and
  `APP_DEBUG=true`. The docs: *"If the variable is set to `true` in production, you risk exposing
  sensitive configuration values to your application's end users."* Worse, the debug error page
  is itself code: Ignition (`facade/ignition` before 1.16.14, 2.4.2 and 2.5.2 on its three
  lines, per the Packagist advisory) with debug on gave unauthenticated remote code
  execution, CVE-2021-3129, in CISA KEV. Debug on in production is the precondition, not a
  leak to be weighed.
- **Symfony:** with no `APP_ENV`, the Runtime component assumes `dev`, and `APP_DEBUG` defaults
  to on for every environment not listed in `prod_envs` (default `['prod']`) (read in
  `SymfonyRuntime.php`, 8.0 branch). So `APP_ENV=staging` runs with debug on. The docs: *"the web
  profiler must **never** be enabled in production"*; keep `symfony/web-profiler-bundle` and
  similar debug bundles in `require-dev`, so `composer install --no-dev` removes them.
- **The built-in server is not a production server.** `php -S`, and `php artisan serve`, which
  runs it, is single-threaded, and php.net says it *"should not be used on a public network"*.
  A container `CMD` that runs either is a finding. Serve through PHP-FPM or an application server.
- **Assert it at boot.** Fail startup when the environment says production and debug is on (e.g.
  `if ($env === 'prod' && $debug) { throw new LogicException('debug in production'); }` in the
  front controller or a service provider), and check the running app with a request that
  forces an error: the body must be the generic page, never a trace.

OWASP: Error Handling cheat sheet, Secure Headers Project; ASVS 5.0 V13.4.

## 5c. Web server to PHP-FPM: only the front controller executes

Which files PHP runs is decided by the web server and the FPM pool, not by the app. Each
setting below has an exploited CVE behind it.

- **The docroot is `public/` (the framework's equivalent), holding the front controller and
  static assets only.** `vendor/`, `.env`, `composer.*`, `storage/` and the source tree sit beside
  it. CVE-2017-9841 (CISA KEV): PHPUnit's `src/Util/PHP/eval-stdin.php` (before 4.8.28, and 5.x
  before 5.6.3) ran a POST body as PHP, and NVD records it exploited through an exposed
  `/vendor` folder. `--no-dev` removes PHPUnit, not the class: every vendor file with top-level
  code is an endpoint once `vendor/` is reachable.
- **FPM `security.limit_extensions = .php`.** The built-in default is `.php .phar` (php-src
  `sapi/fpm/fpm/fpm_conf.c`; measured with `php-fpm -tt` on 8.5.9), so a default pool also runs
  an uploaded `.phar`. This is the FPM-side refusal of `avatar.jpg`, whatever the server forwards.
- **`cgi.fix_pathinfo = 0`.** It defaults to `1` (measured under `php-cgi -n` and `php-fpm -n -i`
  on 8.5.9), where PHP walks a path such as `/uploads/a.jpg/x.php` back to the file that exists,
  `a.jpg`, and runs it. Only an app that routes on `PATH_INFO` needs `1`; it then depends on
  `limit_extensions` and the existence check below.
- **nginx forwards only files that exist, ideally only the front controller.**
  `try_files $uri /index.php$is_args$args;` in `location /`, and `fastcgi_pass` only in
  `location = /index.php`; a generic `location ~ \.php$` needs `try_files $uri =404;` before
  `fastcgi_pass`. CVE-2019-11043 (CISA KEV; PHP 7.1–7.3 before 7.1.33, 7.2.24, 7.3.11): with
  `fastcgi_split_path_info ^(.+?\.php)(/.*)$;`, `fastcgi_param PATH_INFO $fastcgi_path_info;` and
  no existence check, a newline in the URL emptied `PATH_INFO` and overflowed an FPM buffer into
  RCE. The researcher's precondition list names `try_files $uri =404` as the easiest fix. The
  patch closes that bug; the existence check keeps the next one unreachable.
- Apache: `DocumentRoot` at `public/`, the PHP handler bound by `<FilesMatch "\.php$">` rather
  than `AddHandler` (which also matches `x.php.jpg`), and no handler in upload directories.

## 6. Security headers

Set centrally (middleware or webserver), not per-page:

- `Content-Security-Policy` — nonce/hash-based `script-src`, `object-src
  'none'`, `frame-ancestors` (replaces `X-Frame-Options`); start
  `Content-Security-Policy-Report-Only`.
- `Strict-Transport-Security: max-age=31536000; includeSubDomains` once HTTPS
  is universal; cookies also `__Host-` prefixed where possible.
- `X-Content-Type-Options: nosniff`, `Referrer-Policy:
  strict-origin-when-cross-origin`, restrictive `Permissions-Policy`.
- CORS: explicit origin allowlist; `Access-Control-Allow-Origin: *` with
  credentials is invalid anyway — reflecting arbitrary Origins with
  credentials is the real-world HIGH.

## Audit checklist

Run from repo root; verify each hit manually.

- [ ] **Does an object property hold a secret as a plain string (§5a)? MEDIUM, HIGH when the object
      reaches `print_r`, `var_dump`, `var_export`, `serialize` or an error page**:
      `grep -rniE '((readonly|static)[[:space:]]+)?(public|protected|private|var)([[:space:]]+(readonly|static))*([[:space:]]+[?]?(string|mixed)([|]null)?)?[[:space:]]+[$][a-z0-9_]*(pass(word|wd|phrase)?|pwd|secret|token|api_?key|private_?key|credential|auth_?key|signing_?key)' --include='*.php' . | grep -viE '(:[0-9]+:([[:space:]]*([*]|//|#)))|(:[0-9]+:.*([$][a-z0-9_]*(pass(word|wd|phrase)?|pwd|secret|token|api_?key|private_?key|credential|auth_?key|signing_?key)[a-z0-9_]*_(is|equals|not|less|greater|in|ends|begins|bitwise|contains|between)[a-z]*))|(:[0-9]+:.*([$][a-z0-9_]*(pass(word|wd|phrase)?|pwd|secret|token|api_?key|private_?key|credential|auth_?key|signing_?key)[a-z0-9_]*(length|len|expir[a-z]*|date|history[0-9]*|hash|hashed|url|uri|id|name|type|field|file|path)[[:space:]]*[;=]))|(:[0-9]+:.*([$](_?(md5|sha[0-9]*|hashed?)[a-z0-9_]*(pass(word|wd|phrase)?|pwd|secret|token|api_?key|private_?key|credential|auth_?key|signing_?key))))|(:[0-9]+:.*([$]pass(cookies|thru|through|ive)))'`
      — read each hit: `#[\SensitiveParameter]` on a promoted property protects the trace only.
      Comments, generated query-filter properties (`$Password_IsLike`) and names ending in a length,
      date, expiry, history, hash, id or path are filtered out.
- [ ] **Session config — effective values, not file greps alone** (§1) —
      `php -r 'foreach (["use_strict_mode","use_only_cookies","cookie_secure","cookie_httponly","cookie_samesite"] as $k) echo "session.$k=", ini_get("session.$k"), PHP_EOL;'`
      ; `grep --null -rl 'password_verify' --include='*.php' src/ | xargs -0 -r grep -L 'session_regenerate_id'` (lists files that call `password_verify` but never regenerate the ID: HIGH);
      `grep -rnE 'session_id\s*\(\s*\$' --include='*.php' src/` (attacker-settable ID)
- [ ] **Session ini overrides (§1) — MEDIUM (HIGH for `use_trans_sid` on)** — each hit sets
      URL IDs, auto-start, the default name or a shared temp dir:
      `grep -rniE 'session\.(use_trans_sid[]"]?[[:space:]]*[[:space:]=][[:space:]]*"?(1|on)|use_cookies[]"]?[[:space:]]*[[:space:]=][[:space:]]*"?(0|off)|auto_start[]"]?[[:space:]]*[[:space:]=][[:space:]]*"?(1|on)|name[]"]?[[:space:]]*[[:space:]=][[:space:]]*"?PHPSESSID|save_path[]"]?[[:space:]]*[[:space:]=][[:space:]]*"?(/tmp|/var/tmp))' --include='*.ini' --include='*.conf' --include='.htaccess' --include='.user.ini' .`
      ; no hit is not a pass — read the effective values: `php -r 'foreach (["use_cookies","use_trans_sid","auto_start","name","save_path"] as $k) echo "session.$k=", ini_get("session.$k"), PHP_EOL;'`
- [ ] **Session tunables deprecated in 8.4 (§1) — LOW on 8.4+, MEDIUM for `use_only_cookies`
      off on any version** —
      `grep -rniE '^[^;#]*session\.(sid_length|sid_bits_per_character|referer_check|trans_sid_(tags|hosts))|^[^;#]*session\.use_only_cookies[]"]?[[:space:]]*[[:space:]=][[:space:]]*"?(0|off)' --include='*.ini' --include='*.conf' --include='.htaccess' --include='.user.ini' .`
      ; on the production image, any startup deprecation it prints is a finding:
      `php -d display_startup_errors=1 -d error_reporting=-1 -r '' 2>&1 | grep 'PHP Startup'`
- [ ] **App-set cookies (§1a)** — each hit lacks SameSite; the positional form cannot set it, so
      rewrite it to the options array with `secure`, `httponly` and `samesite` (a multi-line
      options array also shows up here: read it):
      `grep -rnE 'set(raw)?cookie[[:space:]]*\(' --include='*.php' src/ | grep -viE '^[^:]+:[0-9]+:.*(samesite)'`
- [ ] **Password handling** —
      `grep -rnE '\b(md5|sha1|crypt)\s*\(' --include='*.php' src/ | grep -iE 'pass|pwd'` ;
      `grep -rn 'password_hash' --include='*.php' src/` (lists every use of the recommended API; each
      hit is read, not a finding) ;
      `grep --null -rl 'password_verify' --include='*.php' src/ | xargs -0 -r grep -L 'password_needs_rehash'` (lists files that verify passwords but never rehash: MEDIUM (stuck costs)) ;
      `grep -rnE 'PASSWORD_(DEFAULT|BCRYPT)' --include='*.php' src/` (bcrypt, §2: confirm the
      input is rejected above 72 bytes by `strlen`, else MEDIUM)
- [ ] **Weak randomness / timing-unsafe compares — HIGH where security-relevant** —
      `grep -rnE '\b(rand|mt_rand|uniqid|str_shuffle|array_rand)\s*\(' --include='*.php' src/` ;
      `grep -rnE '(===?)\s*\$.*(token|signature|hmac|hash)' -i --include='*.php' src/` ;
      `grep -rn 'hash_equals' --include='*.php' src/` (lists every constant-time compare; each hit is
      read, not a finding) ;
      `grep -rn 'base_convert' --include='*.php' src/` (on a token, key or ID = HIGH, §3)
- [ ] **Crypto** (§3) — `grep -rn 'mcrypt' --include='*.php' src/` (removed 7.2 — abandoned code);
      `grep -rnE "openssl_encrypt\([^)]*(cbc|ecb)" -i --include='*.php' src/` ;
      `grep -rn 'sodium_crypto' --include='*.php' src/` (lists every sodium call, the recommended
      primitive; each hit is read, not a finding)
- [ ] **Framework application key committed or hard-coded (§3) — CRITICAL for a production
      value** — a key in a tracked env file (`.example`, `.dist`, `.dev` and `.test` skipped):
      `git ls-files | grep -E '(^|/)\.env(\.[^/]*)?$' | grep -vE '\.(example|dist|dev|test)$' | while IFS= read -r f; do grep -nHE '^[[:space:]]*(APP_KEY|APP_SECRET)[[:space:]]*=[[:space:]]*[^[:space:]#]' "$f"; done`
      ; a literal in config or an image:
      `grep -rnE ''"'"'key'"'"'[[:space:]]*=>[[:space:]]*'"'"'base64:|^[[:space:]]*secret:[[:space:]]*["'"'"']?[^%"'"'"'[:space:]]|(ENV|ARG)[[:space:]]+APP_(KEY|SECRET)[[:space:]=]+[^[:space:]$]' --include='*.php' --include='*.yaml' --include='*.yml' --include='Dockerfile*' .`
      . A hit that was ever pushed is a leaked key: rotate it, do not just delete the line. Then
      check that boot fails when the key is empty in the deployed environment
- [ ] **Laravel decrypt that unserializes (§3) — HIGH where the payload is request-derived** —
      `grep -rnE '(^|[^_A-Za-z])decrypt[[:space:]]*\(|\$serialize[[:space:]]*=[[:space:]]*true' --include='*.php' --exclude-dir=vendor .`
      (a `decrypt(` with no second argument `false` unserializes; `decryptString(` is not matched)
- [ ] **CSRF — token verified centrally? exclusions? (§4; CWE-352) — HIGH on a state change** —
      `grep -rqiE 'csrf' --include='*.php' src/ || echo "src/: NO CSRF TOKEN HANDLING FOUND"` ;
      `grep -rnE -A5 'protected[[:space:]]+\$except' app/ | grep -E "['\"][^'\"]+['\"]"` (e.g. Laravel: prints the routes listed in a non-empty `$except`, each one exempt from CSRF) ;
      `grep -rniE "Route::get[[:space:]]*\([[:space:]]*['\"][^'\"]*(delete|remove|destroy|update|logout)" --include='*.php' --exclude-dir=vendor .`
      (a GET route that mutates state is a CSRF hole through `<img src>`)
- [ ] **ini hardening + headers (§5, §6) — MEDIUM for a missing header, HIGH for a reflected
      Origin with credentials** —
      `php -r 'foreach (["display_errors","expose_php","allow_url_include","allow_url_fopen","open_basedir","disable_functions"] as $k) echo "$k=", ini_get($k), PHP_EOL;'`
      ;
      `curl -sI https://target/ | grep -iE 'content-security|strict-transport|x-content-type|referrer-policy|permissions-policy|x-powered-by'`
      ; `grep -rnE 'Access-Control-Allow-Origin[^;]*HTTP_ORIGIN' --include='*.php' --exclude-dir=vendor .`
      (the request's Origin echoed back: HIGH when credentials are allowed)
- [ ] **Error and attack-surface directives (§5; CWE-200) — MEDIUM (`display_errors` on in production
      per the severity guide)** — each hit turns on HTML errors, `dl()`, repeat suppression or
      error display, or keeps `E` in `variables_order`:
      `grep -rniE '^[^;#]*(html_errors|enable_dl|ignore_repeated_errors|display_errors)[]"]?[[:space:]]*[[:space:]=][[:space:]]*"?(1|on)|^[^;#]*variables_order[]"]?[[:space:]]*[[:space:]=][[:space:]]*"?[GPCS]*E' --include='*.ini' --include='*.conf' --include='.htaccess' --include='.user.ini' .`
      ; then the effective values, on the production image and SAPI (the CLI forces
      `html_errors` off): `php -r 'foreach (["error_reporting","html_errors","error_log","ignore_repeated_errors","enable_dl","variables_order","file_uploads","upload_tmp_dir","include_path","extension_dir","doc_root"] as $k) echo "$k=", ini_get($k), PHP_EOL;'`
      . An empty `error_log`, or one nothing ships and alerts on = MEDIUM
- [ ] **Resource caps, and a wall-clock bound (§5)** — `request_terminate_timeout` unset or `0`
      on a web pool = MEDIUM; a request-derived sleep duration = MEDIUM:
      `php -r 'foreach (["memory_limit","max_execution_time","max_input_vars","post_max_size","upload_max_filesize"] as $k) echo "$k=", ini_get($k), PHP_EOL;'`
      ; `php-fpm -tt 2>&1 | grep 'request_terminate_timeout ='` (the effective value per pool;
      the binary may carry a version suffix; measured default `0s`) ;
      `grep -rnE '(u|time_nano)?sleep[[:space:]]*\([^;]*\$' --include='*.php' src/`
- [ ] **Secrets reaching traces or `phpinfo()` (§5a; CWE-200)** — run on the production image, not a dev
      box: `php --ini | grep 'Loaded Configuration'` ;
      `php -r 'foreach (["zend.exception_ignore_args","zend.exception_string_param_max_len","display_errors"] as $k) echo "$k=", ini_get($k), PHP_EOL;'`
      ; `grep -rnE 'phpinfo[[:space:]]*\(' --include='*.php' .` ;
      `grep -rniE 'function[^(]*\([^)]*\$(pass(word)?|secret|token|api_?key|credentials?)' --include='*.php' src/ | grep -vE '^[^:]+:[0-9]+:.*(SensitiveParameter)'`
      (one-line signatures only: a signature split across lines, as PER-CS formats long ones,
      needs reading)

- [ ] **Debug mode or the development server in production (§5b) — HIGH** — `APP_DEBUG` on,
      a dev `APP_ENV`, or `php -S` / `artisan serve` in a deploy file:
      `grep -rnE 'APP_DEBUG.?[=:][[:space:]]*.?(true|1)([^0-9A-Za-z]|$)|APP_ENV.?[=:][[:space:]]*.?(dev|local)([^A-Za-z]|$)|php[0-9.]*.?,?[[:space:]]*.?-S[[:space:]"]|artisan.?,?[[:space:]]*.?serve' --include='.env*' --include='Dockerfile*' --include='*.yml' --include='*.yaml' --include='Procfile' .`
      . Values injected by the platform are not in the repo: read the running process's
      environment, and force an error on the live app to confirm the generic page
- [ ] **Ignition in the lock (§5b) — CRITICAL if a vulnerable version is paired with debug on**
      — `grep -A1 '"name": "facade/ignition"' composer.lock | grep -E '"version": "v?(1\.([0-9]|1[0-5])\.|1\.16\.([0-9]|1[0-3])"|2\.[0-3]\.|2\.4\.[01]"|2\.5\.[01]")'` (CVE-2021-3129 affects versions
      below 1.16.14, 2.0.0–2.4.1 and 2.5.0–2.5.1; `composer audit --locked` also reports it)
- [ ] **8.5 memory cap and a removed directive (§5)** — `disable_classes` still set = MEDIUM on
      8.5+ (it no longer restricts anything); no `max_memory_limit` on 8.5+ = LOW:
      `grep -rnE '^[^;#]*disable_classes[[:space:]]*=' --include='*.ini' --include='*.conf' .` ;
      `php -r 'var_dump(ini_get("max_memory_limit"));'` (`-1` = no cap). Only the grep finds
      `disable_classes`: measured on 8.5.9, `ini_get()` returns `false` even when `php.ini` sets it
- [ ] **FPM pool user and a webroot it cannot write (§5) — HIGH** — repo-shipped pools:
      `printf 'root_pool_lines=%s\n' "$(grep -rnE '^[[:space:]]*(user|group)[[:space:]]*=[[:space:]]*root([[:space:]]|$)' --include='*.conf' . | wc -l | tr -d ' ')"` (nonzero = HIGH); on the image,
      `php-fpm -tt 2>&1 | grep -E '[[:space:]](user|group) = '` per pool (prints `user = www-data`
      on the official image), no two pools sharing a user, and `find <app-root> -writable` run as
      the pool user listing only the cache, upload and session directories
- [ ] **Web server / FPM handoff (§5c) — HIGH, CRITICAL when `vendor/` is web-reachable** —
      `vendor/` under a docroot: `find . \( -path '*/public/vendor' -o -path '*/web/vendor' -o -path '*/htdocs/vendor' -o -path '*/public_html/vendor' \) -type d -prune -print`
      ; a docroot that is not a `public/` or `web/` directory (read each hit):
      `grep -rnE '^[[:space:]]*(root|DocumentRoot)[[:space:]]' --include='*.conf' --include='*.conf.template' --include='nginx*' . | grep -vE '/(public|web)/?[";[:space:]]*$'`
      ; FPM extensions other than `.php`:
      `grep -rnE '^[[:space:]]*security\.limit_extensions[[:space:]]*=.*\.(phar|pht|phtml|php[0-9]|html?|jpe?g|png|gif)' --include='*.conf' .`
      ; `cgi.fix_pathinfo` on: `grep -rniE '^[^;#]*cgi\.fix_pathinfo[[:space:]]*=[[:space:]]*"?(1|on)' --include='*.ini' --include='*.conf' .`
      ; nginx config that forwards to FPM with no existence check:
      `grep -rlE 'fastcgi_pass' --include='*.conf' --include='*.conf.template' --include='nginx*' . | while IFS= read -r f; do grep -qE 'try_files|-f[[:space:]]+\$' "$f"; case $? in 0) ;; 1) echo "FASTCGI WITH NO EXISTENCE CHECK: $f" ;; *) echo "SWEEP FAILED: $f" ;; esac; done`
      . No hit is not a pass: read the effective values on the image,
      `php-fpm -tt 2>&1 | grep 'security.limit_extensions'` (default `.php .phar`) and
      `php-fpm -i | grep cgi.fix_pathinfo`, and request `https://target/vendor/autoload.php`
      and `/composer.json` (anything but 403/404 is the finding)

Severity guide: fixation (no strict mode + no regeneration) HIGH; md5/sha1
passwords HIGH; predictable tokens HIGH; missing CSRF on state change HIGH;
`display_errors=On` in prod MEDIUM (HIGH if traces confirmed reaching users);
missing CSP/headers MEDIUM; an auth-bearing `setcookie()` without `secure`/`httponly` HIGH;
`base_convert` on a token HIGH; reachable `phpinfo()` HIGH; `zend.exception_ignore_args` off
with unmarked secret parameters MEDIUM; a committed or hard-coded production application key
CRITICAL, an empty key with no boot-time check MEDIUM; `vendor/` under the docroot CRITICAL;
`security.limit_extensions` beyond `.php`, `cgi.fix_pathinfo=1` or an nginx FPM block with no
existence check HIGH; bcrypt with no 72-byte cap MEDIUM.
