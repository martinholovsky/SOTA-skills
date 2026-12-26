# 03 — Idioms, Pitfalls, Exceptions & Logging

The bugs Python invites, and the idioms that prevent them. Most items here are mechanical to
audit (grep/ruff patterns at the end) and mechanical to fix.

## 1. Mutable default arguments (B006)

Defaults are evaluated **once at definition**. Every call shares the same object.

```python
# Bad — every caller without `tags` shares one list
def create(name: str, tags: list[str] = []) -> Item: ...

# Good
def create(name: str, tags: list[str] | None = None) -> Item:
    tags = [] if tags is None else tags
```

Also applies to `{}`, `set()`, `datetime.now()` (frozen at import time!), and any class
instance default. `dataclass` fields: use `field(default_factory=list)` — Python raises for
bare mutable defaults in dataclasses but not for arbitrary mutable objects.

## 2. Late-binding closures (B023)

Loop variables are looked up when the closure **runs**, not when it's created:

```python
# Bad — all callbacks see the final value of `name`
callbacks = [lambda: greet(name) for name in names]

# Good — bind at definition time
callbacks = [lambda name=name: greet(name) for name in names]
# Better — functools.partial states intent
callbacks = [partial(greet, name) for name in names]
```

Hits hardest with callbacks registered in loops (Qt signals, asyncio callbacks, pytest
parametrization done by hand).

## 3. Comprehensions vs loops

- Comprehension when it fits on 1–2 lines and produces a collection. Loop when there are side
  effects, multiple accumulators, or nested conditionals — a 4-line comprehension with three
  `if`s is worse than a loop.
- **Generator expressions** when the consumer is an aggregator or you iterate once:
  `sum(x.price for x in items)` — no intermediate list.
- Never a comprehension for side effects: `[db.save(x) for x in items]` allocates a list of
  `None`s and hides intent. Use a `for` loop.
- `dict`/`set` comprehensions over `dict(zip(...))` gymnastics. Know
  `{k: f(v) for k, v in d.items()}`.

## 4. Context managers for every resource

Anything with acquire/release semantics goes through `with`: files, locks, connections,
transactions, subprocesses, tempfiles, sockets.

```python
# Bad — leaks on exception, ResourceWarning under -X dev
f = open(path); data = f.read(); f.close()

# Good
with open(path) as f:
    data = f.read()

# Own resources: contextmanager for simple cases
@contextmanager
def acquired(lock: Lock) -> Iterator[None]:
    lock.acquire()
    try:
        yield
    finally:
        lock.release()

# Dynamic numbers of resources
with ExitStack() as stack:
    files = [stack.enter_context(open(p)) for p in paths]
```

Run tests with `python -X dev` occasionally — `ResourceWarning` surfaces unclosed handles.

## 5. pathlib over os.path / string surgery

```python
# Bad
out = os.path.join(os.path.dirname(__file__), "..", "data", name + ".json")

# Good
out = (Path(__file__).parent.parent / "data" / f"{name}.json").resolve()
data = out.read_text(encoding="utf-8")
```

`Path.read_text/write_text/read_bytes`, `.glob`, `.mkdir(parents=True, exist_ok=True)`,
`.with_suffix`, `.relative_to`. Always pass `encoding="utf-8"` to text I/O while your floor is
below 3.15 — before that the default is the locale encoding (cp1252 on many Windows hosts), so
the same file reads differently per machine. UTF-8 mode is on by default from 3.15 (PEP 686;
`sys.flags.utf8_mode` read 1 on 3.15.0b4 and 0 on 3.14.6, measured 2026-09-25), and an
explicit `encoding=` stays correct on every version. **`sys.stdin` and `sys.stdout` have the same
default and no `encoding=` to pass**: a filter, hook or stdio server calls `.reconfigure(encoding="utf-8")`
on **both** before the first read or `print`, or uses `sys.stdin.buffer` and `sys.stdout.buffer` (measured 2026-12-23: 8 of 8
such scripts failed on `→` under cp1252, and passed after). Security note: `Path` does NOT prevent
traversal; see [rules/05](05-security.md) §4.

## 6. EAFP vs LBYL

