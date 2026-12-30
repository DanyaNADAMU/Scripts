# scripts

Centralized repository of automation utilities, server administration tools, workstation workflows, and cryptographic media attestation scripts for the `nada.mu` ecosystem.

All commits are cryptographically signed with SSH Ed25519 (`git@nada.mu`) and anchored into the Bitcoin blockchain via OpenTimestamps (`git-ots`).

---

## Directory Structure & Architecture

```text
scripts/
├── .github/workflows/       # CI & OpenTimestamps blockchain anchoring
├── .githooks/               # Git post-commit & pre-push hooks
├── .allowed_signers         # Canonical trusted SSH commit signers
├── SECURITY.md              # Security policy & disclosure guidelines
├── manifest.txt             # Single source of truth for all declared utilities
├── scripts                  # Unified CLI manager (install, update, list, uninstall)
├── install.sh               # Bootstrap launcher (local & curl | bash)
├── README.md                # Repository index & documentation
│
├── docs/                    # Documentation & man pages
│   ├── STANDARDS.md         # Engineering & documentation standards
│   ├── en/                  # User-facing policy (English)
│   ├── ru/                  # User-facing policy (Russian)
│   ├── plans/               # Trajectory of multi-step changes
│   └── man/man1/            # Troff Linux man pages (media.1, setup-user.1, keylight.1, scripts.1)
│
├── completions/             # Shell tab-completions
│   ├── bash/                # Bash completions
│   ├── zsh/                 # Zsh completions
│   └── fish/                # Fish completions
│
├── server/                  # Server-side administration & provisioning
│   ├── setup_user.sh        # Linux user provisioning with rootless Podman
│   ├── backup_seafile.sh    # Resilient encrypted Seafile to Google Drive backup
│   └── languagetool_portal.py # Self-service token portal for LanguageTool & Authentik
│
├── desktop/                 # Workstation & desktop environment scripts
│   ├── backup_seadrive.sh   # Automated encrypted SeaDrive to Google Drive backup
│   ├── bisync_synced.sh     # Resilient bidirectional Google Drive sync with Btrfs snapshots
│   ├── gdrive_upload.sh     # Rapid direct file/folder upload to Google Drive
│   ├── bluetooth_send.sh    # Dynamic Bluetooth transfer to paired phone
│   ├── rclone_crypt_mirror.py # One-way mirror with automatic crypt decryption
│   ├── keylight.py          # High-performance keyboard RGB backlight profile switcher
│   └── compat/              # Integration bridges & upstream compatibility shims
│       ├── nautilus_kdeconnect.sh # URL & path translator for GNOME Nautilus
│       └── sshfs_shim.sh    # PATH shim stripping deprecated DSA from sshfs
│
└── media/                   # Cryptographic media & attestation tools
    └── media.py             # C2PA manifest signing, invisible watermarking & asset pipeline
```

---

## Quick Start & Installation

### Option 1: Standalone Install via `curl | bash` (No git clone needed)
Ideal for fresh servers or remote workstations. Installs all utilities automatically without interactive prompts:

```bash
curl -fsSL https://raw.githubusercontent.com/DanyaNADAMU/Scripts/main/install.sh | bash
```

**Pin the release for anything unattended.** `main` is a moving branch and is not
an install source: a server bootstrap must name a release tag, so the exact code
that landed is the code that runs:

```bash
curl -fsSL https://raw.githubusercontent.com/DanyaNADAMU/Scripts/main/install.sh | bash -s -- --ref v1.2.0
```

**Zero-Prompt Defaults:**
* **Scope:** Automatically targets user space (`~/.local/bin`, no sudo required). If executed by `root`, automatically targets system space (`/usr/local/bin`).
* **Category:** Synchronizes `all` declared utilities.
* **Displays:** Prints a clean summary table of installed utilities, categories, and descriptions.

#### Customizing Installation:
```bash
# Install server utilities only to ~/.local/bin
curl -fsSL https://raw.githubusercontent.com/DanyaNADAMU/Scripts/main/install.sh | bash -s -- --category server

# Force system-wide installation
curl -fsSL https://raw.githubusercontent.com/DanyaNADAMU/Scripts/main/install.sh | sudo bash -s -- --scope system
```

---

### Option 2: Developer Workflow (Cloned Repository)
For developing and contributing to scripts:

```bash
# 1. Clone into standard projects directory
git clone https://github.com/DanyaNADAMU/Scripts.git ~/projects/scripts
cd ~/projects/scripts

# 2. Link utilities into ~/.local/bin (symlinks allow live edits)
./scripts update
```

