"""Unit tests: no rclone process is started."""

from __future__ import annotations

import argparse
import json
import threading
from pathlib import Path

import pytest
from conftest import rcm

# --------------------------------------------------------------------------- #
# Remote parsing and path arithmetic
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("spec", "name", "path"),
    [
        ("gdrive:Synced", "gdrive", "Synced"),
        ("gdrive:Synced/", "gdrive", "Synced"),
        ("gdrive:/Synced/", "gdrive", "Synced"),
        ("gdrive:", "gdrive", ""),
        ("gdrive:///a//b/", "gdrive", "a/b"),
        ("my remote:Dir with spaces", "my remote", "Dir with spaces"),
        ("remote:Кириллица/Под", "remote", "Кириллица/Под"),
        ("remote:.", "remote", ""),
    ],
)
def test_parse_remote(spec: str, name: str, path: str) -> None:
    parsed = rcm.parse_remote(spec)
    assert (parsed.name, parsed.path) == (name, path)


@pytest.mark.parametrize("spec", ["", "no-colon-here", "/local/path", "./rel:path"])
def test_parse_remote_rejects_non_remote(spec: str) -> None:
    with pytest.raises(rcm.ConfigError):
        rcm.parse_remote(spec)


@pytest.mark.parametrize(
    ("child", "parent", "expected"),
    [
        ("Synced/A", "Synced", "A"),
        ("Synced/A/B", "Synced", "A/B"),
        ("Synced2/A", "Synced", None),
        ("Synced", "Synced", None),
        ("Synced/A", "", "Synced/A"),
        ("", "Synced", None),
        ("Synced_Archive/A", "Synced", None),
    ],
)
def test_strictly_inside(child: str, parent: str, expected: str | None) -> None:
    assert rcm.strictly_inside(child, parent) == expected


def test_join_paths() -> None:
    assert rcm.join_paths("a/b", "c") == "a/b/c"
    assert rcm.join_paths("", "c") == "c"
    assert rcm.join_paths("a", "") == "a"


# --------------------------------------------------------------------------- #
# Filter generation
# --------------------------------------------------------------------------- #


def test_escape_filter_path_covers_every_reserved_character() -> None:
    assert rcm.escape_filter_path("a\\b*c?d[e]f{g}h") == "a\\\\b\\*c\\?d\\[e\\]f\\{g\\}h"


def test_escape_filter_path_leaves_plain_names_alone() -> None:
    assert rcm.escape_filter_path("Backups/Glacier 2026/Кириллица") == (
        "Backups/Glacier 2026/Кириллица"
    )


def test_filter_rules_emit_directory_and_content_rules() -> None:
    branches = [
        rcm.Branch(section="encA", rel="Backups/Glacier"),
        rcm.Branch(section="encB", rel="Dir [2026] *x*"),
    ]
    rules = rcm.filter_rules(branches)
    assert rules.splitlines() == [
        "- /Backups/Glacier/",
        "- /Backups/Glacier/**",
        "- /Dir \\[2026\\] \\*x\\*/",
        "- /Dir \\[2026\\] \\*x\\*/**",
    ]


def test_filter_rules_empty_without_branches() -> None:
    assert rcm.filter_rules([]) == ""


# --------------------------------------------------------------------------- #
# Discovery
# --------------------------------------------------------------------------- #

ALPHA = {"type": "crypt", "remote": "cloud:Synced/Backups/Glacier"}


def test_resolve_location_plain() -> None:
    location, error = rcm.resolve_location({"cloud": {"type": "local"}}, "cloud:Synced/A")
    assert error is None
    assert location is not None
    assert (location.name, location.path) == ("cloud", "Synced/A")


def test_resolve_location_single_alias() -> None:
    config = {
        "cloud": {"type": "local"},
        "store": {"type": "alias", "remote": "cloud:Synced"},
    }
    location, error = rcm.resolve_location(config, "store:Backups/Glacier")
    assert error is None
    assert location is not None
    assert (location.name, location.path) == ("cloud", "Synced/Backups/Glacier")


