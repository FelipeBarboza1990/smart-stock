"""Login, renovação de token, usuário atual e gestão de usuários (admin)."""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import record
from app.config import get_settings
from app.db import get_db
from app.models import Role, User
from app.schemas import DemoInfo, LoginIn, RefreshIn, TokenPair, UserCreate, UserOut, UserUpdate
from app.security import (
    client_ip,
    create_token,
    current_user,
    hash_password,
    login_limiter,
    require_admin,
    user_from_token,
    verify_password,
)
from app.seed import DEMO_USERS

router = APIRouter(prefix="/api", tags=["autenticação e usuários"])
DEMO_USERNAMES = {u.username for u in DEMO_USERS}


def _tokens(user: User) -> TokenPair:
    return TokenPair(
        access_token=create_token(user, "access"),
        refresh_token=create_token(user, "refresh"),
        expires_in=get_settings().access_token_minutes * 60,
        user=UserOut.model_validate(user),
    )


def _authenticate(db: Session, request: Request, username: str, password: str) -> User:
    key = f"{client_ip(request)}|{username.lower()}"
    if login_limiter.blocked(key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Muitas tentativas. Aguarde alguns minutos.")
    user = db.scalar(select(User).where(User.username == username.lower()))
    if user is None or not user.is_active or not verify_password(password, user.password_hash):
        login_limiter.fail(key)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Usuário ou senha inválidos.")
    login_limiter.reset(key)
    return user


@router.post("/auth/login", response_model=TokenPair, summary="Login (JSON): devolve token de acesso e de renovação")
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    return _tokens(_authenticate(db, request, body.username, body.password))


@router.post("/auth/token", response_model=TokenPair, summary="Login OAuth2 (formulário), usado pelo Swagger")
def token(request: Request, form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    return _tokens(_authenticate(db, request, form.username, form.password))


@router.post("/auth/refresh", response_model=TokenPair, summary="Troca o token de renovação por um novo par")
def refresh(body: RefreshIn, db: Session = Depends(get_db)):
    user = user_from_token(db, body.refresh_token, "refresh")
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sessão expirada. Entre novamente.")
    return _tokens(user)


@router.get("/auth/me", response_model=UserOut, summary="Usuário autenticado")
def me(user: User = Depends(current_user)):
    return user


@router.get("/auth/demo", response_model=DemoInfo, summary="Credenciais de demonstração (só com DEMO_MODE)")
def demo_info():
    settings = get_settings()
    if not settings.demo_mode:
        return DemoInfo(enabled=False)
    return DemoInfo(
        enabled=True,
        password=settings.demo_password,
        users=[{"username": u.username, "role": u.role} for u in DEMO_USERS],
    )


# --- usuários (admin) ---------------------------------------------------------------------------------


@router.get("/users", response_model=list[UserOut], summary="Lista usuários")
def list_users(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return db.scalars(select(User).order_by(User.username)).all()


@router.post("/users", response_model=UserOut, status_code=201, summary="Cria usuário")
def create_user(body: UserCreate, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    username = body.username.lower()
    if db.scalar(select(User.id).where(User.username == username)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Já existe um usuário com esse login.")
    user = User(
        username=username, full_name=body.full_name, role=body.role.value, password_hash=hash_password(body.password)
    )
    db.add(user)
    db.flush()
    record(db, admin, "create", "user", user.id, {"username": username, "perfil": user.role})
    db.commit()
    return user


@router.patch("/users/{user_id}", response_model=UserOut, summary="Altera nome, perfil, situação ou senha")
def update_user(user_id: int, body: UserUpdate, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuário não encontrado.")
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    role_changed = changes.get("role") not in (None, user.role)
    deactivating = changes.get("is_active") is False and user.is_active
    if user.id == admin.id and (deactivating or role_changed):
        raise HTTPException(status.HTTP_409_CONFLICT, "Você não pode desativar nem rebaixar o próprio usuário.")
    if (
        get_settings().demo_mode
        and user.username in DEMO_USERNAMES
        and (deactivating or role_changed or "password" in changes)
    ):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Usuários de demonstração não podem ser desativados, ter o perfil ou a senha alterados.",
        )
    if "full_name" in changes:
        user.full_name = changes["full_name"]
    if "role" in changes:
        user.role = Role(changes["role"]).value
    if "is_active" in changes:
        user.is_active = changes["is_active"]
    if "password" in changes:
        user.password_hash = hash_password(changes["password"])
    if role_changed or deactivating or "password" in changes:
        user.token_version += 1  # derruba as sessões abertas desse usuário
    record(
        db,
        admin,
        "update",
        "user",
        user.id,
        {k: ("***" if k == "password" else str(v)) for k, v in changes.items()},
    )
    db.commit()
    return user
