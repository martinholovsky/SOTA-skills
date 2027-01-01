#!/usr/bin/env python3
"""action-rules-hook.py — a PreToolUse hook on Bash that keys on the ACTION a command takes.

Two field reports (2026-11-18, ADOPTION-LOG; ROADMAP 98) found the same miss: a step taken
through Bash reached no owning rules file. A release signed commits with an OpenPGP card and
never opened `sota-cli-ux` rules/03 §9 (one `Bad PIN`, two timeouts), and a CI redesign edited
pipeline templates through `python3 - <<EOF` scripts with `sota-devsecops` invoked and its
rules/09, 13 and 16 never opened. The code-rules hook sees Edit/Write only, and a description
or a router row only helps when routing fires; this fires on the command itself.

Ten classes, each acted on at most once per session (src_edit once per rules file and language):

  sign      a command that signs or unlocks with a person's key (`git commit -S`, `git tag -s`,
            a commit or annotated tag when `commit.gpgSign`/`tag.gpgSign` is set, `gpg --sign`,
            `ssh-keygen -Y sign`, `cosign sign --sk`, `ykman`, `fido2-token`, ...). REFUSED once,
            because each failed or timed-out attempt can spend one of the person's PIN tries and
            a note shown after the command would arrive too late: Claude Code places a
            PreToolUse `additionalContext` next to the tool RESULT (hooks reference, read
            2026-11-18). Issued again, the same command runs.
  registry  a push, copy or retag of an image (`docker push`, `crane tag`, `skopeo copy`, ...).
  ci_edit   a write to a CI definition or a container build file from the shell, including a
            path held in a variable the same command assigned (`f=…ci.yml && sed -i … "$f"`), a
            script in a heredoc that opens one for writing, or a heredoc that writes a CI object
            (`kind: Workflow`, `WorkflowTemplate`, a Tekton `PipelineRun`).
  scan      an image or filesystem vulnerability scan (`trivy image`, `grype`).
  src_edit  a write to a source file from the shell (`cat > x.go <<EOF`, `tee`, `sed -i`, a heredoc
            script that opens a quoted source path for writing). The code-rules hook keys on
            Edit/Write, so a source file written through Bash reached no rules file: a field report
            (2026-11-20, ADOPTION-LOG) counted 126 Bash writes of Go files against 20 Edit/Write in
            one session, and a fail-open defect in one of the 126. The command text (heredoc body
            included) goes to the code-rules hook's own `respond()` as a Write event, so the same
            triggers, language note and once-per-session state apply as for an Edit.
  gate_chain  a merge, push, rebase, pull, cherry-pick or apply (`gh pr merge` too) followed by a
            step that moves the checkout or sets work aside (`switch`, `checkout`, `stash`,
            `reset`, `clean`, `branch -D`, `worktree remove`) with only `;`, a newline or a pipe
            between them. REFUSED once. Field report 2026-11-21: `gh pr merge 42 --rebase 2>&1 |
            tail -2; git stash push … && git switch main && … git switch -c new` ran on after the
            merge failed and cut the branch from the wrong base; the always-loaded block already
            said to gate with `&&`, and it was in context.
  cmdline_kill  `pkill -f`/`--full`, or `kill` over `pgrep -f`, not limited by `-P`. REFUSED
            once: the pattern matches every shell whose arguments carry it, the issuing one
            included on Linux (field reports 2026-10-24 and 2026-11-21; rules/09 §5c).
  secret_read  a reader that prints content (cat, cut, grep, jq, sed, python -c, ...) given a
            secret-looking file: `.env*`, a private key, `credentials`, a service-account JSON,
            `.npmrc`/`.pypirc`/`.netrc`; templates (`.example`, `.sample`, ...) and `.pub` exempt, and
            a grep pattern or jq filter is not a file, nor is an output redirect's target (written,
            not printed; field report 2026-12-12, F1). REFUSED once: a field session's
            `cut -d= -f1` over a JSON key file printed a private key into the transcript
            (field report 2026-11-25, F1; sota-secrets-management rules/05 §8, rules/04 §7).
            Replayed 2026-11-26 over 521 transcripts (44,314 Bash calls): 88 calls in 15 sessions,
            every one naming a real secret-file type (a first draft matched 131 in 25, most of them
            grep patterns, jq filters and source files named *credentials*).

  prune     `podman`/`docker` `image|system|volume|container|builder|network prune` with no
            `--filter label=…`. REFUSED once: it deletes every project's unused objects in that
            store, not the caller's; a 2026-11-07 field case and a 2026-12-09 one both ran it with
            output to /dev/null on a VM other projects shared, so what went is unknown
            (sota-devsecops rules/07 §7.7, which neither session had open).

  release   a step that creates a release tag locally (`git tag v1.2.0`, `git tag -a …`; listing,
            verifying and deleting are not) or publishes a version: `git push` of a tag (`--tags`,
            `--follow-tags`, `refs/tags/…`, a version-shaped refspec), `gh release create`, or a
            package upload (`npm`/`pnpm`/`yarn`/`cargo`/`uv`/`poetry`/`hatch`/`flit publish`, `twine
            upload`, `gem push`, `dotnet nuget push`); a dry run is not. A NOTE, never a refusal
            (operator decision 2026-12-14). A field session (2026-12-14, F2) tagged, pushed and
            released `v0.2.0` in one command with the manifest still at `0.1.0`, and
            sota-docs-workflow rules/04 §5 was never opened. A note arrives beside the result, so it
            reaches a session in time only when the tag is created in an earlier command than the
            push: it would NOT have caught that incident, which is why local tag creation fires it.
            Replayed 2026-12-14 over 486 transcripts (41,613 Bash calls): 43 calls in 13 sessions,
            all read and real (23 create a release tag, 20 push one or create a release).

sign, gate_chain, cmdline_kill, secret_read and prune refuse; the other five add context and never
block. A note would not do for the refusing five: it arrives after the command has run.

The command is parsed into segments and argv, not grepped: a commit message, a grep pattern or
`git log -S` (a pickaxe search) is not a signing step. Replay over one operator's transcripts
(2026-11-18: 39,464 Bash calls, 94 sessions): `sign` fired on 13 calls in 2 sessions, all real,
including all 7 `git commit -S` calls of the incident; `ci_edit` caught all 11 edits of the
incident's pipeline templates and fires in 36 of 94 sessions, at most once each; `scan` in 5;
`registry` in none. Re-run it with `--replay` (default root ~/.claude/projects).
src_edit, replayed 2026-11-20 over 472 transcripts (43,405 Bash calls): it matches 4,070 calls in 77
sessions, but the note shown is the code-rules hook's, which skips tests and the scratchpad and names
each rules file once per session: 352 notes in 73 sessions, 2 to 6 in most, 18 at most. Of 30 sampled
notes, at least 21 named a file the command writes; 4 named a file a script only read (`importlib`,
`read_text`, a glob in a listing), and 5 named a scratchpad path first, their note coming from
another path in the same command. On the field report's own defect the note names the language
skill and four `sota-code-security` files, not `sota-golang` rules/01: that session had already
read the SKILL.md, so it is not shown to have prevented that one.
gate_chain and cmdline_kill, replayed 2026-11-21 over 464 transcripts (42,507 Bash calls), nested commands
(`ssh host '…'`, `bash -c '…'`, `podman exec`, `kubectl exec --`) included: gate_chain matches 30 calls in
11 sessions, each the real shape on reading all 30 (most `gh pr merge … | tail -N; git switch -q main`,
`… | tail -2 && git switch …`, whose `&&` tests tail, or `git pull … | tail -1; git switch -q -c <new>`);
three `bash -c 'set -euo pipefail; …'` harnesses that matched before errexit was read are now exempt.
cmdline_kill matches 7 calls in 6 sessions, among them the incident and `ssh root@vm '…; pkill -f
unattended-upgrade …'`, which on Linux matches the remote shell itself; two `pkill -P <ppid> -f` calls
are exempt. The managed block had already cut the cmdline rate from 5.30 to 1.26 per 1,000 Bash calls
(pkill -f and pgrep -f, before and after 2026-10-25).
Sibling sweep, same day (every intake re-read for the same mechanism elsewhere): inner commands now
include a heredoc fed to `ssh host`/`bash`, and pass up `sign` and `registry` too (explicit flags only:
a remote command reads no local git config); wrapper flags that take a value (`sudo -u root`, `nice -n
10`, `timeout -s KILL 10`) are skipped with their value; `command -v` is a lookup; a heredoc opener
keeps its redirect (`cat <<'EOF' > a.go`); `>|`, `dd of=`, `install -t DIR`, `rsync` and `writeFile`
are writes; `pgrep -f … | xargs kill` and `for p in $(pgrep -f …)` are cmdline kills; and a script
that names what it writes is credited with those files only, not with every quoted path it reads.
Re-replayed over 471 transcripts (43,107 Bash calls; ids now counted once across files, where a forked
or resumed transcript had counted them again): gate_chain 30 calls in 11 sessions, cmdline_kill 8 in
6, sign 14 in 3, src_edit 4,003 in 73 (136 calls fewer: scripts that only read the named file, 8 of 8
sampled correct).

Off with SOTA_ACTION_RULES_HOOK=off. Any internal error lets the command run (exit 0, no decision on stdout)
and prints one line on stderr naming the error, so a failed run is told apart from nothing to flag:
a hook must never break the shell. `--self-test` runs the labelled cases.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import sys

# subprocess, tempfile and hashlib are imported where they are used: together they cost about
# 37 ms of the hook's start-up, measured 2026-11-18, and most commands match no class at all.
LIB = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))


def rf(skill: str, name: str) -> str:
    return os.path.join(LIB, "skills", skill, "rules", name)


NOTES = {
    "sign": (
        "sota action-rules: this command signs or unlocks with a person's key, and each failed or "
        "timed-out attempt can spend one of their PIN tries. It was not run; this happens once per "
        "session, and the same command runs if it is issued again. What decides it first: whether "
        "the project asks for this signature at all (its policy, and `git config --get "
        "commit.gpgSign` / `tag.gpgSign`): a signature it does not require is a prompt the task "
        "does not need. The retry counter reads without spending an attempt (`gpg --card-status`, "
        "`fido2-token -I <device>`). The person hears every prompt in order (PIN, then touch) and "
        "how many signing steps the task has, before the first one, and a touch step starts after "
        "they say ready. Owning rules: %s §9; %s §2.7."
        % (rf("sota-cli-ux", "03-behavior-lifecycle.md"), rf("sota-devsecops", "02-provenance-signing.md"))
    ),
    "registry": (
        "sota action-rules: this command pushes, copies or retags an image. Owning rules: %s §3 "
        "(build to a candidate that is unique per build, promote the same digest after the last "
        "gate) and %s §8.3 (a tag is mutable, a consumer pins the digest)."
        % (rf("sota-devsecops", "09-gates-that-hold.md"), rf("sota-devsecops", "08-registry-security.md"))
    ),
    "ci_edit": (
        "sota action-rules: this command writes a CI pipeline definition or a container build file "
        "from the shell, which the code-rules hook (Edit/Write) does not see. Owning rules: %s "
        "(workflow hardening), %s §3 (gates and promotion), %s §16.2a (a cache outage must not fail "
        "the build), %s (Dockerfiles)."
        % (rf("sota-devsecops", "01-pipeline-security.md"), rf("sota-devsecops", "09-gates-that-hold.md"),
           rf("sota-devsecops", "16-fast-ci-without-blind-spots.md"), rf("sota-devsecops", "04-build-containers.md"))
    ),
    "scan": (
        "sota action-rules: this command runs a vulnerability scan. A scanner's fixed version for an "
        "OS package is the distribution's fixed build; whether the base image's package channel "
        "carries it, for each architecture, is a separate check before a rebuild is promised. "
        "Owning rules: %s §13.6." % rf("sota-devsecops", "13-vulnerability-remediation.md")
    ),
    "gate_chain": (
        "sota action-rules: in this command a merge, push, rebase, pull or apply is followed by a "
        "command that moves the checkout or sets work aside (switch, checkout, stash, reset, branch "
        "deletion), joined so that it runs even when the merge failed: `;` or a newline, or a pipe, "
        "after which `&&` tests `tail`, not the merge. A step whose success the next command assumes is a gate. It was not run; this "
        "happens once per session, and the same command runs if it is issued again. Join the step to "
        "what depends on it with `&&`, and read its status directly, not through `| tail` (which "
        "returns tail's 0). Owning rules: %s §1b." % rf("sota-shell-scripting", "04-ci-and-operational.md")
    ),
    "secret_read": (
        "sota action-rules: this command reads a secret-looking file (a `.env`, a key, a credentials or "
        "service-account file) with a tool that prints what it reads, and whatever it prints lands in "
        "the session transcript, which is a credential store from then on. It was not run; this "
        "happens once per session, and the same command runs if it is issued again. Learn what you "
        "need from metadata first: `ls -l`, `git check-ignore -v`, `file`; for key NAMES, a parser "
        "that emits only names (`jq 'keys'`, a `python3 -I` that prints `list(d)`). A reader that "
        "assumes a format (`cut -d= -f1`, `grep -o '^[A-Z_]*='`) prints every line that does not "
        "match it whole: a JSON key file through `cut -d=` printed a private key (field-reported "
        "2026-11-23). Owning rules: %s §8; %s §7."
        % (rf("sota-secrets-management", "05-credential-types.md"),
           rf("sota-secrets-management", "04-detection-and-remediation.md"))
    ),
    "prune": (
        "sota action-rules: this command prunes a container store without a label filter, so it deletes "
        "every project's dangling or unused objects in that store, not only yours: on a shared VM or "
        "Docker host, other projects' images, volumes and build cache too. It was not run; this happens "
        "once per session, and the same command runs if it is issued again. Remove what you created by "
        "the IDs or names you recorded (`podman rmi <id>`, `podman volume rm <name>`), or scope it "
        "(`--filter label=<yours>`), and keep its output: it is the only record of what it removed. "
        "Owning rules: %s §7.7." % rf("sota-devsecops", "07-runtime-ops.md")
    ),
    "release": (
        "sota action-rules: this command creates a release tag or publishes a release (pushes a tag, "
        "creates a hosted release or uploads a package). A local tag can still be moved; a pushed tag "
        "is never moved and an uploaded version number is never reused. Before anything is published: "
        "the version in every manifest the build reads equals the tag, read at the tagged commit (`git "
        "show <tag>:pyproject.toml`, likewise `package.json`, `Cargo.toml`), and the changelog has that "
        "version's section. If this command already published a mismatch, cut a new patch version; "
        "never move the tag. Owning rules: %s §5."
        % rf("sota-docs-workflow", "04-commits-branches-releases.md")
    ),
    "cmdline_kill": (
        "sota action-rules: this command signals processes selected by their command line (`pkill "
        "-f`, or `kill` over `pgrep -f`). The pattern also matches every shell whose own arguments "
        "carry it: on Linux that includes the shell running this command, or an ssh session's, and "
        "BSD/macOS `pkill` spares only its own ancestors. It was not run; this happens once per "
        "session, and the same command runs if it is issued again. Signal the PIDs you recorded at "
        "launch (`$!`, a pid file), or list the matches first and pick by PID. Owning rules: %s §5c."
        % rf("sota-shell-scripting", "09-listing-and-selection.md")
    ),
}

CLASSES = ("sign", "registry", "ci_edit", "scan", "src_edit", "gate_chain", "cmdline_kill", "secret_read", "prune",
           "release")
# Classes that refuse the first matching command of a session; the rest add context only.
REFUSE_ONCE = ("sign", "gate_chain", "cmdline_kill", "secret_read", "prune")

# ---------------------------------------------------------------- parsing

HEREDOC = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1([^\n]*)\n(.*?)\n?[ \t]*\2[ \t]*(?=\n|$)", re.S)


def drop_bodies(cmd: str) -> str:
    """The command with heredoc bodies removed and the rest of each opener line KEPT:
    `cat <<'EOF' > a.go` still redirects to a.go (sibling sweep 2026-11-21: the old form ate it)."""
    return HEREDOC.sub(lambda m: "<<HEREDOC" + m.group(3) + "\n", cmd)
ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
WRAPPERS = {"sudo", "env", "command", "exec", "time", "nice", "nohup", "xargs", "!"}
# A wrapper flag that takes a value: `sudo -u root pkill -f x` is pkill, not `root` (sibling sweep).
WRAPPER_ARG_FLAGS = {"sudo": {"-u", "-g", "-C", "-D", "-h", "-p", "-r", "-t", "-U"},
                     "env": {"-u", "-C", "-S", "--unset", "--chdir"}, "nice": {"-n"},
                     "timeout": {"-s", "-k", "--signal", "--kill-after"},
                     "xargs": {"-I", "-n", "-P", "-L", "-d", "-s", "-E", "-a"}}


def segments(cmd: str) -> list[str]:
    """Split on ; && || | & newlines and subshell brackets outside quotes, heredoc bodies removed."""
    cmd = drop_bodies(cmd)
    out: list[str] = []
    buf: list[str] = []
    quote = None
    i = 0
    while i < len(cmd):
        c = cmd[i]
        if quote:
            buf.append(c)
            if c == quote:
                quote = None
            elif c == "\\" and quote == '"' and i + 1 < len(cmd):
                buf.append(cmd[i + 1])
                i += 1
        elif c in "'\"":
            quote = c
            buf.append(c)
        elif c == "\\" and i + 1 < len(cmd):
            buf.append(cmd[i:i + 2])
            i += 1
        elif c == "|" and buf and buf[-1].endswith(">"):
            buf.append(c)                                   # >| (clobber): a redirect
        elif c in ";|&\n(){}":
            out.append("".join(buf))
            buf = []
        else:
            buf.append(c)
        i += 1
    out.append("".join(buf))
    return [s.strip() for s in out if s.strip()]


def argv_of(seg: str) -> list[str]:
    try:
        words = shlex.split(seg, comments=True)
    except ValueError:
        return []
    while words and (ASSIGN.match(words[0]) or words[0] in WRAPPERS or words[0] == "timeout"):
        wrapper = words[0]
        words = words[1:]
        if wrapper == "command" and words[:1] in (["-v"], ["-V"]):
            return []                                                 # a lookup, not a run
        while words and words[0].startswith("-") and len(words) > 1:  # a wrapper's own flags
            takes = words[0] in WRAPPER_ARG_FLAGS.get(wrapper, ())
            words = words[2:] if takes else words[1:]
        if wrapper == "timeout" and words:                            # its duration
            words = words[1:]
    if words:
        words[0] = words[0].rsplit("/", 1)[-1]
    return words


def git_sub(argv: list[str]) -> tuple[str, list[str], str | None]:
    """(subcommand, its args, the -C directory if any)."""
    i, cdir = 1, None
    while i < len(argv):
        a = argv[i]
        if a == "-C" and i + 1 < len(argv):
            cdir = argv[i + 1]
            i += 2
            continue
        if a in ("-c", "--git-dir", "--work-tree", "--namespace"):
            i += 2
            continue
        if a.startswith("-"):
            i += 1
            continue
        return a, argv[i + 1:], cdir
    return "", [], cdir


def git_config_true(key: str, cwd: str | None) -> bool:
    import subprocess
    try:
        r = subprocess.run(["git", "config", "--get", "--type=bool", key], cwd=cwd or None,
                           capture_output=True, text=True, timeout=2, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.stdout.strip() == "true"


def short_flags(args: list[str]) -> set[str]:
    out: set[str] = set()
    for a in args:
        if a.startswith("-") and not a.startswith("--") and len(a) > 1:
            out.update(a[1:])
    return out


def is_sign(argv: list[str], cwd: str | None, config=git_config_true) -> bool:
    if not argv:
        return False
    tool, args = argv[0], argv[1:]
    if set(args) & {"--help", "-h"}:
        return False
    if tool == "git":
        sub, rest, cdir = git_sub(argv)
        flags = [r for r in rest if r.startswith("-")]
        where = os.path.join(cwd or ".", os.path.expanduser(cdir)) if cdir else cwd
        if sub in ("commit", "merge", "rebase", "cherry-pick", "revert", "am", "pull"):
            if any(f.startswith("-S") or f.startswith("--gpg-sign") for f in flags):
                return True
            if "--no-gpg-sign" in flags or sub != "commit":
                return False
            return config("commit.gpgSign", where)
        if sub == "tag":
            if any(f in ("-s", "--sign", "-u") or f.startswith("--local-user") for f in flags):
                return True
            if "--no-sign" in flags or set(flags) & {"-d", "--delete", "-l", "--list", "-v", "--verify"}:
                return False
            annotated = any(f in ("-a", "--annotate", "-m", "-F") or f.startswith(("--message", "--file")) for f in flags)
            return annotated and config("tag.gpgSign", where)
        if sub == "push":
            return any(f.startswith("--signed") for f in flags)
        return False
    if tool in ("gpg", "gpg2"):
        longs = {a.split("=")[0] for a in args if a.startswith("--")}
        if longs & {"--sign", "--clearsign", "--clear-sign", "--detach-sign", "--card-edit", "--edit-card",
                    "--sign-key", "--quick-sign-key", "--lsign-key", "--change-pin"}:
            return True
        return bool(short_flags(args) & {"s", "b"})
    if tool == "ssh-keygen":
        return "-Y" in args and "sign" in args
    if tool == "cosign":
        return bool(args) and args[0] in ("sign", "sign-blob", "attest", "attest-blob") and (
            "--sk" in args or any("pkcs11:" in a for a in args))
    if tool == "ykman":
        return bool(args) and not set(args) & {"info", "list", "--version"}
    if tool in ("yubico-piv-tool", "pkcs11-tool"):
        return any(a in ("--login", "-l", "--verify-pin") for a in args) or (
            tool == "yubico-piv-tool" and any(a.startswith("-a") and a not in ("-astatus", "-aversion") for a in args))
    if tool == "fido2-token":
        return bool(args) and not set(args) & {"-I", "-L"}
    if tool == "age-plugin-yubikey":
        return bool(set(args) & {"--generate", "-g"})
    return False


def is_registry(argv: list[str]) -> bool:
    if not argv or set(argv) & {"--help", "-h", "help"}:
        return False
    tool, args = argv[0], argv[1:]
    sub = next((a for a in args if not a.startswith("-")), "")
    if tool in ("docker", "podman", "nerdctl", "buildah"):
        if sub == "push" or args[:2] in (["image", "push"], ["manifest", "push"]):
            return True
        return sub in ("build", "buildx") and ("--push" in args or any("type=registry" in a for a in args))
    if tool == "crane":
        return sub in ("push", "copy", "cp", "tag", "mutate", "append", "rebase", "delete")
    if tool == "skopeo":
        return sub in ("copy", "delete", "sync")
    if tool == "oras":
        return sub in ("push", "cp", "copy", "tag", "attach")
    if tool == "regctl":
        return args[:2] in (["image", "copy"], ["image", "mod"], ["image", "delete"]) or sub == "tag"
    if tool == "cosign":
        return sub == "copy"
    if tool in ("executor", "kaniko"):
        return any(a.startswith("--destination") for a in args)
    return False


CI_NAME = (r"\.github/workflows/[^/\s'\"]+\.ya?ml|\.gitlab-ci\.ya?ml|Jenkinsfile|\.circleci/config\.ya?ml"
           r"|azure-pipelines\.ya?ml|bitbucket-pipelines\.ya?ml|\.buildkite/[^\s'\"]+\.ya?ml|\.tekton/[^\s'\"]+\.ya?ml"
           r"|[^/\s'\"]*(?:workflow|pipeline)[^/\s'\"]*\.ya?ml|(?:Docker|Container)file(?:\.[\w.-]+)?")
CI_PATH = re.compile(r"(?:^|/)(?:%s)$" % CI_NAME)
# the CI path as a whole quoted string, the way a script names a file it opens, not a word in prose
CI_PATH_QUOTED = re.compile(r"(['\"])[^'\"\s]*?(?:%s)\1" % CI_NAME)
SCRIPT_WRITE = re.compile(r"open\([^)]*['\"][wa]\+?['\"]|\.write_text\(|\bwrite\(|\bwriteFile(?:Sync)?\(")
CI_KIND = re.compile(r"^\s*kind:\s*(?:Workflow|WorkflowTemplate|ClusterWorkflowTemplate|CronWorkflow"
                     r"|Pipeline|PipelineRun|TaskRun)\s*$", re.M)
WRITE_TO_FILE = re.compile(r"(?:cat|tee)\b[^\n|;&]*<<|>\s*['\"]?[^\s'\"&|;]+\.ya?ml")
REDIRECT = re.compile(r">[>|]?\s*(['\"]?)([^\s'\"&|;]+)\1")


def ci_edit_in_text(cmd: str) -> bool:
    """A script (usually a heredoc body) that opens a CI file for writing, or writes a CI object."""
    if CI_PATH_QUOTED.search(cmd) and SCRIPT_WRITE.search(cmd):
        return True
    return bool(CI_KIND.search(cmd) and WRITE_TO_FILE.search(cmd))


def is_ci_edit(argv: list[str], seg: str) -> bool:
    if not argv:
        return False
    tool, args = argv[0], argv[1:]
    for m in REDIRECT.finditer(seg):
        if CI_PATH.search(m.group(2)):
            return True
    if not any(CI_PATH.search(a) for a in args):
        return False
    if tool == "sed":
        return any(a.startswith("-i") or a.startswith("--in-place") for a in args)
    if tool == "perl":
        return any(a.startswith("-") and not a.startswith("--") and "i" in a[1:] for a in args)
    if tool in ("tee", "truncate"):
        return True
    if tool in ("cp", "mv", "install", "ln"):
        return bool(args) and bool(CI_PATH.search(args[-1]))
    if tool == "kubectl":
        return bool(args) and args[0] in ("apply", "create", "replace")
    if tool == "argo":
        return bool(args) and (args[0] == "submit" or args[:2] in (
            ["template", "create"], ["template", "update"], ["cron", "create"]))
    return False


SRC_EXT = r"pyi?|go|rs|c|h|cc|cpp|cxx|hpp|java|kts?|cs|php|rb|swift|jsx?|mjs|cjs|tsx?|sh|bash"
SRC_PATH = re.compile(r"(?:^|/)[^/\s'\"]+\.(?:%s)$" % SRC_EXT)
SRC_PATH_QUOTED = re.compile(r"(['\"])([^'\"\s]+\.(?:%s))\1" % SRC_EXT)


ASSIGN_VALUE = re.compile(r"(?:^|[\s;&(])([A-Za-z_][A-Za-z0-9_]*)=['\"]?([^'\"\s;&|)]+)")
VAR_PREFIX = re.compile(r"^\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))")
VAR_ANY = re.compile(r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))")


def expand_vars(word: str, env: dict[str, str]) -> str:
    """`$f`, `${f}` replaced by a value the same command assigned (`f=.github/workflows/ci.yml && sed -i … "$f"`):
    field-reported 2026-12-11, two CI edits through a variable got no ci_edit note. An unknown name is kept."""
    return VAR_ANY.sub(lambda m: env.get(m.group(1) or m.group(2), m.group(0)), word)


WRITE_CALL = re.compile(
    r"open\(\s*(?:(['\"])([^'\"\n]+)\1|([A-Za-z_]\w*))\s*,\s*(?:mode\s*=\s*)?['\"][wax]\+?b?['\"]"
    r"|(?:Path\(\s*(['\"])([^'\"\n]+)\4\s*\)|([A-Za-z_]\w*))\.write_(?:text|bytes)\("
    r"|writeFile(?:Sync)?\(\s*(?:(['\"])([^'\"\n]+)\7|([A-Za-z_]\w*))")
NAME_VALUE = re.compile(r"(?m)(?:^|[\s;(])([A-Za-z_]\w*)\s*=\s*(?:Path\(\s*|pathlib\.Path\(\s*)?(['\"])([^'\"\n]+)\2")


def script_write_targets(cmd: str) -> list[str] | None:
    """What a script writes, when every write names a literal or a variable assigned a literal; None when
    any target is computed. Sibling sweep 2026-11-21: a heredoc that wrote one file had every quoted
    source path in its text (test strings, files it read) named as written."""
    names = {m.group(1): m.group(3) for m in NAME_VALUE.finditer(cmd)}
    out = []
    for m in WRITE_CALL.finditer(cmd):
        lit = m.group(2) or m.group(5) or m.group(8)
        var = m.group(3) or m.group(6) or m.group(9)
        if lit:
            out.append(lit)
        elif var in names:
            out.append(names[var])
        else:
            return None
    return out or None


def read_only_use(cmd: str, path: str) -> bool:
    """True when every quoted use of PATH in the command reads it."""
    q = re.escape(path)
    uses = len(re.findall(r"['\"]%s['\"]" % q, cmd))
    reads = len(re.findall(r"open\(\s*['\"]%s['\"]\s*(?:,\s*['\"]r[bt]?['\"]\s*)?\)|['\"]%s['\"]\s*\)\.read(?:_text|_bytes)?\("
                           r"|spec_from_file_location\([^)]*['\"]%s['\"]|readFileSync\(\s*['\"]%s['\"]" % (q, q, q, q), cmd))
    return uses > 0 and reads >= uses


def src_paths(cmd: str) -> list[str]:
    """Source files this command writes: a redirect, tee, sed -i / perl -pi, cp/mv/install to one,
    or a script (usually a heredoc) that names a quoted source path and writes a file."""
    out: list[str] = []
    if SCRIPT_WRITE.search(cmd):
        # A path the script only READS (`open(p).read()`, `read_text`, an import by path) is not a
        # write target: the note named `scripts/check-checklist-probes.py` for a heredoc that loaded
        # it and wrote a scratchpad file (sibling sweep 2026-11-21), and the exemption never applied.
        targets = script_write_targets(cmd)
        if targets is not None:          # the script names what it writes: only those count
            env0 = dict(ASSIGN_VALUE.findall(cmd))           # `"$F"` in an unquoted heredoc is the shell's $F
            targets = [VAR_PREFIX.sub(lambda m: env0.get(m.group(1) or m.group(2), m.group(0)), t) for t in targets]
            out += [t for t in targets if SRC_PATH.search(t)]
        else:                            # a computed target (f-string, argv): every quoted path not only read
            out += [m.group(2) for m in SRC_PATH_QUOTED.finditer(cmd) if not read_only_use(cmd, m.group(2))]
    # A relative path written after a `cd` in the same command is under that directory, so the
    # scratchpad and test exemptions see `cd "$S/x"; cat > a.py` (2026-11-21, the intake's own
    # probe: the note named `a.py` and the scratchpad exemption missed it).
    here = ""

    def at(p: str) -> str:
        return p if not here or p.startswith(("/", "$", "~")) else here.rstrip("/") + "/" + p

    env = dict(ASSIGN_VALUE.findall(cmd))
    for seg in segments(cmd):
        argv = [expand_vars(a, env) for a in argv_of(seg)]
        if argv[:1] == ["cd"] and len(argv) > 1:
            here = at(argv[1])
            continue
        for m in REDIRECT.finditer(expand_vars(seg, env)):
            if SRC_PATH.search(m.group(2)):
                out.append(at(m.group(2)))
        if not argv:
            continue
        tool, args = argv[0], argv[1:]
        files = [at(a) for a in args if SRC_PATH.search(a)]
        if not files:
            continue
        if tool == "sed" and any(a.startswith("-i") or a.startswith("--in-place") for a in args):
            out += files
        elif tool == "perl" and any(a.startswith("-") and not a.startswith("--") and "i" in a[1:] for a in args):
            out += files
        elif tool == "tee":
            out += files
        elif tool in ("cp", "mv", "install") and ("-t" in args or any(a.startswith("--target-directory") for a in args)):
            i = args.index("-t") + 1 if "-t" in args else -1      # `-t DIR src…`: each source lands in DIR
            tdir = args[i] if i > 0 and i < len(args) else next(a.split("=", 1)[1] for a in args if a.startswith("--target-directory="))
            out += [at(tdir.rstrip("/") + "/" + f.rsplit("/", 1)[-1]) for f in files if f != at(tdir)]
        elif tool in ("cp", "mv", "install", "rsync") and SRC_PATH.search(args[-1]):
            out.append(at(args[-1]))
        elif tool == "dd":
            out += [at(a[3:]) for a in args if a.startswith("of=") and SRC_PATH.search(a)]
    # a path named through a variable assigned in the same command (`S=/…/scratchpad; cat > $S/x.py`)
    # resolves to its value, so the code-rules hook's scratchpad and test exemptions can see it
    env = dict(ASSIGN_VALUE.findall(cmd))
    out = [VAR_PREFIX.sub(lambda m: env.get(m.group(1) or m.group(2), m.group(0)), x) for x in out]
    seen: set[str] = set()
    return [x for x in out if not (x in seen or seen.add(x))]


def _same_path(a: str, b: str) -> bool:
    return a == b or a.endswith("/" + b) or b.endswith("/" + a)


def written_content(cmd: str, path: str) -> str:
    """The text this command plausibly writes to PATH, for the code-rules hook's trigger matching.

    Field-reported 2026-12-12: the whole command was passed as every path's content, so a trigger
    word in Markdown prose bound for a `.md` file was credited to a `setup.sh` edited by the same
    heredoc ("decides who may do what", from `role` in the prose). In order: the heredoc body
    whose opener redirects or tees to PATH; the body of a script that names PATH as a literal
    write target; the shell segment that names PATH (`sed -i` expression, `echo … > a.py`);
    else nothing, so a computed target gets the language pointer and no trigger matching."""
    env = dict(ASSIGN_VALUE.findall(cmd))
    for m in HEREDOC.finditer(cmd):
        opener = expand_vars(cmd[cmd.rfind("\n", 0, m.start()) + 1:m.start()] + m.group(3), env)
        targets = [t.group(2) for t in REDIRECT.finditer(opener)]
        for seg in segments(opener):
            argv = argv_of(seg)
            if argv[:1] == ["tee"]:
                targets += [a for a in argv[1:] if not a.startswith("-")]
        if any(_same_path(t, path) for t in targets):
            return m.group(4)
    literal = script_write_targets(cmd) or []
    if any(_same_path(t, path) for t in literal):
        q = re.compile(r"['\"]%s['\"]" % re.escape(path.rsplit("/", 1)[-1]))
        body = next((m.group(4) for m in HEREDOC.finditer(cmd) if SCRIPT_WRITE.search(m.group(4))
                     and (q.search(m.group(4)) or any(q.search(v) for v in env.values()))), None)
        return body if body is not None else cmd
    for seg in segments(cmd):
        if any(_same_path(expand_vars(w, env), path) for w in argv_of(seg)) or \
                any(_same_path(expand_vars(t.group(2), env), path) for t in REDIRECT.finditer(seg)):
            return seg
    return ""


def code_rules_note(paths: list[str], cmd: str, event: dict) -> str:
    """The code-rules hook's own note for these paths, as if each had been written with Write,
    each with only the text written to it (written_content), never the whole command."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "sota_code_rules_hook", os.path.join(os.path.dirname(os.path.realpath(__file__)), "code-rules-hook.py"))
    if spec is None or spec.loader is None:
        return ""
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    notes = []
    for path in paths:
        out = mod.respond({"tool_name": "Write", "tool_input": {"file_path": path, "content": written_content(cmd, path)},
                           "session_id": event.get("session_id"), "transcript_path": event.get("transcript_path"),
                           "cwd": event.get("cwd")})
        if out:
            notes.append(json.loads(out)["hookSpecificOutput"]["additionalContext"])
    if not notes:
        return ""
    return ("sota action-rules: this command writes source from the shell, which the code-rules hook "
            "(Edit/Write) does not see; its note follows.\n" + "\n\n".join(notes))


