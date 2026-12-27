"""Hash & verify password with Argon2id (argon2-cffi)."""
from threading import BoundedSemaphore

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import settings

_ph = PasswordHasher()
# Each Argon2 run needs about 64 MB, so hashing and verifying share one process-wide limit.
# These functions run in worker threads, hence a threading semaphore, not an asyncio one.
_argon2_slots = BoundedSemaphore(settings.MAX_CONCURRENT_PASSWORD_HASHES)


def hash_password(password: str) -> str:
    """Hash a password to store in users.password_hash."""
    with _argon2_slots:
        return _ph.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify password against hash; catches mismatch/verification errors safely."""
    try:
        with _argon2_slots:
            return _ph.verify(hashed_password, plain_password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(hashed_password: str) -> bool:
    """Check if the hash was created with older/weaker Argon2 parameters."""
    return _ph.check_needs_rehash(hashed_password)
