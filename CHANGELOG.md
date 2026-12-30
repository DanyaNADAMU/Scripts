# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

A release section is written before the tag is created; a tag without a section
is a release without a description.

## [Unreleased]

### Changed

- **Published versions are write-once.** `media publish` (and
  `media build --publish`) now refuses to write into a `<asset>/<version>/` that
  already contains files, because the CDN serves those paths as `immutable` for
  a year: a rewrite is invisible to every client that already cached it. A fix is
  a new version; `--republish` is the explicit escape hatch for a version that
  never left the build host, and `--delete` (which removes files from a published
  version) requires it. The check runs before the first byte is written and also
  under `--dry-run`, so a dry run cannot promise something the real run refuses.

## [v1.2.3] - 2026-12-30

### Changed

- **`media publish` projects a build into a local CDN directory**, and
  `media build --publish` chains it after a successful build. `generated/` is
  copied flat into `<asset>/<version>/`, `signed/` into `<version>/signed/`, the
  manifest is written as strict JSON with the `watermark` object removed, and the
  plain-text `latest` pointer is written last. Sources, proofs and dotfiles are
  never published. Destination comes from `--cdn` / `$MEDIA_CDN`; no path is
  compiled in.
- **SSH-agent signing asks once, not twice.** With an Ed25519 key bound by
  `media keys gen --agent`, the C2PA signing key is derived in RAM (HKDF over one
  agent signature) and the same signature yields the watermark secret, so a build
  shows a single Bitwarden `[Authorize]` window. Distinct keys still cost two.
- **Signing fails closed.** A locked or refusing agent, a missing key, an
  unresolvable Bitwarden item and a missing watermark secret are hard errors; the
  host-derived `sha256(nodename-login-NADAMU)` fallback is gone, so an
  unverifiable release can no longer be produced silently.
- **`manifest.signed.sizes` is honoured.** It was written by the manifest
  generator but read as `signed.targets`, so configured signed sizes never
  rendered; `targets` is still accepted with a deprecation warning.
- **Rebuilds drop stale outputs.** Files in `generated/` that the current
  manifest no longer produces are removed (`--keep-stale` keeps them).
- **Signed WebP keeps its quality.** Re-encoding after watermarking no longer
  falls back to Pillow's lossy `quality=80` default.
- **No favicon for non-square masters**, and an SVG in `to_sign/` no longer leaks
  into `generated/` when the manifest omits `svg` from `formats`.
- **The watermark value is no longer printed** in build logs, and the derived
  secret prefix is gone from `keys gen --agent` output.

### Added

- **`media` fish completion covers arguments, not just subcommands.** Asset and
  version names come from `$ICONS_DIR`, `keys use` offers `agent`/`ssh-agent`/
  `local`, `keys gen` and `build` offer their own flags, `--resize-mode` offers
  its four values, and path options complete directories while every other
  argument stops offering the whole home directory.
- `tests/test_media.py`: publication contract (layout, exclusions, `latest`
  semantics, `--delete`, `--dry-run`, redaction, re-publish over `0444`) and
  agent-backed signing (single prompt, exact key selection, fail-closed paths).

### Fixed
- **`media keys show` describes the certificate mode it is actually in.** With an
  Ed25519 key bound by `media keys gen --agent`, the C2PA signing key is derived in
  RAM per build, so the screen now says one `[Authorize]` prompt and a derived
  in-memory key instead of claiming "0 bytes in RAM"; the legacy agent-key mode
  still reports two prompts. The hint shown for local credentials no longer
  promises "zero keys in RAM / disk".

- `scripts doctor` reports `/usr/bin` as the install path when the package owns
  the files. It printed `/usr/local/bin`, a directory this manager writes to and
  which the package never uses, so the reported path and the reported channel
  contradicted each other.

- `scripts update` no longer writes a second copy of a package-provided binary
  into a directory that precedes `/usr/bin` in `PATH`. With the packaged install
  it put unmanaged copies in `/usr/local/bin` that shadowed the package: pacman
  kept reporting a healthy install while every command executed the copy, and
  the `sshfs` shim replaced the distribution binary of the same name. A system
  sync now refuses when `/usr/bin/scripts` belongs to `pacman`, utilities
  provided by another package are skipped by name, existing shadowing copies are
  listed with the `rm` that removes them, and `scripts doctor` reports which
  channel is actually installed.

- **Agent-bound certificates can sign again.** `media keys gen --agent` wrote a
  leaf certificate marked as a CA (`ca=True`, `key_cert_sign=True`), which libc2pa
  rejects with "the certificate is invalid"; the leaf is now an end-entity
  certificate. Anyone who bound keys with `--agent` before this change must re-run
  `media keys gen --agent`.

## [v1.2.2] - 2026-12-30

### Fixed

- The stable `packaging/aur/scripts` package could not build: it installs
  `LICENSE` into `/usr/share/licenses`, and `v1.2.1` was tagged before the file
  existed. The recipe still described a tag that could not satisfy it. CI now
  builds that tree instead of only the root `PKGBUILD`, and rejects a recipe
  whose `pkgver` leads the manager's `VERSION` (it may lag one release, since an
  archive's `sha256` cannot exist before the tag).

### Added

- `packaging/aur/`: a stable `scripts` package built from the release tag with a
  real `sha256`, and a generated `scripts-git` VCS package. `scripts` is what a
  laptop should install: `main` is not an install source, so the version and the
  checksum move only with a tag. CI fails if `scripts-git` drifts from the root
  `PKGBUILD`.