PRUNE_OBJECTS = {"image", "system", "volume", "container", "builder", "network", "pod", "buildx"}


def is_prune(argv: list[str]) -> bool:
    """`podman|docker <object> prune` (or `docker buildx prune`, `podman system prune`) with no
    label filter. A `--filter label=...` scopes it to an owner; `until=` alone does not."""
    if not argv or argv[0] not in ("podman", "docker") or set(argv) & {"--help", "-h"}:
        return False
    args = [a for a in argv[1:] if not a.startswith("-")]
    if len(args) < 2 or args[0] not in PRUNE_OBJECTS or args[1] != "prune":
        return False
    flat = " ".join(argv)
    return not re.search(r"--filter[= ]+['\"]?label!?=", flat)


TAG_REF = re.compile(r"^\+?(?:refs/tags/\S+|v?\d+\.\d+(?:\.\d+)?(?:[-+]\S*)?)$")
PUBLISH = {("npm", "publish"), ("pnpm", "publish"), ("yarn", "publish"), ("cargo", "publish"),
           ("twine", "upload"), ("uv", "publish"), ("poetry", "publish"), ("hatch", "publish"),
           ("flit", "publish"), ("gem", "push"), ("dotnet", "nuget")}


def is_release(argv: list[str]) -> bool:
    """A step that creates a release tag locally (`git tag v1.2.0`, `git tag -a …`: the moment a note
    still helps, since a local tag can be moved) or publishes a version: a tag pushed (`--tags`,
    `--follow-tags`, `refs/tags/…`, or a refspec shaped like a version), `gh release create`, or a
    package upload. A dry run is not one, nor is listing, verifying or deleting tags."""
    if not argv or set(argv) & {"--help", "-h", "--dry-run", "-n"}:
        return False
    tool, args = argv[0], argv[1:]
    if tool == "git":
        sub, rest, _ = git_sub(argv)
        if sub == "tag":
            listing = {"-l", "--list", "-d", "--delete", "-v", "--verify", "--contains", "--no-contains",
                       "--merged", "--no-merged", "--points-at", "--column"}
            if any(a in listing or a.split("=")[0] in listing or a.startswith("--sort") for a in rest):
                return False
            return any(not a.startswith("-") for a in rest)
        if sub != "push":
            return False
        return bool(set(rest) & {"--tags", "--follow-tags"}) or any(
            TAG_REF.match(a.split(":")[-1]) for a in rest if not a.startswith("-"))
    words = [a for a in args if not a.startswith("-")]
    if tool == "gh":
        return words[:2] == ["release", "create"]
    if tool == "yarn" and words[:2] == ["npm", "publish"]:
        return True
    if tool == "dotnet":
        return words[:2] == ["nuget", "push"]
    return bool(words) and (tool, words[0]) in PUBLISH


