# Scripts Engineering Standards

This document establishes the mandatory architectural and coding standards for all utilities maintained in the `scripts` repository.

---

## 1. Directory Structure & Organization

All scripts must reside in one of the approved category directories:

* **`server/`** — Server administration, provisioning, systemd units, network routing, and container daemons.
* **`desktop/`** — Workstation utilities, display managers (Wayland, Niri), audio systems, and local workflows.
* **`media/`** — Cryptographic attestation (C2PA), steganographic watermarking, media transformation, and timestamping.
* **`common/`** — Shared helper libraries (sourced, not directly executed).

Files must use single-word or snake_case naming for sources (`setup_user.sh`, `media.py`), while installed command names must use kebab-case or concise single-word names (`setup-user`, `media`).

---

## 2. Mandatory Metadata Header

Every script must begin with a standardized header block containing:
1. Script file name.
2. Category name.
3. Concise one-line description.
4. Target operating system/environment.
5. Runtime dependencies.
6. Usage synopsis.

### Bash Example:
```bash
#!/usr/bin/env bash
# ==============================================================================
# Script:      setup_user.sh
# Category:    server
# Description: Provisions a new Linux user with Zsh, SSH keys, and rootless Podman.
# Target:      Linux server (systemd)
# Requires:    bash, systemd, podman (optional)
# Usage:       sudo ./setup_user.sh [--help]
# ==============================================================================
```

### Python Example:
```python
#!/usr/bin/env -S uv run --script
"""
Script:      media.py
Category:    media
Description: Unified media lifecycle: C2PA attestation, steganography & Bitcoin timestamping.
Target:      Linux (Debian, Arch/CachyOS)
Requires:    python >= 3.11, uv
Usage:       media [command] [options]
"""
```

---

## 3. Mandatory CLI Self-Documentation (`--help`)

Every script must implement `-h` and `--help` flags:
* Must output a clear usage synopsis, list of arguments/flags, and examples.
* Must exit with status code `0`.
* In Bash scripts, use a `show_help()` function and `getopts` or a `case "$1"` parser.
* In Python scripts, use standard `argparse` or `click`.

---

## 4. Error Handling & Robustness

### Shell Scripts:
* Must use strict mode:
  ```bash
  set -euo pipefail
  ```
  *(Or `set -e` if pipefail/nounset is incompatible with specific external environments).*
* Must validate required inputs and tool availability (`command -v <tool>`).
* Must provide clear error messages to `stderr` (`>&2 echo "Error: ..."`).
* Must use meaningful exit codes (`0` for success, non-zero for failures).

### Python Scripts:
* Must catch anticipated exceptions gracefully and output human-readable messages.
* Must avoid polluting the system Python environment; scripts should specify dependencies in PEP 723 inline script metadata for seamless execution via `uv run`.

---

## 5. Documentation, Man Pages & Completions

For every user-facing utility added to the repository:
1. **Manifest Entry:** An entry must be added to `manifest.txt`:
   ```text
   <path_in_repo>:<installed_name>:<category>:<one_line_description>
   ```
2. **Man Page:** A corresponding troff manual page should be placed in `docs/man/man1/<installed_name>.1`.
3. **Shell Completions:** Completions must be added for every shell that has a
   completion mechanism: `completions/bash/<installed_name>`,
   `completions/zsh/_<installed_name>` and
   `completions/fish/<installed_name>.fish`.

---

## 6. Shell Portability Contract

Every utility is an **executable file**, never a sourced library and never a
shell function. The caller's interactive shell is irrelevant: `sh`/`dash`,
`bash`, `zsh` and `fish` must observe identical arguments, exit codes, stdout
and stderr.

- The shebang is part of the contract: `#!/usr/bin/env bash` for shell
  utilities. Python utilities that need third-party packages use
  `#!/usr/bin/env -S uv run --script` with PEP 723 metadata; stdlib-only
  utilities — including anything a systemd unit or a backup hook starts — keep
  `#!/usr/bin/env python3` so they run without `uv`. `/bin/bash` and a bare
  interpreter path are violations.
