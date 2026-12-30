"""Integration tests against a real rclone binary, fully offline."""

from __future__ import annotations

import os
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest
from conftest import MODULE_PATH, rcm, requires_rclone, write

pytestmark = requires_rclone


# --------------------------------------------------------------------------- #
# Core behaviour
# --------------------------------------------------------------------------- #


def test_mixed_tree_full_sync(fx) -> None:
    write(fx.cloud / "Direct" / "a.txt", "direct")
    write(fx.cloud / "Tiny" / "Direct" / ".keep", "")
    write(fx.cloud / "Backups" / "Zalupa" / "unnamed-cipher", "cipher")
    fx.add_crypt("encA", "Backups/Glacier", "alpha")
    fx.add_crypt("encB", "Filebrowser/Encrypted", "beta")
    fx.seed_crypt("encA", {"report.txt": "glacier"})
    fx.seed_crypt("encB", {"notes.md": "encrypted"})

    assert fx.run("--rclone-config", str(fx.config)) == rcm.EXIT_OK

    assert set(fx.tree()) == {
        "Direct/a.txt",
        "Tiny/Direct/.keep",
        "Backups/Glacier/report.txt",
        "Filebrowser/Encrypted/notes.md",
        "Backups/Zalupa/unnamed-cipher",
    }
    assert (fx.stage / "Backups/Glacier/report.txt").read_text() == "glacier"
    assert (fx.stage / "Filebrowser/Encrypted/notes.md").read_text() == "encrypted"


def test_incremental_preserves_inode_and_mtime(fx) -> None:
    write(fx.cloud / "Direct" / "a.txt", "direct")
    fx.add_crypt("encA", "Backups/Glacier", "alpha")
    fx.seed_crypt("encA", {"report.txt": "glacier"})
    assert fx.run("--rclone-config", str(fx.config)) == rcm.EXIT_OK

    def snapshot() -> dict[str, tuple[int, int]]:
        result = {}
        for rel in fx.tree():
            st = (fx.stage / rel).stat()
            result[rel] = (st.st_ino, st.st_mtime_ns)
        return result

    before = snapshot()
    time.sleep(0.05)
    assert fx.run("--rclone-config", str(fx.config)) == rcm.EXIT_OK
    assert snapshot() == before


def test_lifecycle_ciphertext_plaintext_ciphertext(fx) -> None:
    fx.add_crypt("encA", "Backups/Glacier", "alpha")
    fx.seed_crypt("encA", {"report.txt": "glacier"})

    # phase 1: key not configured -> verbatim ciphertext
    fx.write_config({})
    assert fx.run("--rclone-config", str(fx.config)) == rcm.EXIT_OK
    cipher_only = set(fx.tree())
    assert len(cipher_only) == 1
    assert "Backups/Glacier/report.txt" not in cipher_only

    # phase 2: key configured -> decrypted, ciphertext gone
    fx.add_crypt("encA", "Backups/Glacier", "alpha")
    assert fx.run("--rclone-config", str(fx.config)) == rcm.EXIT_OK
    assert set(fx.tree()) == {"Backups/Glacier/report.txt"}

    # phase 3: key removed -> ciphertext returns, plaintext name gone
    fx.write_config({})
    assert fx.run("--rclone-config", str(fx.config)) == rcm.EXIT_OK
    assert set(fx.tree()) == cipher_only


def test_removed_key_with_empty_cloud_folder(fx) -> None:
    fx.add_crypt("encA", "Backups/Glacier", "alpha")
    fx.seed_crypt("encA", {"report.txt": "glacier"})
    assert fx.run("--rclone-config", str(fx.config)) == rcm.EXIT_OK
    assert set(fx.tree()) == {"Backups/Glacier/report.txt"}

    for entry in (fx.cloud / "Backups" / "Glacier").iterdir():
        entry.unlink()
    fx.write_config({})
    assert fx.run("--rclone-config", str(fx.config)) == rcm.EXIT_OK
    assert fx.tree() == {}


def test_glob_metacharacters_in_branch_path(fx) -> None:
    odd = "Filebrowser/Dir [2026] *test? {1}"
    write(fx.cloud / "Filebrowser" / "keep.md", "keep")
    fx.add_crypt("encA", odd, "alpha")
    fx.seed_crypt("encA", {"a b.txt": "plain"})

    expected = {f"{odd}/a b.txt", "Filebrowser/keep.md"}
    assert fx.run("--rclone-config", str(fx.config)) == rcm.EXIT_OK
    assert set(fx.tree()) == expected

    # a second run must not have the raw sync delete the decrypted subtree
    assert fx.run("--rclone-config", str(fx.config)) == rcm.EXIT_OK
    assert set(fx.tree()) == expected


