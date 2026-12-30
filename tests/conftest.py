"""Shared fixtures: a real rclone config over local + crypt backends."""

from __future__ import annotations

import dataclasses
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

MODULE_PATH = Path(__file__).resolve().parents[1] / "desktop" / "rclone_crypt_mirror.py"


def load_module():
    spec = importlib.util.spec_from_file_location("rclone_crypt_mirror", MODULE_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    # Register before executing: dataclasses resolves string annotations through
    # sys.modules on 3.11 and finds nothing otherwise.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


rcm = load_module()

requires_rclone = pytest.mark.skipif(
    shutil.which("rclone") is None, reason="rclone is not installed"
)


def obscure(secret: str) -> str:
    out = subprocess.run(
        ["rclone", "obscure", secret],
        check=True,
        capture_output=True,
        text=True,
    )
    return out.stdout.strip()


@dataclasses.dataclass
class Fixture:
    root: Path
    cloud: Path
    stage: Path
    config: Path
    keys: dict[str, tuple[str, str]]
    remotes: dict[str, dict[str, str]] = dataclasses.field(default_factory=dict)

    @property
    def src(self) -> str:
        return f"cloud:{self.cloud}"

    def write_config(self, remotes: dict[str, dict[str, str]] | None = None) -> None:
        if remotes is not None:
            self.remotes = remotes
        lines = ["[cloud]", "type = local", ""]
        for name in sorted(self.remotes):
            lines.append(f"[{name}]")
            for key, value in self.remotes[name].items():
                lines.append(f"{key} = {value}")
            lines.append("")
        self.config.write_text("\n".join(lines), encoding="utf-8")

    def add_crypt(self, name: str, rel: str, key: str = "alpha") -> str:
        """Declare a crypt remote over ``cloud/<rel>`` and make it usable."""
        self.remotes[name] = self.crypt(self.cloud / rel, key)
        self.write_config()
        return name

    def drop_remote(self, name: str) -> None:
        self.remotes.pop(name, None)
        self.write_config()

    def seed_crypt(self, name: str, files: dict[str, str]) -> None:
        """Write files through a configured crypt remote (real ciphertext on disk)."""
        source = self.root / "seed" / name
        for rel, content in files.items():
            write(source / rel, content)
        self.rclone("copy", str(source), f"{name}:")

    def crypt(self, path: Path, key: str = "alpha") -> dict[str, str]:
        password, salt = self.keys[key]
        return {
            "type": "crypt",
            "remote": f"cloud:{path}",
            "password": password,
            "password2": salt,
        }

    def rclone(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["rclone", "--config", str(self.config), *args],
            check=check,
            capture_output=True,
            text=True,
        )

    def seed(self, local: Path, remote: str) -> None:
        self.rclone("copy", str(local), remote)

    def run(self, *args: str) -> int:
        return rcm.main(["--src", self.src, "--dst", str(self.stage), *args])

    def tree(self) -> dict[str, int]:
        return rcm.local_files(self.stage)


@pytest.fixture
def fx(tmp_path: Path) -> Fixture:
    root = tmp_path
    cloud = root / "cloud"
    stage = root / "stage"
    cloud.mkdir()
    stage.mkdir()
    keys = {
        "alpha": (
            obscure("alpha-password-0123456789"),
            obscure("alpha-salt-0123456789"),
        ),
        "beta": (obscure("beta-password-0123456789"), obscure("beta-salt-0123456789")),
    }
    fixture = Fixture(
        root=root,
        cloud=cloud,
        stage=stage,
        config=root / "rclone.conf",
        keys=keys,
    )
    fixture.write_config({})
    return fixture


def write(path: Path, content: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path