def is_scan(argv: list[str]) -> bool:
    if not argv or set(argv) & {"--help", "-h", "--version"}:
        return False
    tool, args = argv[0], argv[1:]
    if tool == "trivy":
        return bool(args) and args[0] in ("image", "i", "fs", "rootfs", "sbom")
    return tool == "grype" and bool(args)


def chain(cmd: str) -> list[tuple[str, str]]:
    """(segment, the separator after it) outside quotes, heredoc bodies removed. `&&`, `||`, `|`,
    `;` and a newline are told apart; the `&` of a redirect (`2>&1`, `&>`) is not a separator, so
    `git push 2>&1 | tail -1` stays one pipeline whose status `pipefail` can carry."""
    cmd = drop_bodies(cmd)
    out: list[tuple[str, str]] = []
    buf: list[str] = []
    quote = None
    depth = 0          # inside `$( … )` or backticks a separator belongs to the inner command
    tick = False
    i = 0
    while i < len(cmd):
        c = cmd[i]
        if not quote and c == "$" and cmd[i + 1:i + 2] == "(":
            depth += 1
            buf.append("$(")
            i += 2
            continue
        if not quote and depth and c == ")":
            depth -= 1
            buf.append(c)
            i += 1
            continue
        if not quote and c == "`":
            tick = not tick
            buf.append(c)
            i += 1
            continue
        if (depth or tick) and not quote and c not in "'\"":
            buf.append(c)
            i += 1
            continue
        if quote:
            buf.append(c)
            if c == quote:
                quote = None
            elif c == "\\" and quote == '"' and i + 1 < len(cmd):
                buf.append(cmd[i + 1])
                i += 1
        elif c in "'\"":
            quote = c
            buf.append(c)
        elif c == "\\" and i + 1 < len(cmd):
            buf.append(cmd[i:i + 2])
            i += 1
        elif c == "&" and ((buf and buf[-1].endswith(">")) or cmd[i + 1:i + 2] == ">"):
            buf.append(c)                                   # 2>&1, >&2, &>file: a redirect
        elif c == "|" and buf and buf[-1].endswith(">"):
            buf.append(c)                                   # >| (clobber): a redirect
        elif c in ";|&\n":
            op = cmd[i:i + 2] if cmd[i:i + 2] in ("&&", "||") else c
            out.append(("".join(buf).strip(), op))
            buf = []
            i += len(op) - 1
        else:
            buf.append(c)
        i += 1
    out.append(("".join(buf).strip(), ""))
    return [(s, op) for s, op in out if s]


