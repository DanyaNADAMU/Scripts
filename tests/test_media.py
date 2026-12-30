"""Specification for `media`: CDN publication and agent-backed signing.

The module is heavy (c2pa, numpy, Pillow), so it is skipped when those wheels are
absent rather than failing a laptop that only lints the shell utilities.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest

pytest.importorskip("c2pa")
pytest.importorskip("numpy")
pytest.importorskip("PIL")
pytest.importorskip("scipy")

MODULE_PATH = Path(__file__).resolve().parents[1] / "media" / "media.py"


def load_module():
    spec = importlib.util.spec_from_file_location("media_cli", MODULE_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


media = load_module()


@pytest.fixture
def home(tmp_path, monkeypatch):
    """Redirects every config and certificate path into the test's tmp dir."""
    cfg_dir = tmp_path / "cfg"
    monkeypatch.setattr(media, "DEFAULT_CONFIG_DIR", cfg_dir)
    monkeypatch.setattr(media, "DEFAULT_CONFIG_FILE", cfg_dir / "c2pa.json")
    monkeypatch.setattr(media, "DEFAULT_KEY_DIR", cfg_dir / "c2pa")
    monkeypatch.setattr(media, "DEFAULT_KEY_PATH", cfg_dir / "c2pa" / "es256_private.key")
    monkeypatch.setattr(media, "DEFAULT_CERT_PATH", cfg_dir / "c2pa" / "es256_certs.pem")
    return tmp_path


@pytest.fixture
def library(tmp_path):
    """A built asset: generated/, signed/, raw/, dot-dirs and proofs."""
    root = tmp_path / "icons"
    version = root / "duck" / "v1"
    (version / "generated").mkdir(parents=True)
    (version / "signed" / ".backup").mkdir(parents=True)
    (version / "raw").mkdir()
    (version / "to_sign").mkdir()
    (version / "generated" / "duck_512.png").write_bytes(b"png")
    (version / "generated" / "duck_512.png.ots").write_bytes(b"proof")
    (version / "generated" / ".DS_Store").write_bytes(b"junk")
    (version / "signed" / "duck_signed.png").write_bytes(b"signed")
    (version / "signed" / ".backup" / "old.png").write_bytes(b"history")
    (version / "raw" / "duck.xcf").write_bytes(b"source")
    (version / "to_sign" / "master.png").write_bytes(b"input")
    (version / "manifest.json").write_text(
        '{\n  // authored by hand\n  "name": "duck",\n  "version": "v1",\n'
        '  "metadata": {"author": "A", "domain": "example.org"},\n'
        '  "watermark": {"text": "TOPSECRET"}\n}\n',
        encoding="utf-8",
    )
    return root


def test_validate_cdn_token_accepts_url_safe_names():
    for value in ("duck", "v1", "2026-12-30", "v1.2_rc1", "A9"):
        assert media.validate_cdn_token(value, "version") == value


@pytest.mark.parametrize("bad", ["", "  ", "latest", ".hidden", "..", "a/b", "a\\b", "-x", "v1 "])
def test_validate_cdn_token_rejects_hostile_names(bad):
    with pytest.raises(ValueError):
        media.validate_cdn_token(bad, "version")


def test_public_manifest_strips_comments_and_the_watermark(tmp_path):
    src = tmp_path / "manifest.json"
    src.write_text(
        '{\n  // comment\n  "name": "duck",\n  "metadata": {"author": "A"},\n'
        '  "watermark": {"text": "TOPSECRET"}\n}\n',
        encoding="utf-8",
    )
    rendered = media.render_public_manifest_json(src)
    data = json.loads(rendered)
    assert "watermark" not in rendered
    assert data["metadata"] == {"author": "A"}
    assert "TOPSECRET" not in rendered


def test_public_manifest_refuses_non_object_and_broken_json(tmp_path):
    array = tmp_path / "array.json"
    array.write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(ValueError):
        media.render_public_manifest_json(array)

    broken = tmp_path / "broken.json"
    broken.write_text('{"name": }', encoding="utf-8")
    with pytest.raises(ValueError):
        media.render_public_manifest_json(broken)


def test_publishable_files_skip_sources_proofs_and_dotfiles(library):
    version = library / "duck" / "v1"
    generated = media._publishable_files(version / "generated")
    assert [rel for _, rel in generated] == ["duck_512.png"]
    signed = media._publishable_files(version / "signed", prefix="signed/")
    assert [rel for _, rel in signed] == ["signed/duck_signed.png"]


