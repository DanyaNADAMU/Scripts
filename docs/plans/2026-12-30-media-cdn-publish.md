# Plan — local CDN publication and one-prompt signing for `media`

**Status:** Active
**Last touched:** 2026-12-30
**Task:** TGSEMY
**Scope:** `DanyaNADAMU/Scripts` only. `rclone` remote transport is deliberately out
of scope; the interface is left ready for it.

---

## 1. Goal

1. `media publish <name> <version>` projects a built release into a **local**
   directory that a CDN mirror can serve, and `media build --publish` chains it.
2. Signing through the Bitwarden SSH agent asks for authorization **once** per
   build when one Ed25519 key serves both roles, and never signs with a key the
   caller did not name.
3. `generated/` and `signed/` stop contradicting their own manifest.

## 2. Publication contract

```text
<cdn>/<asset>/<version>/            # generated/* copied flat (0644, atomic replace)
<cdn>/<asset>/<version>/signed/     # signed/* copied here
<cdn>/<asset>/<version>/manifest.json   # strict JSON, `watermark` removed
<cdn>/<asset>/latest                # plain text, one line: "<version>\n", written last
```

Rules:

- Destination is only ever `--cdn` or `$MEDIA_CDN`; nothing is compiled in.
- `raw/`, `to_sign/`, `to_generate/`, `*.ots` and dotfiles (including
  `signed/.backup/`) are never published.
- `watermark` is a signing secret and is removed from the published manifest;
  `metadata` stays.
- `latest` is a text file, not a symlink, and is written after every file it
  names, so a mirror never switches to a half-published version.
- Files are written `0644` through a temp file + `os.replace`, so re-publishing
  over a `0444` release works.
- Names must match `[A-Za-z0-9][A-Za-z0-9._-]*`; `latest` is reserved.
- `--delete` prunes files the current build no longer produces inside the target
  version; `--dry-run` writes nothing; `--no-latest` verifies at the versioned URL.

## 3. Signing

- `select_agent_key()` matches the configured comment case-insensitively and
  fails loudly otherwise. The old "first ECDSA/Ed25519 key in the agent" fallback
  is gone, as is the `sha256(nodename-login-NADAMU)` secret fallback.
- `media keys gen --agent` with an **Ed25519** key derives the C2PA signing key
  from one agent signature (HKDF-SHA256 over the challenge, metadata in
  `c2pa_cert_mode: agent-hkdf`) and issues the leaf for that derived key. Builds
  then re-derive it in RAM: one `[Authorize]` window covers signing and
  watermarking. The same signature yields the watermark secret
  (`sha256(sig)`), preserving verification of already-signed assets.
- Distinct watermark/C2PA keys, or an ECDSA key, keep the two-prompt session path.
- A locked agent, a rejected prompt, a missing key or a certificate that does not
  match the derived key is a hard error.

## 4. Correctness fixes found while wiring this up

| Defect | Effect | Fix |
|---|---|---|
| `manifest.signed.sizes` written, `signed.targets` read | configured signed sizes never rendered | read `sizes`, accept `targets` with a warning |
| agent leaf certificate `ca=True` | libc2pa rejects every signature | leaf is an end-entity certificate |
| `wm_text` printed in build logs | signing secret in the journal | removed from output |
| static WebP re-encoded with Pillow's `quality=80` default | visible quality loss on signed masters | `quality=95, method=6` |
| `if "svg" in formats or vector_sources` | SVG leaked into `generated/` | `and` |
| favicon generated for every aspect ratio | padded icons nobody asked for | only for `1:1` |
| stale outputs kept in `generated/` | removed targets kept being published | rebuild removes them (`--keep-stale` opts out) |

## 5. Verification

- `pytest tests/` — 130 tests, including the publication contract, the single
  prompt count, the fail-closed paths and a real C2PA sign/read round trip.
- `ruff check` / `ruff format --check` on `tests/`.
- `man --warnings -l docs/man/man1/media.1`; `bash -n`, `fish -n`, `zsh -n` on
  the completions.
- Manual: `media build <asset> <ver> --no-sign --no-stamp`, then
  `media publish <asset> <ver> --cdn <tmp>` → layout, `0644`, text pointer, no
  `raw/`, no `.ots`, no `watermark` in the manifest.

## 6. Out of scope

- `rclone` remote publishing (`remote:path`). The `execute_publish()` destination
  is already isolated so an adapter can be added without touching the contract.
- Rotating existing assets to the new single-prompt certificate.