def test_resolve_location_two_hop_alias() -> None:
    config = {
        "cloud": {"type": "local"},
        "root": {"type": "alias", "remote": "cloud:Synced"},
        "store": {"type": "alias", "remote": "root:Backups"},
    }
    location, error = rcm.resolve_location(config, "store:Glacier")
    assert error is None
    assert location is not None
    assert location.path == "Synced/Backups/Glacier"


def test_resolve_location_alias_cycle() -> None:
    config = {
        "a": {"type": "alias", "remote": "b:x"},
        "b": {"type": "alias", "remote": "a:y"},
    }
    location, error = rcm.resolve_location(config, "a:")
    assert location is None
    assert error is not None and "cycle" in error


@pytest.mark.parametrize("kind", ["union", "combine", "chunker", "compress", "hasher", "crypt"])
def test_resolve_location_refuses_non_raw_wrappers(kind: str) -> None:
    config = {"wrapped": {"type": kind, "remote": "cloud:Synced"}}
    location, error = rcm.resolve_location(config, "wrapped:")
    assert location is None
    assert error is not None and kind in error


def test_resolve_location_undefined_remote() -> None:
    location, error = rcm.resolve_location({}, "gone:path")
    assert location is None
    assert error is not None and "not defined" in error


def test_discover_extracts_relative_paths() -> None:
    config = {
        "cloud": {"type": "local"},
        "encA": ALPHA,
        "encB": {"type": "crypt", "remote": "cloud:Synced/Filebrowser/Encrypted"},
        "remoteOnly": {"type": "crypt"},
    }
    discovery = rcm.discover(config, rcm.parse_remote("cloud:Synced"))
    assert [b.rel for b in discovery.branches] == [
        "Backups/Glacier",
        "Filebrowser/Encrypted",
    ]
    assert [b.section for b in discovery.branches] == ["encA", "encB"]
    assert any("no 'remote' field" in w for w in discovery.warnings)


def test_discover_prefix_boundary() -> None:
    config = {
        "cloud": {"type": "local"},
        "near": {"type": "crypt", "remote": "cloud:Synced2/Archive"},
        "other": {"type": "crypt", "remote": "elsewhere:Synced/Archive"},
        "inside": {"type": "crypt", "remote": "cloud:Synced/Archive"},
    }
    discovery = rcm.discover(config, rcm.parse_remote("cloud:Synced"))
    assert [b.section for b in discovery.branches] == ["inside"]


def test_discover_root_match_warns_and_skips() -> None:
    config = {
        "cloud": {"type": "local"},
        "whole": {"type": "crypt", "remote": "cloud:Synced"},
    }
    discovery = rcm.discover(config, rcm.parse_remote("cloud:Synced"))
    assert discovery.branches == []
    assert any("source root itself" in w for w in discovery.warnings)


def test_discover_duplicate_claims_pick_lexicographic_winner() -> None:
    config = {
        "cloud": {"type": "local"},
        "zeta": {"type": "crypt", "remote": "cloud:Synced/A"},
        "alpha": {"type": "crypt", "remote": "cloud:Synced/A"},
    }
    discovery = rcm.discover(config, rcm.parse_remote("cloud:Synced"))
    assert [b.section for b in discovery.branches] == ["alpha"]
    assert any("claim 'A'" in w for w in discovery.warnings)


def test_discover_nested_claims_keep_ancestor() -> None:
    config = {
        "cloud": {"type": "local"},
        "inner": {"type": "crypt", "remote": "cloud:Synced/Backups/Glacier/Deep"},
        "outer": {"type": "crypt", "remote": "cloud:Synced/Backups/Glacier"},
    }
    discovery = rcm.discover(config, rcm.parse_remote("cloud:Synced"))
    assert [b.rel for b in discovery.branches] == ["Backups/Glacier"]
    assert any("nested inside" in w for w in discovery.warnings)