def _git_step(argv: list[str]) -> str:
    """'gate' for a step whose failure later commands must not ignore, 'move' for one that moves
    the checkout or sets work aside, '' otherwise."""
    if argv[:3] == ["gh", "pr", "merge"]:
        return "gate"
    if not argv or argv[0] != "git":
        return ""
    sub, rest, _ = git_sub(argv)
    if sub in ("merge", "rebase", "pull", "push", "cherry-pick", "am", "apply") and not (
            set(rest) & {"--abort", "--quit", "--help", "-h", "--dry-run", "-n"} if sub != "push" else
            set(rest) & {"--help", "-h", "--dry-run", "-n"}):
        return "gate"
    if sub in ("switch", "checkout", "reset", "clean"):
        return "move"
    if sub == "stash":
        return "" if rest[:1] and rest[0] in ("list", "show") else "move"
    if sub == "branch" and set(rest) & {"-D", "-d", "--delete", "-f", "--force"}:
        return "move"
    if sub == "worktree" and rest[:1] == ["remove"]:
        return "move"
    return ""


def is_gate_chain(cmd: str) -> bool:
    """A gate (a merge, push, rebase, pull, apply) whose exit status does not reach a later step that
    moves the checkout. The status reaches it through `&&`/`||`, or `;` under `set -e`; a pipe hands
    on the last command's status unless `pipefail` is set, so `merge | tail -1 && switch` matches.
    A fresh `&&`/`||` after the gate's own pipeline means something else was checked (field report
    2026-11-21: a failed `gh pr merge … | tail -2;` went on to stash, switch and cut a branch from
    the wrong base)."""
    # Under `set -e` a failing step stops the script at `;` and a newline, and with `pipefail` at a
    # pipe too: three `bash -c 'set -euo pipefail; …'` harnesses matched before this (2026-11-21).
    errexit = bool(re.search(r"\bset\s+-[A-Za-z]*e|\bset\s+-o\s+errexit", cmd))
    steps = [(_git_step(argv_of(s)), op) for s, op in chain(cmd)]
    pipefail = bool(re.search(r"\bpipefail\b", cmd))
    for i, (kind, _op) in enumerate(steps):
        if kind != "gate":
            continue
        j, masked = i, False
        while steps[j][1] == "|" and j + 1 < len(steps):   # the gate's own pipeline
            j += 1
            masked = masked or not pipefail                 # its status is now the last command's
        end = steps[j][1]
        if not masked and (end in ("&&", "||") or (errexit and end in (";", "\n"))):
            continue                                        # the gate's status reaches what follows
        for later, later_op in steps[j + 1:]:
            if later == "move":
                return True
            if later_op in ("&&", "||"):                    # a fresh check gates the rest
                break
    return False


