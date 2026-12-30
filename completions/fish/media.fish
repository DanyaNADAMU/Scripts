# Fish completion for media
# C2PA attestation, steganography, and OpenTimestamps pipeline.
#
# Where the library lives: $ICONS_DIR, then the classic SeaDrive/Seafile
# locations, then ~/Icons. Asset and version arguments are completed from the
# filesystem because the pipeline's argument is a directory, not an id.

function __media_library
    for candidate in $ICONS_DIR $SEAFILE_ICONS $SEADRIVE_ICONS ~/Icons ~/data/Icons
        if test -d "$candidate"
            echo $candidate
            return 0
        end
    end
    return 1
end

function __media_assets
    set -l dir (__media_library)
    test -n "$dir" || return 0
    for path in $dir/*/
        test -d "$path" || continue
        basename $path
    end
end

function __media_current_asset
    # `media <cmd> <asset> <version>`: the asset is the third token.
    set -l tokens (commandline -opc)
    test (count $tokens) -ge 3; and echo $tokens[3]
end

function __media_versions
    set -l dir (__media_library)
    set -l asset (__media_current_asset)
    test -n "$dir" -a -n "$asset" || return 0
    for path in $dir/$asset/*/
        test -d "$path" || continue
        basename $path
    end
end

# Files are offered only where an option takes a path (`-F` below); every other
# argument is a name, a version or a fixed keyword.
complete -c media -f

# --- Subcommands -------------------------------------------------------------

complete -c media -f -n __fish_use_subcommand -a init -d 'Initialize directory structure for an asset version'
complete -c media -f -n __fish_use_subcommand -a build -d 'Build, sign, and render multi-scale dist assets from master'
complete -c media -f -n __fish_use_subcommand -a publish -d 'Publish a built version into a local CDN directory'
complete -c media -f -n __fish_use_subcommand -a audit -d 'Run full non-blocking integrity and proof audit'
complete -c media -f -n __fish_use_subcommand -a list -d 'List managed assets, versions, and latest symlinks'
complete -c media -f -n __fish_use_subcommand -a migrate -d 'Migrate legacy folders to the 1:1 mirror layout'
complete -c media -f -n __fish_use_subcommand -a upgrade -d 'Recursively upgrade OpenTimestamps proofs in Bitcoin'
complete -c media -f -n __fish_use_subcommand -a sign -d 'Sign an individual image with C2PA and invisible watermark'
complete -c media -f -n __fish_use_subcommand -a verify -d 'Inspect and verify C2PA, watermarks & OpenTimestamps'
complete -c media -f -n __fish_use_subcommand -a stamp -d 'Anchor any file in Bitcoin blockchain via OpenTimestamps'
complete -c media -f -n __fish_use_subcommand -a timer -d 'Manage background systemd timer for OpenTimestamps upgrades'
complete -c media -f -n __fish_use_subcommand -a keys -d 'Manage C2PA signing keys and Bitwarden integration'

# --- Positional arguments ----------------------------------------------------

complete -c media -f -n '__fish_seen_subcommand_from init build publish audit migrate' -a '(__media_assets)' -d 'Asset'
complete -c media -f -n '__fish_seen_subcommand_from init build publish audit migrate upgrade' -a '(__media_versions)' -d 'Version'

# --- Paths and flags shared by the pipeline ---------------------------------

complete -c media -n '__fish_seen_subcommand_from init build publish audit list migrate upgrade' -s d -l dir -r -F -d 'Icons library directory'
complete -c media -n '__fish_seen_subcommand_from init build audit list migrate upgrade' -s p -l proofs-dir -r -F -d 'Proofs archive directory'

# Build
complete -c media -n '__fish_seen_subcommand_from build' -s m -l master -r -F -d 'Master media file'
complete -c media -n '__fish_seen_subcommand_from build' -s r -l raw -r -F -d 'Raw project canvas'
complete -c media -f -n '__fish_seen_subcommand_from build' -l sizes -x -d 'Comma-separated target sizes'
complete -c media -f -n '__fish_seen_subcommand_from build' -l resize-mode -x -a 'pad crop stretch fit' -d 'Fitting policy'
complete -c media -f -n '__fish_seen_subcommand_from build' -l pad-color -x -d 'Padding colour for pad mode'
complete -c media -f -n '__fish_seen_subcommand_from build' -l agent -l ssh-agent -d 'Sign via SSH Agent (Bitwarden)'
complete -c media -f -n '__fish_seen_subcommand_from build' -l key-name -x -d 'C2PA key comment in agent'
complete -c media -f -n '__fish_seen_subcommand_from build' -l wm-key -l wm-key-name -x -d 'Watermark key comment in agent'
complete -c media -f -n '__fish_seen_subcommand_from build' -l bw -l bw-item -x -d 'Bitwarden item with C2PA credentials'
complete -c media -f -n '__fish_seen_subcommand_from build' -l no-sign -d 'Skip C2PA signing and watermarking'
complete -c media -f -n '__fish_seen_subcommand_from build' -l no-stamp -d 'Skip OpenTimestamps anchoring'
complete -c media -f -n '__fish_seen_subcommand_from build' -l force -d 'Rebuild despite audit mismatches'
complete -c media -f -n '__fish_seen_subcommand_from build' -l keep-stale -d 'Keep generated files this build no longer produces'
complete -c media -f -n '__fish_seen_subcommand_from build' -l tsa -x -d 'RFC 3161 timestamp authority URL'
complete -c media -f -n '__fish_seen_subcommand_from build' -l publish -d 'Publish after a successful build'

