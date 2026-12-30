# Fish completion for media
# C2PA attestation, steganography, and OpenTimestamps pipeline

complete -c media -f -n "__fish_use_subcommand" -a "init" -d "Initialize directory structure for an asset version"
complete -c media -f -n "__fish_use_subcommand" -a "build" -d "Build, sign, and render multi-scale dist assets from master"
complete -c media -f -n "__fish_use_subcommand" -a "publish" -d "Publish a built version into a local CDN directory"
complete -c media -f -n "__fish_use_subcommand" -a "audit" -d "Run full non-blocking integrity and proof audit"
complete -c media -f -n "__fish_use_subcommand" -a "list" -d "List managed assets, versions, and latest symlinks"
complete -c media -f -n "__fish_use_subcommand" -a "upgrade" -d "Recursively upgrade OpenTimestamps proofs in Bitcoin"
complete -c media -f -n "__fish_use_subcommand" -a "sign" -d "Sign an individual image with C2PA and invisible watermark"
complete -c media -f -n "__fish_use_subcommand" -a "verify" -d "Inspect and verify C2PA, watermarks & OpenTimestamps"
complete -c media -f -n "__fish_use_subcommand" -a "stamp" -d "Anchor any file in Bitcoin blockchain via OpenTimestamps"
complete -c media -f -n "__fish_use_subcommand" -a "timer" -d "Manage background systemd timer for OpenTimestamps upgrades"
complete -c media -f -n "__fish_use_subcommand" -a "keys" -d "Manage C2PA signing keys and Bitwarden integration"

complete -c media -s h -l help -d "Show help message"
complete -c media -s v -l version -d "Show version"
# Publication flags (media publish / media build --publish)
complete -c media -n "__fish_seen_subcommand_from build publish" -l cdn -r -d "Local CDN directory"
complete -c media -n "__fish_seen_subcommand_from build publish" -l cdn-url -x -d "Base URL printed with the result"
complete -c media -n "__fish_seen_subcommand_from build publish" -l no-latest -d "Publish without switching the latest pointer"
complete -c media -n "__fish_seen_subcommand_from build publish" -l delete -d "Delete files this build no longer produces"
complete -c media -n "__fish_seen_subcommand_from build publish" -l dry-run -d "Print planned operations without writing"
complete -c media -n "__fish_seen_subcommand_from build" -l publish -d "Publish after a successful build"
complete -c media -n "__fish_seen_subcommand_from build" -l keep-stale -d "Keep generated files this build no longer produces"
