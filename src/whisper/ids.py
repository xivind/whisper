import secrets

from whisper.errors import InvalidId

ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"
ID_LENGTH = 6
MIN_PREFIX = 3


def new_id() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(ID_LENGTH))


def normalize_ref(ref: str) -> str:
    ref = ref.strip().lower()
    if ref.startswith("#"):
        ref = ref[1:]
    return ref


def check_ref(ref: str) -> str:
    normalized = normalize_ref(ref)
    if not MIN_PREFIX <= len(normalized) <= ID_LENGTH:
        raise InvalidId()
    if any(ch not in ALPHABET for ch in normalized):
        raise InvalidId()
    return normalized
