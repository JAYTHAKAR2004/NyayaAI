"""AES-256-GCM document blob and extracted-text envelope cryptography (M2-04 Unit 2A-1).

Reuses the approved Phase 1 keyring resolution and AAD builders without inventing
alternative key schemes or AAD formats.

Security notes:
- Production encryption always generates a fresh 12-byte CSPRNG nonce via ``os.urandom``.
- Never falls back silently to another encryption key version.
- Never logs keys, nonces, ciphertexts, or decrypted plaintext.
- Python manages immutable ``bytes`` objects on the heap; guaranteed memory zeroization
  is not claimed here.
"""

from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass
import hashlib
import hmac
import json
import os
import re
from types import MappingProxyType
from typing import Mapping
import uuid

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import (
    AES_GCM_KEY_BYTES,
    Settings,
    resolve_document_encryption_keyring,
)
from app.models.document import (
    AES_GCM_NONCE_BYTES,
    build_document_file_aad,
    build_document_text_aad,
)

TEXT_ENVELOPE_VERSION = 1
_AES_GCM_TAG_BYTES = 16
_TEXT_ENVELOPE_KEYS = frozenset({"v", "text", "truncated", "low_ocr_confidence"})
_KEY_VERSION_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
_SHA256_HEX_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_B64URL_RE = re.compile(r"^[A-Za-z0-9_-]*={0,2}$")


class DocumentCryptoError(Exception):
    """Base error for document encryption, decryption, and integrity failures."""


class DocumentKeyError(DocumentCryptoError):
    """Raised when an encryption key version is invalid, missing, or unconfigured."""


class DocumentDecryptionError(DocumentCryptoError):
    """Raised when ciphertext authentication or encoding validation fails."""


class DocumentIntegrityError(DocumentCryptoError):
    """Raised when decrypted plaintext fails SHA-256 integrity verification."""


class DocumentTextEnvelopeError(DocumentCryptoError):
    """Raised when an extracted-text JSON envelope is malformed or unsupported."""


def _validate_key_version(key_version: object) -> str:
    if not isinstance(key_version, str) or not _KEY_VERSION_RE.fullmatch(key_version):
        raise DocumentKeyError("Invalid encryption key version identifier.")
    return key_version


def _validate_key_bytes(key: object) -> bytes:
    if not isinstance(key, bytes) or len(key) != AES_GCM_KEY_BYTES:
        raise DocumentKeyError("Encryption key must be exactly 32 bytes.")
    return key


def _encode_b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii")


def _decode_b64url(
    encoded: object,
    *,
    field_name: str,
    expected_length: int | None = None,
) -> bytes:
    if not isinstance(encoded, str) or not encoded:
        raise DocumentDecryptionError(f"Invalid {field_name} encoding.")
    if not _B64URL_RE.fullmatch(encoded):
        raise DocumentDecryptionError(f"Invalid {field_name} encoding.")
    # Allow unpadded or padded URL-safe base64, rejecting invalid length remainders.
    unpadded = encoded.rstrip("=")
    if len(unpadded) % 4 == 1:
        raise DocumentDecryptionError(f"Invalid {field_name} encoding.")
    padded = unpadded + ("=" * ((4 - len(unpadded) % 4) % 4))
    try:
        decoded = base64.b64decode(
            padded.translate(str.maketrans("-_", "+/")).encode("ascii"),
            validate=True,
        )
    except (ValueError, binascii.Error) as exc:
        raise DocumentDecryptionError(f"Invalid {field_name} encoding.") from exc
    if expected_length is not None and len(decoded) != expected_length:
        raise DocumentDecryptionError(f"Invalid {field_name} length.")
    return decoded


def _as_bytes(data: bytes | bytearray | memoryview, *, field_name: str) -> bytes | memoryview:
    if isinstance(data, bytes):
        return data
    if isinstance(data, bytearray):
        return memoryview(data)
    if isinstance(data, memoryview):
        return data
    raise TypeError(f"{field_name} must be bytes, bytearray, or memoryview.")


def compute_sha256_hex(data: bytes | bytearray | memoryview) -> str:
    """Return the lowercase 64-character hexadecimal SHA-256 digest of ``data``."""
    view = _as_bytes(data, field_name="data")
    return hashlib.sha256(view).hexdigest()