PGREP_F = r"pgrep\s+(?:-[A-Za-z]*\s+)*-[A-Za-z]*f"
PS_GREP = r"ps\b[^|)]*\|\s*grep\b"


def pgrep_feeds_kill(cmd: str) -> bool:
    """`pgrep -f x | xargs kill`, `for p in $(pgrep -f x); do kill $p; done` (sibling sweep 2026-11-21)."""
    steps = chain(cmd)
    for i, (seg, op) in enumerate(steps):
        argv = argv_of(seg)
        if argv[:1] == ["pgrep"] and "-P" not in argv and ("--full" in argv or "f" in short_flags(argv[1:])) \
                and op == "|" and i + 1 < len(steps) and argv_of(steps[i + 1][0])[:1] == ["kill"]:
            return True
    text = drop_bodies(cmd)           # a heredoc body is text unless a shell runs it (heredoc_inners)
    return bool(re.search(r"\bfor\s+\w+\s+in\s+\$\(\s*(?:%s|%s)" % (PGREP_F, PS_GREP), text)
                and re.search(r"(?:^|[\s;&|(])kill\s", text))


# A file whose CONTENT is a secret by its name. Templates committed on purpose, public keys and
# certificates are exempt, and so is source code that merely has "credentials" in its name.
SECRET_NAME = re.compile(
    r"(?:^|/)(?:\.env(?:[.-][^/]*)?|[^/]*\.(?:p12|pfx|key|keystore|jks)|[^/]*(?:key|private|secret)[^/]*\.pem"
    r"|id_(?:rsa|ed25519|ecdsa|dsa)|credentials|\.git-credentials|[^/]*credentials[^/]*\.(?:json|ya?ml|ini|txt)"
    r"|[^/]*service[-_]?account[^/]*\.json|\.npmrc|\.pypirc|\.netrc)$", re.I)
SECRET_TEMPLATE = re.compile(r"\.(?:example|sample|template|dist)$|\.pub$", re.I)
SECRET_READERS = {"cat", "head", "tail", "less", "more", "cut", "sed", "awk", "gawk", "grep", "egrep", "rg",
                  "jq", "yq", "strings", "xxd", "od", "hexdump", "base64", "bat", "python", "python3",
                  "node", "ruby", "perl", "sort", "uniq", "tr", "column"}
# Tools whose first operand is a pattern or program, not a file, unless -e/-f supplied it.
PROGRAM_FIRST = {"grep", "egrep", "rg", "jq", "yq", "sed", "awk", "gawk"}
PROGRAM_FLAGS = {"-e", "-f", "--regexp", "--file", "--expression", "--from-file"}
# Flags that take a value, per tool, so the value is not mistaken for the program or a file
# (`grep -n` and `sed -n` take none; `head -n` and `cut -d` do).
VALUE_FLAGS = {"grep": {"-A", "-B", "-C", "-m", "--max-count"}, "egrep": {"-A", "-B", "-C", "-m"},
               "rg": {"-A", "-B", "-C", "-m", "-g", "--glob", "-t", "--type", "-T", "--type-not", "--max-count"},
               "awk": {"-F", "-v"}, "gawk": {"-F", "-v"}, "cut": {"-d", "-f", "-c", "-b"},
               "head": {"-n", "-c"}, "tail": {"-n", "-c"}, "sort": {"-k", "-t", "-o"}}
TWO_VALUE_FLAGS = {"--arg", "--argjson", "--slurpfile", "--rawfile"}   # jq/yq: name, then value
SECRET_IN_TEXT = re.compile(r"""(?:^|[\s'"(<=/])((?:\.env(?:[.-][A-Za-z0-9_.-]*)?|[A-Za-z0-9_.-]*\.(?:p12|key)"""
                            r"""|id_(?:rsa|ed25519|ecdsa)|[A-Za-z0-9_.-]*service[-_]?account[A-Za-z0-9_.-]*\.json))(?=$|[\s'")])""", re.I)


def _secret_file(word: str) -> bool:
    w = word.rstrip("/")
    return bool(SECRET_NAME.search(w)) and not SECRET_TEMPLATE.search(w)


def _file_operands(argv: list[str]) -> list[str]:
    """The arguments a reader treats as files: flags, their values, and (for grep/rg/jq/yq/sed/awk)
    the leading pattern or program are skipped. jq's `--arg name value` takes two values."""
    tool, args, out, skip, program_seen = argv[0], argv[1:], [], 0, False
    if tool in PROGRAM_FIRST and any(a in PROGRAM_FLAGS or a.startswith(("-e", "--regexp=", "--expression=")) for a in args):
        program_seen = True
    for a in args:
        if skip:
            skip -= 1
            continue
        if a == "--":
            continue
        if a.startswith("-") and a != "-":
            if tool in ("jq", "yq") and a in TWO_VALUE_FLAGS:
                skip = 2
            elif a in VALUE_FLAGS.get(tool, ()) or (a in PROGRAM_FLAGS and tool in PROGRAM_FIRST):
                skip = 1        # the -e/-f value is the program, never a file to read
            continue
        if tool in PROGRAM_FIRST and not program_seen:
            program_seen = True
            continue
        out.append(a)
    return out


OUT_REDIRECT_OP = re.compile(r"^(?:\d+|&)?>[>|]?$")        # `>`, `>>`, `>|`, `2>`, `&>` as their own word
OUT_REDIRECT_ATTACHED = re.compile(r"^(?:\d+|&)?>[>|&]?.")   # `>out.key`, `2>err.key`, `2>&1`
UNQUOTED_OUT_REDIRECT = re.compile(r"(?:\d|&)?>[>|&]?")


def _drop_output_redirects(argv: list[str], seg: str) -> list[str]:
    """argv without its output redirects: a redirect target is WRITTEN, never printed (field report
    2026-12-12, F1: `python3 -c '…' > master.key` was refused as a read). shlex has removed the quotes, so
    a quoted `'>'` (a grep pattern) looks like the operator: only as many operators as the segment holds
    OUTSIDE quotes are dropped, counted from the end, where redirects sit."""
    n = len(UNQUOTED_OUT_REDIRECT.findall(re.sub(r"'[^']*'|\"(?:\\.|[^\"\\])*\"", "", seg)))
    out = list(argv)
    i = len(out) - 1
    while n and i > 0:
        if OUT_REDIRECT_OP.match(out[i]) and i + 1 < len(out):
            del out[i:i + 2]
            n -= 1
        elif OUT_REDIRECT_ATTACHED.match(out[i]):
            del out[i]
            n -= 1
        i -= 1
    return out


def is_secret_read(argv: list[str], seg: str) -> bool:
    """A reader that prints content, given a secret-looking file: as a file operand, through `<`, or
    named inside an interpreter's -c/-e string. `ls`, `file`, `stat`, `wc` and `git check-ignore`
    are not readers: they print metadata (field report 2026-11-25, F1)."""
    if not argv or argv[0] not in SECRET_READERS:
        return False
    argv = _drop_output_redirects(argv, seg)
    if any(_secret_file(a) for a in _file_operands(argv)):
        return True
    if any(_secret_file(m.group(2)) for m in re.finditer(r"<\s*(['\"]?)([^\s'\"<>|;&]+)\1", seg)):
        return True
    if argv[0] in ("python", "python3", "node", "ruby", "perl"):
        return any(_secret_file(m.group(1)) for a in argv[1:] for m in SECRET_IN_TEXT.finditer(a))
    return False


def is_cmdline_kill(argv: list[str], seg: str) -> bool:
    """`pkill` selecting by the full command line, or `kill` fed by `pgrep -f`."""
    if not argv:
        return False
    tool, args = argv[0], argv[1:]
    if set(args) & {"--help", "-h"}:
        return False
    if tool == "pkill":
        # `-P <ppid>` limits the match to that parent's children, which the issuing shell is not
        if "-P" in args or any(a.startswith("--parent") for a in args):
            return False
        return "--full" in args or "f" in short_flags([a for a in args if not a[1:2].isdigit()])
    if tool == "kill":
        return bool(re.search(r"(?:\$\(|`)\s*(?:%s|%s)" % (PGREP_F, PS_GREP), seg))
    return False


SSH_OPT_ARG = set("bcDEeFIiJLlmOoPpQRSWw")
EXEC_OPT_ARG = {"-u", "--user", "-e", "--env", "-w", "--workdir", "--env-file", "-c", "--container", "-n", "--namespace"}


def inner_command(argv: list[str]) -> str:
    """The command another command runs: `ssh host '…'`, `bash -c '…'`, `podman exec ctr …`,
    `kubectl exec pod -- …`. The 2026-10-24 incident was a `pkill -f` inside `ssh vm '…'`,
    the case where it kills the remote shell (Linux), and the first cut of cmdline_kill missed it."""
    if not argv:
        return ""
    tool, args = argv[0], argv[1:]
    if tool in ("ssh", "autossh"):
        i = 0
        while i < len(args) and args[i].startswith("-"):
            i += 2 if args[i][-1:] in SSH_OPT_ARG and len(args[i]) == 2 else 1
        return " ".join(args[i + 1:])
    if tool in ("sh", "bash", "zsh", "dash", "ksh"):
        for i, a in enumerate(args):
            if a.startswith("-") and not a.startswith("--") and "c" in a[1:]:
                return args[i + 1] if i + 1 < len(args) else ""
        return ""
    if tool == "podman" and args[:2] == ["machine", "ssh"]:     # podman machine ssh [vm] [--] '…'
        rest = [x for x in args[2:] if x != "--"]
        return " ".join(rest[1:] if len(rest) > 1 else rest)
    if tool == "kubectl" and "exec" in args and "--" in args:
        return " ".join(args[args.index("--") + 1:])
    if tool in ("docker", "podman", "nerdctl") and args[:1] == ["exec"]:
        i = 1
        while i < len(args) and args[i].startswith("-"):
            i += 2 if args[i] in EXEC_OPT_ARG else 1
        return " ".join(args[i + 1:])
    return ""


SHELLS = ("sh", "bash", "zsh", "dash", "ksh")
# Classes an inner command passes up. Inner commands read no local git config (a remote
# `git commit` is not this machine's commit.gpgSign): explicit flags only.
INNER_CLASSES = {"cmdline_kill", "gate_chain", "sign", "registry", "prune"}


def heredoc_inners(cmd: str) -> list[str]:
    """Heredoc bodies that a shell executes: `ssh host <<EOF`, `ssh host bash -s <<EOF`,
    `bash <<EOF` (sibling sweep 2026-11-21: `ssh vm <<'EOF'\npkill -f x\nEOF` classified as nothing)."""
    out = []
    for m in HEREDOC.finditer(cmd):
        opener = cmd[cmd.rfind("\n", 0, m.start()) + 1:m.start()]
        segs = chain(opener)
        argv = argv_of(segs[-1][0]) if segs else []
        if not argv:
            continue
        if argv[0] in SHELLS and not any(a.startswith("-") and "c" in a[1:] for a in argv[1:]):
            out.append(m.group(4))
        elif argv[0] in ("ssh", "autossh"):
            rest = inner_command(argv).split()
            if not rest or rest[0].rsplit("/", 1)[-1] in SHELLS:
                out.append(m.group(4))
    return out


