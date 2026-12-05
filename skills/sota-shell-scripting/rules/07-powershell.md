# 07 — PowerShell (`pwsh`) — CI steps, deploy scripts, entrypoints

Scope: this skill's premise is that shell hides in CI blocks, entrypoints and Makefile
recipes ([`rules/04`](04-ci-and-operational.md)). On a Windows runner — and increasingly on Linux ones — that shell is
PowerShell, and **none of `set -euo pipefail`, `${PIPESTATUS[0]}` or ShellCheck exists
there**. The failure classes are the same; the mechanisms are not. Read this together with
[`rules/01`](01-safety-baseline.md) §3 (the safety baseline it replaces) and [`rules/06`](06-ad-hoc-commands.md) (ad-hoc commands, where the
exit-status traps below bite hardest). A command sent over `ssh` to a Windows host runs in
**cmd.exe**, the default shell of Windows OpenSSH, unless it names `powershell` or `pwsh`; cmd's
own status trap is the last bullet of §2.

Two dialects, and they are different products: **PowerShell 7.x** (`pwsh`, cross-platform,
MIT-licensed, ships separately) and **Windows PowerShell 5.1** (`powershell.exe`, a Windows
OS component, frozen). Guidance below is for 7.x unless it says otherwise. Versions and
end-of-support dates are in §7 — check them before you pin.

## 1. There is no `set -euo pipefail`. Assemble the equivalent, and know what it misses

**Rule: a PowerShell script that matters opens with an explicit error posture, because the
defaults continue past errors.**

`$ErrorActionPreference` defaults to **`Continue`** — Microsoft's own table — and it
"[d]etermines how PowerShell responds to a non-terminating error, an error that doesn't stop
the cmdlet processing." So a failing cmdlet prints red text and the script carries on, which
is the `set -e`-less behaviour in [`rules/01`](01-safety-baseline.md) §3 with a more convincing error message.

```powershell
#!/usr/bin/env pwsh
Set-StrictMode -Version Latest        # undeclared variables & bad property refs become errors
$ErrorActionPreference = 'Stop'       # cmdlet errors terminate  (default: Continue)
$PSNativeCommandUseErrorActionPreference = $true   # native non-zero exits too (default: $false)
```

- **`$ErrorActionPreference` is wider than `-ErrorAction`.** The preference variable "applies
  to **both** non-terminating and statement-terminating errors", while the `-ErrorAction`
  parameter "only affects non-terminating errors". Setting one per-call is not the same
  control as setting the posture.