@dataclass(frozen=True, slots=True)
class DocumentKeyring:
    """Immutable mapping of configured AES-256-GCM document keys by version."""

    active_version: str
    _keys: Mapping[str, bytes]

    def __repr__(self) -> str:
        versions = sorted(self._keys.keys())
        return f"DocumentKeyring(active_version={self.active_version!r}, versions={versions!r})"

    @classmethod
    def from_keys(
        cls,
        *,
        active_version: str,
        keys_by_version: Mapping[str, bytes],
    ) -> "DocumentKeyring":
        """Build a validated keyring without reading global settings."""
        validated_active = _validate_key_version(active_version)
        if not isinstance(keys_by_version, Mapping) or not keys_by_version:
            raise DocumentKeyError("Document encryption keyring must not be empty.")
        validated: dict[str, bytes] = {}
        for ver, key in keys_by_version.items():
            validated[_validate_key_version(ver)] = _validate_key_bytes(key)
        if validated_active not in validated:
            raise DocumentKeyError("Active encryption key version is missing from keyring.")
        return cls(active_version=validated_active, _keys=MappingProxyType(validated))

    @classmethod
    def from_settings(cls, app_settings: Settings) -> "DocumentKeyring":
        """Resolve keyring from Phase 1 ``resolve_document_encryption_keyring``."""
        try:
            active_version, _active_key, all_keys = resolve_document_encryption_keyring(
                app_settings
            )
        except ValueError as exc:
            raise DocumentKeyError(str(exc)) from exc
        return cls.from_keys(active_version=active_version, keys_by_version=all_keys)

    @property
    def available_versions(self) -> frozenset[str]:
        return frozenset(self._keys.keys())

    def get_key(self, key_version: str) -> bytes:
        """Return the exact 32-byte key for ``key_version``; never falls back."""
        validated_version = _validate_key_version(key_version)
        key = self._keys.get(validated_version)
        if key is None:
            raise DocumentKeyError(
                f"Requested encryption key version {validated_version!r} is unavailable."
            )
        return key


@dataclass(frozen=True, slots=True)
class EncryptedDocumentBlob:
    """Result of encrypting raw document bytes with AES-256-GCM."""

    ciphertext: bytes
    nonce_b64: str
    key_version: str
    sha256_checksum: str

    def __repr__(self) -> str:
        return (
            "EncryptedDocumentBlob("
            f"ciphertext_len={len(self.ciphertext)}, "
            f"key_version={self.key_version!r}, "
            f"sha256_checksum={self.sha256_checksum!r})"
        )


@dataclass(frozen=True, slots=True)
class EncryptedDocumentText:
    """Result of encrypting a versioned extracted-text envelope with AES-256-GCM."""

    ciphertext_b64: str
    nonce_b64: str
    key_version: str

    def __repr__(self) -> str:
        return (
            "EncryptedDocumentText("
            f"ciphertext_b64_len={len(self.ciphertext_b64)}, "
            f"key_version={self.key_version!r})"
        )


@dataclass(frozen=True, slots=True)
class DocumentTextEnvelope:
    """Versioned extracted-text envelope stored encrypted in ``extracted_text_encrypted``."""

    text: str
    truncated: bool = False
    low_ocr_confidence: bool = False
    version: int = TEXT_ENVELOPE_VERSION

    def __post_init__(self) -> None:
        if type(self.version) is not int or self.version != TEXT_ENVELOPE_VERSION:
            raise DocumentTextEnvelopeError(
                f"Unsupported text envelope version; expected {TEXT_ENVELOPE_VERSION}."
            )
        if type(self.text) is not str:
            raise DocumentTextEnvelopeError("Text envelope 'text' field must be a string.")
        if type(self.truncated) is not bool:
            raise DocumentTextEnvelopeError("Text envelope 'truncated' field must be a boolean.")
        if type(self.low_ocr_confidence) is not bool:
            raise DocumentTextEnvelopeError(
                "Text envelope 'low_ocr_confidence' field must be a boolean."
            )

    def __repr__(self) -> str:
        return (
            "DocumentTextEnvelope("
            f"version={self.version}, "
            f"text_len={len(self.text)}, "
            f"truncated={self.truncated}, "
            f"low_ocr_confidence={self.low_ocr_confidence})"
        )


