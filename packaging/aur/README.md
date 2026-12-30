# AUR packages

Two package trees, published to two separate AUR repositories:

| Directory | AUR package | Source | Audience |
|---|---|---|---|
| `scripts/` | `scripts` | release tag `v$pkgver` + `sha256` | default: a pinned, reproducible install |
| `scripts-git/` | `scripts-git` | `git+https://…/Scripts.git`, `pkgver()` from `git describe` | tracking `main` |

`main` is not an install source (`docs/STANDARDS.md` §9), so `scripts` is the
package to recommend. `scripts-git` exists for the case "I want today's `main`"
and is generated from the repository root: its `PKGBUILD` and `.SRCINFO` must
stay byte-identical to the root ones, and CI enforces that.

## Publishing (maintainer)

AUR repositories are plain git repositories over SSH:

```sh
git clone ssh://aur@aur.archlinux.org/scripts.git
git clone ssh://aur@aur.archlinux.org/scripts-git.git
```

A clone of a name that does not exist yet fails with "remote: repository not
found"; the package is created by the first push of a branch that contains
`PKGBUILD` and `.SRCINFO`. The account and its SSH key are registered in
`https://aur.archlinux.org/account/`.

First publication of this repository:

```sh
git clone ssh://aur@aur.archlinux.org/scripts.git
cp packaging/aur/scripts/PKGBUILD packaging/aur/scripts/.SRCINFO scripts/
cd scripts
git add PKGBUILD .SRCINFO && git commit -m "Initial upload: scripts 1.2.1" && git push
```

## Releasing a new version

1. Tag the release in this repository (the `release.yml` workflow publishes the
   archive and `SHA256SUMS`).
2. Update `packaging/aur/scripts/PKGBUILD`: `pkgver`, `sha256sums` from
   `sha256sum` of `https://github.com/DanyaNADAMU/Scripts/archive/vX.Y.Z.tar.gz`.
3. Regenerate `.SRCINFO` with `makepkg --printsrcinfo > .SRCINFO` inside
   `packaging/aur/scripts/`.
4. Copy the changed files into the AUR clone, commit (`upgpkg: scripts X.Y.Z-1`)
   and push.

`scripts-git` needs no version bump: `pkgver()` derives it. Its files are copied
from the repository root whenever the root `PKGBUILD` changes.

## Why the checksums matter here

`scripts` installs files into `/usr/bin`, so `pacman` owns them. The package
ships the ALPM hook in check-only form; a hook that fetched a newer tree from
the network would break the package database. See `docs/STANDARDS.md` §8–§9.
