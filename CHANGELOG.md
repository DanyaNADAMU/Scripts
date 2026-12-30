# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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