def serialize_text_envelope(envelope: DocumentTextEnvelope) -> bytes:
    """Serialize a validated ``DocumentTextEnvelope`` deterministically to UTF-8 JSON."""
    if not isinstance(envelope, DocumentTextEnvelope):
        raise DocumentTextEnvelopeError("Expected a DocumentTextEnvelope instance.")
    payload = {
        "v": envelope.version,
        "text": envelope.text,
        "truncated": envelope.truncated,
        "low_ocr_confidence": envelope.low_ocr_confidence,
    }
    return json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise DocumentTextEnvelopeError("Text envelope JSON contains duplicate keys.")
        result[key] = value
    return result


def _reject_json_constant(_value: str) -> None:
    raise DocumentTextEnvelopeError("Text envelope JSON contains unsupported numeric constant.")


def deserialize_text_envelope(raw_bytes: bytes) -> DocumentTextEnvelope:
    """Parse and strictly validate a UTF-8 JSON ``DocumentTextEnvelope``."""
    if not isinstance(raw_bytes, (bytes, bytearray, memoryview)):
        raise DocumentTextEnvelopeError("Text envelope payload must be bytes.")
    try:
        decoded_text = bytes(raw_bytes).decode("utf-8")
        parsed = json.loads(
            decoded_text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_json_constant,
        )
    except DocumentTextEnvelopeError:
        raise
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise DocumentTextEnvelopeError("Text envelope payload is not valid UTF-8 JSON.") from exc

    if not isinstance(parsed, dict):
        raise DocumentTextEnvelopeError("Text envelope JSON root must be an object.")
    if set(parsed.keys()) != _TEXT_ENVELOPE_KEYS:
        raise DocumentTextEnvelopeError("Text envelope JSON keys do not match schema.")

    return DocumentTextEnvelope(
        version=parsed["v"],  # type: ignore[arg-type]
        text=parsed["text"],  # type: ignore[arg-type]
        truncated=parsed["truncated"],  # type: ignore[arg-type]
        low_ocr_confidence=parsed["low_ocr_confidence"],  # type: ignore[arg-type]
    )


def _generate_nonce() -> bytes:
    """Generate a cryptographically random 12-byte AES-GCM nonce."""
    return os.urandom(AES_GCM_NONCE_BYTES)


def _validate_aad_sha256(sha256_checksum: object) -> str:
    if not isinstance(sha256_checksum, str) or not _SHA256_HEX_RE.fullmatch(sha256_checksum):
        raise DocumentIntegrityError("sha256_checksum must be a 64-character hex digest.")
    return sha256_checksum.lower()


def _build_file_aad_checked(
    *,
    document_id: uuid.UUID,
    user_id: uuid.UUID,
    sha256_checksum: str,
    key_version: str,
) -> bytes:
    try:
        return build_document_file_aad(
            document_id=document_id,
            user_id=user_id,
            sha256_checksum=sha256_checksum,
            key_version=key_version,
        )
    except ValueError as exc:
        raise DocumentCryptoError(str(exc)) from exc


def _build_text_aad_checked(
    *,
    document_id: uuid.UUID,
    user_id: uuid.UUID,
    key_version: str,
) -> bytes:
    try:
        return build_document_text_aad(
            document_id=document_id,
            user_id=user_id,
            key_version=key_version,
        )
    except ValueError as exc:
        raise DocumentCryptoError(str(exc)) from exc


def encrypt_document_bytes(
    *,
    plaintext: bytes | bytearray | memoryview,
    document_id: uuid.UUID,
    user_id: uuid.UUID,
    keyring: DocumentKeyring,
    key_version: str | None = None,
    sha256_checksum: str | None = None,
) -> EncryptedDocumentBlob:
    """Encrypt document bytes with AES-256-GCM using the Phase 1 file AAD builder."""
    if not isinstance(keyring, DocumentKeyring):
        raise DocumentKeyError("Expected a DocumentKeyring instance.")
    view = _as_bytes(plaintext, field_name="plaintext")
    resolved_version = keyring.active_version if key_version is None else key_version
    key = keyring.get_key(resolved_version)

    computed_sha256 = compute_sha256_hex(view)
    if sha256_checksum is None:
        final_sha256 = computed_sha256
    else:
        normalized_expected = _validate_aad_sha256(sha256_checksum)
        if not hmac.compare_digest(computed_sha256, normalized_expected):
            raise DocumentIntegrityError(
                "Provided sha256_checksum does not match plaintext content."
            )
        final_sha256 = normalized_expected

    aad = _build_file_aad_checked(
        document_id=document_id,
        user_id=user_id,
        sha256_checksum=final_sha256,
        key_version=resolved_version,
    )
    nonce = _generate_nonce()
    ciphertext = AESGCM(key).encrypt(nonce, view, aad)
    return EncryptedDocumentBlob(
        ciphertext=ciphertext,
        nonce_b64=_encode_b64url(nonce),
        key_version=resolved_version,
        sha256_checksum=final_sha256,
    )


