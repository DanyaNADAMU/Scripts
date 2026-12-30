# policy: shell portability, distribution, explicit execution

Status: Active
Last touched: 2026-12-30
Task: A0XGYB

Turn three verbal guarantees into normative requirements, then make the code
obey them: (1) every utility works regardless of the caller's shell, (2) exactly
two delivery channels — Debian servers and the CachyOS laptop — both pinned to a
signed tag, (3) no utility schedules itself; the package updater is the single
documented exception and it is **on by default** and must be switchable off
durably.

---

## Requirements (`R*`)

### Portability

- **R1 Shell contract.** Every utility is an executable file with an explicit
  shebang. The interactive shell (`sh`/`dash`, `bash`, `zsh`, `fish`) never
  affects arguments, exit codes, or stream contents. Nothing is sourced and no
  utility depends on a shell function.
- **R2 Completion scope.** Flag completion ships for bash, zsh and fish. `sh`
  has no completion mechanism; that is documented as N/A, never claimed as
  support.
- **R3 Docs are POSIX.** Every documented example is valid POSIX `sh`. Anything
  shell-specific (PATH, variables, hooks) is printed in the dialect of the
  running `$SHELL`: `export ...` for bash/zsh, `fish_add_path ...` for fish.
- **R4 Support matrix.** Debian 12/13 and Arch/CachyOS only. macOS is not a
  target and must not appear in headers or docs.
- **R5 Shebang policy.** `#!/usr/bin/env bash` for shell utilities;
  `#!/usr/bin/env -S uv run --script` with PEP 723 for Python. `/bin/bash` and
  `env python3` are violations.
- **R6 TTY hygiene.** No ANSI or progress output when stdout is not a TTY.
  `-h`/`--help` exits `0` everywhere. Every command has a man page and three
  completions.

### Distribution

- **R7 One source of install.** A signed `vX.Y.Z` tag with a `CHANGELOG.md`
  section. `main` is not an install source on any machine.
- **R8 Debian servers.** `Infra/roles/scripts` installs a pinned tag and
  verifies `SHA256SUMS`. The playbook run is the explicit update actor.
- **R9 CachyOS.** AUR `scripts-git` and user-scope symlinks are both supported
  with identical commands, flags, man pages and completions. CI exercises both.
- **R10 Ownership.** `scripts update` writes only inside its own directories and
  never into files owned by the package manager. A package-owned target makes
  the manager refuse the sync and name the correct command instead.
- **R11 Packaging.** `pkgver` derives from the tag, `uv` is an optdepend, and
  the ALPM hook never rewrites package-owned files.
- **R12 Clean removal.** `uninstall` leaves no unit, hook, marker, cron entry or
  state behind.

### Execution

- **R13 No self-scheduling utilities.** No `.desktop` autostart entries, no
  units created as a side effect, no edits to user dotfiles.
- **R14 Persistence needs an explicit verb.** `scripts autoupdate enable`,
  `--setup-timer`, `--install-service`, `scripts nautilus install`.
- **R15 The updater is the exception.** It is installed by default, named
  explicitly in the docs, visible in `scripts autoupdate status`, and disabled
  with `scripts autoupdate disable`.
- **R16 Disable is durable.** The opt-out is a marker in the state directory
  that every later `scripts update` honours. Without it a "disable" is undone by
  the next sync.
- **R17 One gate for all mechanisms.** A single stamp and a single lock are
  shared by the apt hook, the systemd timer, the shell hook and cron; no two
  mechanisms may sync the same scope twice in one window or concurrently.
- **R18 Default mechanism set.** System scope: apt Post-Invoke (Debian) and the
  systemd system timer. Package mode: the ALPM hook in check-only form. User
  scope: the systemd user timer. Shell and cron hooks are opt-in only.
- **R19 Check-only mode.** When the target binaries are package-owned, every
  mechanism only compares the installed version with the newest tag, reports to
  the journal (and `notify-send` when available), writes nothing, and exits `0`.
- **R20 No dependency installation from the automatic path.** The background
  hook may not run `curl | sh`. Dependencies are reported; installation is
  `scripts doctor --fix`.
- **R21 Network is announced.** Any command that must reach the network says so;
  offline is a normal degraded mode, never a silent skip.

## Constraints (`I*`)

- **I1** One task, one worktree (`A0XGYB`), never the primary checkout.
- **I2** `ruleset: 2` baseline is a prerequisite (inherited from `VRFGV9`).
- **I3** No behaviour change to sibling utilities; `backup-*`, `bisync-synced`,
  `media`, `keylight`, `scan-reality` are touched only in their `--help`/docs if
  at all.
