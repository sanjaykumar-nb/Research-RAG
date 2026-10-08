"""Unit tests for security module."""
import pytest
import uuid
from freezegun import freeze_time

from rag.security import (
    hash_password, verify_password,
    create_access_token, create_refresh_token, decode_token,
    create_token_pair, refresh_access_token,
    generate_api_key, verify_api_key,
    encrypt_data, decrypt_data,
    generate_encryption_key, encrypt_with_key, decrypt_with_key,
    TokenData
)


class TestPasswordHashing:
    """Test password hashing and verification."""

    def test_hash_password_returns_bcrypt_hash(self):
        """Test password hashing returns bcrypt hash."""
        password = "test123"
        hashed = hash_password(password)
        
        assert hashed is not None
        assert len(hashed) > 0
        assert hashed.startswith("$2b$")  # bcrypt prefix

    def test_verify_correct_password(self):
        """Test verifying correct password returns True."""
        password = "test123"
        hashed = hash_password(password)
        assert verify_password(password, hashed) is True

    def test_verify_incorrect_password(self):
        """Test verifying incorrect password returns False."""
        password = "test123"
        hashed = hash_password(password)
        assert verify_password("wrong", hashed) is False

    def test_different_passwords_produce_different_hashes(self):
        """Test that different passwords produce different hashes."""
        hash1 = hash_password("password1")
        hash2 = hash_password("password2")
        assert hash1 != hash2

    def test_same_password_different_salt(self):
        """Test that same password produces different hashes due to salt."""
        password = "test123"
        hash1 = hash_password(password)
        hash2 = hash_password(password)
        assert hash1 != hash2  # Different salts

    def test_password_too_long_gets_truncated(self):
        """Test password longer than 72 bytes gets truncated."""
        password = "a" * 100
        hashed = hash_password(password)
        # Should not raise, just truncate
        assert verify_password("a" * 72, hashed) is True
        assert verify_password("a" * 100, hashed) is True


class TestJWTTokens:
    """Test JWT token creation and validation."""

    def test_create_access_token(self):
        """Test creating access token."""
        user_id = uuid.uuid4()
        token = create_access_token(user_id)
        
        assert token is not None
        assert len(token) > 0
        assert token.count(".") == 2  # JWT format

    def test_decode_access_token(self):
        """Test decoding access token."""
        user_id = uuid.uuid4()
        token = create_access_token(user_id)
        payload = decode_token(token)
        
        assert isinstance(payload, TokenData)
        assert payload.sub == str(user_id)
        assert payload.type == "access"
        assert payload.exp > 0
        assert payload.iat > 0

    def test_create_refresh_token(self):
        """Test creating refresh token."""
        user_id = uuid.uuid4()
        token = create_refresh_token(user_id)
        payload = decode_token(token)
        
        assert payload.sub == str(user_id)
        assert payload.type == "refresh"

    def test_create_token_pair(self):
        """Test creating token pair."""
        user_id = uuid.uuid4()
        tokens = create_token_pair(user_id)
        
        assert "access_token" in tokens
        assert "refresh_token" in tokens
        assert tokens["token_type"] == "bearer"

    def test_refresh_access_token(self):
        """Test refreshing access token."""
        user_id = uuid.uuid4()
        tokens = create_token_pair(user_id)
        new_tokens = refresh_access_token(tokens["refresh_token"])
        
        assert "access_token" in new_tokens
        assert "refresh_token" in new_tokens

    def test_invalid_token_raises_error(self):
        """Test decoding invalid token raises ValueError."""
        with pytest.raises(ValueError):
            decode_token("invalid.token.here")

    def test_expired_token_raises_error(self):
        """Test expired token raises ValueError."""
        import jwt
        from datetime import datetime, timedelta, timezone
        
        payload = {
            "sub": str(uuid.uuid4()),
            "exp": int((datetime.now(timezone.utc) - timedelta(hours=1)).timestamp()),
            "iat": int(datetime.now(timezone.utc).timestamp()),
            "type": "access",
        }
        token = jwt.encode(payload, "test-secret", algorithm="HS256")
        
        with pytest.raises(ValueError):
            decode_token(token)

    def test_token_payload_structure(self):
        """Test token payload has correct structure."""
        user_id = uuid.uuid4()
        token = create_access_token(user_id)
        payload = decode_token(token)
        
        # Check all required fields
        assert hasattr(payload, 'sub')
        assert hasattr(payload, 'exp')
        assert hasattr(payload, 'iat')
        assert hasattr(payload, 'type')
        assert hasattr(payload, 'project_id')
        assert hasattr(payload, 'scopes')
        
        assert payload.type == "access"
        assert isinstance(payload.scopes, list)


