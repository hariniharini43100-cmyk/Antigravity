"""Unit tests for OOP domain models and X25519 + AES-256-GCM E2EE."""

from __future__ import annotations

import pytest

from intrasocial.core.security import (
    EncryptionError,
    generate_e2ee_keypair,
    hash_password,
    unlock_private_key,
)
from intrasocial.models.entities import Comment, Message, Post, User


def test_user_entity_validation_and_hashing() -> None:
    pw_hash, pw_salt = hash_password("StrongPass123")
    bundle = generate_e2ee_keypair("StrongPass123")
    user = User(
        username="jdoe",
        display_name="Jane Doe",
        email="jane.doe@intrasocial.local",
        department="Engineering",
        role="member",
        public_key_b64=bundle["public_key_b64"],
        password_hash=pw_hash,
        password_salt=pw_salt,
        encrypted_private_key_b64=bundle["encrypted_private_key_b64"],
        key_salt_b64=bundle["key_salt_b64"],
        key_nonce_b64=bundle["key_nonce_b64"],
        entity_id=1,
    )
    user.validate()
    assert user.check_password("StrongPass123") is True
    assert user.check_password("WrongPass") is False
    public_view = user.to_dict()
    assert "password_hash" not in public_view
    assert "encrypted_private_key_b64" not in public_view


def test_user_invalid_username_raises() -> None:
    user = User(username="x", display_name="Short", email="a@b.co")
    with pytest.raises(ValueError):
        user.validate()


def test_post_and_comment_entities() -> None:
    post = Post(
        author_id=1,
        title="LAN Maintenance Notice",
        content="Router firmware upgrade scheduled for 22:00.",
        department="Operations",
        tags=["network", "ops"],
        entity_id=10,
    )
    post.validate()
    assert post.matches_filter(department="Operations", tag="network") is True
    assert post.matches_filter(department="Security") is False

    comment = Comment(post_id=10, author_id=2, content="Acknowledged by Security.")
    comment.validate()
    assert comment.to_dict()["post_id"] == 10


def test_e2ee_message_roundtrip_and_third_party_isolation() -> None:
    alice_bundle = generate_e2ee_keypair("AliceSecret!")
    bob_bundle = generate_e2ee_keypair("BobSecret!")
    eve_bundle = generate_e2ee_keypair("EveSecret!")

    alice_priv = unlock_private_key(
        "AliceSecret!",
        alice_bundle["encrypted_private_key_b64"],
        alice_bundle["key_salt_b64"],
        alice_bundle["key_nonce_b64"],
    )
    bob_priv = unlock_private_key(
        "BobSecret!",
        bob_bundle["encrypted_private_key_b64"],
        bob_bundle["key_salt_b64"],
        bob_bundle["key_nonce_b64"],
    )
    eve_priv = unlock_private_key(
        "EveSecret!",
        eve_bundle["encrypted_private_key_b64"],
        eve_bundle["key_salt_b64"],
        eve_bundle["key_nonce_b64"],
    )

    secret_text = "Quarterly audit tokens rotated on LAN node 4."
    msg = Message.create_encrypted(
        sender_id=1,
        recipient_id=2,
        plaintext=secret_text,
        sender_private_key_b64=alice_priv,
        recipient_public_key_b64=bob_bundle["public_key_b64"],
    )

    # Server payload must never contain plaintext
    assert secret_text not in msg.ciphertext_b64

    # Both Bob (recipient) and Alice (sender) can decrypt using peer public key
    assert msg.decrypt(own_private_key_b64=bob_priv, peer_public_key_b64=alice_bundle["public_key_b64"]) == secret_text
    assert msg.decrypt(own_private_key_b64=alice_priv, peer_public_key_b64=bob_bundle["public_key_b64"]) == secret_text

    # Third party (Eve) cannot decrypt
    with pytest.raises(EncryptionError):
        msg.decrypt(own_private_key_b64=eve_priv, peer_public_key_b64=alice_bundle["public_key_b64"])
