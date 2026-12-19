"""Focused unit tests for M2-04 Unit 2A-1 document AES-256-GCM cryptography."""

from __future__ import annotations

import base64
import json
import uuid

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import SecretStr
import pytest

from app.core.config import Settings
from app.models.document import (
    AES_GCM_NONCE_BYTES,
    build_document_file_aad,
    build_document_text_aad,
)
from app.services.document_crypto import (
    DocumentDecryptionError,
    DocumentIntegrityError,
    DocumentKeyError,
    DocumentKeyring,
    DocumentTextEnvelope,
    DocumentTextEnvelopeError,
    compute_sha256_hex,
    decrypt_document_bytes,
    decrypt_document_text,
    deserialize_text_envelope,
    encrypt_document_bytes,
    encrypt_document_text,
    serialize_text_envelope,
)


def _key(seed: int) -> bytes:
    return bytes([seed]) * 32


def _b64_key(seed: int) -> str:
    return base64.urlsafe_b64encode(_key(seed)).decode("ascii")


def _keyring(active: str = "v2") -> DocumentKeyring:
    return DocumentKeyring.from_keys(
        active_version=active,
        keys_by_version={"v1": _key(11), "v2": _key(22)},
    )


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii")


def _raw_encrypt_text(
    payload_bytes: bytes,
    *,
    doc_id: uuid.UUID,
    user_id: uuid.UUID,
    key_version: str,
    key: bytes,
    nonce: bytes,
) -> tuple[str, str]:
    aad = build_document_text_aad(document_id=doc_id, user_id=user_id, key_version=key_version)
    ct = AESGCM(key).encrypt(nonce, payload_bytes, aad)
    return _b64url(ct), _b64url(nonce)


def test_file_encryption_round_trip_and_phase1_aad_compatibility():
    keyring = _keyring("v2")
    doc_id = uuid.uuid4()
    user_id = uuid.uuid4()
    plaintext = b"%PDF-1.7\nConfidential legal notice"

    encrypted = encrypt_document_bytes(
        plaintext=plaintext,
        document_id=doc_id,
        user_id=user_id,
        keyring=keyring,
    )

    assert encrypted.key_version == "v2"
    assert encrypted.sha256_checksum == compute_sha256_hex(plaintext)
    assert len(encrypted.nonce_b64) <= 32
    assert encrypted.ciphertext != plaintext
    assert "Confidential" not in repr(encrypted)
    assert encrypted.nonce_b64 not in repr(encrypted)

    # Confirm ciphertext decrypts directly via the raw Phase 1 AAD builder contract.
    raw_nonce = base64.urlsafe_b64decode(encrypted.nonce_b64)
    assert len(raw_nonce) == AES_GCM_NONCE_BYTES
    expected_aad = build_document_file_aad(
        document_id=doc_id,
        user_id=user_id,
        sha256_checksum=encrypted.sha256_checksum,
        key_version="v2",
    )
    assert AESGCM(_key(22)).decrypt(raw_nonce, encrypted.ciphertext, expected_aad) == plaintext

    decrypted = decrypt_document_bytes(
        ciphertext=encrypted.ciphertext,
        nonce_b64=encrypted.nonce_b64,
        document_id=doc_id,
        user_id=user_id,
        sha256_checksum=encrypted.sha256_checksum,
        key_version=encrypted.key_version,
        keyring=keyring,
    )
    assert decrypted == plaintext


def test_file_encryption_generates_unique_nonces_and_supports_empty_and_large_data():
    keyring = _keyring("v1")
    doc_id = uuid.uuid4()
    user_id = uuid.uuid4()

    # Empty data round trip
    empty_enc = encrypt_document_bytes(
        plaintext=b"",
        document_id=doc_id,
        user_id=user_id,
        keyring=keyring,
    )
    assert (
        decrypt_document_bytes(
            ciphertext=empty_enc.ciphertext,
            nonce_b64=empty_enc.nonce_b64,
            document_id=doc_id,
            user_id=user_id,
            sha256_checksum=empty_enc.sha256_checksum,
            key_version=empty_enc.key_version,
            keyring=keyring,
        )
        == b""
    )

    # Nonce uniqueness across repeated encryptions of identical input
    nonces = {
        encrypt_document_bytes(
            plaintext=b"same-payload",
            document_id=doc_id,
            user_id=user_id,
            keyring=keyring,
        ).nonce_b64
        for _ in range(32)
    }
    assert len(nonces) == 32

    # Large payload (15 MiB max approved upload size)
    large_plaintext = bytearray(b"A" * (15 * 1024 * 1024))
    large_enc = encrypt_document_bytes(
        plaintext=large_plaintext,
        document_id=doc_id,
        user_id=user_id,
        keyring=keyring,
    )
    assert (
        decrypt_document_bytes(
            ciphertext=large_enc.ciphertext,
            nonce_b64=large_enc.nonce_b64,
            document_id=doc_id,
            user_id=user_id,
            sha256_checksum=large_enc.sha256_checksum,
            key_version=large_enc.key_version,
            keyring=keyring,
        )
        == bytes(large_plaintext)
    )