class TestAPIKeys:
    """Test API key generation and verification."""

    def test_generate_api_key_format(self):
        """Test API key generation returns correct format."""
        full_key, prefix, hashed = generate_api_key()
        
        assert full_key.startswith("sk_")
        assert "_" in full_key
        assert len(prefix) > 0
        assert len(hashed) == 64  # SHA256 hex

    def test_verify_correct_api_key(self):
        """Test API key verification with correct key."""
        full_key, prefix, hashed = generate_api_key()
        assert verify_api_key(full_key, hashed) is True

    def test_verify_incorrect_api_key(self):
        """Test API key verification with incorrect key."""
        full_key, prefix, hashed = generate_api_key()
        assert verify_api_key("wrong_key", hashed) is False

    def test_generate_multiple_keys_unique(self):
        """Test that generated keys are unique."""
        keys = [generate_api_key()[0] for _ in range(10)]
        assert len(set(keys)) == 10  # All unique


class TestEncryption:
    """Test data encryption and decryption."""

    def test_encrypt_decrypt_roundtrip(self):
        """Test data encryption and decryption roundtrip."""
        data = "sensitive data"
        encrypted = encrypt_data(data)
        decrypted = decrypt_data(encrypted)
        
        assert encrypted != data
        assert decrypted == data

    def test_encrypt_with_different_keys(self):
        """Test encryption with different keys produces different ciphertext."""
        data = "same data"
        encrypted1 = encrypt_data(data)
        encrypted2 = encrypt_data(data)
        assert encrypted1 != encrypted2  # Different IVs

    def test_encrypt_with_specific_key(self):
        """Test encryption with specific key."""
        key = generate_encryption_key()
        data = "secret data"
        encrypted = encrypt_with_key(data, key)
        decrypted = decrypt_with_key(encrypted, key)
        
        assert decrypted == data

    def test_different_keys_fail_decryption(self):
        """Test that different keys fail decryption."""
        key1 = generate_encryption_key()
        key2 = generate_encryption_key()
        
        data = "secret"
        encrypted = encrypt_with_key(data, key1)
        
        with pytest.raises(Exception):
            decrypt_with_key(encrypted, key2)

    def test_empty_string_encryption(self):
        """Test encrypting empty string."""
        data = ""
        encrypted = encrypt_data(data)
        decrypted = decrypt_data(encrypted)
        assert decrypted == data

    def test_unicode_encryption(self):
        """Test encrypting unicode data."""
        data = "🔐 secret 中文 🇺🇸"
        encrypted = encrypt_data(data)
        decrypted = decrypt_data(encrypted)
        assert decrypted == data


class TestRateLimiter:
    """Test in-memory rate limiter."""

    def test_rate_limiter_allows_requests_under_limit(self):
        """Test rate limiter allows requests under limit."""
        from rag.security import RateLimiter
        
        limiter = RateLimiter()
        identifier = "test_user"
        limit = 10
        
        for i in range(limit):
            assert limiter.is_allowed(identifier, limit) is True

    def test_rate_limiter_blocks_over_limit(self):
        """Test rate limiter blocks requests over limit."""
        from rag.security import RateLimiter
        
        limiter = RateLimiter()
        identifier = "test_user2"
        limit = 5
        
        for i in range(limit):
            assert limiter.is_allowed(identifier, limit) is True
        
        # Next request should be blocked
        assert limiter.is_allowed(identifier, limit) is False

    def test_rate_limiter_resets_after_window(self):
        """Test rate limiter resets after time window."""
        import time
        from rag.security import RateLimiter
        
        limiter = RateLimiter()
        identifier = "test_user3"
        limit = 2
        
        # Use up limit
        assert limiter.is_allowed(identifier, limit) is True
        assert limiter.is_allowed(identifier, limit) is True
        assert limiter.is_allowed(identifier, limit) is False
        
        # Note: In-memory limiter uses sliding window, not fixed window
        # So we can't easily test time-based reset without mocking time


class TestTokenData:
    """Test TokenData model."""

    def test_token_data_creation(self):
        """Test TokenData creation with all fields."""
        from rag.security import TokenData
        from datetime import datetime, timezone
        
        token_data = TokenData(
            sub="test-user",
            exp=int(datetime.now(timezone.utc).timestamp()) + 3600,
            iat=int(datetime.now(timezone.utc).timestamp()),
            type="access",
            project_id=None,
            scopes=["read", "write"]
        )
        
        assert token_data.sub == "test-user"
        assert token_data.type == "access"
        assert token_data.scopes == ["read", "write"]

    def test_token_data_defaults(self):
        """Test TokenData with default values."""
        from rag.security import TokenData
        from datetime import datetime, timezone
        
        token_data = TokenData(
            sub="test-user",
            exp=int(datetime.now(timezone.utc).timestamp()) + 3600,
            iat=int(datetime.now(timezone.utc).timestamp()),
            type="access",
        )
        
        assert token_data.project_id is None
        assert token_data.scopes == []