- **I4** The in-flight `feat/VRFGV9-rclone-crypt-mirror` branch is not rebased,
  rewritten or cherry-picked from; only the ruleset commit is duplicated
  verbatim so the merge stays conflict-free.
- **I5** `manifest.txt` stays the single source of truth for the command set.
- **I6** The repo has no test harness; verification is `bash -n`, `dash -n`,
  fixture-driven runs of the manager in a temporary `HOME`, and the existing
  `arch-package.yml` for packaging.
- **I7** Signing and OTS hooks stay intact; every commit carries `Refs: A0XGYB`.

## Facts (`F*`)

| ID | Fact | Class | Evidence |
|---|---|---|---|
| F1 | `cmd_sync` installs the apt and pacman hooks unconditionally in system scope. | `[code]` | `scripts`, `cmd_sync` hook block |
| F2 | `PKGBUILD` ships `/usr/share/libalpm/hooks/99scripts.hook`, so installing the package enables self-update on every transaction. | `[code]` | `PKGBUILD`, `package()` |
| F3 | The ALPM hook triggers on `Operation = Upgrade`, `Target = *` — any package upgrade. | `[code]` | `hooks/pacman/99scripts.hook` |
| F4 | `disable` writes no state; the next `scripts update` reinstalls the hooks. | `[code]` | `scripts`, `cmd_sync` vs `cmd_autoupdate disable` |
| F5 | Rate limiting is per manager (`/var/lib/scripts/last_${mgr}_update`) and per manager lock (`/run/lock/scripts-${mgr}.lock`), so the hook and the timer can both sync within one day. | `[code]` | `scripts`, `cmd_autoupdate apt|pacman` |
| F6 | `check_dependencies` installs `uv` via `curl ... astral.sh/uv/install.sh | sh` and symlinks `/usr/bin/uv`, including when invoked from the background hook. | `[code]` | `scripts`, `check_dependencies` |
| F7 | `server/setup_user.sh` uses `#!/bin/bash`; `server/languagetool_portal.py` uses `#!/usr/bin/env python3`. | `[code]` | file line 1 |
| F8 | The manager and `doctor` print `export PATH=...` regardless of `$SHELL`. | `[code]` | `scripts`, `cmd_sync` summary and `cmd_doctor` |
| F9 | Repo has zero tags and no `CHANGELOG.md`; `PKGBUILD` falls back to `1.1.0.rN.gSHA`. | `[probe]` | `git tag -l | wc -l` → 0 |
| F10 | README claims shell completion works in `sh`, that macOS is a target, and that `scripts update` "verifies SHA-256 digests"; none hold. | `[code]` | `README.md` |
| F11 | `Infra/roles/scripts` bootstraps `raw.githubusercontent.com/.../main/install.sh` and reruns `scripts update` on every playbook run. | `[code]` | `Infra/roles/scripts/defaults/main.yml`, `tasks/install.yml` |
| F12 | `completions/` has bash, zsh and fish; there is no `sh` completion and no mechanism to add one. | `[probe]` | `ls completions/*` |
| F13 | Sibling branch `feat/VRFGV9-rclone-crypt-mirror` already adopted `ruleset: 2` in commit `4002346` and is unmerged. | `[probe]` | `git log feat/VRFGV9-rclone-crypt-mirror -1` |
| F14 | `arch-package.yml` diffs `.SRCINFO` against `makepkg --printsrcinfo`, so `.SRCINFO` must be edited in lockstep. | `[code]` | `.github/workflows/arch-package.yml` |

## Decisions (`D*`)

