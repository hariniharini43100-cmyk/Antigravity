"""Cryptographic primitives: password hashing, signed JWT tokens, and X25519 + AES-256-GCM E2EE."""

from __future__ import annotations

import base64
import hashlib
import hmac
import html
import json
import os
import time
from typing import Any

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import x25519
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from intrasocial.config import settings

_PBKDF2_ITERATIONS = 310_000
_KEY_ENCRYPTION_AAD = b"intrasocial-e2ee-key-v1"
_DM_HKDF_INFO = b"intrasocial-dm-v1"


class AuthenticationError(Exception):
    """Raised when credentials or session tokens are invalid."""


class EncryptionError(Exception):
    """Raised when E2EE key unlocking or message encryption/decryption fails."""


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode((data + padding).encode("ascii"))


def sanitize_text(value: str) -> str:
    """Escape HTML special characters before rendering inside HTML templates."""
    return html.escape(value, quote=True)


def hash_password(password: str, salt: bytes | None = None) -> tuple[str, str]:
    """Hash a password using PBKDF2-HMAC-SHA256 with a cryptographic random salt."""
    if not password or len(password) < 6:
        raise ValueError("Password must be at least 6 characters long.")
    actual_salt = salt if salt is not None else os.urandom(16)
    derived = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        actual_salt,
        _PBKDF2_ITERATIONS,
    )
    return base64.b64encode(derived).decode("ascii"), base64.b64encode(actual_salt).decode("ascii")


def verify_password(password: str, stored_hash_b64: str, salt_b64: str) -> bool:
    """Verify a password against a stored PBKDF2 hash and salt in constant time."""
    try:
        salt = base64.b64decode(salt_b64.encode("ascii"))
        expected = base64.b64decode(stored_hash_b64.encode("ascii"))
    except Exception:
        return False
    candidate = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        _PBKDF2_ITERATIONS,
    )
    return hmac.compare_digest(candidate, expected)


def create_access_token(
    user_id: int,
    username: str,
    role: str,
    secret: str | None = None,
    ttl_seconds: int | None = None,
) -> str:
    """Create an HMAC-SHA256 signed JWT token."""
    signing_secret = (secret or settings.jwt_secret).encode("utf-8")
    ttl = ttl_seconds if ttl_seconds is not None else settings.token_ttl_seconds
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": str(user_id),
        "username": username,
        "role": role,
        "iat": now,
        "exp": now + ttl,
    }
    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    signature = hmac.new(signing_secret, signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(signature)}"


def decode_access_token(token: str, secret: str | None = None) -> dict[str, Any]:
    """Validate and decode an HMAC-SHA256 signed JWT token."""
    signing_secret = (secret or settings.jwt_secret).encode("utf-8")
    parts = token.strip().split(".")
    if len(parts) != 3:
        raise AuthenticationError("Malformed authentication token.")
    header_b64, payload_b64, sig_b64 = parts
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = hmac.new(signing_secret, signing_input, hashlib.sha256).digest()
    try:
        actual_sig = _b64url_decode(sig_b64)
    except Exception as exc:
        raise AuthenticationError("Invalid token signature encoding.") from exc
    if not hmac.compare_digest(expected_sig, actual_sig):
        raise AuthenticationError("Invalid token signature.")
    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception as exc:
        raise AuthenticationError("Invalid token payload.") from exc
    if int(payload.get("exp", 0)) < int(time.time()):
        raise AuthenticationError("Session token has expired.")
    return payload


def _derive_key_wrapping_key(passphrase: str, salt: bytes) -> bytes:
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=_PBKDF2_ITERATIONS,
    )
    return kdf.derive(passphrase.encode("utf-8"))


