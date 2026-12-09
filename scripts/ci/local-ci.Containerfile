# The Linux runner for scripts/local-ci.py: stands in for GitHub's ubuntu-latest, which was
# "ubuntu-26.04" in the job log of run 48328994927 (2026-12-09). Change the base with that label.
#
# Pinned by digest (sota-devsecops rules/04): a tag moves, and a moved tag silently changes what
# every local run tests against. To refresh: `podman pull docker.io/library/ubuntu:26.04`, then
# `podman image inspect docker.io/library/ubuntu:26.04 --format '{{.Digest}}'`.
FROM docker.io/library/ubuntu:26.04@sha256:59ece4bf6b7ecc5850550e13c2703fd252715fa4b0108bddb402651f68274c4c

# What the hosted runner has preinstalled and ci.yml relies on (git, python3 with venv, shellcheck,
# curl, jq, sudo), plus python3-yaml, which local-ci.py uses to read ci.yml. zsh, ugrep and ripgrep
# are what ci.yml installs per run; having them here is the cache, and ci.yml's own install steps
# still run and find them current. A layer cache keys on this text, not on what apt fetches
# (rules/16 §16.2a), so local-ci.py rebuilds with --pull when the image is older than 7 days.
RUN apt-get update -qq \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends \
      git python3 python3-venv python3-yaml shellcheck curl ca-certificates jq sudo \
      zsh ugrep ripgrep xz-utils file \
 && rm -rf /var/lib/apt/lists/*

# The hosted runner runs steps as an unprivileged user with passwordless sudo. Root would pass a
# probe that relies on a permission being refused, so the steps run as `runner` too.
RUN useradd --create-home --uid 1001 runner \
 && echo 'runner ALL=(ALL) NOPASSWD:ALL' > /etc/sudoers.d/runner \
 && chmod 0440 /etc/sudoers.d/runner \
 && git config --system --add safe.directory '*'
# safe.directory: podman machine's file mount on macOS reports a directory's owner as 0 or as the
# container user from one call to the next (measured 2026-12-09, with and without keep-id), and git
# then refuses the repository as "dubious ownership". Each container holds only its own job's
# repositories, so trusting all of them changes nothing a hosted runner would check.

# Numeric, so a runtime check for non-root can verify it. `sudo` stays although
# sota-devsecops rules/04 §4.2 says no sudo: ci.yml's own steps call `sudo apt-get`.
USER 1001
WORKDIR /home/runner
# The pip cache volume local-ci.py mounts here starts with this directory's owner, so pip can
# write it. pip still checks every hash (--require-hashes), so a cached wheel is verified.
RUN mkdir -p /home/runner/.cache/pip
