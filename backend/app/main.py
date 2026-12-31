"""Aplicação FastAPI: rotas, CORS, cabeçalhos de segurança, tratamento de erros e inicialização."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.config import get_settings
from app.db import Base, SessionLocal, engine
from app.routers import auth, catalog, insights, purchase_orders, stock
from app.services import BusinessRuleError

log = logging.getLogger("app")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
}
# O Swagger UI carrega JS/CSS do jsDelivr.
DOCS_CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; img-src 'self' data: https://fastapi.tiangolo.com; "
    "connect-src 'self'; frame-ancestors 'none'"
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    if settings.using_dev_secret:
        log.warning("SECRET_KEY de desenvolvimento em uso. Defina SECRET_KEY antes de publicar.")
    if settings.demo_mode:
        # Demonstração: garante as tabelas e carrega dados fictícios se o banco estiver vazio.
        # Fora da demo, a estrutura vem só das migrações (alembic upgrade head).
        from app.seed import seed

        Base.metadata.create_all(engine)
        with SessionLocal() as db:
            if seed(db, settings.demo_password):
                log.info("Dados de demonstração carregados.")
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Smart Stock API",
        version="1.0.0",
        description=(
            "Gestão de estoque com razão de movimentos, custo médio, pedidos de compra e reposição inteligente "
            "(previsão de demanda, estoque de segurança e ponto de pedido). Dados de demonstração fictícios."
        ),
        lifespan=lifespan,
    )

    # Autenticação por cabeçalho Bearer, sem cookies: allow_credentials fica desligado.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
        expose_headers=["Content-Disposition"],
        max_age=600,
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        if request.url.path in ("/docs", "/redoc"):
            response.headers["Content-Security-Policy"] = DOCS_CSP
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        if request.headers.get("x-forwarded-proto") == "https":
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        return response

    @app.exception_handler(BusinessRuleError)
    async def business_rule(_: Request, exc: BusinessRuleError):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})

    @app.exception_handler(IntegrityError)
    async def integrity_error(_: Request, exc: IntegrityError):
        log.info("Conflito de integridade: %s", exc.orig)
        return JSONResponse(status_code=409, content={"detail": "Operação viola uma regra de integridade dos dados."})

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        log.exception("Erro não tratado em %s %s", request.method, request.url.path)
        return JSONResponse(status_code=500, content={"detail": "Erro interno. Tente novamente em instantes."})

    @app.get("/health", tags=["infra"], summary="Verificação de saúde (usada pelo Render e pelo front-end)")
    def health():
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        return {"status": "ok", "demo": settings.demo_mode}

    @app.get("/", include_in_schema=False)
    def root():
        return RedirectResponse("/docs")

    for module in (auth, catalog, stock, purchase_orders, insights):
        app.include_router(module.router)
    return app


app = create_app()
