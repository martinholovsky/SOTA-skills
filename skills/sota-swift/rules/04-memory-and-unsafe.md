# 04 — Memory, resources and unsafe code

ARC, ownership of resources, and the places the compiler stops checking. Moved from the
former Swift-language file in [`sota-mobile`](../../sota-mobile/SKILL.md) (noncopyable types, ARC, unsafe interop) on
2026-10-07, plus strict memory safety.

## 1. Retain cycles: closures capturing `self`

- ARC frees an object when its last strong reference drops; **cycles never drop**. The canonical
  cycle: `self` stores a closure (handler, observer, long-lived `Task`) that captures `self`.

```swift
// BAD — self → task → closure → self
task = Task { while true { await self.tick(); try? await Task.sleep(for: .seconds(5)) } }
// GOOD
task = Task { [weak self] in
    while !Task.isCancelled {
        guard let self else { return }
        await self.tick()
        try? await Task.sleep(for: .seconds(5))
    }
}
```

- `weak` becomes `nil` when the target goes; `unowned` crashes if touched after deallocation —
  the Swift book: *"ARC never sets an unowned reference's value to `nil`."* Use `unowned` only
  when the closure structurally cannot outlive its target; `unowned(unsafe)` turns the crash into
  undefined behaviour and is an escape hatch ([rules/03](03-concurrency.md) §2).
- Cycle suspects: delegates not declared `weak`, notification/KVO tokens never removed,
  `Timer` retaining its target, stored cancellables capturing `self`.
- Verify empirically: a `deinit`-fires assertion in tests for controller-like objects; on a
  server, RSS per request under load ([rules/07](07-performance.md)).

## 2. Resource lifecycle and ownership

- Release resources deterministically with `defer` right after acquisition:
  `let h = try FileHandle(forReadingFrom: url); defer { try? h.close() }`. A file descriptor,
  socket or database connection released "when ARC gets to it" is a leak under load.
- **Noncopyable types** (`~Copyable`, SE-0390, Swift 5.9) make unique ownership a compile-time
  fact — two owners of a descriptor become a compile error instead of a double close. Pair with
  `borrowing`/`consuming` parameters; `consuming func close()` ends the caller's access.
- Connection pools and NIO channels have explicit shutdown (`try await client.shutdown()`);
  skipping it leaks threads and file descriptors in tests and on reload.

## 3. Unsafe pointers: the checking stops where you type `Unsafe`

- Pointers from `withUnsafePointer(to:)`, `withUnsafeBytes` and passing `&array` to C are valid
  **only inside that closure or call**; storing or returning them is undefined behaviour.
- `UnsafeBufferPointer` subscripts are not bounds-checked in release builds. Prefer **`Span`**
  (Swift 6.2) — bounds-checked, non-escapable, zero overhead — and `InlineArray` for fixed-size
  inline storage.
- `unsafeBitCast`, `assumingMemoryBound(to:)`, `withMemoryRebound`, `Unmanaged` assert facts the
  compiler cannot check; each needs a comment proving the layout or lifetime claim.
- C interop: document who frees (`deallocate` vs C `free`); add nullability annotations to C
  headers rather than sprinkling `!`.

## 4. Strict memory safety (opt-in, Swift 6.2)

- SE-0458: enable with `-strict-memory-safety`, or in SwiftPM
  `swiftSettings: [.strictMemorySafety()]`; diagnostics land in the `StrictMemorySafety` group.
  Each unsafe use is acknowledged with the `unsafe` expression keyword (`unsafe p.pointee`);
  `@unsafe` marks a *declaration* as unsafe and pushes the acknowledgement to its callers. The
  proposal is explicit about its limits: *"strict safety checking does not by itself make the code
  more memory-safe… making it easier to audit for unsafe behavior."*
- Turn it on for modules that parse attacker-controlled bytes (codecs, protocol parsers,
  crypto glue): it turns the unsafe surface into a reviewable list.
- **The diagnostics are warnings.** Measured on Swift 6.3.2: `swiftc -strict-memory-safety` on an
  unacknowledged pointer use prints the warning and exits 0. Add `-Werror StrictMemorySafety`
  (SE-0443) or warnings-as-errors and it exits 1. Without one of those in CI, the flag does not
  gate anything. Tests of this code run under the sanitizers ([rules/08](08-tooling-ci-testing.md) §4).

## Audit checklist

- [ ] Retain cycles (§1): escaping closures and long-lived `Task`s stored by `self` capture `[weak self]`; delegates are `weak`; `unowned`/`[unowned` (grep) only with structurally bounded lifetime; no `unowned(unsafe)` without justification; notification/KVO tokens are removed, and `Timer` targets and stored cancellables do not capture `self` strongly.
- [ ] Resource lifecycle (§2): every file handle, socket, connection pool and client is released on all paths — a `defer ` block right after acquisition, or explicit shutdown; unique resources use `~Copyable` or a single-owner wrapper.
- [ ] Unsafe surface (§3) is small, concentrated and comment-justified — grep `Unsafe(Mutable)?(Raw)?(Buffer)?Pointer|unsafeBitCast|assumingMemoryBound|withMemoryRebound|Unmanaged|withUnsafe`; no pointer escapes its closure or C call; C interop documents who frees (`deallocate` vs C `free`) and adds nullability annotations to C headers instead of `!`.
- [ ] Pointer escapes its closure (§3; CWE-416) (HIGH): `grep -rnE 'withUnsafe[A-Za-z]*(\([^)]*\))?[[:space:]]*\{[[:space:]]*(\$0(\.baseAddress!?)?|([a-z][A-Za-z0-9]*) in[[:space:]]+(return[[:space:]]+)?[a-z][A-Za-z0-9]*(\.baseAddress!?)?)[[:space:]]*\}' --include='*.swift' .` — each hit returns the pointer, and any use after the closure is a use after free.
- [ ] Length or offset decoded from input reaches an unsafe call (§3; CWE-120, CWE-122, CWE-125, CWE-787) (HIGH, CRITICAL when remote). Copies: `grep -rnE '(memcpy|memmove)\(.*,[[:space:]]*Int\([^)]*\)[[:space:]]*\)|(copyMemory|initialize|update)\(from:.*(byteCount|count):[[:space:]]*Int\(' --include='*.swift' .`. Reads: `grep -rnE '\.load(Unaligned)?\(fromByteOffset:[[:space:]]*Int\(|Unsafe(Raw)?BufferPointer\(start:.*count:[[:space:]]*Int\(|advanced\(by:[[:space:]]*Int\([^)]*\)\)\.(pointee|load)' --include='*.swift' .` — `Int(…)` around a fixed-width field is the sign of a decoded value: find the comparison with the buffer's length, or use `Span`.
- [ ] Modules parsing untrusted bytes (§3) use `Span`/`InlineArray`, or enable `.strictMemorySafety()` (SE-0458) and acknowledge each `unsafe` use.
- [ ] Strict memory safety gates (§4) (MEDIUM): a target with `strictMemorySafety` or `-strict-memory-safety` (grep `Package.swift` and CI) also builds with `-Werror StrictMemorySafety`, `-warnings-as-errors` or `.treatAllWarnings(as: .error)`; without that it exits 0 on every unacknowledged use.
- [ ] Leak checks are empirical (§1): `deinit`-fires tests for controller-like objects, RSS-under-load for servers.