def test_discover_rejects_path_traversal() -> None:
    config = {
        "cloud": {"type": "local"},
        "evil": {"type": "crypt", "remote": "cloud:Synced/../secret"},
    }
    with pytest.raises(rcm.ConfigError):
        rcm.discover(config, rcm.parse_remote("cloud:Synced"))


def test_discover_alias_backed_crypt_is_found() -> None:
    config = {
        "cloud": {"type": "local"},
        "store": {"type": "alias", "remote": "cloud:Synced"},
        "enc": {"type": "crypt", "remote": "store:Backups/Glacier"},
    }
    discovery = rcm.discover(config, rcm.parse_remote("cloud:Synced"))
    assert [b.rel for b in discovery.branches] == ["Backups/Glacier"]


def test_discover_warns_on_unresolvable_alias() -> None:
    config = {
        "cloud": {"type": "local"},
        "store": {"type": "alias", "remote": "missing:Synced"},
        "enc": {"type": "crypt", "remote": "store:Backups"},
    }
    discovery = rcm.discover(config, rcm.parse_remote("cloud:Synced"))
    assert discovery.branches == []
    assert any("copied as ciphertext" in w for w in discovery.warnings)


# --------------------------------------------------------------------------- #
# CLI validation
# --------------------------------------------------------------------------- #


def base_args(**overrides: object) -> argparse.Namespace:
    values: dict[str, object] = {
        "src": "cloud:Synced",
        "dst": "/tmp/dst",
        "rclone_bin": "rclone",
        "max_parallel": 3,
        "transfers": 12,
        "checkers": 24,
        "rclone_arg": [],
    }
    values.update(overrides)
    return argparse.Namespace(**values)


@pytest.mark.parametrize("flag", ["--delete-excluded", "--ignore-errors", "--checksum"])
def test_validate_args_rejects_dangerous_flags(flag: str) -> None:
    with pytest.raises(rcm.ConfigError, match=flag):
        rcm.validate_args(base_args(rclone_arg=[flag]))


def test_validate_args_rejects_dangerous_flag_with_value() -> None:
    with pytest.raises(rcm.ConfigError):
        rcm.validate_args(base_args(rclone_arg=["--max-delete=0", "--delete-excluded=true"]))


def test_validate_args_accepts_profile_flags() -> None:
    rcm.validate_args(base_args(rclone_arg=["--drive-pacer-min-sleep=20ms", "--fast-list"]))


def test_validate_args_requires_source() -> None:
    with pytest.raises(rcm.ConfigError, match="--src"):
        rcm.validate_args(base_args(src=None))


def test_validate_args_requires_destination() -> None:
    with pytest.raises(rcm.ConfigError, match="--dst"):
        rcm.validate_args(base_args(dst=None))


def test_validate_args_rejects_missing_binary() -> None:
    with pytest.raises(rcm.ConfigError, match="rclone binary"):
        rcm.validate_args(base_args(rclone_bin="definitely-not-installed-rclone"))


# --------------------------------------------------------------------------- #
# Destination guards
# --------------------------------------------------------------------------- #


def test_mount_fstype_detects_fuse_rclone(tmp_path: Path) -> None:
    mountinfo = tmp_path / "mountinfo"
    mountinfo.write_text(
        "36 35 98:0 / / rw,relatime - ext4 /dev/sda1 rw\n"
        "37 36 0:41 / /home/u/Drive rw,nosuid - fuse.rclone rclone rw,user_id=1000\n",
        encoding="utf-8",
    )
    assert rcm.mount_fstype(Path("/home/u/Drive/Synced"), mountinfo) == "fuse.rclone"
    assert rcm.mount_fstype(Path("/srv/data"), mountinfo) == "ext4"


def test_mount_fstype_decodes_octal_escapes(tmp_path: Path) -> None:
    mountinfo = tmp_path / "mountinfo"
    mountinfo.write_text(
        "37 36 0:41 / /mnt/my\\040drive rw - fuse.rclone rclone rw\n",
        encoding="utf-8",
    )
    assert rcm.mount_fstype(Path("/mnt/my drive/sub"), mountinfo) == "fuse.rclone"


