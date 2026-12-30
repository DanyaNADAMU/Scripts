"""Every documented command must be pasteable, and every completion must parse."""

from __future__ import annotations

import shlex
import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import rcm

REPO = Path(__file__).resolve().parents[1]

# The exact invocations the man page and README show. Line continuations are
# resolved so each entry is one command.
DOCUMENTED = [
    'rclone-crypt-mirror --src gdrive:Synced --dst "$HOME/Mirror/Synced" --explain',
    'rclone-crypt-mirror --src gdrive:Synced --dst "$HOME/Mirror/Synced" --dry-run',
    'rclone-crypt-mirror --src gdrive:Synced --dst "$HOME/Mirror/Synced" '
    "--rclone-arg=--drive-chunk-size=64M",
    'rclone-crypt-mirror --src gdrive:Synced --dst "$HOME/Mirror/Synced" --lock-timeout 300',
]


@pytest.mark.parametrize("command", DOCUMENTED)
def test_documented_command_is_posix_shell_safe(command: str) -> None:
    if shutil.which("dash") is None:
        pytest.skip("dash is not installed")
    result = subprocess.run(["dash", "-n"], input=command + "\n", text=True, capture_output=True)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("command", DOCUMENTED)
def test_documented_command_parses_with_the_real_cli(command: str) -> None:
    argv = shlex.split(command)
    assert argv[0] == "rclone-crypt-mirror"
    args = rcm.build_parser().parse_args(argv[1:])
    assert args.src and args.dst


@pytest.mark.parametrize("command", DOCUMENTED)
def test_documented_command_works_in_other_shells_where_available(command: str) -> None:
    for shell, flag in (("bash", "-n"), ("zsh", "-n")):
        if shutil.which(shell) is None:
            continue
        result = subprocess.run([shell, flag], input=command + "\n", text=True, capture_output=True)
        assert result.returncode == 0, f"{shell}: {result.stderr}"


def test_bash_completion_parses() -> None:
    completion = REPO / "completions" / "bash" / "rclone-crypt-mirror"
    result = subprocess.run(["bash", "-n", str(completion)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_zsh_completion_parses() -> None:
    completion = REPO / "completions" / "zsh" / "_rclone-crypt-mirror"
    if shutil.which("zsh") is None:
        pytest.skip("zsh is not installed")
    result = subprocess.run(["zsh", "-n", str(completion)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_fish_completion_parses() -> None:
    completion = REPO / "completions" / "fish" / "rclone-crypt-mirror.fish"
    if shutil.which("fish") is None:
        pytest.skip("fish is not installed")
    result = subprocess.run(
        ["fish", "--no-execute", str(completion)], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr


def test_every_flag_is_completed_in_all_three_shells() -> None:
    parser = rcm.build_parser()
    flags = {
        option
        for action in parser._actions
        for option in action.option_strings
        if option.startswith("--") and option != "--help"
    }
    bash = (REPO / "completions" / "bash" / "rclone-crypt-mirror").read_text(encoding="utf-8")
    zsh = (REPO / "completions" / "zsh" / "_rclone-crypt-mirror").read_text(encoding="utf-8")
    fish = (REPO / "completions" / "fish" / "rclone-crypt-mirror.fish").read_text(encoding="utf-8")
    for flag in sorted(flags):
        assert flag in bash, f"bash completion misses {flag}"
        assert flag in zsh, f"zsh completion misses {flag}"
        # fish declares long options without the leading dashes
        assert f"-l {flag[2:]}" in fish, f"fish completion misses {flag}"


def test_man_page_documents_every_flag() -> None:
    parser = rcm.build_parser()
    man = (REPO / "docs" / "man" / "man1" / "rclone-crypt-mirror.1").read_text(encoding="utf-8")
    plain = man.replace("\\-", "-")
    for action in parser._actions:
        for option in action.option_strings:
            if option.startswith("--") and option != "--help":
                assert option in plain, f"man misses {option}"


def test_man_page_renders_without_warnings() -> None:
    man = REPO / "docs" / "man" / "man1" / "rclone-crypt-mirror.1"
    if shutil.which("groff") is None:
        pytest.skip("groff is not installed")
    result = subprocess.run(
        ["groff", "-man", "-ww", "-z", str(man)], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    assert "warning" not in result.stderr.lower(), result.stderr


def test_manifest_entry_points_at_a_real_file() -> None:
    entries = [
        line.split(":")
        for line in (REPO / "manifest.txt").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    ]
    ours = [e for e in entries if e[1] == "rclone-crypt-mirror"]
    assert len(ours) == 1, "exactly one manifest entry expected"
    path, _command, category, description = ours[0]
    assert (REPO / path).is_file()
    assert category == "desktop"
    assert description
