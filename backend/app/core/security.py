import hashlib
import secrets
import time
import uuid
from datetime import datetime, timezone
from typing import Optional

import jwt
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.models.system import RevokedToken


def hash_password(password: str) -> tuple[str, str]:
    """Hash a password using PBKDF2-HMAC-SHA256 with a unique 16-byte random salt."""
    salt = secrets.token_hex(16)
    key = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        100_000,
    )
    return key.hex(), salt


def verify_password(stored_hash: str, salt: str, password_attempt: str) -> bool:
    """Verify a password against stored hash and salt using constant-time comparison."""
    attempt_key = hashlib.pbkdf2_hmac(
        "sha256",
        password_attempt.encode("utf-8"),
        salt.encode("utf-8"),
        100_000,
    )
    return secrets.compare_digest(stored_hash, attempt_key.hex())


def create_access_token(
    user_id: int,
    email: str,
    role: str,
    name: str,
    expires_seconds: Optional[int] = None,
) -> str:
    """Generate a signed HS256 JWT access token with unique jti for revocation."""
    now = int(time.time())
    ttl = expires_seconds if expires_seconds is not None else settings.ACCESS_TOKEN_EXPIRE_SECONDS
    payload = {
        "jti": uuid.uuid4().hex,
        "sub": str(user_id),
        "user_id": user_id,
        "email": email,
        "role": role,
        "name": name,
        "iat": now,
        "exp": now + ttl,
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str, db: Optional[Session] = None) -> Optional[dict]:
    """Validate JWT signature, expiration, and optional revocation status."""
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
        )
    except jwt.PyJWTError:
        return None

    jti = payload.get("jti")
    if db is not None and jti:
        revoked = db.query(RevokedToken).filter(RevokedToken.jti == jti).first()
        if revoked is not None:
            return None

    return payload


def revoke_token(token: str, db: Session) -> bool:
    """Persist token JTI in revoked_tokens so logout invalidates the token."""
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
            options={"verify_exp": False},
        )
    except jwt.PyJWTError:
        return False

    jti = payload.get("jti")
    if not jti:
        return False

    existing = db.query(RevokedToken).filter(RevokedToken.jti == jti).first()
    if not existing:
        exp_ts = payload.get("exp")
        expires_at = (
            datetime.fromtimestamp(exp_ts, tz=timezone.utc).replace(tzinfo=None)
            if exp_ts
            else None
        )
        db.add(
            RevokedToken(
                jti=jti,
                user_id=payload.get("user_id"),
                expires_at=expires_at,
            )
        )
        db.commit()
    return True
