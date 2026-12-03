import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings

_cipher = Fernet(base64.urlsafe_b64encode(hashlib.sha256(settings.secret_key.encode()).digest()))


def encrypt(value: str | None) -> str | None:
    if value is None:
        return None
    return _cipher.encrypt(value.encode()).decode()


def decrypt(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        return _cipher.decrypt(value.encode()).decode()
    except InvalidToken:
        return value
