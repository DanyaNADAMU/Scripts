# Runtime and update policy

What this repository guarantees, and what it deliberately does not do.

## Supported platforms

Two machine classes, nothing else:

| Class | Platform | How the code arrives |
|---|---|---|
| Servers | Debian 12/13 | `Infra` Ansible role `scripts`, pinned to a signed tag |
| Workstation | Arch Linux / CachyOS | `scripts-git` package (AUR) **or** user-scope symlinks |

macOS is not supported. GNU `sed -i`, `stat -c`, systemd units and `/run/lock`
are used throughout.

## Your shell does not matter

Every command is an executable file with its own shebang. It behaves the same in
`sh`, `dash`, `bash`, `zsh` and `fish`: same arguments, same exit codes, same
output streams.

Tab completion of flags is available for `bash`, `zsh` and `fish`. `sh` has no
completion mechanism at all, so none is shipped for it.

Documentation examples are POSIX `sh`. Anything shell-specific is printed in the
dialect of your `$SHELL` — `export PATH=...` for bash/zsh, `fish_add_path` for
fish.

## What runs by itself: the updater, and only the updater

No utility schedules itself. There are no autostart entries, no timers created as
a side effect, and no edits to your shell startup files.

The package updater is the single exception, and it is **on by default**:

| Scope | Mechanism |
|---|---|
| System, Debian (files in `/usr/local/bin`) | `apt` Post-Invoke hook + systemd system timer |
| System, Arch package (files in `/usr/bin`) | ALPM hook in **check-only** mode |
| User (`~/.local/bin`) | systemd user timer |

Check-only means: compare the installed version with the newest release tag,
write one line to the journal (and a desktop notification when available), touch
nothing, exit `0`. Files owned by `pacman` are never rewritten by a network
fetch — that is what keeps `pacman -Syu` and the on-disk state in agreement.

Background mechanisms are rate-limited to one run per 24 hours and serialized by
a single lock, so an `apt update` and the daily timer cannot sync at the same
time. The automatic path never installs dependencies: `uv`, `rclone` and friends
are reported by `scripts doctor` and installed by `scripts doctor --fix`.

## Turning the updater off

```sh
scripts autoupdate disable            # write the opt-out marker
scripts autoupdate status             # verify every mechanism is off
```

The marker lives in the state directory (`/var/lib/scripts` for a system
install, `~/.local/state/scripts` for a user install). It is durable: later
`scripts update` runs see it and do not reinstall anything. Re-enable with
`scripts autoupdate enable all`.

## Updating on each machine

Debian servers update when the playbook runs:

```sh
ansible-playbook playbooks/scripts.yml
```

CachyOS updates through the package manager:

```sh
paru -Syu
```

A local clone updates through the manager itself:

```sh
scripts update
```

`scripts update` refuses to overwrite files owned by the package manager and
tells you which command to use instead. This is intentional: two owners for one
file is how the installed version and the package database drift apart.