- **The line that is actually missing is the third one.** `$PSNativeCommandUseErrorActionPreference`
  defaults to **`$false`**: when it is `$true`, "native commands with non-zero exit codes issue
  errors according to `$ErrorActionPreference`." Left at the default, `$ErrorActionPreference =
  'Stop'` does **nothing** for `git`, `docker`, `kubectl`, `terraform`, `msbuild` or any other
  executable — a failed `git push` mid-script is invisible and the script runs on. This is the
  single highest-yield defect in PowerShell CI, and it looks fixed because the second line is
  present. (PowerShell 7.4 added control over how `stderr` writes are handled; 7.2 stopped
  redirected native errors reaching `$Error`.)
- **Deliberate non-zero exits exist**: `robocopy` uses exit codes as information. Scope the
  opt-out to the call rather than the script, as Microsoft's own example does — a scriptblock
  setting `$PSNativeCommandUseErrorActionPreference = $false`, then checking `$LASTEXITCODE`
  explicitly.
- **`try/catch` only catches *terminating* errors.** A non-terminating error under `Continue`
  never enters `catch`. Either set the posture above or pass `-ErrorAction Stop` on the call
  you are guarding; a `catch` around unguarded cmdlets is decoration.
- Audit: a `.ps1` under `ci/`, `deploy/` or a container entrypoint with no
  `$ErrorActionPreference` line = **High**; one that sets it but not
  `$PSNativeCommandUseErrorActionPreference` while calling native tools = **High** (the
  control is present and inert — [`sota-code-security` rules/10](../../sota-code-security/rules/10-silent-control-failure.md)).

## 2. Three ways to read "did that work", and they disagree

**Rule: name which status you are reading, and never read a status through a wrapper that
does not propagate it.** This is [`rules/06`](06-ad-hoc-commands.md)'s table for bash, re-derived: the mechanism
differs, the false green is identical.

| you read | it means | the trap |
|---|---|---|
| `$?` | execution status of the **last command**: `True` if it succeeded | set by `Write-Error` **but not for the function that called it** |
| `$LASTEXITCODE` | "the exit code of the last **native program or PowerShell script**" | unset if no native command has run yet; a stale value otherwise |
| `throw` / `catch` | a terminating error | never fires for a non-terminating one, nor for a native non-zero exit at the default preference |

- **`$?` does not climb out of a function.** Microsoft's documented example: a function that
  calls `Write-Error` shows `$?` as `False` *inside* the function and **`True`** on the next
  line outside it. "The `Write-Error` cmdlet always sets `$?` to **False** immediately after
  it's executed, but won't set `$?` to **False** for a function calling it" — use
  `$PSCmdlet.WriteError()` when the caller must see it. A wrapper function that validates
  input and `Write-Error`s on bad input therefore reports success to its caller.
- **For executables the two agree by construction**: `$?` "is set to **True** when
  `$LASTEXITCODE` is 0, and set to **False** when `$LASTEXITCODE` is any other value." So for
  native tools, read `$LASTEXITCODE` — it carries the number, and `$?` throws it away.
- **`$LASTEXITCODE` is not reset by a cmdlet.** Only a native command or a script's `exit`
  moves it, so a check after a cmdlet-only stretch reads whatever the last executable left
  there — the stale-status shape of [`rules/06`](06-ad-hoc-commands.md) §1.
- **A pipeline has no `PIPESTATUS`.** PowerShell pipelines pass objects, not exit codes; there
  is nothing to index. If you need the producer's status, do not pipe it — capture output and
  check `$LASTEXITCODE` on its own line, the same conclusion [`rules/01`](01-safety-baseline.md) §3 reaches for zsh.
- **On a Windows SSH line, cmd.exe runs first, and it reads `%ERRORLEVEL%` before the line runs.**
  `ssh host 'powershell -File x.ps1 & echo EXIT=%ERRORLEVEL%'` is a cmd line. cmd substitutes
  `%VAR%` when it reads the line, and `&` does not start a new read, so the label prints the status
  from *before* the line ran. The trailing `echo` then becomes the line's exit status, and ssh's:
  both channels read success under a failure. Reproduced 2026-11-29 on Windows 10.0.26100:
  `cmd /c exit 3 & echo EXIT=%ERRORLEVEL%` printed `EXIT=0` with ssh rc 0, while `cmd /c exit 3`
  alone gave rc 3 (field-reported the same week: `EXIT=0` printed under PowerShell's "argument to the
  -File parameter does not exist"). Microsoft's `cmd` page says only that `!VAR!` under `/v:on` is
  substituted "at run time". Put the command you are checking last on the line, so ssh carries its
  status (`echo before & cmd /c exit 3` gave rc 3), gate with `&&`, or read `!ERRORLEVEL!` under
  `cmd /v:on /c "…"`, which printed 3.
- Audit: `if ($?)` after anything other than the immediately preceding native command =
  **Medium**; a wrapper function whose only failure signal is `Write-Error` = **High**.

## 3. `pwsh -File` and `pwsh -Command` end differently

**Rule: know which invocation form your CI uses, because they derive the process exit code by
different rules.** From `about_Automatic_Variables`:

- Called with **`-File`**, `$LASTEXITCODE` is `1` "if the script terminated due to an
  exception", the value of `exit` if used, or `0` on success.
- Called with **`-Command`**, it is `1` "if the script terminated due to an exception **or if
  the result of the last command set `$?` to `$false`**", and `0` "if the script completed
  successfully and the result of the last command set `$?` to `$true`".

So under `-Command` the **last statement decides the verdict**. A step that ends with a
`Write-Host` summary, a cleanup call, or a log tail reports success no matter what failed
three lines earlier — the masked-exit-code defect of [`rules/06`](06-ad-hoc-commands.md), promoted to an entire CI
step. End such a script with an explicit `exit` you computed, never with a convenience call.

## 4. GitHub Actions: the built-in shell is safe, and opting out silently removes the safety

**Rule: use the bare `shell: pwsh` keyword, and treat any custom shell string as taking over
responsibility for fail-fast and exit propagation.**

For the built-in `pwsh` and `powershell` keywords, GitHub prepends `$ErrorActionPreference =
'stop'` to the script and appends `if ((Test-Path -LiteralPath variable:\LASTEXITCODE)) {
exit $LASTEXITCODE }`, so the step's status reflects the script's last exit code
([workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax)).
That is a good default and it is **not inherited** by a custom shell:

```yaml
- shell: pwsh                 # GOOD: fail-fast prepended, exit code appended
  run: ./deploy.ps1