Ensure `~/.local/bin` is in `$PATH`. Use the form for your shell:
```bash
# bash / zsh — add to ~/.bashrc or ~/.zshrc
export PATH="$HOME/.local/bin:$PATH"
```
```fish
# fish — persists across sessions
fish_add_path ~/.local/bin
```

---

### Option 3: Arch Linux & CachyOS First-Class Integration

For Arch Linux, CachyOS, and other ALPM-based systems, `scripts` provides native first-class integration:

#### A. AUR Helper (Paru / Yay)
> **Not published yet.** There is no `scripts-git` package in the AUR, so
> `paru -S scripts-git` fails. Until it is published (task `AHQQ06`), build the
> package locally with option B or C below.

#### B. Intelligent Bootstrap Installer (`install.sh`)
When executed on Arch Linux or CachyOS, `install.sh` automatically detects the environment:
```bash
# Interactive mode: prompts to choose native makepkg or user-space symlinks
./install.sh

# Direct native build & install
./install.sh --native

# Remote one-liner building native pacman package directly
curl -fsSL https://raw.githubusercontent.com/DanyaNADAMU/Scripts/main/install.sh | bash -s -- --native
```

#### C. Local Package Building (`scripts pkgbuild` / `makepkg`)
To build and install the native `.pkg.tar.zst` directly from your local working tree without re-cloning from GitHub:
```bash
cd ~/projects/scripts
scripts pkgbuild -i
# or standard makepkg
makepkg -si
```

This builds and installs `scripts-git`, placing binaries in `/usr/bin`, registering man pages and shell completions (Bash, Zsh, Fish), and installing the ALPM hook in **check-only** form (`/usr/share/libalpm/hooks/99scripts.hook`): it compares the installed version with the newest tag and writes nothing, because those files belong to `pacman`. Real updates arrive through the package manager.

---

## System Diagnostics: `scripts doctor`

Run the built-in diagnostic tool to inspect environment health, core runtime requirements (`bash`, `git`, `systemd`, `uv`), and optional tool dependencies:

```bash
scripts doctor
```

On Arch Linux and CachyOS, `scripts doctor` identifies missing optional tools and outputs the exact `pacman` command to install them. Use `--fix` to run remediation automatically:

```bash
scripts doctor --fix
```

---

## Management via the `scripts` Command

Once installed, the `scripts` manager is available anywhere in your terminal:

```bash
scripts update               # Pull upstream updates and sync all utilities (default: all)
scripts list                 # View all declared utilities and installation status
scripts doctor               # Run comprehensive system and dependency diagnostics
scripts pkgbuild             # Build native Arch/CachyOS package from local tree
scripts autoupdate status    # Check status of automated update mechanisms across the system
scripts autoupdate run       # Perform a gated background sync (used by every mechanism)
scripts autoupdate check     # Compare the installed version with the newest tag, write nothing
scripts autoupdate disable   # Switch the updater off for good (persistent opt-out marker)
scripts uninstall            # Cleanly remove all utilities, man pages, and completions
scripts --help               # View command options and help
```

### Runtime and update policy

Nothing in this repository starts by itself. No utility ships an autostart
entry, a timer or a shell-profile snippet, and installing or updating never
edits your startup files. Persistence is only ever created by an explicit verb:
`scripts autoupdate enable`, `<utility> --setup-timer`,
`<utility> --install-service`, `scripts nautilus install`.

The package **updater is the single exception, and it is on by default**:

| Scope | Mechanism |
| :--- | :--- |
| System, Debian (`/usr/local/bin`) | `apt` Post-Invoke hook + systemd system timer |
| System, Arch package (`/usr/bin`) | ALPM hook in **check-only** mode |
| User (`~/.local/bin`) | systemd user timer |

Check-only means the hook only compares the installed version with the newest
release tag, reports it, and writes nothing — files owned by `pacman` are never
rewritten by a network fetch. All mechanisms share one 24-hour stamp and one
lock, and the automatic path never installs dependencies.

To switch it off permanently:

```bash
scripts autoupdate disable
scripts autoupdate status
```

The opt-out marker survives later `scripts update` runs; `scripts autoupdate
enable all` removes it. The full text lives in
[`docs/en/policy.md`](docs/en/policy.md) and [`docs/ru/policy.md`](docs/ru/policy.md).

* **Scope Protection:** If you run `scripts update` and an existing installation is detected with mismatched privileges, `scripts` safely prompts you to choose the desired action rather than creating accidental duplicates.
* **Package Ownership:** `scripts update` refuses to overwrite files owned by the package manager and names the correct command (`paru -Syu`) instead. Two owners for one file is how the package database and the disk drift apart.

---

## Documentation & Manual Pages