- `LICENSE`: the `PKGBUILD` declared MIT while the repository carried no licence
  file, which is not a licence.
- `# SPDX-License-Identifier: 0BSD` in `hooks/pacman/99scripts.hook`: `package()`
  installs that file, which makes it a packaging source under RFC 0040, not
  software covered by the upstream licence.

### Changed

- **The packaging files declare their own licence (`0BSD`).** `PKGBUILD` now
  carries `SPDX-License-Identifier: 0BSD` with a comment separating it from the
  upstream `MIT` in `license=()`, because Arch Linux RFC 0040/0052 licenses the
  packaging sources, not the packaged software. No behaviour changes.

## [v1.2.1] - 2026-12-30

### Fixed

- `scripts update` honoured `SCRIPTS_REF` for single-file downloads but still
  fetched the whole tree from `archive/refs/heads/main.tar.gz`, so a pinned host
  silently installed the moving `main` snapshot. The archive URL now uses the
  requested ref, which is what makes the Ansible pin real.

### Fixed

- `.allowed_signers` listed two keys, neither of which signs commits in this
  repository: `git verify-commit` and `git tag -v` failed for every commit on
  `main`, so the "signed and verifiable" claim in `SECURITY.md` could not be
  checked and the release gate could not pass. The agent signing key is now
  listed.

## [v1.2.0] - 2026-12-30

### Added

- **`rclone-crypt-mirror`**: one-way mirror of a cloud tree into a local
  directory that decrypts every `crypt` remote configured inside it and copies
  everything else verbatim. No manifest and no state file: `rclone.conf` is the
  only input, so adding or removing a key changes the next run's behaviour on
  its own. A subtree is decrypted via additive `rclone copy`, verified name by
  name, and only then cleaned up with `rclone sync`, so a wrong key (which
  rclone reports as a successful run that transferred nothing) fails loudly
  instead of emptying a decrypted subtree; the raw ciphertext is copied
  alongside as a fallback. Backend tuning is passed through `--rclone-arg`, the
  destination is locked, an empty source never wipes a populated mirror, and
  unchanged files keep their inode and modification time for fast incremental
  backups. Man page and bash, zsh and fish completions included.
- **`AGENTS.md` and task-gated hooks**: the repository had no rules file, so the
  conformance gate could not be satisfied. Adopted ruleset 2 together with the
  template hooks that enforce the task trailer, the signature and the ADR and
  context-budget checks at commit time.
- **`tests/` and `.github/workflows/tests.yml`**: the repository had no test
  gate. Unit tests cover discovery, path arithmetic, filter escaping and the
  guards; integration tests drive a real `rclone` binary against `local` plus
  `crypt` fixtures in a temporary directory, offline, including the wrong-key,
  missing-folder, lifecycle, locking and signal paths.
- `docs/{en,ru}/policy.md`: supported platforms, the updater exception and the
  durable opt-out, in both languages.
- `docs/STANDARDS.md` §6–§9: shell portability contract, supported platforms,
  invocation policy, release and distribution rules.
- `scripts autoupdate run`: the single gate (opt-out marker → shared 24 h stamp
  → shared lock) every automatic mechanism now calls.
- `scripts autoupdate check`: compare the installed version with the newest
  release tag, report it, write nothing. Used by the ALPM hook on Arch, where
  the installed files belong to `pacman`.
- `scripts autoupdate disable` writes a persistent opt-out marker
  (`/var/lib/scripts` or `~/.local/state/scripts`) that later
  `scripts update` runs honour.
- Package ownership guard: `scripts update` refuses to overwrite a file owned by
  the package manager and names `paru -Syu` instead.
- `install.sh --ref <tag|sha>` and `SCRIPTS_REF`: an unattended bootstrap can
  name the release it installs instead of resolving the moving `main` branch.
- `.github/workflows/release.yml`: a tag-triggered release that refuses an
  unsigned tag, a tag off `main`, or a missing CHANGELOG section, and publishes
  the source archive plus `SHA256SUMS` covering it and the pinned `install.sh`.

### Changed

- The updater is installed by default: `apt` hook + systemd system timer for a
  system install on Debian, systemd user timer for a user install, check-only
  ALPM hook for the Arch package.
- All mechanisms share one 24 h stamp and one lock; previously the apt hook and
  the daily timer could each sync within the same day.
- The ALPM hook narrows from `Target = *` on every upgrade to the
  `scripts-git` package and calls `autoupdate check --quiet`.
- `scripts check_dependencies` no longer installs `uv` from the automatic path;
  the background hook reports instead. `scripts doctor --fix` still installs.
- `uv` is an optional dependency of the Arch package; `pkgver` derives from the
  release tag.
- `pkgver` collapses `git describe`'s `-0-g<sha>` at an exact tag, so the version
  is `1.2.0` rather than `1.2.0.r0.g<sha>`; the packaging CI no longer diffs the
  derived `pkgver` line, which a committed `.SRCINFO` cannot pin.

### Fixed

- README no longer claims macOS support, `sh` flag completion, or SHA-256
  verification of downloads.
- Shell-specific guidance (`PATH`, startup hooks) is printed in the dialect of
  the caller's `$SHELL`.
- `scripts autoupdate disable` no longer chmods the tracked
  `.githooks/post-merge`; it unsets `core.hooksPath` instead.