def test_publish_writes_contract_layout(home, library, tmp_path):
    cdn = tmp_path / "cdn"
    rc = media.execute_publish(
        "duck", "v1", cdn, base_dir=library, cdn_url="https://cdn.example.org"
    )
    assert rc == 0

    version = cdn / "duck" / "v1"
    assert (version / "duck_512.png").read_bytes() == b"png"
    assert (version / "signed" / "duck_signed.png").is_file()
    assert not (version / "raw").exists()
    assert not (version / "to_sign").exists()
    assert not list(version.rglob("*.ots"))
    assert not list(version.rglob(".backup"))

    latest = cdn / "duck" / "latest"
    # The mirror reads this as text: a symlink would be invisible to rclone.
    assert not latest.is_symlink()
    assert latest.read_text(encoding="utf-8") == "v1\n"

    manifest = json.loads((version / "manifest.json").read_text(encoding="utf-8"))
    assert "watermark" not in manifest
    assert manifest["metadata"]["author"] == "A"

    assert oct((version / "duck_512.png").stat().st_mode & 0o777) == oct(0o644)


def test_republish_overwrites_read_only_release(home, library, tmp_path):
    cdn = tmp_path / "cdn"
    assert media.execute_publish("duck", "v1", cdn, base_dir=library) == 0
    target = cdn / "duck" / "v1" / "duck_512.png"
    target.chmod(0o444)

    (library / "duck" / "v1" / "generated" / "duck_512.png").write_bytes(b"png-v2")
    assert media.execute_publish("duck", "v1", cdn, base_dir=library, republish=True) == 0
    assert target.read_bytes() == b"png-v2"
    assert oct(target.stat().st_mode & 0o777) == oct(0o644)


def test_publish_refuses_to_overwrite_a_published_version(home, library, tmp_path, capsys):
    """Versions are write-once: the CDN serves them as immutable for a year."""
    cdn = tmp_path / "cdn"
    assert media.execute_publish("duck", "v1", cdn, base_dir=library) == 0

    (library / "duck" / "v1" / "generated" / "duck_512.png").write_bytes(b"png-v2")
    before = (cdn / "duck" / "v1" / "duck_512.png").read_bytes()

    assert media.execute_publish("duck", "v1", cdn, base_dir=library) == 2
    assert (cdn / "duck" / "v1" / "duck_512.png").read_bytes() == before
    assert (cdn / "duck" / "latest").read_text(encoding="utf-8") == "v1\n"
    assert "--republish" in capsys.readouterr().err


def test_delete_requires_republish(home, library, tmp_path):
    cdn = tmp_path / "cdn"
    assert media.execute_publish("duck", "v1", cdn, base_dir=library) == 0

    (library / "duck" / "v1" / "generated" / "duck_512.png").unlink()
    assert media.execute_publish("duck", "v1", cdn, base_dir=library, delete_extra=True) == 2
    assert (cdn / "duck" / "v1" / "duck_512.png").is_file()


def test_dry_run_on_a_published_version_still_refuses_without_republish(home, library, tmp_path):
    """`--dry-run` must predict the real outcome, not a friendlier one."""
    cdn = tmp_path / "cdn"
    assert media.execute_publish("duck", "v1", cdn, base_dir=library) == 0
    assert media.execute_publish("duck", "v1", cdn, base_dir=library, dry_run=True) == 2
    assert (
        media.execute_publish("duck", "v1", cdn, base_dir=library, dry_run=True, republish=True)
        == 0
    )


def test_publish_no_latest_leaves_pointer_untouched(home, library, tmp_path):
    cdn = tmp_path / "cdn"
    assert media.execute_publish("duck", "v1", cdn, base_dir=library) == 0
    assert (
        media.execute_publish(
            "duck", "v1", cdn, base_dir=library, update_latest=False, republish=True
        )
        == 0
    )
    assert (cdn / "duck" / "latest").read_text(encoding="utf-8") == "v1\n"


def test_publish_delete_removes_files_this_build_no_longer_produces(home, library, tmp_path):
    cdn = tmp_path / "cdn"
    assert media.execute_publish("duck", "v1", cdn, base_dir=library) == 0

    (library / "duck" / "v1" / "generated" / "duck_512.png").unlink()
    assert (
        media.execute_publish(
            "duck", "v1", cdn, base_dir=library, delete_extra=True, republish=True
        )
        == 0
    )
    assert not (cdn / "duck" / "v1" / "duck_512.png").exists()
    assert (cdn / "duck" / "v1" / "signed" / "duck_signed.png").is_file()


