# rclone-crypt-mirror

Status: Active
Last touched: 2026-12-30
Task: VRFGV9

Universal, zero-config CLI utility that mirrors a cloud tree (`--src`) into a
local directory (`--dst`), transparently decrypting every `rclone` `crypt`
subtree whose configuration resolves inside `--src`, while guaranteeing that
unconfigured or failing subtrees are still copied verbatim as ciphertext.

---

## Requirements (`R*`)

- **R1 Environment independence.** No hardcoded paths, remote names, shells or
  backend-specific flags in the core. Backend tuning arrives through
  `--rclone-arg`.
- **R2 Zero own configuration.** Only `--src` and `--dst` are required. No
  manifest, no state file in `--dst`, no registration step. Adding or removing a
  `crypt` section in `rclone.conf` changes behaviour on the next run.
- **R3 Autonomous catch-all.** A folder with no matching `crypt` remote is
  copied verbatim by the base pass. Missing key never means "skipped".
- **R4 Autonomous fallback.** If the config cannot be read, or a `crypt` branch
  fails (wrong key, missing folder, unreadable remote), the run still leaves the
  raw ciphertext in `--dst` and exits non-zero rather than silently short.
- **R5 Healthy state.** A successful `crypt` branch leaves only decrypted names;
  no ciphertext remains in that subtree.
- **R6 Safe transitions.** Adding a key, removing a key, or failing mid-way never
  empties a previously populated subtree.
- **R7 No accidental wipe.** A present-but-empty source never wipes a non-empty
  `--dst` without an explicit override.
- **R8 Shell compatibility.** The tool needs no particular shell; every
  documented example is POSIX-safe for `sh`/`dash`, `bash`, `zsh` and `fish`;
  completions ship for bash, zsh and fish.
- **R9 Backup friendliness.** Native local files, unchanged files keep `inode`
  and `mtime`, deterministic exit codes, `stderr` diagnostics, lock on `--dst`,
  clean child teardown on `SIGINT`/`SIGTERM`.
- **R10 Repository conformance.** Declared in `manifest.txt`, man page, three
  completions, README catalog row. Sibling utilities untouched.
- **R11 Offline verifiability.** Real `rclone` encryption/decryption is exercised
  in `pytest` against `local` + `crypt` fixtures, gated by GitHub Actions.

## Constraints (`I*`)

- **I1** Work happens in a task-bound worktree (`VRFGV9`), never in the primary
  checkout.
- **I2** `AGENTS.md` carries `ruleset: 2` (adopted in this branch).
- **I3** Python: `#!/usr/bin/env -S uv run --script`, PEP 723, stdlib only at
  runtime; dev tools declared separately.
- **I4** Runtime tool installation is recorded in `Agent/container/Dockerfile`.
- **I5** Never print config values, passwords or obscured keys.
- **I6** Never emit `--delete-excluded`, `--ignore-errors`, `--checksum`; reject
  them when passed through `--rclone-arg`.
- **I7** Docs examples stay POSIX-safe.

## Facts (`F*`)