def classify(cmd: str, cwd: str | None = None, config=git_config_true, depth: int = 0) -> set[str]:
    found: set[str] = set()
    if depth < 2:
        inners = [inner_command(argv_of(seg)) for seg, _op in chain(cmd)] + heredoc_inners(cmd)
        for inner in filter(None, inners):
            found |= classify(inner, None, lambda *_: False, depth + 1) & INNER_CLASSES
    if is_gate_chain(cmd):
        found.add("gate_chain")
    if ci_edit_in_text(cmd):
        found.add("ci_edit")
    if src_paths(cmd):
        found.add("src_edit")
    here = cwd
    env = dict(ASSIGN_VALUE.findall(cmd))
    for seg in segments(cmd):
        argv = argv_of(seg)
        if argv[:1] == ["cd"] and len(argv) > 1:
            here = os.path.join(here or ".", os.path.expanduser(argv[1]))
            continue
        if is_sign(argv, here, config):
            found.add("sign")
        if is_registry(argv):
            found.add("registry")
        if is_ci_edit([expand_vars(a, env) for a in argv], expand_vars(seg, env)):
            found.add("ci_edit")
        if is_scan(argv):
            found.add("scan")
        if is_secret_read(argv, seg):
            found.add("secret_read")
        if is_prune(argv):
            found.add("prune")
        if is_release(argv):
            found.add("release")
    # chain() keeps `$( … )` inside its segment, so `kill $(pgrep -f x)` is seen whole
    if any(is_cmdline_kill(argv_of(seg), seg) for seg, _op in chain(cmd)) or pgrep_feeds_kill(cmd):
        found.add("cmdline_kill")
    return found

# ---------------------------------------------------------------- once per session


STATE_TTL = 14 * 86400   # a session folder untouched this long is removed when another session starts


def state_root() -> str:
    """Per-user state, never the shared temp dir. Until 2026-12-18 it was <tempdir>/sota-action-rules-hook:
    on a shared Linux /tmp another user who created that folder first made every claim() raise, and
    main() swallowed it, so the signing and secret-read refusals silently stopped (external review of
    v1.68.2, F-03, reproduced in a container). code-rules-hook.py carries the same function: keep them equal."""
    base = os.environ.get("CLAUDE_PLUGIN_DATA") or os.path.join(
        os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude"),
        "sota-skills-data")
    return os.path.join(base, "run")


def own_dir(d: str) -> str:
    """Create `d` (mode 0700) and refuse it unless it is a real directory owned by this user."""
    import stat
    new = not os.path.lexists(d)
    os.makedirs(d, mode=0o700, exist_ok=True)
    st = os.lstat(d)
    uid = getattr(os, "getuid", lambda: st.st_uid)()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != uid:
        raise PermissionError("%s is not a directory owned by this user" % d)
    if new:   # a new session: drop the folders of sessions long gone, so the state does not grow forever
        import shutil
        import time
        parent = os.path.dirname(d)
        for name in os.listdir(parent):
            old = os.path.join(parent, name)
            try:
                if old != d and os.path.isdir(old) and not os.path.islink(old) \
                        and time.time() - os.stat(old).st_mtime > STATE_TTL:
                    shutil.rmtree(old, ignore_errors=True)
            except OSError:
                pass
    return d


def state_dir(session_id: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", session_id or "nosession")[:80]
    return os.path.join(state_root(), "action-rules-hook", safe)


def claim(d: str, cls: str) -> bool:
    """True for exactly one caller per (session, class), even when two copies of the hook race."""
    import hashlib
    own_dir(d)
    try:
        fd = os.open(os.path.join(d, hashlib.sha256(cls.encode()).hexdigest()[:32]),
                     os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        return False
    os.close(fd)
    return True


def as_context(text: str) -> dict:
    """A note as added context, twice for two agents: Claude Code reads the inner copy and ignores the
    outer, Copilot CLI reads only the outer (measured 2026-12-10 and 2027-01-01, docs/MULTI-AGENT.md)."""
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": text},
            "additionalContext": text}


def decide(event: dict, sd: str | None = None, config=git_config_true) -> dict | None:
    if event.get("tool_name") != "Bash":
        return None
    cmd = (event.get("tool_input") or {}).get("command")
    if not isinstance(cmd, str) or not cmd.strip():
        return None
    classes = classify(cmd, event.get("cwd"), config)
    if not classes:
        return None
    if sd is None:
        sd = state_dir(str(event.get("session_id") or ""))
    try:
        own_dir(sd)
    except OSError as e:
        # No state means no "once": a refusal would then repeat on every retry and block the command
        # for good. So every note, refusals included, becomes context, with the reason (F-03).
        sys.stderr.write("sota action-rules: state folder unusable (%s: %s); notes only, no refusal\n"
                         % (type(e).__name__, e))
        notes = [NOTES[c] for c in tuple(REFUSE_ONCE) + ("registry", "ci_edit", "scan", "release") if c in classes]
        if not notes:
            return None
        notes.append("(sota action-rules: its state folder is unusable, so this note repeats and refuses nothing: "
                     "%s: %s)" % (type(e).__name__, e))
        return as_context("\n".join(notes))
    for c in REFUSE_ONCE:
        if c in classes and claim(sd, c):
            return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                           "permissionDecisionReason": NOTES[c]}}
    notes = [NOTES[c] for c in ("registry", "ci_edit", "scan", "release") if c in classes and claim(sd, c)]
    if "src_edit" in classes:
        cr = code_rules_note(src_paths(cmd), cmd, event)  # code-rules' own state: once per rules file
        if cr:
            notes.append(cr)
    if not notes:
        return None
    return as_context("\n".join(notes))


def main() -> int:
    if os.environ.get("SOTA_ACTION_RULES_HOOK", "").lower() in ("off", "0", "false", "no"):
        return 0
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        out = decide(event)
    except Exception as e:  # noqa: BLE001 — a hook must never break the shell it guards
        sys.stderr.write("sota action-rules: %s: %s — no note this time\n" % (type(e).__name__, e))
        return 0
    if out:
        sys.stdout.write(json.dumps(out))
    return 0

# ---------------------------------------------------------------- replay and self-test


