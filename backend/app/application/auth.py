import secrets
import threading
import time
from collections.abc import Callable

from app.domain.auth import hash_password, verify_password
from app.domain.entities import StoredUser
from app.domain.ports.users import UserRepository

# Hash falso calculado una vez: verificar contra él cuesta lo mismo que contra un usuario real.
_DUMMY_HASH = hash_password(secrets.token_hex(16))

MAX_FAILURES = 5
LOCK_WINDOW_SECONDS = 15 * 60


class LoginThrottle:
    """Bloquea una clave (IP y email) tras demasiados intentos fallidos (en memoria)."""

    def __init__(
        self,
        max_failures: int = MAX_FAILURES,
        window_seconds: float = LOCK_WINDOW_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._max = max_failures
        self._window = window_seconds
        self._clock = clock
        self._failures: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, key: str) -> list[float]:
        now = self._clock()
        return [at for at in self._failures.get(key, []) if now - at < self._window]

    def is_locked(self, email: str) -> bool:
        return len(self._recent(email.strip().lower())) >= self._max

    def record_failure(self, email: str) -> None:
        key = email.strip().lower()
        with self._lock:
            # Olvida las claves caducadas: probar correos al azar no debe llenar la memoria.
            alive = {k: recent for k in self._failures if (recent := self._recent(k))}
            alive[key] = [*alive.get(key, []), self._clock()]
            self._failures = alive

    def reset(self, email: str) -> None:
        with self._lock:
            self._failures.pop(email.strip().lower(), None)


def ensure_owner(
    users: UserRepository, email: str | None, password: str | None
) -> StoredUser | None:
    """Crea o actualiza la cuenta del dueño. Sin credenciales configuradas no crea nada."""
    if not email or not password:
        return None
    existing = users.get_by_email(email)
    if (
        existing is not None
        and users.count() == 1
        and verify_password(password, existing.password_hash)
    ):
        return existing
    return users.set_owner(email, hash_password(password))


def is_configured_owner(email: str, owner_email: str | None) -> bool:
    """Solo vale la cuenta que coincide con OWNER_EMAIL; si se quita la variable, nadie entra."""
    return bool(owner_email) and email.strip().lower() == (owner_email or "").strip().lower()


def authenticate(users: UserRepository, email: str, password: str) -> StoredUser | None:
    user = users.get_by_email(email)
    if user is None:
        # Gasta el mismo tiempo que una clave errónea para no revelar si el email existe.
        verify_password(password, _DUMMY_HASH)
        return None
    return user if verify_password(password, user.password_hash) else None
