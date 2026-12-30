---
project: Scripts
ruleset: 2
class: content
staging: none
production: none
summary: Portable CLI utilities for the owner's workstation and servers, installed into PATH by one manager.
---

# Scripts — Project Rules

## What this is

Self-contained command-line utilities for a single owner's ecosystem: servers,
workstations, media pipelines. There is no service and no deploy target — the
repository ships executables. `manifest.txt` is the single source of truth for
what exists; `scripts` installs and verifies it, `PKGBUILD` builds an Arch
package from the same file.

## Non-negotiables

- A utility that is not declared in `manifest.txt` does not exist: neither
  `scripts update|list|doctor` nor the package will see it.
- Utilities stay portable. No hardcoded home paths, host names, remote names or
  distribution assumptions in code; environment-specific values arrive as flags,
  environment variables, or the caller's own configuration file.
- Sibling tools are compatibility surface. Changing behaviour of
  `backup-seadrive`, `bisync-synced` or `backup-seafile` is its own task, not a
  side effect of a neighbouring change.
- A documented example must be pastable. Docs and man pages use POSIX `sh`
  syntax only, because the reader may be in `sh`, `bash`, `zsh` or `fish`.

## Module boundaries

- `scripts` — the manager. Bash, may not be sourced, may not import utility code.
- `server/`, `desktop/`, `media/` — one executable per file; no cross-imports
  between utilities and no shared library unless it earns a `common/` entry.
- `docs/man/man1/` and `completions/` — mirrors of a utility's CLI. A new flag
  without its completion and man entry is an incomplete change.

## Routing — read before acting

| Before you… | Read |
|---|---|
| write or review a utility's code | `docs/STANDARDS.md` |
| add, rename or remove a command | `manifest.txt`, `README.md` catalog |
| change the package build | `PKGBUILD`, `.SRCINFO` |
| touch a backup or sync utility | that utility's man page and `--help` |

## Conventions

- Bash: `set -euo pipefail`, mandatory metadata header, `-h`/`--help` that exits `0`.
- Python: `#!/usr/bin/env -S uv run --script` with PEP 723 metadata; stdlib-only
  when the utility runs from a `systemd` unit or a backup hook.
- Meaningful exit codes; diagnostics on `stderr`; no progress output when not on
  a TTY.
- `CHANGELOG.md`: a line under `## [Unreleased]` in the pull request that changes
  behaviour.