def replay(root: str) -> int:
    """Count, per class, the Bash calls and sessions this hook would act on in local transcripts."""
    calls = {c: 0 for c in CLASSES}
    sessions: dict[str, set[str]] = {c: set() for c in CLASSES}
    total, files = 0, 0
    # One set across files: a forked subagent or a resumed session repeats the parent's tool_use ids
    # in another transcript, and a per-file set counted each again (sibling sweep 2026-11-21).
    seen: set[str] = set()
    for dp, _dn, fn in os.walk(os.path.expanduser(root), followlinks=True):
        for f in fn:
            if not f.endswith(".jsonl"):
                continue
            files += 1
            with open(os.path.join(dp, f), encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    try:
                        o = json.loads(line)
                    except ValueError:
                        continue
                    content = (o.get("message") or {}).get("content")
                    if not isinstance(content, list):
                        continue
                    for b in content:
                        if not (isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") == "Bash"):
                            continue
                        if b.get("id") in seen:
                            continue
                        seen.add(b.get("id"))
                        cmd = (b.get("input") or {}).get("command")
                        if not isinstance(cmd, str):
                            continue
                        total += 1
                        for c in classify(cmd, None, lambda *_: False):
                            calls[c] += 1
                            sessions[c].add(str(o.get("sessionId")))
    print("transcripts %d, Bash calls %d (git signing config not read: explicit flags only)" % (files, total))
    for c in CLASSES:
        print("  %-12s %5d calls in %3d sessions" % (c, calls[c], len(sessions[c])))
    return 0 if files else 1


CASES = [
    # release (field report 2026-12-14, F2): a publish step is refused once; a local tag, a dry run,
    # a branch push and a release listing are not
    ("git push origin v0.2.0 && gh release create v0.2.0 --title v0.2.0 --notes-file n.md", (), {"release"}),
    ("git push -q origin v1.61.0", (), {"release"}),
    ("git push --follow-tags origin main", (), {"release"}),
    ("git push origin refs/tags/v2", (), {"release"}),
    ("npm publish --access public", (), {"release"}),
    ("cargo publish", (), {"release"}),
    ("twine upload dist/*", (), {"release"}),
    ("yarn npm publish", (), {"release"}),
    ("git tag -a v0.2.0 -m v0.2.0", (), {"release"}),
    ("git tag v1.2.0 60b9b76", (), {"release"}),
    ("git tag --sort=-creatordate | head -3", (), set()),
    ("git tag -l 'v*'", (), set()),
    ("git tag", (), set()),
    ("git tag --contains HEAD", (), set()),
    ("git push origin main", (), set()),
    ("git push -u origin intake/x-2026-12-14", (), set()),
    ("cargo publish --dry-run", (), set()),
    ("gh release view v1.0.0", (), set()),
    ("gh release list", (), set()),
    # secret_read (field report 2026-11-25, F1): a reader given a secret-looking file is refused once
    ("cut -d= -f1 .env; echo; cut -d= -f1 .env-gcloud | head", (), {"secret_read"}),
    ("cat .env", (), {"secret_read"}),
    ("head -5 config/service-account.json", (), {"secret_read"}),
    ("grep -c . ~/.ssh/id_ed25519", (), {"secret_read"}),
    ("jq keys < gcp-credentials.json", (), {"secret_read"}),
    ("python3 -I -c \"import json;print(list(json.load(open('svc_service_account.json'))))\"", (), {"secret_read"}),
    ("sed -n 1p tls/server.key", (), {"secret_read"}),
    ("cat .env.example", (), set()),                  # a template committed on purpose
    ("ls -l .env .env-gcloud", (), set()),            # metadata, not content
    ("git check-ignore -v .env", (), set()),
    ("file service-account.json", (), set()),
    ("cat ~/.ssh/id_ed25519.pub", (), set()),          # a public key
    ("grep -rn API_KEY src/", (), set()),             # no secret file named
    ("grep -rn credentials src/", (), set()),         # a pattern, not a file
    ("rg 'csrf|credentials:' web/", (), set()),
    ("jq '.env.SOTA_FIELD_REPORTS' ~/.claude/settings.json", (), set()),   # a jq filter, not a file
    ("sed -n 1,40p src/auth/credentials.ts", (), set()),                    # source code
    ("cat certs/tsa-ca.pem", (), set()),                                    # a public certificate
    ("grep -n DATABASE_URL .env", (), {"secret_read"}),                     # the file operand
    ("grep -e PASS -- .env.e2e.local", (), {"secret_read"}),
    ("cat ~/.aws/credentials", (), {"secret_read"}),
    # a redirect target is written, not printed (field report 2026-12-12, F1)
    ("python3 -c 'import secrets; print(secrets.token_hex(16))' > \"$P/master.key\"; chmod 600 \"$P/master.key\"", (), set()),
    ("cat notes.txt > backup.key", (), set()),
    ("sed s/a/b/ in.txt > .env", (), set()),                    # writing a .env is not reading one
    ("cat notes.txt 2> err.key", (), set()),
    ("cat notes.txt >>app.key", (), set()),                     # attached target
    ("cat notes.txt >| app.key", (), set()),
    ("cat .env > copy.txt", (), {"secret_read"}),               # the read beside the write is kept
    ("cat < .env", (), {"secret_read"}),
    ("head -n 3 server.key 2>/dev/null", (), {"secret_read"}),
    ("grep '>' server.key > out.txt", (), {"secret_read"}),     # a quoted '>' is a pattern, not a redirect
    # (command, config true for, expected classes)
    ('git commit -q -S -m "docs: release"', (), {"sign"}),
    ('git add a && git commit -S -F - <<\'EOF\'\nmsg\nEOF', (), {"sign"}),
    ("git -C repo commit --gpg-sign=ABCD -m x", (), {"sign"}),
    ("git rebase --force-rebase --gpg-sign main", (), {"sign"}),
    ("git tag -s v1.0.0 -m v1.0.0", (), {"sign", "release"}),
    ("git commit -m x", ("commit.gpgSign",), {"sign"}),
    ("git tag -a v1 -m v1", ("tag.gpgSign",), {"sign", "release"}),
    ("echo test | gpg --local-user ABCD --clearsign", (), {"sign"}),
    ("gpg -bsa file.tar.gz", (), {"sign"}),
    ("ssh-keygen -Y sign -f key -n file x", (), {"sign"}),
    ("ykman piv keys generate 9c pub.pem", (), {"sign"}),
    ("git log -S needle --oneline", ("commit.gpgSign",), set()),
    ("git commit -m 'mention git commit -S here'", (), set()),
    ("git commit --no-gpg-sign -m x", ("commit.gpgSign",), set()),
    ("git tag -l", ("tag.gpgSign",), set()),
    ("git tag v1", ("tag.gpgSign",), {"release"}),       # unsigned (lightweight), but a release tag
    ("grep -rn 'git commit -S' docs/", (), set()),
    ("cat > RELEASING.md <<'EOF'\nSign the release:\ngit tag -s v1.0.0\nEOF", (), set()),
    ("gpg --card-status", (), set()),
    ("gpg --verify sig.asc", (), set()),
    ("fido2-token -I /dev/hidraw0", (), set()),
    ("ykman info", (), set()),
    ("docker push registry.example/app:candidate-123", (), {"registry"}),
    ("crane tag registry.example/app@sha256:ab release", (), {"registry"}),
    ("skopeo copy --help | grep creds", (), set()),
    ("docker tag a b", (), set()),
    ("sed -i '' 's/x/y/' .github/workflows/ci.yml", (), {"ci_edit"}),
    ("cat > Dockerfile <<'EOF'\nFROM scratch\nEOF", (), {"ci_edit"}),
    ("python3 - <<'EOF'\np='kustomize/workflows/build/workflow-template.yaml'; s=open(p).read()\n"
     "open(p,'w').write(s.replace('a','b'))\nEOF", (), {"ci_edit"}),
    ("cat > /tmp/run.yaml <<'EOF'\napiVersion: argoproj.io/v1alpha1\nkind: Workflow\nEOF\n"
     "kubectl create -f /tmp/run.yaml", (), {"ci_edit"}),
    ("python3 - <<'EOF'\np='docs/notes.md'; s=open(p).read()\ns=s.replace('x','the Containerfile')\n"
     "open(p,'w').write(s)\nEOF", (), set()),
    ("grep -n runs-on .github/workflows/ci.yml", (), set()),
    ("actionlint .github/workflows/ci.yml", (), set()),
    ("trivy image --scanners vuln app:1", (), {"scan"}),
    # prune (2026-12-09): unscoped prunes refuse; a label filter, an rmi, a listing and help do not
    ("podman image prune -f >/dev/null", (), {"prune"}),
    ("podman image prune -f", (), {"prune"}),
    ("docker system prune -af --volumes", (), {"prune"}),
    ("podman volume prune -f", (), {"prune"}),
    ("docker buildx prune -f", (), {"prune"}),
    ("podman image prune -f --filter until=24h", (), {"prune"}),
    ("podman machine ssh -- 'podman image prune -f'", (), {"prune"}),
    ("podman image prune -f --filter label=owner=me", (), set()),
    ("docker image prune --filter 'label=project=x' -f", (), set()),
    ("podman rmi localhost/x:1 localhost/x:2", (), set()),
    ("podman images --format '{{.ID}}'", (), set()),
    ("podman image prune --help", (), set()),
    ("echo 'never run podman image prune here'", (), set()),
    ("trivy --version", (), set()),
    # src_edit (2026-11-20 field report): a source file written through Bash
    ("cat > internal/intel/fetch.go <<'EOF'\npackage intel\nEOF", (), {"src_edit"}),
    ("cat >> cmd/api/main.go <<'EOF'\nfunc x() {}\nEOF", (), {"src_edit"}),
    ("printf 'x' | tee src/app.ts", (), {"src_edit"}),
    ("sed -i '' 's/a/b/' pkg/store/user.go", (), {"src_edit"}),
    ("python3 - <<'EOF'\np='internal/worker/tasks/report_sources.go'\ns=open(p).read()\nopen(p,'w').write(s)\nEOF", (), {"src_edit"}),
    ("grep -rn 'io.ReadAll' --include='*.go' .", (), set()),
    ("cat internal/intel/fetch.go | head", (), set()),
    ("git commit -m 'fix internal/intel/fetch.go'", (), set()),
    ("go test ./internal/... > test-output.txt", (), set()),
    ('S=/x/scratchpad; cd "$S/ans"\ncat > j.py <<\'EOF\'\nimport os\nEOF', (), {"src_edit"}),
    # sibling sweep 2026-11-21: heredoc opener before the redirect, other write forms, read-only paths
    ("cat <<'EOF' > .github/workflows/ci.yml\non: push\nEOF", (), {"ci_edit"}),
    # field report 2026-12-11: the CI path held in a variable assigned earlier in the same command
    ("f=.github/workflows/ci.yml && grep -n x \"$f\" && sed -i '' -e 's/a/b/' \"$f\"", (), {"ci_edit"}),
    ("f=.github/workflows/ci.yml; printf 'x' > \"${f}\"", (), {"ci_edit"}),
    ("f=.github/workflows/ci.yml; grep -n x \"$f\"", (), set()),
    ("F=src/app.py; sed -i '' 's/a/b/' \"${F}\"", (), {"src_edit"}),
    ("sed -i '' 's/a/b/' \"$UNSET_NAME\"", (), set()),
    ("cat <<'EOF' > internal/a.go\npackage a\nEOF", (), {"src_edit"}),
    ("echo x >| internal/a.go", (), {"src_edit"}),
    ("install -m 644 /tmp/x.go -t internal/", (), {"src_edit"}),
    ("dd if=/tmp/x of=internal/a.go", (), {"src_edit"}),
    ("node -e \"require('fs').writeFileSync('src/a.ts','x')\"", (), {"src_edit"}),
    ("python3 - <<'EOF'\nsrc = open('scripts/lib.py').read()\nopen('/tmp/out.txt', 'w').write(src)\nEOF", (), set()),
    # wrappers with flag values, and inner commands through heredocs and -c
    ("sudo -u root pkill -f worker", (), {"cmdline_kill"}),
    ("nice -n 10 pkill -f worker", (), {"cmdline_kill"}),
    ("timeout -s KILL 10 pkill -f worker", (), {"cmdline_kill"}),
    ("ssh vm <<'EOF'\npkill -f worker\nEOF", (), {"cmdline_kill"}),
    ("ssh vm bash -s <<'EOF'\ngh pr merge 1 | tail -1; git switch main\nEOF", (), {"gate_chain"}),
    ("ssh vm 'cat > /tmp/notes.txt' <<'EOF'\npkill -f worker\nEOF", (), set()),
    ("ssh host 'git tag -s v1 -m x'", (), {"sign"}),
    ("bash -c 'git commit -m x'", ("commit.gpgSign",), set()),
    ("pgrep -f worker | xargs -r kill -9", (), {"cmdline_kill"}),
    ("for p in $(pgrep -f worker); do kill $p; done", (), {"cmdline_kill"}),
    ("kill $(ps aux | grep worker | awk '{print $2}')", (), {"cmdline_kill"}),
    ("pgrep -f worker | wc -l", (), set()),
    ("F=internal/a.go; python3 - <<EOF\nopen(\"$F\", 'w').write('package a')\nEOF", (), {"src_edit"}),
    ("python3 - <<'EOF'\np = 'scripts/hook.py'; s = open(p).read()\ncases = ['/w/Tests/A.swift', 'internal/a.go']\n"
     "open(p, 'w').write(s)\nEOF", (), {"src_edit"}),
    ("python3 - <<'EOF'\np = 'docs/notes.md'; s = open(p).read()\ncases = ['internal/a.go']\nopen(p, 'w').write(s)\nEOF",
     (), set()),
    ("command -v fido2-token ykman", (), set()),
    ("ssh vm 'command -v ykman; fido2-token -L'", (), set()),
    ("python3 - <<'EOF'\ncases = ['for p in $(pgrep -f w); do kill $p; done']\nEOF", (), set()),
    # gate_chain (2026-11-21 field report): the incident, verbatim apart from the names
    ("gh pr merge 42 --rebase 2>&1 | tail -2; git stash push -u -q -m wip && git switch -q main && "
     "git pull -q --ff-only && git switch -q -c feat/x && git stash pop -q", (), {"gate_chain"}),
    ("gh pr merge 47 --squash 2>&1 | tail -1; git switch -q main && git pull -q --ff-only", (), {"gate_chain"}),
    ("git push -q origin feat\ngit switch main", (), {"gate_chain"}),
    ("git pull --ff-only; git branch -D old", (), {"gate_chain"}),
    ("gh pr merge 42 --rebase && git switch -q main && git pull -q --ff-only", (), set()),
    ("gh pr merge 709 --squash; echo \"rc=$?\"; gh pr view 709 --json state; git pull -q --ff-only", (), set()),
    ("gh pr merge 1; gh pr view 1 -q .state | grep -q MERGED && git switch main", (), set()),
    ("git merge --abort; git switch main", (), set()),
    ("git stash list; git switch main", (), set()),
    ("git log --oneline -3; git switch main", (), set()),
    ("echo 'gh pr merge 1; git switch main' > notes.txt", (), set()),
    # cmdline_kill (2026-11-21 field report; rules/09 §5c)
    ("pkill -INT -f 'pytest tests/ -q'; sleep 1", (), {"cmdline_kill"}),
    ("pkill --full 'node server.js'", (), {"cmdline_kill"}),
    ("kill $(pgrep -f 'python3 run.py')", (), {"cmdline_kill"}),
    ("pkill -9 firefox", (), set()),
    ("pkill -P $$ -f 'sleep 3000'", (), set()),
    # nested and remote: the 2026-10-24 incident's shape (a remote shell carrying the pattern)
    ("ssh vm 'pkill -f run_vllm.sh'", (), {"cmdline_kill"}),
    ("ssh -p 2222 -o BatchMode=yes u@vm \"pkill -f 'python3 app.py'\"", (), {"cmdline_kill"}),
    ("bash -lc 'pkill -f worker'", (), {"cmdline_kill"}),
    ("podman exec -u root ctr pkill -f server", (), {"cmdline_kill"}),
    ("kubectl exec pod-0 -- pkill -f server", (), {"cmdline_kill"}),
    ("ssh vm 'cd repo && git pull; git switch -c x'", (), {"gate_chain"}),
    ("ssh vm 'pgrep -f run_vllm.sh'", (), set()),
    ("bash -c 'set -euo pipefail; git push -q origin x | tail -1; git switch main'", (), set()),
    ("set -e; git pull --ff-only; git switch -c x", (), set()),
    ("set -e; git pull --ff-only | tail -1; git switch -c x", (), {"gate_chain"}),
    ("gh pr merge 5 --squash 2>&1 | tail -1 && git switch -q main", (), {"gate_chain"}),
    ("set -euo pipefail; git push 2>&1 | tail -1; git switch main", (), set()),
    ("set -o pipefail; git push | tail -1 && git switch main", (), set()),
    ("ssh vm uptime", (), set()),
    ("bash -c 'echo pkill -f x'", (), set()),
    ("pgrep -f 'python3 run.py'", (), set()),
    ("kill -INT \"$PID\"", (), set()),
    ("grep -n 'pkill -f' docs/notes.md", (), set()),
]


def self_test() -> int:
    import tempfile
    from pathlib import Path
    fails = 0
    # Every claim below, and the code-rules hook it calls, writes state under the config dir: keep it
    # out of the user's real one for the whole run.
    cfg_tmp = tempfile.TemporaryDirectory()
    os.environ.pop("CLAUDE_PLUGIN_DATA", None)
    os.environ["CLAUDE_CONFIG_DIR"] = cfg_tmp.name
    if not state_root().startswith(cfg_tmp.name):
        print("FAIL state_root() ignores CLAUDE_CONFIG_DIR: %s" % state_root())
        return 1
    # F-03 (external review of v1.68.2): a state folder this user cannot use turns the refusal into a
    # note that says why, never a silent pass and never a refusal that repeats on every retry.
    blocked = os.path.join(cfg_tmp.name, "blocked")
    with open(blocked, "w", encoding="utf-8") as f:
        f.write("a file where the folder should be")
    ev0 = {"tool_name": "Bash", "tool_input": {"command": "git commit -S -m x"}, "session_id": "f03"}
    out0 = (decide(ev0, os.path.join(blocked, "s")) or {}).get("hookSpecificOutput") or {}
    if out0.get("permissionDecision") or "state folder is unusable" not in out0.get("additionalContext", ""):
        fails += 1
        print("FAIL an unusable state folder did not turn the signing refusal into a note: %r" % out0)
    for cmd, cfg, want in CASES:
        got = classify(cmd, None, lambda k, _w, cfg=cfg: k in cfg)
        if got != want:
            fails += 1
            print("FAIL classify(%r) = %s, want %s" % (cmd[:70], sorted(got), sorted(want)))
    with tempfile.TemporaryDirectory() as d:
        sd = os.path.join(d, "s")
        ev = {"tool_name": "Bash", "tool_input": {"command": "git commit -S -m x"}, "session_id": "t"}
        first, second = decide(ev, sd), decide(ev, sd)
        if not (first and first["hookSpecificOutput"].get("permissionDecision") == "deny"):
            fails += 1
            print("FAIL the first signing command of a session was not refused")
        if second is not None:
            fails += 1
            print("FAIL a repeated signing command was refused again")
        ev2 = {"tool_name": "Bash", "tool_input": {"command": "docker push r/a:1 && trivy image r/a:1"}, "session_id": "t"}
        out = decide(ev2, sd)
        ctx = (out or {}).get("hookSpecificOutput", {}).get("additionalContext", "")
        if "permissionDecision" in (out or {}).get("hookSpecificOutput", {}) or "§3" not in ctx or "§13.6" not in ctx:
            fails += 1
            print("FAIL a registry + scan command did not get both notes as context, without a decision")
        if not ctx or (out or {}).get("additionalContext") != ctx or "additionalContext" in (first or {}):
            fails += 1
            print("FAIL a note must also carry the top-level copy Copilot reads, and a refusal must not")
        if decide(ev2, sd) is not None:
            fails += 1
            print("FAIL a context note was repeated in the same session")
        evr = {"tool_name": "Bash", "tool_input": {"command": "git tag -a v1.0.0 -m v1.0.0"}, "session_id": "t"}
        outr = (decide(evr, sd) or {}).get("hookSpecificOutput", {})
        if "permissionDecision" in outr or "04-commits-branches-releases.md" not in outr.get("additionalContext", ""):
            fails += 1
            print("FAIL a release tag did not get the release note as context, without a decision")
        if decide({**evr, "tool_input": {"command": "gh release create v1.0.0"}}, sd) is not None:
            fails += 1
            print("FAIL the release note was repeated in the same session")
        if decide({"tool_name": "Edit", "tool_input": {"command": "git commit -S"}}, sd) is not None:
            fails += 1
            print("FAIL a non-Bash tool was acted on")
        for cls, cmd in (("gate_chain", "gh pr merge 3 --rebase | tail -1; git switch -q main"),
                         ("cmdline_kill", "pkill -f 'pytest tests/'"),
                         ("prune", "podman image prune -f")):
            evk = {"tool_name": "Bash", "tool_input": {"command": cmd}, "session_id": "t"}
            first, second = decide(evk, sd), decide(evk, sd)
            reason = ((first or {}).get("hookSpecificOutput") or {}).get("permissionDecisionReason", "")
            if not (first and first["hookSpecificOutput"].get("permissionDecision") == "deny" and reason == NOTES[cls]):
                fails += 1
                print("FAIL the first %s command of a session was not refused with its note" % cls)
            if second is not None:
                fails += 1
                print("FAIL a repeated %s command was refused again" % cls)
    with tempfile.TemporaryDirectory() as d:
        import uuid
        ev3 = {"tool_name": "Bash", "session_id": "t-" + uuid.uuid4().hex, "transcript_path": "",
               "tool_input": {"command": "cat > internal/intel/fetch.go <<'EOF'\npackage intel\n"
                              "func get(c *http.Client, u string) { resp, _ := c.Get(u); "
                              "body, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20)); _ = body }\nEOF"}}
        ctx = ((decide(ev3, os.path.join(d, "s")) or {}).get("hookSpecificOutput") or {}).get("additionalContext", "")
        if "code-rules hook" not in ctx or "rules/" not in ctx:
            fails += 1
            print("FAIL a Go file written by a heredoc did not get the code-rules note: %r" % ctx[:160])
    # 2026-12-12 field report: one heredoc edited a .md (prose) and setup.sh through a helper taking the
    # path (a computed target); a trigger word in the prose was credited to setup.sh. Known-bad arms carry
    # "role"; each must give setup.sh its language note and no authorization rules file.
    with tempfile.TemporaryDirectory() as d:
        import uuid
        for prose in ("needs an os:operator-or-higher role to restart a service",
                      "needs an elevated role to restart a service", "needs elevated rights", "x"):
            mixed = ("python3 -I - <<'EOF'\nfrom pathlib import Path\ndef sub(path, old, new):\n"
                     "    p = Path(path); p.write_text(p.read_text().replace(old, new))\n"
                     "sub('docs/review.md', 'TBD', '%s')\nsub('setup.sh', '# a', '# b')\nEOF" % prose)
            evm = {"tool_name": "Bash", "tool_input": {"command": mixed}, "session_id": "m-" + uuid.uuid4().hex,
                   "transcript_path": ""}
            ctx = ((decide(evm, os.path.join(d, uuid.uuid4().hex)) or {}).get("hookSpecificOutput") or {}).get(
                "additionalContext", "")
            if "03-authorization" in ctx or "setup.sh" not in ctx:
                fails += 1
                print("FAIL prose bound for a .md was matched as setup.sh's code (%r): %r" % (prose, ctx[:200]))
    for c, p, want in (("cat > a.py <<'EOF'\nimport os\nEOF\necho role > b.md", "a.py", "import os"),
                       ("sed -i 's/x/role/' setup.sh && echo hi", "setup.sh", "sed -i 's/x/role/' setup.sh"),
                       ("f=src/a.py; tee \"$f\" <<'EOF'\nprint(1)\nEOF", "src/a.py", "print(1)"),
                       ("python3 - <<'EOF'\nopen(sys.argv[1], 'w').write('role')\nEOF", "x.sh", "")):
        if written_content(c, p) != want:
            fails += 1
            print("FAIL written_content(%r, %r) = %r, want %r" % (c[:50], p, written_content(c, p), want))
    got = src_paths("python3 - <<'EOF'\np = 'scripts/hook.py'; s = open(p).read()\ncases = ['/w/Tests/A.swift']\n"
                    "open(p, 'w').write(s)\nEOF")
    if got != ["scripts/hook.py"]:
        fails += 1
        print("FAIL a script's named write target was not the only path: %s" % got)
    got = src_paths('S=/x/scratchpad; cd "$S/ans"\ncat > j.py <<\'EOF\'\nimport os\nEOF')
    if got != ["/x/scratchpad/ans/j.py"]:
        fails += 1
        print("FAIL a relative write after cd did not resolve under that directory: %s" % got)
    # the extension list must match the code-rules hook's language map, or a language falls through
    import importlib.util
    spec = importlib.util.spec_from_file_location("crh", os.path.join(os.path.dirname(os.path.realpath(__file__)), "code-rules-hook.py"))
    crh = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(crh)
    exts = {e for e in crh.LANG_SKILL}
    covered = {e for e in exts if SRC_PATH.search("a." + e)}
    if covered != exts:
        fails += 1
        print("FAIL src_edit misses code-rules languages: %s" % sorted(exts - covered))
    for cls, text in NOTES.items():
        for path in re.findall(r"(/\S+?\.md)", text):
            if not Path(path).is_file():
                fails += 1
                print("FAIL the %s note names a missing file: %s" % (cls, path))
    print("self-test: %s (%d classify cases)" % ("ok" if not fails else "FAILED %d" % fails, len(CASES)))
    return 1 if fails else 0


if __name__ == "__main__":
    if "--self-test" in sys.argv[1:]:
        sys.exit(self_test())
    if "--replay" in sys.argv[1:]:
        rest = [a for a in sys.argv[1:] if a != "--replay"]
        sys.exit(replay(rest[0] if rest else "~/.claude/projects"))
    sys.exit(main())