def test_dry_run_writes_nothing(home, library, tmp_path, capsys):
    cdn = tmp_path / "cdn"
    assert media.execute_publish("duck", "v1", cdn, base_dir=library, dry_run=True) == 0
    assert not cdn.exists()
    assert "plan" in capsys.readouterr().out


def test_invalid_manifest_publishes_nothing(home, library, tmp_path):
    cdn = tmp_path / "cdn"
    (library / "duck" / "v1" / "manifest.json").write_text('{"name": }', encoding="utf-8")
    assert media.execute_publish("duck", "v1", cdn, base_dir=library) == 1
    assert not (cdn / "duck" / "v1").exists()


def test_publish_rejects_a_latest_version_name(home, library, tmp_path):
    cdn = tmp_path / "cdn"
    assert media.execute_publish("duck", "latest", cdn, base_dir=library) == 2
    assert not cdn.exists()


def test_missing_version_is_reported(home, library, tmp_path):
    assert media.execute_publish("duck", "v9", tmp_path / "cdn", base_dir=library) == 1


# ------------------------------------------------------------------------------
# SSH agent: key selection, derivation, prompt count
# ------------------------------------------------------------------------------
C2PA_BLOB = b"blob-c2pa-key"
WM_BLOB = b"blob-watermark-key"
KEYS = [(C2PA_BLOB, "ssh-ed25519", "c2pa-signer"), (WM_BLOB, "ssh-ed25519", "watermark-signer")]


def test_select_agent_key_matches_by_comment_case_insensitively():
    assert media.select_agent_key(KEYS, "C2PA-Signer", "C2PA signing")[0] == C2PA_BLOB


def test_select_agent_key_never_falls_back_to_an_unrelated_key():
    with pytest.raises(RuntimeError) as exc:
        media.select_agent_key(KEYS, "missing-key", "C2PA signing")
    assert "missing-key" in str(exc.value)


def test_select_agent_key_refuses_an_unnamed_key():
    with pytest.raises(RuntimeError):
        media.select_agent_key(KEYS, None, "C2PA signing")


def test_hkdf_is_deterministic_and_domain_separated():
    assert media.hkdf_sha256(b"sig", b"info") == media.hkdf_sha256(b"sig", b"info")
    assert media.hkdf_sha256(b"sig", b"a") != media.hkdf_sha256(b"sig", b"b")


def test_derived_key_is_stable_for_one_signature_and_differs_for_another():
    first = media.derive_ec_key_from_signature(b"\x01" * 64).public_key().public_numbers()
    again = media.derive_ec_key_from_signature(b"\x01" * 64).public_key().public_numbers()
    other = media.derive_ec_key_from_signature(b"\x02" * 64).public_key().public_numbers()
    assert first == again
    assert first != other


def _agent_config(home: Path, **extra) -> None:
    cfg = {
        "signing_mode": "ssh-agent",
        "ssh_key_name": "c2pa-signer",
        "watermark_key_name": "c2pa-signer",
        "c2pa_cert_mode": "agent-hkdf",
        "domain": "example.org",
        "tsa_url": "none",
    }
    cfg.update(extra)
    media.DEFAULT_CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    media.DEFAULT_CONFIG_FILE.write_text(json.dumps(cfg), encoding="utf-8")


@pytest.fixture
def fake_agent(home, monkeypatch):
    """A one-key agent whose signature is deterministic, like real Ed25519."""
    sock = home / "agent.sock"
    sock.write_bytes(b"")
    signature = hashlib.sha256(b"challenge").digest() * 2
    calls: list[bytes] = []

    def fake_sign(sock_path, key_blob, key_type, data):
        calls.append(key_blob)
        return signature

    def fake_socket(*args, **kwargs):
        return sock

    def fake_keys(*args, **kwargs):
        return list(KEYS)

    monkeypatch.setattr(media, "find_ssh_agent_socket", fake_socket)
    monkeypatch.setattr(media, "ssh_agent_list_keys", fake_keys)
    monkeypatch.setattr(media, "ssh_agent_sign", fake_sign)
    return signature, calls


def test_same_key_build_asks_the_agent_exactly_once(home, fake_agent, monkeypatch):
    signature, calls = fake_agent
    _agent_config(home)

    derived = media.derive_ec_key_from_signature(signature).public_key()
    chain, _, _ = media.generate_c2pa_certs_for_public_key(derived, "example.org")
    media.DEFAULT_CERT_PATH.parent.mkdir(parents=True, exist_ok=True)
    media.DEFAULT_CERT_PATH.write_bytes(chain)

    signer, secret, mode = media.prepare_ssh_agent_signing(c2pa_key_name="c2pa-signer")

    assert mode == "single-prompt"
    assert calls == [C2PA_BLOB], "one Authorize window must cover signing and watermarking"
    assert secret == hashlib.sha256(signature).hexdigest()
    assert signer is not None