def test_deletions_propagate(fx) -> None:
    write(fx.cloud / "Direct" / "a.txt", "a")
    write(fx.cloud / "Direct" / "b.txt", "b")
    fx.add_crypt("encA", "Backups/Glacier", "alpha")
    fx.seed_crypt("encA", {"one.txt": "1", "two.txt": "2"})
    assert fx.run("--rclone-config", str(fx.config)) == rcm.EXIT_OK

    (fx.cloud / "Direct" / "b.txt").unlink()
    fx.rclone("deletefile", "encA:two.txt")
    assert fx.run("--rclone-config", str(fx.config)) == rcm.EXIT_OK
    assert set(fx.tree()) == {"Direct/a.txt", "Backups/Glacier/one.txt"}


def test_alias_backed_crypt_is_decrypted(fx) -> None:
    fx.remotes = {
        "encA": fx.crypt(Path("Backups/Glacier"), "alpha"),
        "store": {"type": "alias", "remote": f"cloud:{fx.cloud}"},
        "outer": {"type": "alias", "remote": "store:Backups"},
    }
    fx.remotes["encA"]["remote"] = "outer:Glacier"
    fx.write_config()
    fx.seed_crypt("encA", {"report.txt": "glacier"})

    assert fx.run("--rclone-config", str(fx.config)) == rcm.EXIT_OK
    assert set(fx.tree()) == {"Backups/Glacier/report.txt"}


def test_duplicate_claims_use_deterministic_winner(fx) -> None:
    fx.add_crypt("zeta", "Backups/Glacier", "alpha")
    fx.add_crypt("alpha", "Backups/Glacier", "alpha")
    fx.seed_crypt("alpha", {"report.txt": "glacier"})
    assert fx.run("--rclone-config", str(fx.config)) == rcm.EXIT_OK
    assert set(fx.tree()) == {"Backups/Glacier/report.txt"}


# --------------------------------------------------------------------------- #
# Failure modes
# --------------------------------------------------------------------------- #


def test_wrong_crypt_key_fails_loudly_and_keeps_data(fx, capsys) -> None:
    fx.add_crypt("encA", "Backups/Glacier", "beta")
    fx.seed_crypt("encA", {"report.txt": "glacier"})
    assert fx.run("--rclone-config", str(fx.config)) == rcm.EXIT_OK
    assert set(fx.tree()) == {"Backups/Glacier/report.txt"}

    fx.add_crypt("encA", "Backups/Glacier", "alpha")
    assert fx.run("--rclone-config", str(fx.config)) == rcm.EXIT_RUN

    stderr = capsys.readouterr().err
    assert "could not decrypt" in stderr
    assert "encA" in stderr
    tree = fx.tree()
    # the decrypted file survives, and the raw ciphertext is added beside it
    assert "Backups/Glacier/report.txt" in tree
    assert len(tree) == 2


def test_missing_crypt_folder_fails_loudly(fx, capsys) -> None:
    write(fx.cloud / "Direct" / "a.txt", "a")
    fx.add_crypt("encA", "Backups/Glacier", "alpha")
    fx.seed_crypt("encA", {"report.txt": "glacier"})
    fx.add_crypt("encMissing", "Backups/Nope", "alpha")

    assert fx.run("--rclone-config", str(fx.config)) == rcm.EXIT_RUN
    stderr = capsys.readouterr().err
    assert "encMissing" in stderr
    assert "directory not found" in stderr
    assert set(fx.tree()) == {"Direct/a.txt", "Backups/Glacier/report.txt"}


def test_unreadable_config_is_loud_and_destroys_nothing(fx, capsys) -> None:
    write(fx.cloud / "Direct" / "a.txt", "a")
    write(fx.stage / "existing.txt", "keep me")
    fx.config.write_text("this is not a config\n", encoding="utf-8")

    assert fx.run("--rclone-config", str(fx.config)) == rcm.EXIT_RUN
    stderr = capsys.readouterr().err
    assert "configuration" in stderr.lower()
    assert set(fx.tree()) == {"existing.txt"}


def test_copy_failure_never_runs_sync(fx, monkeypatch) -> None:
    fx.add_crypt("encA", "Backups/Glacier", "alpha")
    fx.seed_crypt("encA", {"report.txt": "glacier"})
    write(fx.stage / "Backups/Glacier/stale-cipher", "old")

    real_runner_run = rcm.Runner.run
    calls: list[list[str]] = []

    def failing_copy(self, args):
        calls.append(list(args))
        if args and args[0] == "copy" and "encA:" in args:
            return rcm.Result(list(args), 1, "", "copy exploded")
        return real_runner_run(self, args)

    monkeypatch.setattr(rcm.Runner, "run", failing_copy)
    assert fx.run("--rclone-config", str(fx.config)) == rcm.EXIT_RUN
    assert not [c for c in calls if c and c[0] == "sync" and "encA:" in c]
    assert "Backups/Glacier/report.txt" not in fx.tree()


