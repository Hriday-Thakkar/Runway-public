"""Random secrets and the hashes stored for them.

Session cookies and device tokens are long random strings, so a plain SHA-256 is enough: there is
nothing to guess. Passwords are different and use argon2 (`passwords.py`).
"""

from __future__ import annotations

import hashlib
import re
import secrets

DEVICE_TOKEN_PREFIX = "rwd_"


def new_secret() -> str:
    """256 random bits as URL-safe text (43 characters)."""
    return secrets.token_urlsafe(32)


def hash_secret(secret: str) -> str:
    """What `sessions.token_hash` and `devices.token_hash` hold (64 hex characters)."""
    return hashlib.sha256(secret.encode()).hexdigest()


# Invite codes are typed by a parent, advisor or tutor, so they are short and avoid look-alikes
# (no 0/O, no 1/I/L). 10 characters from 31 is about 50 bits: with the per-address rate limit on
# accepting (20 tries in 15 minutes) and the 7-day expiry, guessing one is not a real attack.
INVITE_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
INVITE_CODE_LENGTH = 10
_CODE_NOISE = re.compile(r"[\s\-]")


def new_invite_code() -> str:
    """A fresh code, without the dash (`format_invite_code` adds it for people)."""
    return "".join(secrets.choice(INVITE_CODE_ALPHABET) for _ in range(INVITE_CODE_LENGTH))


def format_invite_code(code: str) -> str:
    return f"{code[:5]}-{code[5:]}"


def normalize_invite_code(text: str) -> str | None:
    """The typed code as stored: upper case, no spaces or dash. None if it cannot be a code."""
    code = _CODE_NOISE.sub("", text).upper()
    if len(code) != INVITE_CODE_LENGTH or any(c not in INVITE_CODE_ALPHABET for c in code):
        return None
    return code


def new_device_token() -> str:
    """For pairing: show it once and store only `hash_secret(token)`."""
    return DEVICE_TOKEN_PREFIX + new_secret()