- Flag completion exists for `bash`, `zsh` and `fish`. `sh` has no completion
  mechanism; it is reported as N/A and never advertised as supported.
- Documented examples are POSIX `sh` and must pass `dash -n`.
- Anything shell-specific — `PATH`, exported variables, shell startup hooks — is
  printed in the dialect of the running `$SHELL`: `export NAME=value` for
  bash/zsh, `fish_add_path` and `set -gx` for fish.
- Output is plain text when stdout is not a TTY: no ANSI escapes, no progress
  bars, no spinner. `-h` and `--help` exit `0` everywhere.

## 7. Supported Platforms

Exactly two machine classes are supported and tested:

| Class | Platform | Delivery |
|---|---|---|
| Servers | Debian 12/13 | `Infra/roles/scripts`, pinned tag |
| Workstation | Arch Linux / CachyOS | AUR `scripts-git` package, or user-scope symlinks |

macOS and other platforms are **not** targets. A header claiming
`Cross-platform` or `Linux / macOS` is a documentation defect: the code uses GNU
`sed -i`, `stat -c`, systemd units and `/run/lock`, none of which are portable to
BSD userlands.

## 8. Invocation Policy

No utility schedules itself.

- No `.desktop` autostart entries, no systemd units, no cron entries and no
  edits to `~/.bashrc`, `~/.zshrc` or `~/.config/fish/config.fish` as a side
  effect of installing or updating.
- Persistence requires an explicit verb: `scripts autoupdate enable`,
  `<utility> --setup-timer`, `<utility> --install-service`,
  `scripts nautilus install`. The verb prints what will run, when and where,
  and asks for confirmation unless `-y` was given.
- A utility may be **autonomous** — it must behave correctly unattended when
  invoked. That describes its robustness, not a permission to schedule itself.

### The single exception: the updater

The package updater is installed by default and is the only component allowed to
run without a fresh human decision. It is bounded as follows:

- Every mechanism runs `scripts autoupdate run`, which applies, in order: the
  opt-out marker, the shared 24-hour stamp, the shared lock.
- `scripts autoupdate disable` writes the marker into the state directory
  (`/var/lib/scripts` or `~/.local/state/scripts`). Every later
  `scripts update` honours it; without the marker a "disable" is undone by the
  next sync.
- When the installed binaries are owned by the package manager (Arch `/usr/bin`),
  every mechanism degrades to **check-only**: compare the installed version with
  the newest tag, report to the journal and `notify-send`, write nothing.
- The automatic path never installs dependencies. It reports them; installation
  is `scripts doctor --fix` or `--install-deps`.
- Network access is announced. Offline is a normal degraded mode, never a silent
  skip.

## 9. Release and Distribution

- `main` is not an install source. Installations are pinned to a signed tag
  `vX.Y.Z` with a matching `CHANGELOG.md` section and a `SHA256SUMS` file.
- `PKGBUILD` derives `pkgver` from the tag; the constant in `scripts` is only a
  fallback for an untagged checkout.
- `scripts update` writes only inside its own directories: `~/.local/bin`,
  `/usr/local/bin`, man pages, completions and the state directory. When a
  target file is owned by the package manager, the manager refuses the sync and
  names the correct command instead of overwriting it.
- A package is the only owner of what it ships, and no directory the manager
  writes to may shadow it: `~/.local/bin` and `/usr/local/bin` both precede
  `/usr/bin` in `PATH`, so a copy there wins at exec time while `pacman` keeps
  updating the file nobody runs. When `/usr/bin/scripts` is package-owned, the
  manager therefore refuses a system sync and points at `pacman -Syu`; a
  utility another package provides (`sshfs` is the case in point) is never
  installed under that name, and user scope requires an explicit `--scope user`.
- `uninstall` removes every artefact it created: binaries, man pages,
  completions, units, hooks, cron entries, the opt-out marker and the state
  directory.