- shell: pwsh -File {0}       # BAD: both the prepend and the append are gone
  run: ./deploy.ps1
```

- **The prepend does not cover native commands.** It sets `$ErrorActionPreference`, not
  `$PSNativeCommandUseErrorActionPreference` (§1), so a failing `terraform` or `docker` in the
  middle of a step still does not stop it. The appended `exit $LASTEXITCODE` rescues only the
  case where the failing executable was the **last** one to run.
- **The append is conditional on the variable existing** (`Test-Path variable:\LASTEXITCODE`).
  A step that runs no native command never sets it, so the append is a no-op and the step's
  status comes from pwsh itself.
- `shell: powershell` is **Windows PowerShell 5.1**, a different product with a different
  engine; and on a self-hosted Windows runner without PowerShell Core installed, `pwsh` falls
  back to it. Pin the dialect you tested (§7).
- Audit: a custom `shell:` string wrapping PowerShell with no explicit `exit` = **High** —
  this is [`sota-devsecops` rules/09](../../sota-devsecops/rules/09-gates-that-hold.md)'s "the gate's own exit code" question, one layer down.

## 5. Injection: `Invoke-Expression` is `eval`, and string-built commands are the same defect

**Rule: never interpolate untrusted input into a command string.** [`rules/03`](03-security.md) §1 in
PowerShell's vocabulary — the sinks differ, the class does not.

```powershell
# BAD — every one of these is eval
Invoke-Expression "Get-Item $userPath"
& ([scriptblock]::Create($fromRequest))
$cmd = "git checkout $branch"; Invoke-Expression $cmd