def test_dry_run_changes_nothing(fx) -> None:
    write(fx.cloud / "Direct" / "a.txt", "a")
    assert fx.run("--rclone-config", str(fx.config), "--dry-run") == rcm.EXIT_OK
    assert not fx.stage.exists() or fx.tree() == {}


def test_explain_reports_branches_without_touching_anything(fx, capsys) -> None:
    fx.add_crypt("encA", "Backups/Glacier", "alpha")
    fx.seed_crypt("encA", {"report.txt": "glacier"})
    assert fx.run("--rclone-config", str(fx.config), "--explain", "--json") == rcm.EXIT_OK
    payload = capsys.readouterr().out
    assert '"rel": "Backups/Glacier"' in payload
    assert "password" not in payload.lower()
    assert fx.tree() == {}


# --------------------------------------------------------------------------- #
# Safety guards and locking
# --------------------------------------------------------------------------- #


def test_empty_source_does_not_wipe_destination(fx, capsys) -> None:
    (fx.cloud / "Empty").mkdir()
    write(fx.stage / "keep.txt", "keep")
    assert (
        rcm.main(
            [
                "--src",
                f"cloud:{fx.cloud / 'Empty'}",
                "--dst",
                str(fx.stage),
                "--rclone-config",
                str(fx.config),
            ]
        )
        == rcm.EXIT_GUARD
    )
    assert "refusing to run" in capsys.readouterr().err
    assert set(fx.tree()) == {"keep.txt"}


def test_allow_empty_src_bypasses_the_guard(fx) -> None:
    (fx.cloud / "Empty").mkdir()
    write(fx.stage / "keep.txt", "keep")
    assert (
        rcm.main(
            [
                "--src",
                f"cloud:{fx.cloud / 'Empty'}",
                "--dst",
                str(fx.stage),
                "--rclone-config",
                str(fx.config),
                "--allow-empty-src",
            ]
        )
        == rcm.EXIT_OK
    )
    assert fx.tree() == {}


def test_missing_source_leaves_destination_alone(fx) -> None:
    write(fx.stage / "keep.txt", "keep")
    assert (
        rcm.main(
            [
                "--src",
                f"cloud:{fx.cloud / 'Absent'}",
                "--dst",
                str(fx.stage),
                "--rclone-config",
                str(fx.config),
            ]
        )
        == rcm.EXIT_RUN
    )
    assert set(fx.tree()) == {"keep.txt"}


def test_lock_timeout_is_reported(fx) -> None:
    write(fx.cloud / "Direct" / "a.txt", "a")
    lock = rcm.lock_path_for(fx.stage.resolve(), fx.root)
    with rcm.directory_lock(lock, 1):
        code = fx.run(
            "--rclone-config",
            str(fx.config),
            "--lock-dir",
            str(fx.root),
            "--lock-timeout",
            "0",
        )
    assert code == rcm.EXIT_LOCK


def test_different_destinations_do_not_block_each_other(fx) -> None:
    write(fx.cloud / "Direct" / "a.txt", "a")
    other = fx.root / "stage2"
    lock = rcm.lock_path_for(fx.stage.resolve(), fx.root)
    with rcm.directory_lock(lock, 1):
        assert (
            rcm.main(
                [
                    "--src",
                    fx.src,
                    "--dst",
                    str(other),
                    "--rclone-config",
                    str(fx.config),
                    "--lock-dir",
                    str(fx.root),
                    "--lock-timeout",
                    "0",
                ]
            )
            == rcm.EXIT_OK
        )
    assert (other / "Direct/a.txt").read_text() == "a"


# --------------------------------------------------------------------------- #
# Signals
# --------------------------------------------------------------------------- #


def test_sigterm_kills_children_and_exits_143(fx, tmp_path) -> None:
    fake = tmp_path / "fake-rclone"
    pidfile = tmp_path / "child.pid"
    fake.write_text(
        f'#!/bin/sh\necho $$ > "{pidfile}"\nsleep 30\n',
        encoding="utf-8",
    )
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)

    proc = subprocess.Popen(
        [
            sys.executable,
            str(MODULE_PATH),
            "--src",
            "cloud:Synced",
            "--dst",
            str(fx.stage),
            "--rclone-bin",
            str(fake),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    deadline = time.monotonic() + 10
    while not pidfile.exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert pidfile.exists(), "the fake rclone never started"

    proc.send_signal(signal.SIGTERM)
    _out, err = proc.communicate(timeout=15)
    assert proc.returncode == rcm.EXIT_SIGTERM, err

    child = int(pidfile.read_text().strip())
    time.sleep(0.3)
    with pytest.raises(OSError):
        os.kill(child, 0)
