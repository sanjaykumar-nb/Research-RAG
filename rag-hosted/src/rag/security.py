"""Security utilities: JWT, password hashing, API keys, rate limiting, and auth dependencies."""
import base64
import hashlib
import hmac
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any, List

from jose import jwt, JWTError
import bcrypt as bcrypt_lib
from pydantic import BaseModel
from fastapi import Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import settings
from .database import get_db
from .models.orm_models import User, APIKey, Project, ProjectMember
from .exceptions import AuthenticationError, AuthorizationError


class TokenData(BaseModel):
    """JWT token payload."""
    sub: str  # user_id
    project_id: Optional[str] = None
    scopes: List[str] = []
    exp: int
    iat: int
    type: str = "access"  # access or refresh


# ═══════════════════════════════════════════════════════════════════════════
# Passwords
# ═══════════════════════════════════════════════════════════════════════════

def hash_password(password: str) -> str:
    """Hash a password using bcrypt."""
    # Ensure password is within bcrypt's 72-byte limit
    if len(password) > 72:
        password = password[:72]
    salt = bcrypt_lib.gensalt(rounds=settings.PASSWORD_HASH_ROUNDS)
    return bcrypt_lib.hashpw(password.encode('utf-8'), salt).decode('utf-8')


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a password against its hash."""
    if len(plain_password) > 72:
        plain_password = plain_password[:72]
    return bcrypt_lib.checkpw(
        plain_password.encode('utf-8'),
        hashed_password.encode('utf-8')
    )


# ═══════════════════════════════════════════════════════════════════════════
# API keys
# ═══════════════════════════════════════════════════════════════════════════

def generate_api_key() -> tuple[str, str, str]:
    """
    Generate a new API key.
    Returns: (full_key, prefix, hashed_key)
    """
    random_part = secrets.token_urlsafe(32)
    prefix = f"{settings.API_KEY_PREFIX}{secrets.token_urlsafe(4)}"
    full_key = f"{prefix}_{random_part}"
    hashed = hashlib.sha256(full_key.encode()).hexdigest()
    return full_key, prefix, hashed


def verify_api_key(plain_key: str, hashed_key: str) -> bool:
    """Verify an API key against its hash using a constant-time comparison."""
    candidate = hashlib.sha256(plain_key.encode()).hexdigest()
    return hmac.compare_digest(candidate, hashed_key)


# ═══════════════════════════════════════════════════════════════════════════
# JWTs
# ═══════════════════════════════════════════════════════════════════════════

def create_access_token(
    user_id: uuid.UUID,
    project_id: Optional[uuid.UUID] = None,
    scopes: Optional[List[str]] = None,
    expires_delta: Optional[timedelta] = None,
) -> str:
    """Create a JWT access token."""
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(
            minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES
        )

    payload = {
        "sub": str(user_id),
        "project_id": str(project_id) if project_id else None,
        "scopes": scopes or [],
        "exp": int(expire.timestamp()),
        "iat": int(time.time()),
        "type": "access",
    }

    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def create_refresh_token(user_id: uuid.UUID) -> str:
    """Create a JWT refresh token."""
    expire = datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)

    payload = {
        "sub": str(user_id),
        "exp": int(expire.timestamp()),
        "iat": int(time.time()),
        "type": "refresh",
    }

    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def decode_token(token: str) -> TokenData:
    """Decode and validate a JWT token."""
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET,
            algorithms=[settings.JWT_ALGORITHM],
        )
        return TokenData(**payload)
    except JWTError as e:
        raise ValueError(f"Invalid token: {e}")


def create_token_pair(
    user_id: uuid.UUID,
    project_id: Optional[uuid.UUID] = None,
    scopes: Optional[List[str]] = None,
) -> Dict[str, str]:
    """Create both access and refresh tokens."""
    return {
        "access_token": create_access_token(user_id, project_id, scopes),
        "refresh_token": create_refresh_token(user_id),
        "token_type": "bearer",
    }


# ═══════════════════════════════════════════════════════════════════════════
# Encryption (per-document keys, at-rest secrets)
# ═══════════════════════════════════════════════════════════════════════════

def get_fernet() -> Fernet:
    """Get Fernet cipher derived from settings.ENCRYPTION_KEY."""
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b"rag-platform-salt",  # In production, use per-tenant salt
        iterations=100000,
    )
    key = base64.urlsafe_b64encode(kdf.derive(settings.ENCRYPTION_KEY.encode()))
    return Fernet(key)


def encrypt_data(data: str) -> str:
    """Encrypt sensitive data."""
    return get_fernet().encrypt(data.encode()).decode()


def decrypt_data(encrypted: str) -> str:
    """Decrypt sensitive data."""
    return get_fernet().decrypt(encrypted.encode()).decode()


def generate_encryption_key() -> str:
    """Generate a new encryption key for per-document encryption."""
    return Fernet.generate_key().decode()


def encrypt_with_key(data: bytes, key: str) -> bytes:
    """Encrypt bytes with a specific key."""
    f = Fernet(key.encode() if isinstance(key, str) else key)
    return f.encrypt(data)


def decrypt_with_key(encrypted: bytes, key: str) -> bytes:
    """Decrypt bytes with a specific key."""
    f = Fernet(key.encode() if isinstance(key, str) else key)
    return f.decrypt(encrypted)


# ═══════════════════════════════════════════════════════════════════════════
# Rate limiting — Redis-backed, fails open to an in-memory per-process
# counter if Redis is unreachable so a cache outage never takes down the API.
# ═══════════════════════════════════════════════════════════════════════════

class RateLimiter:
    """Fixed-window rate limiter backed by Redis, with an in-memory fallback."""

    def __init__(self):
        self._local: Dict[str, List[float]] = {}

    async def is_allowed(self, key: str, limit: int, window: int = 60) -> bool:
        """Check if a request is allowed, consuming one unit of quota if so."""
        redis_client = self._redis_client()
        if redis_client is not None:
            try:
                redis_key = f"rag:ratelimit:{key}"
                count = await redis_client.incr(redis_key)
                if count == 1:
                    await redis_client.expire(redis_key, window)
                return count <= limit
            except Exception:
                pass  # Redis hiccup - fall through to the local fallback
        return self._is_allowed_local(key, limit, window)

    async def get_remaining(self, key: str, limit: int, window: int = 60) -> int:
        """Get remaining requests in the current window."""
        redis_client = self._redis_client()
        if redis_client is not None:
            try:
                redis_key = f"rag:ratelimit:{key}"
                count = await redis_client.get(redis_key)
                return max(0, limit - (int(count) if count else 0))
            except Exception:
                pass
        now = time.time()
        bucket = self._local.get(key, [])
        current = len([t for t in bucket if now - t < window])
        return max(0, limit - current)

    def _is_allowed_local(self, key: str, limit: int, window: int) -> bool:
        now = time.time()
        bucket = self._local.setdefault(key, [])
        bucket[:] = [t for t in bucket if now - t < window]
        if len(bucket) >= limit:
            return False
        bucket.append(now)
        return True

    @staticmethod
    def _redis_client():
        # Imported lazily to avoid a security.py <-> cache.py import cycle at
        # module load time.
        from .services.cache import cache_manager
        if cache_manager._connected and cache_manager._redis:
            return cache_manager._redis
        return None


# Global rate limiter instance
rate_limiter = RateLimiter()


# ═══════════════════════════════════════════════════════════════════════════
# Auth dependencies — the single canonical get_current_user/get_current_project
# used by every route module (documents, query, admin, and main.py's own
# endpoints all import from here rather than each keeping their own copy).
# ═══════════════════════════════════════════════════════════════════════════

security = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Get current authenticated user from a JWT access token or an API key."""
    if not credentials:
        raise AuthenticationError("Missing authentication credentials")

    token = credentials.credentials

    if token.startswith(settings.API_KEY_PREFIX):
        parts = token.split("_")
        if len(parts) < 3:
            raise AuthenticationError("Invalid API key")
        prefix = f"{parts[0]}_{parts[1]}"

        result = await db.execute(
            select(APIKey).where(APIKey.key_prefix == prefix, APIKey.is_active == True)
        )
        api_key = result.scalar_one_or_none()

        if not api_key or not verify_api_key(token, api_key.hashed_key):
            raise AuthenticationError("Invalid API key")

        if api_key.expires_at and api_key.expires_at < datetime.now(timezone.utc):
            raise AuthenticationError("API key has expired")

        api_key.last_used_at = datetime.now(timezone.utc)
        await db.commit()

        result = await db.execute(select(User).where(User.id == api_key.user_id, User.is_active == True))
        user = result.scalar_one_or_none()
        if not user:
            raise AuthenticationError("User not found")
        return user

    try:
        payload = decode_token(token)
        if payload.type != "access":
            raise AuthenticationError("Invalid token type")

        user_id = uuid.UUID(payload.sub)
        result = await db.execute(select(User).where(User.id == user_id, User.is_active == True))
        user = result.scalar_one_or_none()
        if not user:
            raise AuthenticationError("User not found")
        return user
    except AuthenticationError:
        raise
    except Exception:
        raise AuthenticationError("Invalid token")


async def get_current_project(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> uuid.UUID:
    """Verify the current user has access to the given project."""
    result = await db.execute(
        select(Project).where(Project.id == project_id, Project.owner_id == current_user.id)
    )
    if result.scalar_one_or_none():
        return project_id

    result = await db.execute(
        select(ProjectMember).where(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == current_user.id
        )
    )
    if not result.scalar_one_or_none():
        raise AuthorizationError("Not a member of this project")

    return project_id
