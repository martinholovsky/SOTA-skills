# Skill and hook edits waiting for approval (ROADMAP item 109)

Written 2026-12-22 by an unattended session. Edits under `skills/` and to hooks are the
operator's to approve, so each is recorded here with its evidence and ready wording. **When an edit
lands, delete its section here and mark its ledger row resolved in the same change**; when none is
left, delete this file and close item 109.

"Room" is how many lines the file has left under the 500-line cap (2026-12-22).

## 1. The NIST clock is out of date — `sota-code-security` rules/24 §1 (room: 397)

**Do this one first: the shipped text is wrong.** It quotes the initial public draft of NIST IR 8547.
The final was published in October 2026
([PDF](https://nvlpubs.nist.gov/nistpubs/ir/2026/NIST.IR.8547.pdf), sha256 `3049cdfdd7c20417`), and
its Tables 2 and 4 give every strength of ECDSA, EdDSA, RSA, DH and ECDH one schedule: deprecated
after 2030, disallowed after 2035. The draft's separate treatment of 112-bit strengths is gone.

Replace the bullet "**The clock.**" with:

```text
- **The clock.** NIST IR 8547 (final, October 2026) deprecates every quantum-vulnerable RSA, ECDSA,
  EdDSA, DH and ECDH strength after 2030, P-256 and P-384 included, and disallows them under NIST
  standards after 2035. Deprecated means still allowed, with a risk the data owner must accept.
  US federal high value assets and high impact systems move sooner (EO 14412, OMB M-26-15):
  post-quantum key establishment by 2030-12-31, signatures by 2031-12-31. NIST said in December
  2026 that a "more aggressive" timeline will follow, so read the current one before writing a
  date into a plan. US national security systems have earlier dates: [`sota-security-compliance` rules/02](../../sota-security-compliance/rules/02-nist-800-53-171-cmmc-fedramp.md) §6.
```

`sota-jvm` rules/04 cites this bullet for RSA-2048 "after 2030"; that stays true. The CHANGELOG entry
for 1.69.4 states the draft view and is dated, so supersede it in the new entry.

## 2. A delimiter inside the pattern edits the wrong place — `sota-code-security` rules/12 §1 (room: 1)

The rule lists `s|…|…|` against a pattern containing `|` under "the substitution matched nothing".
Reproduced 2026-12-22: with `\|` in the pattern, perl 5.34.1, BSD `sed -E` and GNU `sed -E` 4.9 all
read it as alternation, rewrote **line 1** of the test file and exited 0. perl left the target line
untouched; both seds also mangled it. Plain `sed` (BRE) and perl's `s{…}{…}` edited the right line.
The rule's first fix, asserting the pattern is present, passes here.

In that bullet, replace "a `sed` delimiter colliding with a character in the pattern (`s|…|…|` against
a pattern containing `|`), an edit tool that no-ops." with:

```text
an edit tool that no-ops. **Or it matched somewhere else**: under `s|…|…|`, perl and `sed -E` read
`\|` as alternation, rewrite the first place either half matches, and exit 0. Read the diff.
```

And one bullet in `sota-shell-scripting` rules/05 §3b (room: 82):

```text
- **Pick a delimiter that is in neither the pattern nor the replacement** (`s{…}{…}` in perl, `s#…#…#`).
  An escaped delimiter does not save you: `\|` under `s|…|…|` is alternation in perl and in `sed -E`
  (BSD and GNU, reproduced 2026-12-22), so the edit lands on another line at exit 0. Afterwards,
  read `git diff` and check that only the lines you meant have changed.
```

## 3. An in-source exception cannot lower a `forbid` — `sota-rust` rules/07 §1 (room: 0) and SKILL.md

Reproduced on rustc 1.97.1 and 1.100.1: `#[expect(deprecated, reason = …)]` builds alone and under
`-D deprecated`, and fails with E0453 under `-F deprecated`. The library covers only the reverse case.
rules/07 is at 500 lines, so extend the "`deny`, never `forbid`" bullet inside its existing lines:

```text
The reverse also fails: `#[expect]` and `#[allow]` cannot lower a lint a wrapper sets with `-F` (a checker, `RUSTFLAGS`), which `Cargo.toml` does not show (E0453). Find how the gating build sets the lint before annotating.
```

In SKILL.md's parenthesis, after "which fails once the exception is stale": `, and cannot lower a lint
the gating build forbids`.

## 4. Landlock ABI v10 to v12 have shipped — `sota-sandboxing` rules/02 R4.1 (room: 105)

`landlock_abi_version` in `security/landlock/syscalls.c` is 10 at tag v7.2, 11 at v7.3 and 12 at v7.4
(released 2026-12-20). What each adds is from the kernel's Landlock page, "Previous limitations".
Replace "mainline (as of 2026-09-26) adds v10 (…) and v11 (…)" with:

```text
ABI v10 (kernel 7.2) adds UDP bind/connect-send and quiet rule logging; v11 (7.3) adds
`LANDLOCK_RESTRICT_SELF_NO_NEW_PRIVS`; v12 (7.4) adds capability and namespace restrictions
```

## 5. A check mode can skip the verifier — `sota-code-security` rules/14 §4 (room: 1)

Reported from an Ansible project: a post-reboot `--check` run was green because the comparison was a
`command` task, which check mode skips, and an `assert` gated on "not check mode". **Not reproduced
here** (no Ansible on this machine). Reproduce it in a container before landing. Room is one line, so
this needs a trim or a line-neutral merge into §4.

```text
**A check, dry-run or plan mode can skip the verifier itself.** Count the verifier's executions in that run's log before quoting its green; Ansible's `display_skipped_hosts = false` hides the skip.
```

## 6. "Different" and "did not run" share a branch — `sota-testing` rules/09 (room: 30)

Reproduced in bash and zsh: with no `cmp` on PATH, `cmp -s a b || fail` takes the failure branch (rc
127), and `! cmp -s a b && ok` passes silently.

```text
- **An assertion on a tool's failure must tell "different" from "did not run".** `cmp`, `diff` and
  `grep` exit 1 for a difference or no match, 2 or more for an error, and 127 when missing;
  `|| fail` and `! cmd` treat all of them alike. Branch on the status you mean, or compare hashes.
```

## 7. A wrapper that redirects its own stdin drops the pipe — `sota-shell-scripting` rules/05 (room: 82)

Reproduced in bash and zsh: `printf CONTENT | w tee out`, where `w` runs its command with `<pw`, wrote
0 bytes at exit 0; the control without the redirect wrote 8.

```text
- **A function that redirects its own stdin (`<file`, `sudo -S <pw`) replaces whatever is piped into
  it.** The data is dropped and the command exits 0. Pass it through a file or a second descriptor.
```

## 8. Census a stateful module by its caller's sandbox — `sota-code-security` rules/14 §6 (room: 1)

Reported, **not reproduced here** (it needs polkit under systemd): `pam_faillock` inside a unit with
`ProtectSystem=strict` could not open a tally under `/var/lib`, so the right password was refused.
rules/14 §6 censuses callers by principal only. Two sentences there, and in `sota-sandboxing`
rules/02 beside `ProtectSystem=strict`: "a unit that loads modules with their own state (PAM, NSS)
needs that state's path in `ReadWritePaths=`".

## 9. Smaller additions

- **`sota-shell-scripting` rules/08 §3** (room: 218). Reproduced on cargo 1.97.1: `cargo new` run in a
  folder inside a workspace added the new crate to the workspace's tracked `Cargo.toml`, and `-q`
  hid the notice. Text: "A scaffolding command run inside a project may edit the project: `cargo new`
  inside a workspace adds the crate to the tracked `Cargo.toml`. Create fixtures outside the repository."
- **`sota-testing` rules/01 §1.2** (room: 247). One reported case: "A value passed to another process
  (an argument, an option, an environment variable) is wiring: test it with one run in which the real
  child receives it, not by testing how your code builds it."
- **`sota-devsecops` rules/09 §2b** (room: 63). One reported case: "When the repository wraps the
  compiler in its own checker, that checker is the gate: run it on the smallest case its CI uses, not
  on a reconstruction of its flags."
- **`sota-shell-scripting` rules/06 §2f** (room: 0, so extend a line): BSD `sed` with `\b` in a
  substitution changes nothing and exits 0 (reproduced), so the failure is an edit that did not happen.
- **`sota-performance` rules/06** (room: 239): speculation rules (prefetch and prerender), now that
  Safari 27.3 ships them (MDN browser-compat-data; released 2026-12-14). Needs its own research pass;
  no wording is proposed.

## 10. Hook: refuse `\b`, `\<`, `\>` in a BSD `sed` substitution — `scripts/zsh-equals-hook.py`

`--check` on `sed -i '' 's/\b_dir/dir/' f` reports clean. A new check needs a replay over local
transcripts with no false refusals first, as the hook's earlier checks had (ledger, 2026-10-27).