# GOOD — arguments stay arguments
Get-Item -LiteralPath $userPath
git checkout -- $branch
$params = @{ Path = $userPath; Recurse = $true }; Get-ChildItem @params   # splatting
```

- **`-LiteralPath` over `-Path`** wherever the value is not yours: `-Path` interprets `*`,
  `?` and `[ ]` as wildcards, so a filename containing them silently selects other files, or
  nothing. The quiet-wrong-set shape of [`rules/06`](06-ad-hoc-commands.md).
- **Splatting (`@params`) is the array-for-command-building rule** of [`rules/05`](05-constructs-and-cleanup.md): it keeps
  arguments as data instead of re-parsing a string.
- **Argument passing to native commands differs by platform**:
  `$PSNativeCommandArgumentPassing` defaults to `Windows` on Windows and `Standard`
  elsewhere, so the same script can pass arguments differently on a Windows runner and a
  Linux one. Test on the platform you deploy to.
- **Double quotes interpolate, single quotes do not** — `"$x"` and `"$($x.Prop)"` expand,
  `'$x'` is literal. A password or token in a double-quoted string headed for a command line
  is [`rules/03`](03-security.md) §2's argv-exposure defect.
- Audit: any `Invoke-Expression`/`iex` reachable from input = **Critical** if the input
  crosses a trust boundary; `-Path` with an externally supplied value = **Medium**.

## 6. Execution policy is not a security control

**Rule: never present `Set-ExecutionPolicy` as a defence, and never treat `-ExecutionPolicy
Bypass` in a pipeline as a finding on its own.** Microsoft is explicit: "The execution policy
isn't a security boundary, it's defense in depth. For example, users can easily bypass a
policy by typing the script contents at the command line when they can't run a script."

- **Enforcement is Windows-only.** On non-Windows "the default execution policy is
  **Unrestricted** and can't be changed"; `Get-ExecutionPolicy` returns `Unrestricted` but
  "the behavior really matches **Bypass**". A cross-platform script that reasons about policy
  is reasoning about nothing on two of its three platforms.
- The real controls are the ones this library already names: signing and provenance
  ([`sota-devsecops` rules/03](../../sota-devsecops/rules/03-dependencies.md)), least privilege for the account the script runs as
  ([`sota-sandboxing`](../../sota-sandboxing/SKILL.md)), and not fetching code at runtime ([`rules/03`](03-security.md) §5 on `curl|bash`, whose
  PowerShell form is `iwr ... | iex` and is the same defect).
- `Unblock-File` clears the mark-of-the-web; note that `curl.exe`, `Invoke-RestMethod` and
  `Invoke-WebRequest` "may not mark the files as coming from the Internet Zone"
  (about_Execution_Policies), so a download through them cannot be assumed marked — and
  RemoteSigned cannot be assumed to stop it.
- **Two hosts, two stores: the policy you read in one is not the other's.** A reliability trap,
  not a security one. Windows PowerShell 5.1 keeps the CurrentUser and LocalMachine policies in
  the registry (`HKCU:`/`HKLM:\Software\Microsoft\PowerShell\1\ShellIds\Microsoft.PowerShell`);
  PowerShell 7 keeps them in `powershell.config.json`, per user and in `$PSHOME`
  (about_Execution_Policies, the 5.1 and 7.5 pages). Group Policy is split the same way:
  PowerShell 7's *Turn on Script Execution* sits under **PowerShell Core** and follows the Windows
  PowerShell setting only when its *Use Windows PowerShell Policy setting* field is set, and "These
  PowerShell Core Administrative Templates don't include settings for Windows PowerShell"
  (about_Group_Policy_Settings). So on a managed machine `pwsh` can run a script that
  `powershell.exe -File` refuses with "running scripts is disabled on this system", while
  `Get-ExecutionPolicy -List` read in `pwsh` shows `RemoteSigned` (field-reported 2026-12-04 from a
  managed Windows machine; not reproduced here). Read the policy **in the host that will run the
  script**, and name that host in the command (`pwsh -NoProfile -File …`) instead of whatever
  `powershell` resolves to on PATH.
- Audit: a remediation that says "set the execution policy to RemoteSigned" and stops =
  **Info, and wrong** — record what actually gates execution. A setup or troubleshooting step
  that reads the policy in one host and runs the script in the other = **Low**.

## 7. Versions, and the EOL date beside each one

Operating principle 1: a version with no end-of-support date beside it has not been looked
up. From Microsoft's support-lifecycle page (checked 2026-09-14 — re-check before pinning,
because two of these fall inside two months):

| release | released | end of support | note |
|---|---|---|---|
| PowerShell 7.6 (LTS) | 18-Mar-2026 | **14-Nov-2028** | LTS, newest at the 2026-09-14 check; prefer the newest supported LTS for new work |
| PowerShell 7.5 | 23-Jan-2025 | **10-Nov-2026** | Stable (non-LTS) |
| PowerShell 7.4 (LTS) | 16-Nov-2023 | **10-Nov-2026** | previous LTS |
| Windows PowerShell 5.1 | Aug-2016 | tied to the **Windows** lifecycle | an OS component, not this product; no new features |

- **5.1 is not "old PowerShell", it is a different runtime** (.NET Framework, `Desktop`
  edition). Scripts that work under `pwsh` can fail under it, and `shell: powershell` in CI
  selects it. If you must support both, say so and test both.
- PowerShell 7.x support "follows the support lifecycle of .NET", so a PowerShell EOL is
  really the underlying .NET EOL — check both when a pin has to be justified.

## 8. Lint and format, because ShellCheck does not run here

**Rule: PowerShell gets its own analyser in CI, gating at the same severity as ShellCheck
does for bash ([`rules/03`](03-security.md) §7).** The analyser is
[PSScriptAnalyzer](https://github.com/PowerShell/PSScriptAnalyzer) (`Invoke-ScriptAnalyzer`),
with `Invoke-Formatter` as the `shfmt` analogue.

- Run it over the whole tree, fail the build on `Error` **and** `Warning` — the argument in
  [`rules/03`](03-security.md) §7 for not dismissing `style` applies unchanged: the low-severity rules are where
  the quoting and scoping defects are.
- Suppressions carry a reason and an owner, like every other ignore in this library
  ([`sota-devsecops` rules/03](../../sota-devsecops/rules/03-dependencies.md) §3.6).
- **Watch the analyser fail once before trusting a green run** — [`sota-code-security`
  rules/11](../../sota-code-security/rules/11-dead-path-diagnostics.md) §7. A misconfigured `-Path` that matches no `.ps1` reports zero findings and
  exits 0, which is the empty-denominator signature this repo gates on.

## 9. A script that reads stdin: test it the way its caller runs it

**Rule: a script whose input arrives on stdin (an agent hook, a git hook, a CI filter) is tested
as a separate process with a real stdin, never by piping into it inside a PowerShell session.**
"stdin isn't connected to the PowerShell pipeline for input" (about_Pipelines).

```powershell
# BAD — runs the script in THIS session; the string arrives as pipeline input ($input),
# not on stdin, so a hook that reads [Console]::In reads this session's console instead
'{"tool_input":{"command":"rm -rf /"}}' | .\hook.ps1