| ID | Fact | Class | Evidence |
|---|---|---|---|
| F1 | `manifest.txt` is the SSoT for `scripts` and `PKGBUILD`; man pages and completions are installed from `docs/man/man1/*.1` and `completions/{bash,zsh,fish}`. | `[doc]` | `manifest.txt`, `PKGBUILD:46-88` |
| F2 | Python utilities in this repository use `uv run --script` with PEP 723; `scripts doctor` requires `uv` for them. | `[doc]` | `media/media.py:1-14`, `keylight.py:1-7`, `scan_reality.py:1-14` |
| F3 | There is no test workflow: CI consists of `arch-package.yml` and `ots-cron.yml`. | `[probe]` | `find .github -type f` |
| F4 | Reserved filter characters are `*`, `**`, `?`, `\`, `[`, `{`, `}`, escaped as `\c`; a trailing `/` makes a directory rule. | `[doc]` | rclone.org/filtering |
| F5 | `--filter-from` treats lines starting with `#` or `;` as comments; inline comments are not supported. | `[doc]` | rclone.org/filtering |
| F6 | `--fast-list` is ignored on backends without `ListR` and disables directory-filter traversal skipping where it is honoured. | `[doc]` | rclone.org/docs#fast-list |
| F7 | `--max-delete N` stops the run with a fatal error *after* N deletions. | `[doc]` | rclone.org/docs#max-delete-n |
| F8 | A `crypt` remote whose key does not match the data makes `rclone copy` exit **0** with zero transferred files, emitting `NOTICE: Skipping undecryptable file name` / `... dir name`. | `[probe]` | `/tmp/opencode/probe*.sh`: `E1`, `A4` |
| F9 | A `crypt` remote pointing at a missing folder exits **3** with `directory not found`. | `[probe]` | `E2` |
| F10 | `rclone sync` from a missing source exits **3** and refuses to delete (`not deleting files as there were IO errors`). | `[probe]` | `E3` |
| F11 | `rclone sync` from an existing but empty source empties a non-empty destination and exits **0**. | `[probe]` | `P12` |
| F12 | Escaping `[ ] { } * ?` in `--filter-from` correctly excludes a directory named `Dir [2026] *test? {1}`. | `[probe]` | `P8`/`E5` |
| F13 | `copy` then `sync` on a ciphertext → plaintext transition removes the ciphertext and keeps `inode`/`mtime` of unchanged plaintext. | `[probe]` | `P9` |
| F14 | `rclone cryptcheck` requires both arguments to be rclone remotes; a local directory is rejected (`is not a crypt remote`). | `[probe]` | `P10` |
| F15 | `crypt` remotes expressed as `alias` chains (one and two hops) and as `cloud:/abs/path` resolve to the same underlying data. | `[probe]` | `A1`–`A3` |
| F16 | A broken config file makes `config dump` exit 1; a missing config prints a notice and dumps `{}` with exit 0. | `[probe]` | `E6` |
| F17 | `rclone lsf -R --files-only --format p` yields plaintext relative paths for a crypt remote, usable for a name-set comparison. | `[probe]` | `A6`, `E7` |
| F18 | The owner's live mirror (`Danya:Synced`, `~/Backups/Synced`, Pika) is unreachable from this container. | `[probe]` | no such path or config here |

## Decisions (`D*`)

| ID | Decision | Rejected alternative | Cost if wrong |
|---|---|---|---|
| D1 | Discover `crypt` remotes from `rclone.conf`; no manifest, no plan/apply commands. | TOML manifest with per-source entries. | A manifest is exactly the "interaction with the tool" R2 forbids. Cost: unusual layouts need `alias` or an explicit `--src` on the crypt remote itself. |
| D2 | Per branch: `copy` (additive) → **verify name set** → `sync` (destructive). Verification gates deletion. | Single `sync` per branch. | F8 proves a wrong key yields exit 0 and an empty transfer, so a plain `sync` would delete the decrypted copy. Cost: one extra listing per crypt branch. |
| D3 | Unwrap `alias` chains recursively with cycle detection; skip `union`, `combine`, `chunker`, `compress`, `hasher`, and nested `crypt` with a warning. | No unwrapping, or full unwrapping. | No unwrapping breaks configured aliases (F15). Full unwrapping has ambiguous semantics. Cost: an exotic layout silently stays ciphertext — visible in stderr and `--explain`. |
| D4 | On branch failure: additively copy raw ciphertext into the same subtree and exit 1. | Leave the subtree as it was. | R4 demands the bytes exist locally. Cost: a mixed plaintext/ciphertext directory until the next healthy run, which D2 self-heals. |
| D5 | Global `--transfers`/`--checkers` budget divided across concurrent branches; base pass runs alone first. | Fixed per-process limits. | Per-process limits multiply against one account and trigger provider throttling. |
| D6 | Empty-source guard: shallow listing before the base pass; refuse (exit 4) on "empty source, non-empty destination" unless `--allow-empty-src`. | Rely on `--max-delete`. | F11: an empty source empties the mirror with exit 0. `--max-delete` only stops after deletions began (F7). |
| D7 | `--fast-list` is never a default; only via `--rclone-arg`. | Hardcode it. | F6: it removes the traversal skipping our exclusions rely on. |
| D8 | Config-dump failure is a warning, not an abort: run with zero branches and copy ciphertext. | Exit 2. | R4 prefers data over diagnostics. Cost: a typo in `--rclone-config` degrades to ciphertext with a warning instead of a hard failure. |
| D9 | Duplicate and nested `crypt` claims resolve deterministically with a warning (lexicographic section name; ancestor wins). Exact root match warns and is skipped. Path traversal is a hard exit 2. | Abort on any conflict. | Aborting contradicts R3/R4. Security keeps the only hard failure. |
| D10 | Verification compares **name sets**, not sizes (`--verify-sizes` opt-in). | Size comparison by default. | Export-size quirks (e.g. Google Docs) would produce false failures; rclone already checks sizes after each transfer. |
| D11 | Dedicated `tests/` plus a new `tests.yml` workflow. | Fold into `arch-package.yml`. | A packaging job is the wrong place for a data-safety gate. |
| D12 | `--explain` (text or `--json`) replaces the `plan` subcommand. | `plan`/`apply` subcommands. | R2: the artifact must not be required to operate the tool. |

## CLI

`--src`, `--dst` (required; env `RCM_SRC`, `RCM_DST`), `--rclone-bin`,
`--rclone-config`, `--max-parallel` (3), `--transfers` (12, global),
`--checkers` (24, global), `--lock-dir`, `--lock-timeout` (300), `--max-delete`,
`--rclone-arg` (repeatable), `--allow-empty-src`, `--allow-fuse-dst`,
`--verify-sizes`, `--dry-run`, `--explain`, `--json`, `-v`, `-q`, `-h`.

Exit codes: `0` ok, `1` a branch or the base pass failed, `2` configuration or
validation error, `3` lock timeout, `4` safety guard refused, `130`/`143`
interrupted.

## Algorithm

1. `umask 077`; verify the `rclone` binary; reject forbidden flags; build the
   child environment (`RCLONE_ASK_PASSWORD=false`, pass `--config`, pass
   `RCLONE_CONFIG_PASS` through, `stdin=/dev/null`).
2. Normalize `--src` into `(remote, path)`; resolve `--dst`; reject `/`,
   non-directories and `fuse.rclone` targets.
3. Take an exclusive lock keyed by `sha256(dst)`.
4. `rclone config dump` → resolve `crypt` sections through `alias` chains → keep
   those strictly inside `--src` with a `/` boundary check → resolve duplicates
   and nesting deterministically → validate each `rel` against `--dst`.
5. `--explain` prints the route map and exits 0.
6. Empty-source guard (D6).
7. Base pass: `rclone sync SRC DST --filter-from <tmp>` excluding each claimed
   subtree with `- /rel/` and `- /rel/**`.
8. Per branch, in a pool: `copy` → verify name set → `sync`; on failure log,
   additively copy raw ciphertext, remember exit 1.
9. Signals: stop starting work, `SIGTERM` children, `SIGKILL` after 5 s, release
   the lock, exit 130/143.

## Test plan

- Unit (no `rclone`): path normalization, prefix boundary, alias chains and
  cycles, non-alias wrappers skipped, duplicate/nested/root claims, traversal,
  filter escaping, forbidden flags, budget division, fuse detection, explain
  redaction.
- Integration (real `rclone`, `local` + `crypt` in `tmp_path`): mixed tree,
  inode preservation, ciphertext→plaintext→ciphertext lifecycle, glob names,
  deletions, alias-backed crypt, **wrong key falls back and exits 1 (F8)**,
  mixed-state self-healing, missing crypt folder, broken config fail-open,
  empty/missing source, lock serialization, dry-run and explain, SIGTERM
  teardown, and "copy fails ⇒ `sync` never runs".
- Shell/docs: completion files parse in bash/zsh/fish; documented snippets pass
  `dash -n`.

## Rollout

1. Task and worktree (done: `VRFGV9`).
2. Ruleset baseline (done: `AGENTS.md`, task-gated hooks).
3. `rclone` in the container, recorded in the Agent Dockerfile.
4. Implementation `desktop/rclone_crypt_mirror.py`.
5. `tests/` and `.github/workflows/tests.yml`.
6. Packaging: `manifest.txt`, man page, three completions, README row.
7. Verification: `ruff`, `pytest`, shell parse checks, `scripts` smoke install.

## Reviews

| Round | Date | Reviewer | Mode | Plan SHA-256 | Result |
|---|---|---|---|---|---|
| 0 | 2026-12-30 | author | `self` | — | Initial; five assumptions were later refuted by probes (`F8`, `F10`, `F11`, `F14`, `F16`) and the verification gate (D2) was added as a result. |