def test_same_key_build_fails_when_the_certificate_does_not_match(home, fake_agent):
    _agent_config(home)
    other = media.ec.generate_private_key(media.ec.SECP256R1()).public_key()
    chain, _, _ = media.generate_c2pa_certs_for_public_key(other, "example.org")
    media.DEFAULT_CERT_PATH.parent.mkdir(parents=True, exist_ok=True)
    media.DEFAULT_CERT_PATH.write_bytes(chain)

    with pytest.raises(RuntimeError) as exc:
        media.prepare_ssh_agent_signing()
    assert "media keys gen --agent" in str(exc.value)


def test_same_key_build_fails_closed_when_the_agent_refuses(home, fake_agent, monkeypatch):
    _agent_config(home)

    def refuse(*args, **kwargs):
        raise RuntimeError("SSH signature request was denied or cancelled by user.")

    monkeypatch.setattr(media, "ssh_agent_sign", refuse)
    with pytest.raises(RuntimeError):
        media.prepare_ssh_agent_signing()


def test_distinct_keys_cost_two_authorizations(home, fake_agent, monkeypatch):
    _, calls = fake_agent
    _agent_config(home, watermark_key_name="watermark-signer", c2pa_cert_mode="agent-key")

    key = media.ec.generate_private_key(media.ec.SECP256R1())
    chain, _, _ = media.generate_c2pa_certs_for_public_key(key.public_key(), "example.org")
    media.DEFAULT_CERT_PATH.parent.mkdir(parents=True, exist_ok=True)
    media.DEFAULT_CERT_PATH.write_bytes(chain)

    used: list[str] = []

    def fake_session_signer(**kwargs):
        used.append(kwargs["key_comment"])
        return object()

    monkeypatch.setattr(media, "create_c2pa_session_signer_from_ssh_agent", fake_session_signer)

    _signer, secret, mode = media.prepare_ssh_agent_signing()

    assert mode == "dual-prompt"
    assert calls == [WM_BLOB], "the watermark secret comes from the watermark key"
    assert used == ["c2pa-signer"], "the session certificate is authorized separately"
    assert len(secret) == 64


def test_agent_certificate_is_an_end_entity_not_a_ca(home):
    """libc2pa rejects a signing certificate that claims to be a CA."""
    key = media.ec.generate_private_key(media.ec.SECP256R1())
    chain, _, _ = media.generate_c2pa_certs_for_public_key(key.public_key(), "example.org")
    leaf, root = media.x509.load_pem_x509_certificates(chain)
    assert root.extensions.get_extension_for_class(media.x509.BasicConstraints).value.ca is True
    assert leaf.extensions.get_extension_for_class(media.x509.BasicConstraints).value.ca is False
    usage = leaf.extensions.get_extension_for_class(media.x509.KeyUsage).value
    assert usage.key_cert_sign is False


def test_single_prompt_signer_produces_a_readable_c2pa_manifest(home, fake_agent, tmp_path):
    """The derived key, not just the plumbing, must yield a valid signature."""
    c2pa = pytest.importorskip("c2pa")
    Image = pytest.importorskip("PIL.Image")

    signature, calls = fake_agent
    _agent_config(home)
    derived = media.derive_ec_key_from_signature(signature).public_key()
    chain, _, _ = media.generate_c2pa_certs_for_public_key(derived, "example.org")
    media.DEFAULT_CERT_PATH.parent.mkdir(parents=True, exist_ok=True)
    media.DEFAULT_CERT_PATH.write_bytes(chain)

    signer, secret, mode = media.prepare_ssh_agent_signing()
    assert mode == "single-prompt" and len(calls) == 1

    src = tmp_path / "in.png"
    Image.new("RGB", (512, 512), (10, 200, 30)).save(src)
    out = tmp_path / "out.png"
    media.process_signing(
        src,
        out,
        author="T",
        domain="example.org",
        stamp=False,
        signer=signer,
        secret=secret,
        no_watermark=True,
        tsa_url="none",
    )
    with c2pa.Reader(str(out)) as reader:
        assert reader.json()


