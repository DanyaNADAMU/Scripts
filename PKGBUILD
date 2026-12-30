# SPDX-License-Identifier: 0BSD
#
# The packaging files in this repository (PKGBUILD and the build helpers) are
# released under 0BSD, as Arch Linux RFC 0040/0052 requires of packaging sources.
# The packaged software itself stays under the upstream licence declared in
# `license=()` below.
#
# Maintainer: DanyaNADAMU <git@nada.mu>
# Contributor: DanyaNADAMU <git@nada.mu>

pkgname=scripts-git
pkgver=1.2.2
pkgrel=1
pkgdesc="Unified manager and personal utilities ecosystem for nada.mu"
arch=('any')
url="https://github.com/DanyaNADAMU/Scripts"
license=('MIT')
depends=('bash' 'systemd')
optdepends=(
    'uv: for Python utilities (keylight, media, scan-reality, languagetool-portal)'
    'rclone: for automated cloud backup utilities (backup-seadrive, backup-seafile, bisync-synced, gdrive-upload)'
    'openrgb: for keyboard RGB backlight profile switching (keylight)'
    'libnotify: for desktop notifications (bisync-synced)'
    'btrfs-progs: for snapshot protection during bidirectional sync (bisync-synced)'
    'blueman: for Bluetooth file transfer integration (bluetooth-send)'
    'nautilus: for GNOME Files context menu integration'
    'sshfs: for sshfs compatibility shim'
)
makedepends=('git')
provides=('scripts')
conflicts=('scripts')
source=("$pkgname::git+https://github.com/DanyaNADAMU/Scripts.git")
sha256sums=('SKIP')

pkgver() {
    local target_dir="$srcdir/$pkgname"
    [ ! -d "$target_dir" ] && target_dir="$srcdir/scripts"
    [ ! -d "$target_dir" ] && target_dir="${startdir:-.}"
    cd "$target_dir"
    local ver
    # An exact tag is just '1.2.0'. Without collapsing describe's '-0-g<sha>'
    # the version shifts on every commit after the tag, so .SRCINFO (which is
    # committed before the tag exists) could never match.
    ver="$(git describe --long --tags --match 'v*' 2>/dev/null || true)"
    ver="${ver#v}"
    if [ -n "$ver" ]; then
        ver="$(printf '%s' "$ver" | awk -F- '{
            if (NF >= 3 && $(NF-1) == "0") print $1;
            else if (NF >= 3) print $1 ".r" $(NF-1) ".g" substr($NF, 2);
            else print $1;
        }')"
    fi
    if [ -z "$ver" ]; then
        ver="$(printf "1.2.0.r%s.g%s" "$(git rev-list --count HEAD 2>/dev/null || echo "0")" "$(git rev-parse --short=7 HEAD 2>/dev/null || echo "0000000")")"
    fi
    printf "%s" "$ver"
}

package() {
    local base_dir="$srcdir/$pkgname"
    [ ! -d "$base_dir" ] && base_dir="$srcdir/scripts"
    [ ! -d "$base_dir" ] && base_dir="${startdir:-.}"
    cd "$base_dir"

    # 1. Install CLI utilities declared in manifest.txt into /usr/bin
    install -dm755 "$pkgdir/usr/bin"
    while IFS=: read -r src cmd cat desc; do
        [[ -z "$src" || "$src" =~ ^[[:space:]]*# ]] && continue
        if [ "$cmd" = "sshfs" ]; then
            # Avoid conflict with official /usr/bin/sshfs provided by package 'sshfs'
            install -Dm755 "$src" "$pkgdir/usr/bin/sshfs-shim"
            continue
        fi
        if [ -f "$src" ]; then
            install -Dm755 "$src" "$pkgdir/usr/bin/$cmd"
        fi
    done < manifest.txt

    # Install unified scripts manager
    install -Dm755 scripts "$pkgdir/usr/bin/scripts"

    # 2. Install Linux manual pages
    install -dm755 "$pkgdir/usr/share/man/man1"
    for manfile in docs/man/man1/*.1; do
        if [ -f "$manfile" ]; then
            install -Dm644 "$manfile" "$pkgdir/usr/share/man/man1/"
        fi
    done

    # 3. Install shell completions (Bash, Zsh, Fish)
    install -dm755 "$pkgdir/usr/share/bash-completion/completions"
    install -dm755 "$pkgdir/usr/share/zsh/site-functions"
    install -dm755 "$pkgdir/usr/share/fish/vendor_completions.d"

    for f in completions/bash/*; do
        [ -f "$f" ] && install -Dm644 "$f" "$pkgdir/usr/share/bash-completion/completions/"
    done
    for f in completions/zsh/*; do
        [ -f "$f" ] && install -Dm644 "$f" "$pkgdir/usr/share/zsh/site-functions/"
    done
    for f in completions/fish/*; do
        [ -f "$f" ] && install -Dm644 "$f" "$pkgdir/usr/share/fish/vendor_completions.d/"
    done

    # 4. Install Pacman / ALPM hook.
    # The hook is check-only: on Arch these very files belong to the package, so
    # a network fetch must never rewrite them (docs/STANDARDS.md §8).
    install -dm755 "$pkgdir/usr/share/libalpm/hooks"
    install -Dm644 hooks/pacman/99scripts.hook "$pkgdir/usr/share/libalpm/hooks/99scripts.hook"

    install -Dm644 LICENSE "$pkgdir/usr/share/licenses/$pkgname/LICENSE"
}