*(audited in [`sota-async-concurrency` rules/02](../../sota-async-concurrency/rules/02-correctness.md): its check-then-act sweep;
the dict double lookup is ruff SIM401, in this file's ruff item)*

Default to EAFP — ask forgiveness — because LBYL check-then-act races:

```python
# Bad — TOCTOU: file can vanish between check and open
if os.path.exists(path):
    with open(path) as f: ...

# Good
try:
    with open(path) as f: ...
except FileNotFoundError:
    handle_missing()
```

Same for `dict` access (`try/KeyError` or `.get` with a real default, not `if k in d` then
`d[k]` twice), and for any filesystem/network/shared-state precondition. LBYL is fine for pure
in-memory validation of caller arguments where no race exists and the check reads better.

## 7. Dataclass patterns

```python
@dataclass(frozen=True, slots=True)
class Money:
    amount: Decimal
    currency: str

    def __post_init__(self) -> None:
        if self.amount.as_tuple().exponent < -2:
            raise ValueError("sub-cent amount")
```

- `frozen=True` by default: hashable, safe as dict keys, no aliasing surprises.
- `slots=True`: ~40–60% memory reduction, faster attribute access, typo'd attributes raise.
  Skip only when you need `__dict__` (dynamic attrs, some mixin patterns, `cached_property`
  needs `__dict__` — use `slots=True` + a manual cache or drop slots there).
- `kw_only=True` for >3 fields or any boolean field — positional booleans are unreadable.
- `field(default_factory=...)` for mutable defaults; `field(repr=False)` for secrets so they
  don't hit logs (pydantic: `SecretStr`). **Neither hides the value in a pydantic
  `ValidationError`.** Measured on pydantic 2.14.3, a `SecretStr` field failing `min_length` printed
  `input_value='hunter2'`. `ConfigDict(hide_input_in_errors=True)` cleans `str(e)` and `repr(e)` only,
  and only when set on the **outermost** model validated (a parent without it printed a nested
  model's secret); `e.errors()` and `e.json()` still carried the value until called with
  `include_input=False`. Anything that serialises errors (an API response, an error tracker) must
  use that form: FastAPI's default 422 body echoed the password (0.162.5) — [rules/07](07-frameworks-testing.md) §1.

## 8. Enums

```python
class Status(StrEnum):          # 3.11+: members ARE str — JSON/DB-friendly
    OPEN = "open"
    CLOSED = "closed"
```

- `StrEnum`/`IntEnum` when values serialize; plain `Enum` + `auto()` when values are opaque.
- Compare by identity (`status is Status.OPEN`); never compare enum to raw string except at
  parse boundaries (`Status(raw)` — which also validates and raises `ValueError`).
- `Flag` for bitmask sets instead of int constants.
- Magic strings appearing ≥3 times with branching logic → that's an enum.

## 9. itertools / functools — use the stdlib, don't reimplement

Know cold: `itertools.chain`, `batched` (3.12), `pairwise`, `groupby` (input must be sorted by
the same key — classic bug), `islice`, `product`, `takewhile`;
`functools.cache`/`lru_cache` (caveats in [rules/06](06-performance.md)), `cached_property`, `partial`, `reduce`
(sparingly), `singledispatch` for type-based dispatch without isinstance ladders;
`collections.Counter`, `defaultdict`, `deque` (O(1) popleft — never `list.pop(0)` in a loop).
Hand-rolled chunking/flattening/windowing functions in a utils.py are an audit smell: replace
with itertools and delete.

## 10. Exception design

**Catch narrowly, raise precisely, never silence.**

```python
# Bad — swallows KeyboardInterrupt/SystemExit, hides every bug
try:
    process(item)
except:               # bare
    pass

# Bad — Exception + pass is barely better
except Exception:
    pass

# Good
try:
    process(item)
except (ValidationError, IOError) as e:
    logger.warning("skipping %s: %s", item.id, e)
```

Rules:
- **Never bare `except:`** (E722). `except Exception` is the widest acceptable catch and only
  at top-level boundaries (request handler, worker loop, CLI main) — and it must log with
  traceback (`logger.exception(...)`) and usually re-raise or convert.
- Define a small exception hierarchy per package: `class AppError(Exception)` root, callers
  catch your types, not `Exception`.
- **Chain on translation:** `raise StorageError("save failed") from e` — preserves the cause;
  `from None` only when deliberately hiding (rare). Bare re-wrap without `from` loses the
  trail (ruff B904).
- **No exceptions as cross-layer control flow.** Inside one function/module, `StopIteration`-
  style signaling is idiomatic; raising `NotFoundError` from the DB layer and catching it in
  the HTTP layer is fine *if it's a declared domain exception*. What's banned: using generic
  exceptions to implement branching across layers ("raise ValueError to mean retry"), and
  try/except spanning 50 lines where you can't tell which statement is expected to fail —
  keep `try` bodies minimal.
- `else:` clause on try when code should run only if no exception — keeps the `try` body tight.
- **Exception groups (3.11+):** `TaskGroup` and concurrent code raise `ExceptionGroup`; handle
  with `except*`:
  ```python
  try:
      async with asyncio.TaskGroup() as tg: ...
  except* httpx.HTTPError as eg:
      for e in eg.exceptions: logger.error("fetch failed: %s", e)
  ```
  Code that catches `Exception` around a TaskGroup and inspects nothing loses errors.
- **What no `except` reaches: bound depth and size before the work, not after.**
  `RecursionError` and `MemoryError` are `Exception` subclasses, so a top-level handler does
  catch them, once the CPU and memory are already spent. Three failures run no handler at
  all: a crash inside a C extension or `ctypes` call (SIGSEGV), the kernel or a container
  limit killing the process for memory (SIGKILL cannot be caught, signal(3)), and on CPython
  ≤ 3.11 C-level recursion after `sys.setrecursionlimit` was raised. Measured: a
  10⁶-deep list through `repr()` with the limit raised exited 139 (SIGSEGV) on 3.11.15 and
  raised a catchable `RecursionError` on 3.12.13 and 3.14.8, which have their own C-stack
  guard. Rules: never raise `sys.setrecursionlimit` on a request path; cap the body size
  before `json.loads` (n levels of nesting cost only 2n bytes); bound the depth of any
  recursive walk over parsed data yourself. `json.loads` has no depth parameter, and the
  depth it accepts depends on the version: measured, 3.12.13 and 3.13.13 rejected 10,000
  levels, 3.14.8 accepted 100,000 and rejected 200,000 (its C-stack guard, not
  `sys.getrecursionlimit()`). So a 3.14 parse can hand a 100,000-deep tree to your own
  recursive code.

## 11. Logging done right

```python
logger = logging.getLogger(__name__)        # module level, never the root logger

# Bad — f-string formats even when DEBUG is off; breaks aggregation grouping
logger.debug(f"user {user_id} fetched {n} rows")

# Good — lazy %-formatting; args interpolated only if the record is emitted
logger.debug("user %s fetched %d rows", user_id, n)

# Errors with traceback
except StorageError:
    logger.exception("save failed for order %s", order_id)   # includes stack automatically
```

- **No f-strings/`.format()`/`+` in log calls** (ruff `G` rules): wasted CPU at high-volume
  call sites, and every message becomes unique — log aggregators can't group them, and
  user-controlled values get interpolated even when not logged (injection surface).
- Libraries: never call `basicConfig()`, never add handlers — configure logging only in the
  application entry point (`logging.config.dictConfig`). A library that configures logging
  hijacks the host app.
- Structured logging for services: `structlog` or stdlib + JSON formatter; bind context
  (request id, user id) once, not per call. Put variable data in fields, not in the message.
- `logger.exception` only inside `except` blocks; `logger.error(..., exc_info=True)` is the
  equivalent elsewhere.
- Never log secrets/tokens/PII — pair with `field(repr=False)` and dedicated redaction.
- No `print()` in library/server code (ruff T20). CLIs print to stdout for *output*, log to
  stderr for *diagnostics*.

## 12. Small-but-deadly grab bag

- `is`/`is not` only for `None`, `True`, `False`, sentinels, enums — never for strings/ints
  (interning makes it *sometimes* work, which is worse).
- Returning `-1`/`0`/`""` to mean "absent" instead of `None`: type-checks, survives a
  truthiness check, and flips ordering comparisons. Producer shape and the three
  detectors in [rules/02](02-typing-correctness.md) §2a.
- Naive datetimes: always `datetime.now(tz=timezone.utc)`; `utcnow()` is deprecated and naive
  (ruff DTZ).
- **Ansible and Jinja run these semantics outside `.py` files**, where no linter looks. Measured
  2026-11-21 on ansible-core 2.21.6 (field report): `now(utc=true)` is a *naive* UTC datetime and
  `.timestamp()` reads a naive value as local time, so `now(utc=true).timestamp()` was off by the
  UTC offset (−3599 s against `date +%s` at UTC+1; `now().timestamp()` within 1 s). In a `when:`
  or `that:` expression a Jinja string literal turns `'\b'` into U+0008 (`'\s'`, `'\w'` stay two
  characters), so an inline regex `(?!Post\b)` became another pattern and the guard failed a
  correct config. Inside a `{{ }}` template value Ansible kept it two characters, but plain
  jinja2 3.1.6 turns it into U+0008 there too, so outside Ansible assume both. Pass a regex in
  through a variable, and compare epochs from an aware or a local datetime.
- `zip(a, b, strict=True)` (3.10+) when silent truncation would hide a length-mismatch bug.
- Shadowing builtins (`list`, `id`, `type`, `input`) — rename (ruff A).
- String building in loops: collect + `"".join(parts)` (perf details [rules/06](06-performance.md)).
- `round()` is banker's rounding; money math uses `Decimal` with explicit quantize.
- **Non-finite numbers from input.** `float()` accepts `"nan"`, `"inf"`, `"Infinity"` in any
  case and with surrounding whitespace; `Decimal("NaN")`/`Decimal("Infinity")` parse too, and
  `json.loads` accepts bare `NaN`/`Infinity`/`-Infinity` by default. Every float comparison
  with NaN is `False`, so `if x < lo or x > hi: raise` lets NaN through (measured, 3.14).
  After parsing, reject with `math.isfinite(x)` / `d.is_finite()`; pass `json.loads(...,
  parse_constant=<raising fn>)` and `json.dumps(..., allow_nan=False)`.
- **Division and the extremes.** `/`, `//`, `%` by zero raise `ZeroDivisionError` for int
  *and* float; `Decimal` raises `DivisionByZero`/`InvalidOperation` under the default traps
  — guard the divisor so the error is a 4xx, not a 500. `int` never overflows (`MIN // -1`
  and `-MIN` are exact), so the risks move: `int(float("inf"))` raises `OverflowError`,
  `1e308 * 10` silently becomes `inf`, `timedelta(seconds=huge)` raises, and a float-built
  unit conversion (`int(secs * 1e9)`) loses precision — do it in `int` or `Decimal`.
  Fixed-width values reappear at C boundaries: numpy `int64` arrays wrap silently on
  add/negate (even under `np.errstate(over="raise")`, which only traps scalars), and
  `struct.pack("<q", ...)`/DB `BIGINT` reject out-of-range — range-check before them.
  (OWASP: Go-SCP general coding practices; SCSVS arithmetic.)
- Don't mutate a list/dict while iterating it — iterate a copy or build a new one.

## 13. Public API surface — what you are promising

Everything above is about code that works. This is about code other people import, where the
cost of a change is paid by someone who cannot see your reasoning. The shared design rules
live in [`sota-architecture`](../../sota-architecture/SKILL.md); what follows is the Python-specific mechanism.

**`__all__` controls exactly one thing, and it is not privacy.** It is the name list for
`from mod import *`, and it is what documentation tooling reads as the public surface. It
does **not** stop anyone importing `mod._helper`, and it does not affect `dir()`. Define it
in every module that is part of a package's public API; a module without it has no stated
surface, so every name in it is arguably public — including your imports, which is the usual
accident (`from .internal import Session` re-exports `Session` from your module).

**A leading underscore is a convention with one enforced exception.** `_name` promises
nothing to the interpreter — it is a signal to readers and a default filter in tooling. Only
`__name` inside a class body is mechanically different, and that is name mangling to
`_Class__name`, which exists to avoid subclass collisions and not to prevent access. Do not
describe either as private in a docstring; describe the support promise instead.

```python
# GOOD — the surface is stated, and re-exported names are deliberate
__all__ = ["Client", "ClientError"]

from ._transport import Session     # NOT in __all__, but still importable as mod.Session
```

**Keyword-only parameters are an API decision, not a style one.** A positional parameter is a
promise about *order* that you can never change; a keyword-only one is a promise about a
*name*. Put `*` before anything optional, anything boolean, and anything you might reorder —
which in practice is most options.

```python
# BAD  — retry and timeout are now positionally frozen forever
def fetch(url, timeout, retry): ...

# GOOD — order is free to change; call sites read at the point of use
def fetch(url, *, timeout: float = 5.0, retry: int = 3): ...
```

A boolean positional argument is the special case worth calling out: `render(doc, True)` is
unreadable at the call site and unchangeable at the definition.

**`__slots__` is a public commitment, and the direction matters.** It removes the per-instance
`__dict__`, so consumers can no longer set arbitrary attributes on your objects. **Adding it
to a released class is a breaking change; removing it is not.** Subclasses need their own
`__slots__` or they regain a `__dict__` and the saving is gone, and `__weakref__` must be
listed explicitly if anything takes weak references. Use it for high-cardinality value
objects, not for everything.

**Deprecate with a decorator, not a docstring.** `warnings.deprecated` (**Python 3.13+**,
PEP 702 — Final) warns at runtime *and* makes type checkers flag call sites, which is the half
a docstring cannot do. Below 3.13 the same decorator is in `typing_extensions`. Emit
`DeprecationWarning` and keep the old name working for at least one minor release; a
deprecation that removes in the same release is a break with extra steps.

```python
from warnings import deprecated          # 3.13+; typing_extensions.deprecated before that

@deprecated("Use Client.fetch() instead; removed in 3.0")
def get(url: str) -> Response: ...
```

**`DeprecationWarning` is hidden by default** outside `__main__`, so the warning your users
need is the one they will not see. Make your test suite fail on **every** warning —
`filterwarnings = ["error", "ignore:<message>:<Category>"]` in pytest config, each `ignore`
scoped to one third-party message with a comment saying why. Scoping the error to a category
(`error::DeprecationWarning`) misses library warnings that subclass `UserWarning`. Measured
2026-10-12: pydantic-settings 2.15's `IncompleteFieldDefinitionWarning` (a settings field "may
fail to correctly resolve its value") is a `UserWarning`, and a blanket `error` turned it into
33 failing tests where it had sat unread in a container log (field-reported).

## Audit checklist

- [ ] **Text I/O without an explicit encoding (§5, below a 3.15 floor) — MEDIUM** —
      `grep -rnE '(open|read_text|write_text)\(' --include="*.py" src/ | grep -vE '^[^:]+:[0-9]+:.*(encoding=)' | grep -vE "['\"](rb|wb|ab|r\+b|w\+b)['\"]"`
      (each hit reads or writes text in the locale encoding: cp1252 on many Windows hosts) ;
      `grep -rnE 'sys\.stdin([^.[:alnum:]_]|\.read|$)' --include="*.py" src/`
      (piped input in the same encoding, unless the file reconfigures `sys.stdin`)
- [ ] **Ruff covers most of this file — run first (§3: C4)** —
      `uvx ruff check --select B006,B008,B023,B904,E722,BLE,G,T20,DTZ,PTH,SIM,A,C4 --statistics .` ;
      `grep -rnE '^[[:space:]]*\[[^]=]+ for [^]]+\][[:space:]]*$' --include='*.py' --exclude-dir=.venv .`
      (a comprehension run for its side effects: use a `for` loop [LOW]; ruff B018 does not flag it, measured)
- [ ] **Bare/broad excepts [HIGH if swallowing, MEDIUM otherwise]** (§10) —
      `grep -rnE 'except:([[:space:]]|$)' --include="*.py" src/` ;
      `grep -rn -A1 "except Exception" --include="*.py" src/ | grep -B1 "pass$"`
- [ ] **Exception chaining lost** (§10) — `uvx ruff check --select B904 .` (raise-without-from in
      except)
- [ ] **Depth and size unbounded before parse or recursion (§10) [HIGH where a request body
      reaches it; MEDIUM otherwise]** —
      `grep -rnE 'setrecursionlimit\(' --include='*.py' src/` (raised: a C-stack crash on
      ≤ 3.11, deeper recursion before the error on any version) ;
      `grep -rnE 'json\.loads?\(' --include='*.py' src/` (lists every JSON parse; each hit is
      read, not a finding: for each request-reachable call, find the body-size cap before it,
      and a depth bound in any recursive walk after it)
- [ ] **Mutable defaults (§1) & late binding (§2)** — `uvx ruff check --select B006,B008,B023,RUF008,RUF009 .`
      (B008: a call such as `datetime.now()` evaluated once as a default; RUF008/RUF009: a mutable
      or call default on a dataclass field)
- [ ] **Logging** (§11) —
      `grep -rn 'logger\.\(debug\|info\|warning\|error\)(f"' --include="*.py" src/` (f-strings
      in logs [LOW-MED]);
      `grep -rn "basicConfig" --include="*.py" src/ | grep -v "main\|__main__\|cli"` (library
      configuring logging [MEDIUM]);
      `grep -rn "print(" --include="*.py" src/ | grep -v "cli\|__main__\|test"` (stray prints
      [LOW])
- [ ] **Secrets reaching logs (§11) [HIGH]** —
      `grep -rniE '(log|logger|logging)\.(debug|info|warning|error|exception|critical|log)\([^)]*(passw|secret|token|api_?key|credential)' --include="*.py" src/`
      (read the arguments: a credential passed to the call is the finding, while message
      text that only *names* one, such as "password reset for %s", also matches) ;
      `grep -rniE '^[[:space:]]+[a-z_]*(passw|pwd|secret|token|api_?key|private_?key|credential|passphrase|signing_?key)[a-z_]*[[:space:]]*:[[:space:]]*(str|bytes|Optional\[str\]|Annotated\[str|"str"|str[[:space:]]*\|[[:space:]]*None)([^[:alnum:]_]|$)' --include='*.py' src/ | grep -v 'repr=False' | grep -viE '(:[0-9]+:.*(,[[:space:]]*(#.*)?$))|(:[0-9]+:([[:space:]]+[a-z_]*(passw|pwd|secret|token|api_?key|private_?key|credential|passphrase|signing_?key)[a-z_]*_(type|kind|env|var|alphabet|hash|hashed|digest|url|uri|endpoint|id|ids|name|names|path|file|dir|count|len|length|limit|ttl|expiry|expires|expires_at|header|prefix|field|scope|scopes|format|regex|pattern)[[:space:]]*:))'`
      (a class field typed plain `str`: a dataclass `repr` prints it — measured,
      `Creds(user='bob', password='hunter2')` — so use `field(repr=False)` or `SecretStr`;
      line-based, so a `field(` split over lines reads as a hit; a parameter on its own line of a
      multi-line signature (it ends in `,`) and a name ending `_type`, `_env`, `_hash`, `_url`, `_id`,
      `_path` or the like are filtered out, while an annotated local such as `token: str = params[…]`
      still matches) ;
      `grep --null -rlE 'SecretStr' --include="*.py" src/ | xargs -0 -r grep -L 'hide_input_in_errors'`
      (a pydantic model file with a `SecretStr` and no `hide_input_in_errors`: its validation
      errors print the value, §7)
- [ ] **Resource handling (§4)** — `grep -rn "= open(" --include="*.py" src/ | grep -vE '^[^:]+:[0-9]+:.*(with )'`
      (unmanaged file handles [MEDIUM]); `grep -rn "\.close()" --include="*.py" src/ | head`
      (manual close → with-able?) ; `grep -rnE '\.acquire\(\)' --include='*.py' --exclude-dir=.venv .`
      (a lock taken by hand, not `with lock:` [MEDIUM])
- [ ] **Ansible/Jinja templates and playbooks** (§12): no `now(utc=true)` fed to `.timestamp()`
      or compared with an epoch, and no backslash regex written inline in a `when:`/`that:`
      expression (it arrives through a variable) [MEDIUM]
- [ ] **datetime & os.path modernization** (§5, §12) — `uvx ruff check --select DTZ,PTH --statistics .` ;
      `grep -rn "utcnow()" --include="*.py" src/` (naive UTC [MEDIUM])
- [ ] **Identity misuse & list.pop(0)** (§12, §9) —
      `grep -rn 'is "" \|is "\| is [0-9]' --include="*.py" src/` ;
      `grep -rn "\.pop(0)" --include="*.py" src/` (O(n) dequeue [perf])
- [ ] **groupby without sort; hand-rolled itertools (§9) (manual review)** — `grep -rn "groupby(" --include="*.py" src/ | grep -vE '^[^:]+:[0-9]+:.*(sorted\()'` ;
      `grep -rnE 'def [a-z_]*(chunk|batch|flatten|window|pairwise)[a-z_]*\(' --include='*.py' --exclude-dir=.venv .`
      (a utils helper that itertools/`batched`/`pairwise` replaces [LOW])
- [ ] **Dataclasses that are not frozen and slotted (§7) [LOW]** —
      `grep -rnE '^[[:space:]]*@(dataclasses\.)?dataclass' --include='*.py' --exclude-dir=.venv . | grep -vE '^[^:]+:[0-9]+:.*(frozen=True.*slots=True|slots=True.*frozen=True)'`
      (each opt-out needs a reason, such as `cached_property` needing `__dict__`) ; a boolean field, or
      more than three fields, without `kw_only=True` is a read of the class
- [ ] **Magic strings and enums compared to raw strings (§8) [LOW]** —
      `grep -rnE '\.(value|name)[[:space:]]*(==|!=)[[:space:]]*["'"'"']' --include='*.py' --exclude-dir=.venv .`
      (compare members by identity past the parse boundary) ;
      `grep -rhoE '(==|!=)[[:space:]]*["'"'"'][A-Za-z_]+["'"'"']' --include='*.py' --exclude-dir=.venv . | sort | uniq -c | awk '$1>=3'`
      (a string branched on three or more times: an enum) ;
      `grep -rnE '^[A-Z_]+[[:space:]]*=[[:space:]]*1[[:space:]]*<<[[:space:]]*[0-9]+' --include='*.py' --exclude-dir=.venv .` (int
      bitmask constants: `Flag`)
- [ ] **--- Public API surface (§13) --- Package modules with no stated surface [MEDIUM for a
      library, INFO for an app]** —
      `grep -rL '__all__' --include='*.py' --exclude='__init__.py' --exclude-dir=tests src/`
      (each file listed is a module with no `__all__`)
- [ ] **Boolean/optional parameters frozen positionally — no `*` in the signature [MEDIUM]** (§13) —
      `grep -rnE 'def [a-z_]+\([^*)]*(flag|force|strict|verbose|dry_run)[^)]*\)' --include="*.py" src/`
- [ ] **Deprecation by docstring only — invisible to type checkers and to runtime [MEDIUM]** (§13) —
      `grep -rn -i 'deprecated' --include="*.py" src/ | grep -vE '^[^:]+:[0-9]+:.*(@deprecated)' | grep -v 'DeprecationWarning' | grep -vE 'import[^#]*deprecated'`
- [ ] **Does the suite fail on warnings? [MEDIUM if absent]** (§13) —
      `command grep -qE 'filterwarnings|-W ?error' pyproject.toml setup.cfg pytest.ini tox.ini || echo "suite does not fail on warnings"`;
      a category-scoped `error::DeprecationWarning` with no blanket `"error"` misses `UserWarning`s
- [ ] **__slots__ added to a class that subclasses something unslotted — no saving [INFO]** (§13) —
      `grep -rn -B3 '__slots__' --include="*.py" src/ | grep 'class .*('`
- [ ] **Money in binary floats (§12) — MEDIUM, HIGH in billing** —
      `grep -rnE 'Decimal\([[:space:]]*-?[0-9]+\.[0-9]' --include='*.py' src/` (built from a
      float literal: measured on 3.14, `Decimal(0.1)` is
      `0.1000000000000000055511151231257827021181583404541015625`; pass the string `'0.1'`) ;
      `grep -rniE '(price|amount|total|balance|cost|fee)[a-z_]*[[:space:]]*(:[[:space:]]*float|=[[:space:]]*float\()' --include='*.py' src/`
      (a money value typed or parsed as `float`)
- [ ] **NaN/Infinity accepted from input, divide-by-zero unguarded (§12) — MEDIUM, HIGH where
      the number is a limit, price or quota** —
      `grep --null -rlE '(float|Decimal)\([a-z_]' --include='*.py' src/ | xargs -0 -r grep -LE 'isfinite|is_finite'`
      (files parsing numbers with no finiteness check) ;
      `grep -rn 'json\.loads(' --include='*.py' src/ | grep -vE '^[^:]+:[0-9]+:.*(parse_constant)'`
      (JSON that accepts bare `NaN`) — then read each `/`, `//`, `%` on a caller value