# GOOD — a new process, and pipeline input written to its stdin, as the caller does it
Get-Content -Raw .\payload.json | pwsh -NoProfile -File .\hook.ps1
$LASTEXITCODE                         # the status the caller reads (§3: -File)
```

- **The in-session test exercises a different input path from production.** A script file receives
  pipeline input through `$input` (about_Automatic_Variables), while a hook written for its real
  caller reads `[Console]::In`. The test then sees no payload, or waits on the console, and says
  nothing about the hook; field-reported 2026-12-04 while testing a Copilot CLI hook, where
  `cmd /c "type payload.json | powershell -File hook.ps1"` reached the script and the in-session pipe
  did not (not reproduced here).
- **`pwsh -File -` is not the fix.** With `-`, "commands are read from standard input"
  (about_Pwsh): the payload is executed as PowerShell, the injection shape of §5.
- Check what the caller checks: the new process's exit code and its stdout, one JSON object where
  the caller parses JSON.
- Audit: a hook or filter whose only test pipes into it in-session = **Medium** (it is untested on
  its real input path).

## Audit checklist

- [ ] Does every `.ps1` that runs in CI, deploy or an entrypoint set `$ErrorActionPreference`
      explicitly rather than inheriting `Continue`? (§1)
- [ ] Where native commands are called, is `$PSNativeCommandUseErrorActionPreference` set to
      `$true` — or is each call's `$LASTEXITCODE` checked on its own line? (Default `$false`
      makes an `ErrorActionPreference = 'Stop'` script silently tolerate a failed `git`.) (§1, §4)
- [ ] Is `Set-StrictMode -Version Latest` set, so a typo'd variable is an error and not `$null`? (§1)
- [ ] Does any `catch` guard a cmdlet that was never made terminating (no `-ErrorAction Stop`,
      no `Stop` preference)? (§1)
- [ ] Does a wrapper function signal failure only through `Write-Error`, which does not set
      `$?` for its caller? (§2)
- [ ] Is `$?` read anywhere other than immediately after the command it describes, or cmd's
      `%ERRORLEVEL%` read on the same line as that command (`a & echo %ERRORLEVEL%`)? (§2)
- [ ] Is `$LASTEXITCODE` read where no native command has necessarily run, so it is stale or
      unset? (§2)
- [ ] Under `pwsh -Command`, does the script end with a convenience call (logging, cleanup)
      whose `$?` becomes the process exit code? (§3)
- [ ] Does any GitHub Actions step use a **custom** `shell:` string for PowerShell, dropping
      the built-in prepend/append — and if so, does it exit explicitly? (§4)
- [ ] Any `Invoke-Expression`, `iex`, `[scriptblock]::Create()` or `iwr | iex` reachable from
      untrusted input? (§5)
- [ ] Is `-Path` used with externally supplied values where `-LiteralPath` is meant? (§5)
- [ ] Are command lines built by string concatenation rather than splatting, or does a double-quoted string carry a
      password or token onto a native command line (§5)?
- [ ] Is an execution policy cited anywhere as a security control, or a file fetched with `curl.exe`/`Invoke-WebRequest`/
      `Invoke-RestMethod` assumed to carry the mark-of-the-web (§6)?
- [ ] Where a script must run on Windows, is the policy read in the host that runs it, and is
      that host named (`pwsh` or `powershell.exe`) rather than left to PATH (§6)?
- [ ] Is the target dialect stated (7.x vs Windows PowerShell 5.1), and is each pinned version
      recorded with its end-of-support date? (§7)
- [ ] Does CI run PSScriptAnalyzer over the whole tree, gate on Warning and above, and has the
      gate been watched producing a finding rather than only a clean run? (§8)
- [ ] Is a script that reads stdin (a hook, a filter) tested as a separate process with a real
      stdin, rather than by piping into it inside a session or through `pwsh -File -`? (§9)
