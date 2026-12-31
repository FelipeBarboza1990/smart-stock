"""Registro de auditoria: quem fez o quê, quando e em qual registro."""

from sqlalchemy.orm import Session

from app.models import AuditEvent, User


def record(db: Session, user: User | None, action: str, entity: str, entity_id: int | None, details: dict | None):
    """Adiciona o evento na sessão atual: grava junto com a alteração (mesmo commit) ou não grava."""
    db.add(
        AuditEvent(
            user_id=user.id if user else None, action=action, entity=entity, entity_id=entity_id, details=details
        )
    )