def test_mount_fstype_is_none_without_procfs(tmp_path: Path) -> None:
    assert rcm.mount_fstype(Path("/"), tmp_path / "absent") is None


# --------------------------------------------------------------------------- #
# Execution plumbing
# --------------------------------------------------------------------------- #


class DummyRunner:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []
        self.stop = threading.Event()
        self.interrupted: int | None = None

    def run(self, args):
        self.calls.append(list(args))
        return rcm.Result(list(args), 0, "", "")

    def log(self, message: str) -> None:
        pass

    warn = error = log

    def terminate_children(self, grace: float = 5.0) -> None:
        pass


def make_mirror(runner, tmp_path: Path, **overrides):
    args = argparse.Namespace(
        src="cloud:Synced",
        dst=str(tmp_path / "stage"),
        rclone_bin="rclone",
        rclone_config=None,
        max_parallel=3,
        transfers=10,
        checkers=20,
        max_delete=None,
        rclone_arg=[],
        dry_run=False,
        verbose=False,
        quiet=True,
        verify_sizes=False,
        allow_empty_src=False,
        allow_fuse_dst=False,
        explain=False,
        json=False,
    )
    for key, value in overrides.items():
        setattr(args, key, value)
    (tmp_path / "stage").mkdir(exist_ok=True)
    mirror = rcm.Mirror(args, runner)
    return mirror, args


def test_transfer_budget_is_divided_across_branches(tmp_path: Path) -> None:
    runner = DummyRunner()
    mirror, args = make_mirror(runner, tmp_path)
    branches = [
        rcm.Branch(section="encA", rel="A"),
        rcm.Branch(section="encB", rel="B"),
    ]
    mirror.run_branches(branches, args.max_parallel)
    copy_calls = [c for c in runner.calls if c[0] == "copy"]
    assert len(copy_calls) == 2
    for call in copy_calls:
        assert "--transfers=5" in call
        assert "--checkers=10" in call


def test_base_pass_excludes_claimed_subtrees(tmp_path: Path, monkeypatch) -> None:
    runner = DummyRunner()
    mirror, _args = make_mirror(runner, tmp_path)
    captured: dict[str, str] = {}

    original_run = runner.run

    def capture(args_list):
        if "--filter-from" in args_list:
            path = Path(args_list[args_list.index("--filter-from") + 1])
            captured["rules"] = path.read_text(encoding="utf-8")
            captured["mode"] = oct(path.stat().st_mode & 0o777)
        return original_run(args_list)

    monkeypatch.setattr(runner, "run", capture)
    mirror.run_base([rcm.Branch(section="encA", rel="Backups/Glacier")], 10, 20)
    assert captured["rules"] == "- /Backups/Glacier/\n- /Backups/Glacier/**\n"
    assert captured["mode"] == "0o600"


def test_explain_never_leaks_secrets(tmp_path: Path, capsys) -> None:
    runner = DummyRunner()
    mirror, _args = make_mirror(runner, tmp_path, json=True)
    discovery = rcm.Discovery(
        branches=[rcm.Branch(section="encA", rel="A")],
        warnings=["crypt remote 'broken': remote 'x' is not defined; copied as ciphertext"],
    )
    mirror.explain(discovery)
    payload = json.loads(capsys.readouterr().out)
    assert payload["branches"] == [{"rel": "A", "remote": "encA", "producer": "decrypted"}]
    assert "password" not in json.dumps(payload).lower()
    assert set(payload) == {
        "src",
        "dst",
        "branches",
        "base_producer",
        "excluded_from_base",
        "warnings",
    }


def test_decryption_broken_markers() -> None:
    assert rcm.Mirror.decryption_broken(
        "NOTICE: 1sh84: Skipping undecryptable file name: bad PKCS#7 padding - too long"
    )
    assert not rcm.Mirror.decryption_broken("NOTICE: 4 B / 4 B, 100%")
