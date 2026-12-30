#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
# ==============================================================================
# Script:      rclone_crypt_mirror.py (rclone-crypt-mirror)
# Category:    desktop
# Description: Mirrors a cloud tree locally, decrypting every configured crypt
#              subtree inside it and keeping everything else as raw ciphertext.
# Target:      Linux (any rclone backend; native local filesystem on the dest)
# Requires:    python >= 3.11, uv, rclone >= 1.60
# Usage:       rclone-crypt-mirror --src REMOTE:PATH --dst DIR [OPTIONS]
# ==============================================================================
"""One-way mirror of a mixed rclone tree into a local directory.

The tree may contain any number of ``crypt`` subtrees at arbitrary depth, each
with its own key. A subtree is claimed by exactly one producer:

* a resolvable ``crypt`` remote inside the source  -> decrypted content;
* everywhere else                                  -> a verbatim copy.

The default producer is therefore always "copy what is there", and decryption
is an override of a single subtree. A missing key, an unreadable configuration,
a wrong key or a vanished folder all degrade to ciphertext rather than to a
skipped path; a branch that fails while the local subtree is already decrypted
additionally gets the raw bytes copied over it, so the destination keeps a
superset of the remote content.

Destructive work is ordered so it can never outrun the data it replaces:

    copy (additive) -> verify the decrypted name set -> sync (cleanup)

``rclone`` reports a wrong crypt key as a successful run that transferred
nothing, so the verification step is what turns a silent empty branch into a
loud failure; ``sync`` is never reached without it.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import contextlib
import dataclasses
import fcntl
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterable, Sequence
from pathlib import Path

EXIT_OK = 0
EXIT_RUN = 1
EXIT_CONFIG = 2
EXIT_LOCK = 3
EXIT_GUARD = 4
EXIT_SIGINT = 130
EXIT_SIGTERM = 143

# Flags that disable the safety properties this tool is built around.
FORBIDDEN_FLAGS = {
    "--delete-excluded": "would erase every decrypted crypt subtree",
    "--ignore-errors": "would delete local files after I/O failures",
    "--checksum": "is meaningless across crypt and silently degrades to size-only",
}

# Freshly written rclone messages for an unreadable crypt. Text matching is the
# only signal rclone offers: it exits 0 in this situation.
DECRYPT_FAILURE_MARKERS = (
    "undecryptable",
    "failed to decrypt",
    "pkcs#7",
    "invalid salt",
)

# Remote types that either wrap a path non-injectively or hide another crypt.
# A crypt defined over one of these cannot be resolved to a raw source path.
NON_RAW_TYPES = {
    "alias": "resolved separately",
    "crypt": "crypt over crypt is not reachable through the raw path",
    "union": "merges several roots into one",
    "combine": "merges several roots into one",
    "chunker": "splits one path into an index plus chunks",
    "compress": "transforms the path layout",
    "hasher": "wraps another remote with its own metadata",
    "memory": "holds no persistent path",
}


class ConfigError(Exception):
    """Configuration or validation problem: exit code 2."""


class GuardRefused(Exception):
    """A safety guard declined to run: exit code 4."""


# --------------------------------------------------------------------------- #
# Remote specification handling
# --------------------------------------------------------------------------- #


@dataclasses.dataclass(frozen=True)
class Remote:
    """A parsed ``remote:path`` specification.

    ``path`` is normalised for comparison only; the original text is what gets
    passed to rclone, because a few backends treat ``remote:/x`` and
    ``remote:x`` as different directories.
    """

    name: str
    path: str
    raw: str


def normalize_path(path: str) -> str:
    parts = [p for p in path.replace("\\", "/").split("/") if p not in ("", ".")]
    return "/".join(parts)


def parse_remote(spec: str) -> Remote:
    """Split ``remote:path`` the way rclone does: the colon must precede any slash."""
    idx = spec.find(":")
    if idx <= 0 or "/" in spec[:idx]:
        raise ConfigError(
            f"not an rclone remote specification: {spec!r} "
            "(expected NAME:PATH, for example 'gdrive:Synced')"
        )
    return Remote(name=spec[:idx], path=normalize_path(spec[idx + 1 :]), raw=spec)


def join_paths(base: str, extra: str) -> str:
    parts = [p for p in (normalize_path(base), normalize_path(extra)) if p]
    return "/".join(parts)


def strictly_inside(child: str, parent: str) -> str | None:
    """Return the path of ``child`` relative to ``parent``, or None.

    The boundary is a ``/``, so ``Synced2/x`` is not inside ``Synced``.
    """
    if not parent:
        return child or None
    if not child.startswith(parent + "/"):
        return None
    return child[len(parent) + 1 :] or None


def has_traversal(rel: str) -> bool:
    return any(part in ("..", ".") for part in rel.split("/"))


# --------------------------------------------------------------------------- #
# Process execution
# --------------------------------------------------------------------------- #


@dataclasses.dataclass
class Result:
    args: list[str]
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.returncode == 0

    def tail(self, lines: int = 8) -> str:
        text = (self.stderr or self.stdout).strip().splitlines()
        return "\n".join(text[-lines:])


class Runner:
    """rclone invocation with a child registry that survives signals."""

    def __init__(
        self,
        binary: str,
        config: str | None,
        base_args: Sequence[str],
        *,
        verbose: bool,
        quiet: bool,
    ) -> None:
        self.binary = binary
        self.config = config
        self.base_args = list(base_args)
        self.verbose = verbose
        self.quiet = quiet
        self.stop = threading.Event()
        self.interrupted: int | None = None
        self._procs: set[subprocess.Popen[str]] = set()
        self._lock = threading.Lock()

    # -- logging ---------------------------------------------------------- #

    def log(self, message: str) -> None:
        if not self.quiet:
            print(message, file=sys.stderr, flush=True)

    def warn(self, message: str) -> None:
        print(f"warning: {message}", file=sys.stderr, flush=True)

    def error(self, message: str) -> None:
        print(f"error: {message}", file=sys.stderr, flush=True)

    # -- process control -------------------------------------------------- #

    def _prefix(self) -> list[str]:
        cmd = [self.binary]
        if self.config:
            cmd += ["--config", self.config]
        return cmd

    def run(self, args: Sequence[str]) -> Result:
        cmd = self._prefix() + list(args)
        if self.verbose:
            self.log("  + " + " ".join(cmd))
        if self.stop.is_set():
            return Result(cmd, EXIT_SIGINT, "", "interrupted")
        env = dict(os.environ)
        env["RCLONE_ASK_PASSWORD"] = "false"
        try:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=env,
                # Own process group: a killed rclone must take its children with
                # it, and a surviving grandchild would hold the pipes open.
                start_new_session=True,
            )
        except OSError as exc:
            return Result(cmd, EXIT_CONFIG, "", f"failed to start rclone: {exc}")
        with self._lock:
            self._procs.add(proc)
        try:
            out, err = proc.communicate()
        finally:
            with self._lock:
                self._procs.discard(proc)
        return Result(cmd, proc.returncode, out or "", err or "")

    def terminate_children(self, grace: float = 5.0) -> None:
        with self._lock:
            procs = list(self._procs)

        def signal_group(proc: subprocess.Popen[str], sig: int) -> None:
            try:
                os.killpg(os.getpgid(proc.pid), sig)
            except (ProcessLookupError, PermissionError):
                with contextlib.suppress(ProcessLookupError):
                    proc.send_signal(sig)

        for proc in procs:
            signal_group(proc, signal.SIGTERM)
        deadline = time.monotonic() + grace
        for proc in procs:
            remaining = max(0.0, deadline - time.monotonic())
            with contextlib.suppress(subprocess.TimeoutExpired):
                proc.wait(timeout=remaining)
        for proc in procs:
            if proc.poll() is None:
                signal_group(proc, signal.SIGKILL)

    def handle_signal(self, signum: int, _frame: object) -> None:
        if self.interrupted is None:
            self.interrupted = signum
        self.stop.set()
        self.terminate_children()

    def install_signal_handlers(self) -> None:
        for signum in (signal.SIGINT, signal.SIGTERM):
            signal.signal(signum, self.handle_signal)


# --------------------------------------------------------------------------- #
# Discovery
# --------------------------------------------------------------------------- #


@dataclasses.dataclass
class Branch:
    section: str  # crypt remote name as configured
    rel: str  # path inside --dst, "/" separated

    @property
    def source(self) -> str:
        return f"{self.section}:"


@dataclasses.dataclass
class Discovery:
    branches: list[Branch] = dataclasses.field(default_factory=list)
    warnings: list[str] = dataclasses.field(default_factory=list)
    config_ok: bool = True


def load_config(runner: Runner) -> dict[str, dict[str, object]]:
    """``rclone config dump`` or an empty mapping.

    An unreadable configuration is not fatal: the caller then owns no crypt
    subtree and the whole tree is copied as ciphertext, which is the documented
    degradation.
    """
    result = runner.run(["config", "dump"])
    if not result.ok:
        runner.warn(
            "cannot read the rclone configuration "
            f"({result.tail(3)}); continuing without decryption"
        )
        return {}
    try:
        data = json.loads(result.stdout or "{}")
    except json.JSONDecodeError as exc:
        runner.warn(f"rclone config dump is not valid JSON ({exc}); continuing without decryption")
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): v for k, v in data.items() if isinstance(v, dict)}


def resolve_location(
    config: dict[str, dict[str, object]],
    spec: str,
) -> tuple[Remote | None, str | None]:
    """Follow ``alias`` hops until a real (non-alias) remote is reached."""
    try:
        current = parse_remote(spec)
    except ConfigError as exc:
        return None, str(exc)
    seen = {current.name}
    for _ in range(16):
        section = config.get(current.name)
        if section is None:
            return None, f"remote {current.name!r} is not defined"
        kind = str(section.get("type", ""))
        if kind == "alias":
            target = section.get("remote")
            if not isinstance(target, str) or not target:
                return None, f"alias {current.name!r} has no target"
            try:
                hop = parse_remote(target)
            except ConfigError as exc:
                return None, f"alias {current.name!r}: {exc}"
            if hop.name in seen:
                return None, f"alias cycle through {current.name!r}"
            seen.add(hop.name)
            current = Remote(
                name=hop.name,
                path=join_paths(hop.path, current.path),
                raw=current.raw,
            )
            continue
        if kind in NON_RAW_TYPES:
            return (
                None,
                f"remote {current.name!r} is type {kind}: {NON_RAW_TYPES[kind]}",
            )
        return Remote(current.name, current.path, current.raw), None
    return None, f"alias chain starting at {current.name!r} is too deep"


def discover(config: dict[str, dict[str, object]], src: Remote) -> Discovery:
    discovery = Discovery()
    claims: list[tuple[str, str]] = []  # (rel, section)

    for section_name in sorted(config):
        section = config[section_name]
        if str(section.get("type", "")) != "crypt":
            continue
        remote_spec = section.get("remote")
        if not isinstance(remote_spec, str) or not remote_spec.strip():
            discovery.warnings.append(
                f"crypt remote {section_name!r} has no 'remote' field; skipped"
            )
            continue
        location, error = resolve_location(config, remote_spec)
        if location is None:
            discovery.warnings.append(
                f"crypt remote {section_name!r}: {error}; copied as ciphertext"
            )
            continue
        if location.name != src.name:
            continue
        if location.path == src.path:
            discovery.warnings.append(
                f"crypt remote {section_name!r} points at the source root itself; "
                f"pass --src {section_name}: to mirror it decrypted"
            )
            continue
        rel = strictly_inside(location.path, src.path)
        if rel is None:
            continue
        if has_traversal(rel):
            raise ConfigError(
                f"crypt remote {section_name!r} resolves to a path escaping "
                f"the destination: {rel!r}"
            )
        claims.append((rel, section_name))

    # Deterministic resolution: lexicographic winner for the same path, and the
    # shallowest ancestor wins over anything nested inside it.
    by_rel: dict[str, list[str]] = {}
    for rel, section in claims:
        by_rel.setdefault(rel, []).append(section)
    chosen: dict[str, str] = {}
    for rel in sorted(by_rel):
        sections = sorted(by_rel[rel])
        chosen[rel] = sections[0]
        for ignored in sections[1:]:
            discovery.warnings.append(
                f"crypt remotes {sections[0]!r} and {ignored!r} claim {rel!r}; "
                f"using {sections[0]!r}"
            )

    accepted: list[str] = []
    for rel in sorted(chosen, key=lambda r: (r.count("/"), r)):
        ancestor = next((a for a in accepted if rel.startswith(a + "/")), None)
        if ancestor is not None:
            discovery.warnings.append(
                f"crypt remote {chosen[rel]!r} is nested inside {chosen[ancestor]!r}; "
                f"skipped, the outer branch covers {rel!r}"
            )
            continue
        accepted.append(rel)

    accepted.sort()
    discovery.branches = [Branch(section=chosen[rel], rel=rel) for rel in accepted]
    return discovery


# --------------------------------------------------------------------------- #
# Filter generation
# --------------------------------------------------------------------------- #


def escape_filter_path(path: str) -> str:
    """Escape rclone glob metacharacters so a path is matched literally."""
    return re.sub(r"([\\*?\[\]{}])", r"\\\1", path)


def filter_rules(branches: Iterable[Branch]) -> str:
    lines = []
    for branch in branches:
        escaped = escape_filter_path(branch.rel)
        # A trailing slash is a directory rule: it lets rclone skip the whole
        # subtree while walking instead of descending and discarding entries.
        lines.append(f"- /{escaped}/")
        lines.append(f"- /{escaped}/**")
    return "\n".join(lines) + ("\n" if lines else "")


# --------------------------------------------------------------------------- #
# Local filesystem helpers
# --------------------------------------------------------------------------- #


def local_files(root: Path) -> dict[str, int]:
    """Relative path -> size for every regular file under ``root``."""
    found: dict[str, int] = {}
    if not root.is_dir():
        return found
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            full = Path(dirpath) / name
            with contextlib.suppress(OSError):
                rel = full.relative_to(root).as_posix()
                found[rel] = full.stat().st_size
    return found


def decode_mountinfo_field(value: str) -> str:
    """Undo the octal escapes the kernel writes into /proc/self/mountinfo."""
    return re.sub(
        r"\\([0-7]{3})",
        lambda m: chr(int(m.group(1), 8)),
        value,
    )


def mount_fstype(target: Path, mountinfo: Path = Path("/proc/self/mountinfo")) -> str | None:
    try:
        lines = mountinfo.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    resolved = str(target.resolve())
    best: tuple[int, str] | None = None
    for line in lines:
        before, _, after = line.partition(" - ")
        pre = before.split()
        post = after.split()
        if len(pre) < 5 or not post:
            continue
        mountpoint = decode_mountinfo_field(pre[4])
        inside = resolved == mountpoint or resolved.startswith(mountpoint.rstrip("/") + "/")
        if inside and (best is None or len(mountpoint) > best[0]):
            best = (len(mountpoint), post[0])
    return best[1] if best else None


def is_fuse_rclone(target: Path) -> bool:
    fstype = mount_fstype(target)
    return bool(fstype and fstype.startswith("fuse.rclone"))


def lock_path_for(dst: Path, lock_dir: Path) -> Path:
    digest = hashlib.sha256(str(dst).encode()).hexdigest()[:16]
    return lock_dir / f"rclone-crypt-mirror-{os.getuid()}-{digest}.lock"


@contextlib.contextmanager
def directory_lock(path: Path, timeout: int):
    handle = path.open("a+")
    try:
        deadline = time.monotonic() + timeout
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if timeout <= 0 or time.monotonic() >= deadline:
                    raise TimeoutError(str(path)) from None
                time.sleep(0.1)
        handle.seek(0)
        handle.truncate()
        handle.write(f"{os.getpid()}\n")
        handle.flush()
        yield
    finally:
        with contextlib.suppress(OSError):
            fcntl.flock(handle, fcntl.LOCK_UN)
        handle.close()


# --------------------------------------------------------------------------- #
# Synchronisation
# --------------------------------------------------------------------------- #


class Mirror:
    def __init__(self, args: argparse.Namespace, runner: Runner) -> None:
        self.args = args
        self.runner = runner
        self.src = parse_remote(args.src)
        self.dst = Path(args.dst).resolve()
        self.failures = 0

    # -- shared rclone flags ---------------------------------------------- #

    def transfer_flags(self, transfers: int, checkers: int) -> list[str]:
        args = [
            f"--transfers={transfers}",
            f"--checkers={checkers}",
            "--create-empty-src-dirs",
        ]
        if self.args.quiet:
            args.append("--stats=0")
        else:
            args += ["--stats-one-line", "--stats-log-level=NOTICE"]
        if self.args.max_delete is not None:
            args.append(f"--max-delete={self.args.max_delete}")
        if self.args.dry_run:
            args.append("--dry-run")
        args += list(self.args.rclone_arg)
        return args

    # -- guards ------------------------------------------------------------ #

    def check_destination(self) -> None:
        if self.dst == Path("/"):
            raise ConfigError("refusing to mirror into /")
        if self.dst.exists() and not self.dst.is_dir():
            raise ConfigError(f"destination is not a directory: {self.dst}")
        if self.dst.exists() and not self.args.allow_fuse_dst and is_fuse_rclone(self.dst):
            raise ConfigError(
                f"destination {self.dst} is an rclone FUSE mount; "
                "mirror to a plain directory or pass --allow-fuse-dst"
            )

    def check_source_not_empty(self) -> None:
        """Refuse to empty a populated mirror because the source looks empty."""
        if self.args.allow_empty_src:
            return
        listing = self.runner.run(["lsf", "--max-depth", "1", self.args.src])
        if not listing.ok:
            raise RuntimeError(f"cannot list source {self.args.src}: {listing.tail(3)}")
        if listing.stdout.strip():
            return
        if not self.dst.is_dir() or not any(self.dst.iterdir()):
            return
        raise GuardRefused(
            f"source {self.args.src} lists no entries while {self.dst} is not empty; "
            "refusing to run (pass --allow-empty-src if this is intended)"
        )

    # -- base pass --------------------------------------------------------- #

    def run_base(self, branches: Sequence[Branch], transfers: int, checkers: int) -> None:
        self.runner.log(f"base: {self.args.src} -> {self.dst}")
        args = ["sync", self.args.src, str(self.dst)]
        args += self.transfer_flags(transfers, checkers)
        rules = filter_rules(branches)
        filter_path: Path | None = None
        try:
            if rules:
                # mkstemp creates the file 0600: it holds remote names and paths.
                fd, name = tempfile.mkstemp(prefix="rcm-filter-", suffix=".txt")
                filter_path = Path(name)
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    handle.write(rules)
                filter_path.chmod(0o600)
                args += ["--filter-from", str(filter_path)]
            if self.args.verbose and rules:
                self.runner.log(
                    "  filter rules:\n" + "\n".join("    " + line for line in rules.splitlines())
                )
            result = self.runner.run(args)
            if not result.ok:
                self.failures += 1
                self.runner.error(f"base sync failed ({result.returncode}):\n{result.tail()}")
        finally:
            if filter_path:
                filter_path.unlink(missing_ok=True)

    # -- crypt branches ---------------------------------------------------- #

    def crypt_names(self, branch: Branch) -> tuple[set[str], dict[str, int], Result]:
        result = self.runner.run(
            ["lsf", "-R", "--files-only", "--format", "ps", f"{branch.section}:"]
        )
        names: set[str] = set()
        sizes: dict[str, int] = {}
        if result.ok:
            for line in result.stdout.splitlines():
                name, _, size = line.rpartition(";")
                if not name:
                    continue
                names.add(name)
                if size.isdigit():
                    sizes[name] = int(size)
        return names, sizes, result

    def raw_listing_empty(self, branch: Branch) -> bool:
        raw = f"{self.args.src.rstrip('/')}/{branch.rel}"
        result = self.runner.run(["lsf", "-R", raw])
        return result.ok and not result.stdout.strip()

    @staticmethod
    def decryption_broken(text: str) -> bool:
        lowered = text.lower()
        return any(marker in lowered for marker in DECRYPT_FAILURE_MARKERS)

    def sync_branch(self, branch: Branch, transfers: int, checkers: int) -> None:
        label = f"[{branch.section} -> {branch.rel}]"
        if self.runner.stop.is_set():
            return
        target = self.dst / branch.rel
        self.runner.log(f"{label} copying")
        copy = self.runner.run(
            [
                "copy",
                f"{branch.section}:",
                str(target),
                *self.transfer_flags(transfers, checkers),
            ]
        )
        if copy.stderr.strip():
            for line in copy.stderr.strip().splitlines()[-6:]:
                self.runner.log(f"{label} {line}")
        if self.runner.stop.is_set():
            return
        if not copy.ok:
            self.branch_failed(branch, label, f"copy exited {copy.returncode}", copy)
            return
        if self.decryption_broken(copy.stderr):
            self.branch_failed(branch, label, "rclone could not decrypt this remote", copy)
            return
        if self.args.dry_run:
            return
        names, sizes, listing = self.crypt_names(branch)
        if not listing.ok:
            self.branch_failed(branch, label, "cannot list the decrypted remote", listing)
            return
        if self.decryption_broken(listing.stderr):
            self.branch_failed(branch, label, "rclone could not decrypt this remote", listing)
            return
        present = local_files(target)
        missing = sorted(names - set(present))
        if missing:
            self.branch_failed(
                branch,
                label,
                f"{len(missing)} of {len(names)} files are missing locally, "
                f"for example {missing[0]!r}",
                listing,
            )
            return
        if self.args.verify_sizes:
            bad = [
                name for name, size in sizes.items() if name in present and present[name] != size
            ]
            if bad:
                self.branch_failed(
                    branch,
                    label,
                    f"{len(bad)} files differ in size, for example {bad[0]!r} "
                    "after a successful copy the content is suspect",
                    listing,
                )
                return
        if not names and present and not self.raw_listing_empty(branch):
            self.branch_failed(
                branch,
                label,
                "the encrypted folder holds data but nothing decrypted; "
                "the key does not match this folder",
                listing,
            )
            return
        self.runner.log(f"{label} cleaning up")
        sync = self.runner.run(
            [
                "sync",
                f"{branch.section}:",
                str(target),
                *self.transfer_flags(transfers, checkers),
            ]
        )
        if not sync.ok:
            self.branch_failed(branch, label, f"sync exited {sync.returncode}", sync)
            return
        self.runner.log(f"{label} ok")

    def branch_failed(self, branch: Branch, label: str, reason: str, result: Result) -> None:
        self.failures += 1
        self.runner.error(f"{label} {reason}")
        if result.tail():
            self.runner.error(f"{label} {result.tail()}")
        if self.args.dry_run:
            return
        # R4: the bytes must exist locally even when they cannot be decrypted.
        raw_source = f"{self.args.src.rstrip('/')}/{branch.rel}"
        self.runner.log(f"{label} copying raw ciphertext as a fallback")
        fallback = self.runner.run(
            [
                "copy",
                raw_source,
                str(self.dst / branch.rel),
                *self.transfer_flags(1, 1),
            ]
        )
        if not fallback.ok:
            self.runner.error(
                f"{label} raw fallback failed ({fallback.returncode}): {fallback.tail()}"
            )

    def run_branches(self, branches: Sequence[Branch], workers: int) -> None:
        if not branches:
            return
        workers = max(1, min(workers, len(branches)))
        transfers = max(1, self.args.transfers // workers)
        checkers = max(1, self.args.checkers // workers)
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {
                pool.submit(self.sync_branch, branch, transfers, checkers): branch
                for branch in branches
            }
            try:
                while futures:
                    done, _ = concurrent.futures.wait(
                        futures,
                        timeout=0.25,
                        return_when=concurrent.futures.FIRST_COMPLETED,
                    )
                    for future in done:
                        futures.pop(future, None)
                        with contextlib.suppress(Exception):
                            future.result()
                    if self.runner.stop.is_set():
                        for future in futures:
                            future.cancel()
                        break
            except KeyboardInterrupt:  # pragma: no cover - signal path
                for future in futures:
                    future.cancel()
                raise

    # -- reporting --------------------------------------------------------- #

    def explain(self, discovery: Discovery) -> None:
        payload = {
            "src": self.args.src,
            "dst": str(self.dst),
            "branches": [
                {"rel": b.rel, "remote": b.section, "producer": "decrypted"}
                for b in discovery.branches
            ],
            "base_producer": "raw",
            "excluded_from_base": [b.rel for b in discovery.branches],
            "warnings": discovery.warnings,
        }
        if self.args.json:
            print(json.dumps(payload, indent=2, ensure_ascii=False))
            return
        print(f"source: {self.args.src}")
        print(f"destination: {self.dst}")
        print(f"decrypted subtrees: {len(discovery.branches)}")
        for branch in discovery.branches:
            print(f"  {branch.rel}  <-  {branch.section}:")
        if not discovery.branches:
            print("  (none: the whole tree is copied as ciphertext)")
        for warning in discovery.warnings:
            print(f"warning: {warning}")


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rclone-crypt-mirror",
        description=(
            "Mirror a cloud tree locally, decrypting every configured crypt "
            "subtree inside it and copying everything else verbatim."
        ),
        epilog=(
            "Exit codes: 0 ok, 1 sync failure, 2 configuration error, "
            "3 lock timeout, 4 safety guard, 130/143 interrupted.\n"
            "Example: rclone-crypt-mirror --src gdrive:Synced --dst ~/Mirror/Synced"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--src", default=os.environ.get("RCM_SRC"), help="source REMOTE:PATH")
    parser.add_argument(
        "--dst", default=os.environ.get("RCM_DST"), help="local destination directory"
    )
    parser.add_argument(
        "--rclone-bin",
        default=os.environ.get("RCM_RCLONE_BIN", "rclone"),
        help="path to the rclone binary (default: rclone)",
    )
    parser.add_argument(
        "--rclone-config",
        default=os.environ.get("RCLONE_CONFIG"),
        help="path to rclone.conf (default: rclone's own default)",
    )
    parser.add_argument(
        "--max-parallel",
        type=int,
        default=int(os.environ.get("RCM_MAX_PARALLEL", "3")),
        help="decrypt at most N subtrees concurrently (default: 3)",
    )
    parser.add_argument(
        "--transfers",
        type=int,
        default=int(os.environ.get("RCM_TRANSFERS", "12")),
        help="global transfer budget, divided across concurrent branches (default: 12)",
    )
    parser.add_argument(
        "--checkers",
        type=int,
        default=int(os.environ.get("RCM_CHECKERS", "24")),
        help="global checker budget, divided across concurrent branches (default: 24)",
    )
    parser.add_argument(
        "--lock-dir",
        default=os.environ.get("RCM_LOCK_DIR")
        or os.environ.get("XDG_RUNTIME_DIR")
        or tempfile.gettempdir(),
        help="directory for the lock file (default: $XDG_RUNTIME_DIR or the temp dir)",
    )
    parser.add_argument(
        "--lock-timeout",
        type=int,
        default=int(os.environ.get("RCM_LOCK_TIMEOUT", "300")),
        help="seconds to wait for the destination lock, 0 to fail at once (default: 300)",
    )
    parser.add_argument(
        "--max-delete",
        type=int,
        default=(int(os.environ["RCM_MAX_DELETE"]) if os.environ.get("RCM_MAX_DELETE") else None),
        help="pass --max-delete to rclone sync calls",
    )
    parser.add_argument(
        "--rclone-arg",
        action="append",
        default=[],
        metavar="FLAG",
        help="extra rclone flag, repeatable (for example --rclone-arg=--drive-chunk-size=64M)",
    )
    parser.add_argument("--dry-run", action="store_true", help="pass --dry-run and change nothing")
    parser.add_argument(
        "--explain",
        action="store_true",
        help="print the resolved route map and exit without touching anything",
    )
    parser.add_argument("--json", action="store_true", help="emit --explain output as JSON")
    parser.add_argument(
        "--allow-empty-src",
        action="store_true",
        help="allow an empty source to empty a populated destination",
    )
    parser.add_argument(
        "--allow-fuse-dst",
        action="store_true",
        help="allow a destination inside an rclone FUSE mount",
    )
    parser.add_argument(
        "--verify-sizes",
        action="store_true",
        help="also compare file sizes during verification (export backends may differ)",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="log every rclone invocation")
    parser.add_argument("-q", "--quiet", action="store_true", help="errors and warnings only")
    return parser


def validate_args(args: argparse.Namespace) -> None:
    if not args.src:
        raise ConfigError("--src is required")
    if not args.dst:
        raise ConfigError("--dst is required")
    if args.max_parallel < 1:
        raise ConfigError("--max-parallel must be at least 1")
    if args.transfers < 1 or args.checkers < 1:
        raise ConfigError("--transfers and --checkers must be at least 1")
    for flag in args.rclone_arg:
        name = flag.split("=", 1)[0]
        if name in FORBIDDEN_FLAGS:
            raise ConfigError(f"{name} is not allowed: {FORBIDDEN_FLAGS[name]}")
    if not shutil.which(args.rclone_bin) and not Path(args.rclone_bin).is_file():
        raise ConfigError(f"rclone binary not found: {args.rclone_bin}")


def main(argv: Sequence[str] | None = None) -> int:
    os.umask(0o077)
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        validate_args(args)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_CONFIG

    runner = Runner(
        args.rclone_bin,
        args.rclone_config,
        [],
        verbose=args.verbose,
        quiet=args.quiet,
    )
    runner.install_signal_handlers()

    try:
        mirror = Mirror(args, runner)
        mirror.check_destination()
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_CONFIG

    config = load_config(runner)
    try:
        discovery = discover(config, mirror.src)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_CONFIG

    for warning in discovery.warnings:
        runner.warn(warning)

    if args.explain:
        mirror.explain(discovery)
        return EXIT_OK

    lock_dir = Path(args.lock_dir)
    lock_dir.mkdir(parents=True, exist_ok=True)
    try:
        with directory_lock(lock_path_for(mirror.dst, lock_dir), args.lock_timeout):
            code = run_mirror(mirror, discovery, args, runner)
    except TimeoutError:
        print(
            f"error: another run holds the lock for {mirror.dst} (waited {args.lock_timeout}s)",
            file=sys.stderr,
        )
        return EXIT_LOCK
    finally:
        if runner.interrupted is not None:
            runner.terminate_children(grace=0)
    # An interruption during a guard or a listing must still report the signal,
    # not the generic failure the aborted step would otherwise produce.
    if runner.interrupted is not None:
        return EXIT_SIGTERM if runner.interrupted == signal.SIGTERM else EXIT_SIGINT
    return code


def run_mirror(
    mirror: Mirror,
    discovery: Discovery,
    args: argparse.Namespace,
    runner: Runner,
) -> int:
    try:
        mirror.check_source_not_empty()
    except GuardRefused as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_GUARD
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_RUN

    if not args.dry_run:
        mirror.dst.mkdir(parents=True, exist_ok=True)

    mirror.run_base(discovery.branches, args.transfers, args.checkers)
    if runner.stop.is_set():
        return EXIT_SIGTERM if runner.interrupted == signal.SIGTERM else EXIT_SIGINT
    mirror.run_branches(discovery.branches, args.max_parallel)
    if runner.interrupted is not None:
        return EXIT_SIGTERM if runner.interrupted == signal.SIGTERM else EXIT_SIGINT
    return EXIT_RUN if mirror.failures else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