Every utility provides multi-level documentation:
1. **Interactive CLI Help:** Run `<command> --help` or `<command> -h` for quick flags and usage.
2. **Linux Man Pages:** Installed automatically into `~/.local/share/man/man1/` or `/usr/local/share/man/man1/`:
   ```bash
   man setup-user
   man scripts
   ```
3. **Repository Specifications:** See [`docs/STANDARDS.md`](docs/STANDARDS.md) for detailed coding rules.
4. **Policy:** See [`docs/en/policy.md`](docs/en/policy.md) and [`docs/ru/policy.md`](docs/ru/policy.md) for the supported platforms, the updater exception and how to switch it off.

---

## Shell Completions (Tab Key)

Tab completion for command names works in every shell — `sh`, `bash`, `zsh`, `fish` — because the commands are ordinary executables on `$PATH`. No completion file is needed for that, and none exists for `sh`, which has no completion mechanism.

Rich argument and flag completions (`setup-user --<Tab>`, `scripts <Tab>`) are installed automatically for:
* **Bash:** Installed to `~/.local/share/bash-completion/completions/` (or `/usr/share/bash-completion/completions/`)
* **Zsh:** Installed to `~/.local/share/zsh/site-functions/` (or `/usr/local/share/zsh/site-functions/`)
* **Fish:** Installed to `~/.config/fish/completions/` (or `/usr/share/fish/vendor_completions.d/`)

Anything shell-specific in this README is written for POSIX `sh`. For `fish`,
use `fish_add_path ~/.local/bin` instead of the `export PATH=...` line above.

---

## Script Catalog

| Command | Source Path | Category | Description | Runtime / Dependencies |
| :--- | :--- | :--- | :--- | :--- |
| `scripts` | `scripts` | **Manager** | CLI package manager for the scripts ecosystem. | Bash |
| `setup-user` | `server/setup_user.sh` | **Server** | *(Deprecated)* Provisions a new Linux user with Zsh, SSH keys, lingering, and rootless Podman. | Bash, `systemd`, `podman` |
| `backup-seafile` | `server/backup_seafile.sh` | **Server** | Automated encrypted incremental backup from Seafile (WebDAV/FUSE) to Google Drive. | Bash, `rclone`, `systemd` |
| `backup-seadrive` | `desktop/backup_seadrive.sh` | **Desktop** | Automated encrypted incremental backup from SeaDrive to Google Drive via Rclone. | Bash, `rclone`, `systemd` |
| `keylight` | `desktop/keylight.py` | **Desktop** | Ultra-low latency keyboard RGB profile switcher via OpenRGB SDK socket. | Python $\ge$ 3.10, `uv`, OpenRGB |
| `languagetool-portal` | `server/languagetool_portal.py` | **Server** | Self-service token portal for LanguageTool with Authentik forward auth. | Python $\ge$ 3.10 (standard library only) |
| `media` | `media/media.py` | **Media** | Unified media lifecycle: C2PA attestation, DWT steganography, Bitcoin timestamps & asset packaging. | Python $\ge$ 3.11, `uv` |
| `scan-reality` | `server/scan_reality.py` | **Server** | High-performance async TLS 1.3 & HTTP/2 camouflage scanner for XTLS Reality. | Python $\ge$ 3.11, `uv` |
| `nautilus-kdeconnect` | `desktop/compat/nautilus_kdeconnect.sh` | **Desktop** | Compatibility bridge translating `kdeconnect://` URLs and `kioexec` cache paths for Nautilus. | Bash, `nautilus` |
| `sshfs` | `desktop/compat/sshfs_shim.sh` | **Desktop** | Compatibility shim stripping deprecated DSA (`ssh-dss`) and enforcing keepalive timeouts for `sshfs`. | Bash, `sshfs` |
| `bisync-synced` | `desktop/bisync_synced.sh` | **Desktop** | Bidirectional Google Drive sync with Btrfs snapshot protection and notifications. | Bash, `rclone`, `btrfs-progs` |
| `gdrive-upload` | `desktop/gdrive_upload.sh` | **Desktop** | Quick upload of files and folders directly to Google Drive via Rclone. | Bash, `rclone` |
| `bluetooth-send` | `desktop/bluetooth_send.sh` | **Desktop** | Wireless file transfer to paired mobile phone via Bluetooth. | Bash, `blueman-sendto` |
| `rclone-crypt-mirror` | `desktop/rclone_crypt_mirror.py` | **Desktop** | One-way mirror of a cloud tree into a local directory, decrypting every crypt subtree configured inside it and copying everything else verbatim. | Python $\ge$ 3.11, `uv`, `rclone` |

