"""Autenticação e proteções básicas.

- Senhas com bcrypt.
- JWT HS256 enviado no cabeçalho `Authorization: Bearer` (o front-end fica em outro domínio, sem cookies).
- Dois tokens: acesso (curto) e renovação (longo). Os dois carregam `ver`, a versão de token do usuário:
  trocar senha, perfil ou desativar o usuário invalida tudo o que já foi emitido.
- Limite de tentativas de login por IP e usuário.
"""

import time
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta
from threading import Lock
from typing import Literal

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import Role, User

ALGORITHM = "HS256"
TokenType = Literal["access", "refresh"]


def hash_password(password: str, rounds: int = 12) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=rounds)).decode()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:
        return False


def create_token(user: User, token_type: TokenType) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    lifetime = (
        timedelta(minutes=settings.access_token_minutes)
        if token_type == "access"  # noqa: S105
        else timedelta(days=settings.refresh_token_days)
    )
    payload = {
        "sub": str(user.id),
        "role": user.role,
        "ver": user.token_version,
        "typ": token_type,
        "iat": now,
        "exp": now + lifetime,
    }
    return jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)


def user_from_token(db: Session, token: str, token_type: TokenType) -> User | None:
    try:
        payload = jwt.decode(token, get_settings().secret_key, algorithms=[ALGORITHM])
        user_id = int(payload["sub"])
        version = int(payload["ver"])
        if payload["typ"] != token_type:
            return None
    except (jwt.InvalidTokenError, KeyError, ValueError, TypeError):
        return None
    user = db.get(User, user_id)
    if user is None or not user.is_active or user.token_version != version:
        return None
    return user


class LoginRateLimiter:
    """Janela deslizante em memória. Com várias instâncias, trocar por Redis."""

    def __init__(self, max_attempts: int, window_seconds: int = 300):
        self.max_attempts = max_attempts
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def _prune(self, key: str, now: float) -> deque[float]:
        hits = self._hits[key]
        while hits and now - hits[0] > self.window:
            hits.popleft()
        return hits

    def blocked(self, key: str) -> bool:
        with self._lock:
            return len(self._prune(key, time.monotonic())) >= self.max_attempts

    def fail(self, key: str) -> None:
        with self._lock:
            now = time.monotonic()
            self._prune(key, now).append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)


login_limiter = LoginRateLimiter(get_settings().login_max_attempts)

_bearer = HTTPBearer(auto_error=False, description="Token de acesso obtido em /api/auth/login")


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer), db: Session = Depends(get_db)
) -> User:
    user = user_from_token(db, credentials.credentials, "access") if credentials else None
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Não autenticado ou sessão expirada.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def require_admin(user: User = Depends(current_user)) -> User:
    if user.role != Role.ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Apenas administradores.")
    return user


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "desconhecido"