def test_derived_mode_refuses_a_separate_watermark_key(home, fake_agent):
    _agent_config(home, watermark_key_name="watermark-signer")
    derived = media.derive_ec_key_from_signature(fake_agent[0]).public_key()
    chain, _, _ = media.generate_c2pa_certs_for_public_key(derived, "example.org")
    media.DEFAULT_CERT_PATH.parent.mkdir(parents=True, exist_ok=True)
    media.DEFAULT_CERT_PATH.write_bytes(chain)

    with pytest.raises(RuntimeError) as exc:
        media.prepare_ssh_agent_signing()
    assert "watermark_key_name" in str(exc.value)


# ------------------------------------------------------------------------------
# CLI mirrors: a flag without its completion is an incomplete change
# ------------------------------------------------------------------------------
REPO = Path(__file__).resolve().parents[1]
PUBLICATION_FLAGS = ("--cdn", "--cdn-url", "--no-latest", "--delete", "--dry-run")


def test_completions_parse_in_their_own_shells():
    import shutil
    import subprocess

    files = {
        "bash": REPO / "completions" / "bash" / "media",
        "zsh": REPO / "completions" / "zsh" / "_media",
        "fish": REPO / "completions" / "fish" / "media.fish",
    }
    for shell, flag in (("bash", "-n"), ("zsh", "-n"), ("fish", "--no-execute")):
        if shutil.which(shell) is None:
            continue
        result = subprocess.run([shell, flag, str(files[shell])], capture_output=True, text=True)
        assert result.returncode == 0, f"{shell}: {result.stderr}"


def test_publication_flags_are_completed_in_all_three_shells():
    bash = (REPO / "completions" / "bash" / "media").read_text(encoding="utf-8")
    zsh = (REPO / "completions" / "zsh" / "_media").read_text(encoding="utf-8")
    fish = (REPO / "completions" / "fish" / "media.fish").read_text(encoding="utf-8")
    for flag in PUBLICATION_FLAGS:
        assert flag in bash, f"bash completion misses {flag}"
        assert flag in zsh, f"zsh completion misses {flag}"
        assert f"-l {flag[2:]}" in fish, f"fish completion misses {flag}"
    for text in (bash, zsh, fish):
        assert "publish" in text


def test_man_page_documents_publication():
    man = (REPO / "docs" / "man" / "man1" / "media.1").read_text(encoding="utf-8")
    plain = man.replace("\\-", "-")
    for token in (*PUBLICATION_FLAGS, "MEDIA_CDN", "MEDIA_CDN_URL", "publish"):
        assert token in plain, f"man page misses {token}"


def test_keys_show_reports_the_certificate_mode(home, capsys, monkeypatch):
    """The status screen must not claim 0 bytes in RAM when the mode derives a key."""
    _agent_config(home)

    def fake_socket(*args, **kwargs):
        return home / "agent.sock"

    def fake_keys(*args, **kwargs):
        return list(KEYS)

    monkeypatch.setattr(media, "find_ssh_agent_socket", fake_socket)
    monkeypatch.setattr(media, "ssh_agent_list_keys", fake_keys)

    media.keys_show()
    out = capsys.readouterr().out
    assert "1 Authorize prompt per build" in out
    assert "Derived per build from one agent signature" in out
    assert "0 bytes (Never leaves Bitwarden process)" not in out

    _agent_config(home, c2pa_cert_mode="agent-key")
    media.keys_show()
    out = capsys.readouterr().out
    assert "2 Authorize prompts per build" in out
    assert "0 bytes (Never leaves Bitwarden process)" in out


def test_verify_names_the_generator_and_format(home, tmp_path, capsys):
    """C2PA 2.x dropped `claim_generator`/`format`; the report must not say Unknown."""
    Image = pytest.importorskip("PIL.Image")
    src = tmp_path / "in.png"
    Image.new("RGB", (512, 512), (1, 2, 3)).save(src)
    signed = tmp_path / "out.png"
    media.process_signing(
        src,
        signed,
        author="T",
        domain="example.org",
        stamp=False,
        no_watermark=True,
        tsa_url="none",
    )

    media.inspect_image(signed)

    out = capsys.readouterr().out
    assert "Generator:  media" in out
    assert "Format:     PNG" in out
    assert "Unknown" not in out


def test_claim_generator_label_accepts_both_shapes():
    assert (
        media._claim_generator_label(
            {"claim_generator_info": [{"name": "media", "version": "2.0.0"}]}
        )
        == "media 2.0.0"
    )
    assert media._claim_generator_label({"claim_generator": "legacy/1"}) == "legacy/1"
    assert media._claim_generator_label({}) == "Unknown"