def generate_e2ee_keypair(passphrase: str) -> dict[str, str]:
    """Generate an X25519 keypair and encrypt the private key with a passphrase-derived KEK."""
    if not passphrase:
        raise EncryptionError("Passphrase cannot be empty.")
    private_key = x25519.X25519PrivateKey.generate()
    public_key = private_key.public_key()

    raw_priv = private_key.private_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PrivateFormat.Raw,
        encryption_algorithm=serialization.NoEncryption(),
    )
    raw_pub = public_key.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )

    salt = os.urandom(16)
    nonce = os.urandom(12)
    kek = _derive_key_wrapping_key(passphrase, salt)
    encrypted_priv = AESGCM(kek).encrypt(nonce, raw_priv, _KEY_ENCRYPTION_AAD)

    return {
        "public_key_b64": base64.b64encode(raw_pub).decode("ascii"),
        "encrypted_private_key_b64": base64.b64encode(encrypted_priv).decode("ascii"),
        "key_salt_b64": base64.b64encode(salt).decode("ascii"),
        "key_nonce_b64": base64.b64encode(nonce).decode("ascii"),
    }


def unlock_private_key(
    passphrase: str,
    encrypted_private_key_b64: str,
    key_salt_b64: str,
    key_nonce_b64: str,
) -> str:
    """Decrypt the user's X25519 private key in memory using their passphrase."""
    try:
        salt = base64.b64decode(key_salt_b64.encode("ascii"))
        nonce = base64.b64decode(key_nonce_b64.encode("ascii"))
        encrypted_priv = base64.b64decode(encrypted_private_key_b64.encode("ascii"))
        kek = _derive_key_wrapping_key(passphrase, salt)
        raw_priv = AESGCM(kek).decrypt(nonce, encrypted_priv, _KEY_ENCRYPTION_AAD)
        # Validate key bytes by loading into X25519PrivateKey
        x25519.X25519PrivateKey.from_private_bytes(raw_priv)
        return base64.b64encode(raw_priv).decode("ascii")
    except Exception as exc:
        raise EncryptionError("Unable to unlock E2EE private key.") from exc


def _derive_conversation_aes_key(own_private_key_b64: str, peer_public_key_b64: str) -> bytes:
    raw_priv = base64.b64decode(own_private_key_b64.encode("ascii"))
    raw_pub = base64.b64decode(peer_public_key_b64.encode("ascii"))
    priv_key = x25519.X25519PrivateKey.from_private_bytes(raw_priv)
    pub_key = x25519.X25519PublicKey.from_public_bytes(raw_pub)
    shared_secret = priv_key.exchange(pub_key)
    return HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=None,
        info=_DM_HKDF_INFO,
    ).derive(shared_secret)


def encrypt_direct_message(
    plaintext: str,
    sender_private_key_b64: str,
    recipient_public_key_b64: str,
    aad_context: str = "",
) -> dict[str, str]:
    """Encrypt a direct message client-side using X25519 ECDH + HKDF-SHA256 + AES-256-GCM."""
    if not plaintext:
        raise EncryptionError("Message plaintext cannot be empty.")
    try:
        aes_key = _derive_conversation_aes_key(sender_private_key_b64, recipient_public_key_b64)
        nonce = os.urandom(12)
        aad_bytes = aad_context.encode("utf-8")
        ciphertext = AESGCM(aes_key).encrypt(nonce, plaintext.encode("utf-8"), aad_bytes)
        return {
            "ciphertext_b64": base64.b64encode(ciphertext).decode("ascii"),
            "nonce_b64": base64.b64encode(nonce).decode("ascii"),
            "aad": aad_context,
        }
    except EncryptionError:
        raise
    except Exception as exc:
        raise EncryptionError("Failed to encrypt direct message.") from exc


def decrypt_direct_message(
    ciphertext_b64: str,
    nonce_b64: str,
    own_private_key_b64: str,
    peer_public_key_b64: str,
    aad_context: str = "",
) -> str:
    """Decrypt an E2EE direct message using own private key and peer public key."""
    try:
        aes_key = _derive_conversation_aes_key(own_private_key_b64, peer_public_key_b64)
        ciphertext = base64.b64decode(ciphertext_b64.encode("ascii"))
        nonce = base64.b64decode(nonce_b64.encode("ascii"))
        aad_bytes = aad_context.encode("utf-8")
        plaintext_bytes = AESGCM(aes_key).decrypt(nonce, ciphertext, aad_bytes)
        return plaintext_bytes.decode("utf-8")
    except Exception as exc:
        raise EncryptionError("Failed to decrypt direct message.") from exc