def test_file_decryption_rejects_wrong_key_nonce_aad_and_tampered_ciphertext():
    keyring = _keyring("v2")
    wrong_keyring = DocumentKeyring.from_keys(active_version="v2", keys_by_version={"v2": _key(99)})
    doc_id = uuid.uuid4()
    other_doc_id = uuid.uuid4()
    user_id = uuid.uuid4()
    other_user_id = uuid.uuid4()
    plaintext = b"Sensitive complaint exhibit"

    enc = encrypt_document_bytes(
        plaintext=plaintext,
        document_id=doc_id,
        user_id=user_id,
        keyring=keyring,
    )

    # Wrong key (same version label, different key material)
    with pytest.raises(DocumentDecryptionError):
        decrypt_document_bytes(
            ciphertext=enc.ciphertext,
            nonce_b64=enc.nonce_b64,
            document_id=doc_id,
            user_id=user_id,
            sha256_checksum=enc.sha256_checksum,
            key_version="v2",
            keyring=wrong_keyring,
        )

    # Wrong nonce
    with pytest.raises(DocumentDecryptionError):
        decrypt_document_bytes(
            ciphertext=enc.ciphertext,
            nonce_b64=_b64url(b"\x01" * AES_GCM_NONCE_BYTES),
            document_id=doc_id,
            user_id=user_id,
            sha256_checksum=enc.sha256_checksum,
            key_version="v2",
            keyring=keyring,
        )

    # Modified AAD: wrong user_id, document_id, key_version (no silent fallback!)
    for bad_doc, bad_user, bad_ver in (
        (other_doc_id, user_id, "v2"),
        (doc_id, other_user_id, "v2"),
        (doc_id, user_id, "v1"),
    ):
        with pytest.raises(DocumentDecryptionError):
            decrypt_document_bytes(
                ciphertext=enc.ciphertext,
                nonce_b64=enc.nonce_b64,
                document_id=bad_doc,
                user_id=bad_user,
                sha256_checksum=enc.sha256_checksum,
                key_version=bad_ver,
                keyring=keyring,
            )

    # Modified ciphertext byte
    tampered = bytearray(enc.ciphertext)
    tampered[0] ^= 0xFF
    with pytest.raises(DocumentDecryptionError):
        decrypt_document_bytes(
            ciphertext=bytes(tampered),
            nonce_b64=enc.nonce_b64,
            document_id=doc_id,
            user_id=user_id,
            sha256_checksum=enc.sha256_checksum,
            key_version="v2",
            keyring=keyring,
        )

    # Truncated ciphertext shorter than 16-byte GCM tag
    with pytest.raises(DocumentDecryptionError):
        decrypt_document_bytes(
            ciphertext=b"short",
            nonce_b64=enc.nonce_b64,
            document_id=doc_id,
            user_id=user_id,
            sha256_checksum=enc.sha256_checksum,
            key_version="v2",
            keyring=keyring,
        )


def test_file_sha256_mismatch_and_invalid_key_version_rejected():
    keyring = _keyring("v2")
    doc_id = uuid.uuid4()
    user_id = uuid.uuid4()
    plaintext = b"original bytes"

    # Encrypt rejects mismatched caller-provided SHA-256
    with pytest.raises(DocumentIntegrityError):
        encrypt_document_bytes(
            plaintext=plaintext,
            document_id=doc_id,
            user_id=user_id,
            keyring=keyring,
            sha256_checksum="0" * 64,
        )

    # Decrypt detects wrong SHA-256 (even if ciphertext was validly encrypted with that wrong AAD)
    bad_sha = "1" * 64
    nonce = b"\x02" * AES_GCM_NONCE_BYTES
    aad_with_bad_sha = build_document_file_aad(
        document_id=doc_id,
        user_id=user_id,
        sha256_checksum=bad_sha,
        key_version="v2",
    )
    ct_bad_sha = AESGCM(_key(22)).encrypt(nonce, plaintext, aad_with_bad_sha)
    with pytest.raises(DocumentIntegrityError):
        decrypt_document_bytes(
            ciphertext=ct_bad_sha,
            nonce_b64=_b64url(nonce),
            document_id=doc_id,
            user_id=user_id,
            sha256_checksum=bad_sha,
            key_version="v2",
            keyring=keyring,
        )

    # Unknown and malformed key versions fail closed (never fall back)
    for bad_version in ("v99", "", "v 2", "../v1", "x" * 33):
        with pytest.raises(DocumentKeyError):
            keyring.get_key(bad_version)
        with pytest.raises(DocumentKeyError):
            encrypt_document_bytes(
                plaintext=plaintext,
                document_id=doc_id,
                user_id=user_id,
                keyring=keyring,
                key_version=bad_version,
            )