# Publication (build --publish and publish)
complete -c media -n '__fish_seen_subcommand_from build publish' -l cdn -r -F -d 'Local CDN directory'
complete -c media -f -n '__fish_seen_subcommand_from build publish' -l cdn-url -x -d 'Base URL printed with the result'
complete -c media -f -n '__fish_seen_subcommand_from build publish' -l no-latest -d 'Publish without switching the latest pointer'
complete -c media -f -n '__fish_seen_subcommand_from build publish' -l republish -d 'Overwrite a version that is already published'
complete -c media -f -n '__fish_seen_subcommand_from build publish' -l delete -d 'Delete files this build no longer produces'
complete -c media -f -n '__fish_seen_subcommand_from build publish' -l dry-run -d 'Print planned operations without writing'

# Attestation
complete -c media -f -n '__fish_seen_subcommand_from sign verify' -l agent -l ssh-agent -d 'Sign or verify via SSH Agent'
complete -c media -f -n '__fish_seen_subcommand_from sign verify' -l key-name -x -d 'C2PA key comment in agent'
complete -c media -f -n '__fish_seen_subcommand_from sign verify' -l wm-key -l wm-key-name -x -d 'Watermark key comment in agent'
complete -c media -f -n '__fish_seen_subcommand_from sign verify' -l bw -l bw-item -x -d 'Bitwarden item'
complete -c media -f -n '__fish_seen_subcommand_from sign' -l stamp -d 'Anchor the signed file in Bitcoin'
complete -c media -f -n '__fish_seen_subcommand_from sign' -s w -l watermark -x -d 'Watermark payload'
complete -c media -f -n '__fish_seen_subcommand_from sign' -l no-watermark -d 'Skip steganographic watermarking'
complete -c media -f -n '__fish_seen_subcommand_from sign' -l no-c2pa -d 'Skip C2PA manifest signing'
complete -c media -f -n '__fish_seen_subcommand_from verify' -l json -d 'Emit structured JSON'
complete -c media -f -n '__fish_seen_subcommand_from stamp' -l wait -d 'Wait for Bitcoin confirmation'
complete -c media -f -n '__fish_seen_subcommand_from stamp' -l force -d 'Re-stamp an already anchored file'

# --- keys --------------------------------------------------------------------

complete -c media -f -n '__fish_seen_subcommand_from keys; and not __fish_seen_subcommand_from show gen export pubkey tsa push use' \
    -a show -d 'Show active certificate details'
complete -c media -f -n '__fish_seen_subcommand_from keys; and not __fish_seen_subcommand_from show gen export pubkey tsa push use' \
    -a gen -d 'Generate or regenerate C2PA credentials'
complete -c media -f -n '__fish_seen_subcommand_from keys; and not __fish_seen_subcommand_from show gen export pubkey tsa push use' \
    -a export -d 'Export private key and certificate'
complete -c media -f -n '__fish_seen_subcommand_from keys; and not __fish_seen_subcommand_from show gen export pubkey tsa push use' \
    -a pubkey -d 'Export public key and trust anchor'
complete -c media -f -n '__fish_seen_subcommand_from keys; and not __fish_seen_subcommand_from show gen export pubkey tsa push use' \
    -a tsa -d 'View or configure the TSA URL'
complete -c media -f -n '__fish_seen_subcommand_from keys; and not __fish_seen_subcommand_from show gen export pubkey tsa push use' \
    -a push -d 'Push local keys to Bitwarden'
complete -c media -f -n '__fish_seen_subcommand_from keys; and not __fish_seen_subcommand_from show gen export pubkey tsa push use' \
    -a use -d 'Set the default signing source'

complete -c media -f -n '__fish_seen_subcommand_from keys; and __fish_seen_subcommand_from use' \
    -a 'agent ssh-agent local' -d 'Signing source'
complete -c media -f -n '__fish_seen_subcommand_from keys; and __fish_seen_subcommand_from gen' \
    -s d -l domain -x -d 'Certificate domain'
complete -c media -f -n '__fish_seen_subcommand_from keys; and __fish_seen_subcommand_from gen' \
    -l agent -l ssh-agent -d 'Bind certificates to an SSH Agent key'
complete -c media -f -n '__fish_seen_subcommand_from keys; and __fish_seen_subcommand_from gen' \
    -l key-name -x -d 'C2PA key comment in agent'
complete -c media -f -n '__fish_seen_subcommand_from keys; and __fish_seen_subcommand_from gen' \
    -l wm-key -l wm-key-name -x -d 'Watermark key comment in agent'
complete -c media -f -n '__fish_seen_subcommand_from keys; and __fish_seen_subcommand_from gen' \
    -l bw -l bw-item -x -d 'Store credentials in Bitwarden'
complete -c media -n '__fish_seen_subcommand_from keys; and __fish_seen_subcommand_from gen' \
    -l out-dir -r -F -d 'Destination directory for keys'

# --- timer -------------------------------------------------------------------

complete -c media -f -n '__fish_seen_subcommand_from timer; and not __fish_seen_subcommand_from setup status remove' \
    -a setup -d 'Install and enable the OTS upgrade timer'
complete -c media -f -n '__fish_seen_subcommand_from timer; and not __fish_seen_subcommand_from setup status remove' \
    -a status -d 'Show timer status'
complete -c media -f -n '__fish_seen_subcommand_from timer; and not __fish_seen_subcommand_from setup status remove' \
    -a remove -d 'Disable and remove the timer'
complete -c media -f -n '__fish_seen_subcommand_from timer; and __fish_seen_subcommand_from setup' \
    -l interval -x -d 'Upgrade interval (e.g. 2h)'
complete -c media -f -n '__fish_seen_subcommand_from timer; and __fish_seen_subcommand_from setup' -a '(__fish_complete_directories)' -d 'Proofs directory'

# --- Global ------------------------------------------------------------------

complete -c media -s h -l help -d 'Show help message'