| ID | Decision | Rejected alternative | Cost if wrong |
|---|---|---|---|
| D1 | The updater is on by default; the opt-out is a marker file honoured by `cmd_sync`. | Install nothing by default. | Owner chose default-on explicitly. Cost: one more state file to document and to remove on uninstall. |
| D2 | Every mechanism executes `scripts autoupdate run`, which applies marker → stamp → lock before `cmd_sync`. | Keep per-manager gates. | F5: duplicated daily sync and concurrent writes. Cost: one indirection in the unit files. |
| D3 | Package-owned targets degrade all mechanisms to check-only instead of writing. | Let the hook rewrite `/usr/bin`. | Violates package ownership (R10/R11) and breaks the next `pacman -Syu`. |
| D4 | The ALPM hook narrows to `Target = scripts-git` and calls `autoupdate check --quiet`. | Keep `Target = *` with a full sync. | Every unrelated package upgrade would hit the network. Cost: a user who keeps the package pinned will not be nudged by unrelated transactions. |
| D5 | `check` resolves the newest tag through the GitHub tags API with a short timeout. | `git ls-remote` (needs a clone) or an embedded version feed. | API without a token is limited to 60 requests/hour; a 24 h gate makes that irrelevant. |
| D6 | Dependencies are never installed from the automatic path; `--install-deps` / `doctor --fix` are explicit. | Keep auto-install everywhere. | R20. Cost: an unattended Debian bootstrap may lack `uv` until someone runs `doctor --fix`; `doctor` already names the exact command. |
| D7 | `scripts update` refuses to write when the target manager is package-owned. | Silently skip those files. | Silent skips hide drift. Cost: `scripts update` on an Arch box with the package installed exits 1 — intentional, it names `paru -Syu`. |
| D8 | New normative text lives in `docs/STANDARDS.md` (contributor, English) plus a bilingual `docs/{en,ru}/policy.md` (user). | Convert the whole repo to bilingual now. | Converting README and every man page is its own task; README stays English and points to the pair. |

## Phases

- [x] P1 Task `A0XGYB`, worktree, ruleset baseline.
- [x] P2 Plan file (this document).
- [x] P3 Normative docs: `docs/STANDARDS.md` §6–§9, `docs/{en,ru}/policy.md`,
      README truth-up, `CHANGELOG.md`.
- [x] P4 Manager: marker, unified `run` gate, `check` mode, default mechanism
      set, package ownership guard, deps report-only on the automatic path.
- [x] P5 Units and hooks: systemd service, apt hook, ALPM hook, shell/cron
      snippets all switched to `autoupdate run`; ALPM hook narrowed.
- [x] P6 Packaging: `PKGBUILD` (`uv` optdepend, tag-derived version),
      `.SRCINFO` in lockstep with F14.
- [x] P7 Verification and commit series.

## Verification

- `bash -n scripts install.sh` and `dash -n` on every documented snippet.
- Manager in a throwaway `HOME`: `--help`, `list` (offline fixture manifest),
  `autoupdate status` before/after `disable`, marker survives `update`,
  `run` honours the 24 h stamp, `check` offline exits `0` silently.
- Package guard: a fake `pacman -Qo` hit must make `update` exit `1` with the
  `paru -Syu` hint.
- `.SRCINFO` matches `PKGBUILD` byte-for-byte in field order (CI enforces).
- `git grep` for the removed claims: `macOS`, `Cross-platform`, `verifies SHA-256`.

## Verification log

- `bash -n scripts install.sh` clean; manager runs `--help`, `list`,
  `autoupdate --help`.
- Throwaway `HOME`: default user mechanism installs a systemd user unit whose
  `ExecStart` is `autoupdate run --scope user`; `disable` writes
  `~/.local/state/scripts/autoupdate.disabled`; the next `update` reports
  "disabled by owner" and installs nothing; `status` shows the marker.
- Gate: a second `autoupdate run` inside the window exits `0` with no output.
- `check` with a stubbed GitHub API prints the newer version and exits `0`;
  with `-q` prints nothing; offline it exits `0` silently.
- `manager_is_package_owned` returns true for a regular file and false for a
  symlink under a stubbed `pacman`; `path_hint` prints `fish_add_path` for fish
  and `export` for zsh.
- `install.sh --ref` without a value exits `1`; with one it is consumed by the
  bootstrap and not forwarded to the manager.

## Risks

- **Default-on updater + durable disable** is the only user-visible behaviour
  change; a wrong marker path silently re-enables it. Covered by the throwaway
  `HOME` check.
- **Package ownership guard** could refuse a legitimate standalone update if
  `pacman -Qo` matches a foreign file; the guard checks the specific target path
  and only when `pacman` exists.
- **Two branches adding `AGENTS.md`** merge cleanly only while the blobs are
  identical; this branch never edits the file.

## Reviews

| Round | Date | Reviewer | Mode | Plan SHA-256 | Result |
|---|---|---|---|---|---|
| 0 | 2026-12-30 | author | `self` | — | Initial. Owner decisions: executables + POSIX docs + three completions; Linux only; signed tag + sha256 in Ansible; both laptop channels; updater default-on with check-only package mode. |