def test_text_envelope_deterministic_serialization_and_round_trip():
    keyring = _keyring("v2")
    doc_id = uuid.uuid4()
    user_id = uuid.uuid4()
    envelope = DocumentTextEnvelope(
        text="न्यायालयीन नोटिस / ગુજરાતી / English",
        truncated=False,
        low_ocr_confidence=True,
    )

    serialized = serialize_text_envelope(envelope)
    assert serialized == (
        '{"v":1,"text":"न्यायालयीन नोटिस / ગુજરાતી / English","truncated":false,"low_ocr_confidence":true}'
    ).encode("utf-8")
    assert serialized == serialize_text_envelope(envelope)
    assert "न्यायालयीन" not in repr(envelope)

    enc = encrypt_document_text(
        envelope=envelope,
        document_id=doc_id,
        user_id=user_id,
        keyring=keyring,
    )
    assert enc.key_version == "v2"
    assert len(enc.nonce_b64) <= 32

    dec = decrypt_document_text(
        ciphertext_b64=enc.ciphertext_b64,
        nonce_b64=enc.nonce_b64,
        document_id=doc_id,
        user_id=user_id,
        key_version="v2",
        keyring=keyring,
    )
    assert dec == envelope

    # Empty text envelope round trip
    empty_env = DocumentTextEnvelope(text="", truncated=False, low_ocr_confidence=False)
    empty_enc = encrypt_document_text(
        envelope=empty_env,
        document_id=doc_id,
        user_id=user_id,
        keyring=keyring,
        key_version="v1",
    )
    assert (
        decrypt_document_text(
            ciphertext_b64=empty_enc.ciphertext_b64,
            nonce_b64=empty_enc.nonce_b64,
            document_id=doc_id,
            user_id=user_id,
            key_version="v1",
            keyring=keyring,
        )
        == empty_env
    )

    # Wrong AAD / no silent key-version fallback on text decryption
    with pytest.raises(DocumentDecryptionError):
        decrypt_document_text(
            ciphertext_b64=enc.ciphertext_b64,
            nonce_b64=enc.nonce_b64,
            document_id=doc_id,
            user_id=user_id,
            key_version="v1",
            keyring=keyring,
        )


@pytest.mark.parametrize(
    "raw_payload",
    [
        b"not-json",
        b"\xff\xfe\xfd",
        b"[]",
        b"{}",
        b'{"v":2,"text":"ok","truncated":false,"low_ocr_confidence":false}',
        b'{"v":true,"text":"ok","truncated":false,"low_ocr_confidence":false}',
        b'{"v":"1","text":"ok","truncated":false,"low_ocr_confidence":false}',
        b'{"v":1,"text":123,"truncated":false,"low_ocr_confidence":false}',
        b'{"v":1,"text":"ok","truncated":"false","low_ocr_confidence":false}',
        b'{"v":1,"text":"ok","truncated":false,"low_ocr_confidence":0}',
        b'{"v":1,"text":"ok","truncated":false}',
        b'{"v":1,"text":"ok","truncated":false,"low_ocr_confidence":false,"extra":1}',
        b'{"v":1,"text":"ok","text":"dup","truncated":false,"low_ocr_confidence":false}',
    ],
)
def test_text_envelope_rejects_invalid_and_unsupported_payloads(raw_payload: bytes):
    with pytest.raises(DocumentTextEnvelopeError):
        deserialize_text_envelope(raw_payload)

    # Same payload validly encrypted must still be rejected after GCM auth succeeds.
    keyring = _keyring("v1")
    doc_id = uuid.uuid4()
    user_id = uuid.uuid4()
    ct_b64, nonce_b64 = _raw_encrypt_text(
        raw_payload,
        doc_id=doc_id,
        user_id=user_id,
        key_version="v1",
        key=_key(11),
        nonce=b"\x07" * AES_GCM_NONCE_BYTES,
    )
    with pytest.raises(DocumentTextEnvelopeError):
        decrypt_document_text(
            ciphertext_b64=ct_b64,
            nonce_b64=nonce_b64,
            document_id=doc_id,
            user_id=user_id,
            key_version="v1",
            keyring=keyring,
        )


def test_keyring_from_settings_and_secret_redaction():
    app_settings = Settings(
        JWT_SECRET_KEY="UnitTest_Secret_Key_For_Crypto_9f8e7d6c5b4a",
        DATABASE_URL="sqlite://",
        ENVIRONMENT="test",
        DOCUMENT_ENCRYPTION_ENABLED=True,
        DOCUMENT_ENCRYPTION_KEY_VERSION="v2",
        DOCUMENT_ENCRYPTION_KEY=SecretStr(_b64_key(22)),
        DOCUMENT_LEGACY_ENCRYPTION_KEYS=SecretStr(json.dumps({"v1": _b64_key(11)})),
    )
    kr = DocumentKeyring.from_settings(app_settings)
    assert kr.active_version == "v2"
    assert kr.available_versions == frozenset({"v1", "v2"})
    assert _b64_key(22) not in repr(kr)
    assert _b64_key(11) not in repr(kr)

    with pytest.raises(DocumentKeyError):
        DocumentKeyring.from_keys(active_version="v1", keys_by_version={"v1": b"short"})
    with pytest.raises(DocumentKeyError):
        DocumentKeyring.from_keys(active_version="v2", keys_by_version={"v1": _key(11)})