def decrypt_document_bytes(
    *,
    ciphertext: bytes | bytearray | memoryview,
    nonce_b64: str,
    document_id: uuid.UUID,
    user_id: uuid.UUID,
    sha256_checksum: str,
    key_version: str,
    keyring: DocumentKeyring,
) -> bytes:
    """Authenticate, decrypt, and SHA-256-verify document blob bytes."""
    if not isinstance(keyring, DocumentKeyring):
        raise DocumentKeyError("Expected a DocumentKeyring instance.")
    view = _as_bytes(ciphertext, field_name="ciphertext")
    if len(view) < _AES_GCM_TAG_BYTES:
        raise DocumentDecryptionError("Encrypted document payload is truncated.")

    key = keyring.get_key(key_version)
    nonce = _decode_b64url(
        nonce_b64,
        field_name="nonce",
        expected_length=AES_GCM_NONCE_BYTES,
    )
    expected_sha256 = _validate_aad_sha256(sha256_checksum)
    aad = _build_file_aad_checked(
        document_id=document_id,
        user_id=user_id,
        sha256_checksum=expected_sha256,
        key_version=key_version,
    )

    try:
        plaintext = AESGCM(key).decrypt(nonce, view, aad)
    except InvalidTag as exc:
        raise DocumentDecryptionError("Document decryption authentication failed.") from exc
    except Exception as exc:
        raise DocumentDecryptionError("Document decryption failed.") from exc

    actual_sha256 = compute_sha256_hex(plaintext)
    if not hmac.compare_digest(actual_sha256, expected_sha256):
        raise DocumentIntegrityError("Decrypted document integrity verification failed.")
    return plaintext


def encrypt_document_text(
    *,
    envelope: DocumentTextEnvelope,
    document_id: uuid.UUID,
    user_id: uuid.UUID,
    keyring: DocumentKeyring,
    key_version: str | None = None,
) -> EncryptedDocumentText:
    """Encrypt a deterministic versioned extracted-text envelope with Phase 1 text AAD."""
    if not isinstance(keyring, DocumentKeyring):
        raise DocumentKeyError("Expected a DocumentKeyring instance.")
    resolved_version = keyring.active_version if key_version is None else key_version
    key = keyring.get_key(resolved_version)

    serialized = serialize_text_envelope(envelope)
    aad = _build_text_aad_checked(
        document_id=document_id,
        user_id=user_id,
        key_version=resolved_version,
    )
    nonce = _generate_nonce()
    ciphertext = AESGCM(key).encrypt(nonce, serialized, aad)
    return EncryptedDocumentText(
        ciphertext_b64=_encode_b64url(ciphertext),
        nonce_b64=_encode_b64url(nonce),
        key_version=resolved_version,
    )


def decrypt_document_text(
    *,
    ciphertext_b64: str,
    nonce_b64: str,
    document_id: uuid.UUID,
    user_id: uuid.UUID,
    key_version: str,
    keyring: DocumentKeyring,
) -> DocumentTextEnvelope:
    """Authenticate, decrypt, and strictly validate a versioned extracted-text envelope."""
    if not isinstance(keyring, DocumentKeyring):
        raise DocumentKeyError("Expected a DocumentKeyring instance.")
    key = keyring.get_key(key_version)
    nonce = _decode_b64url(
        nonce_b64,
        field_name="nonce",
        expected_length=AES_GCM_NONCE_BYTES,
    )
    ciphertext = _decode_b64url(ciphertext_b64, field_name="ciphertext")
    if len(ciphertext) < _AES_GCM_TAG_BYTES:
        raise DocumentDecryptionError("Encrypted text payload is truncated.")

    aad = _build_text_aad_checked(
        document_id=document_id,
        user_id=user_id,
        key_version=key_version,
    )
    try:
        raw_plaintext = AESGCM(key).decrypt(nonce, ciphertext, aad)
    except InvalidTag as exc:
        raise DocumentDecryptionError("Extracted text decryption authentication failed.") from exc
    except Exception as exc:
        raise DocumentDecryptionError("Extracted text decryption failed.") from exc

    return deserialize_text_envelope(raw_plaintext)
