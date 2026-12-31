"""Regras de negócio. Os routers só validam, autorizam e delegam para cá."""


class BusinessRuleError(Exception):
    """Violação de regra de negócio. Vira resposta HTTP com a mensagem para o usuário."""

    def __init__(self, message: str, status_code: int = 409):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class NotFoundError(BusinessRuleError):
    def __init__(self, message: str):
        super().__init__(message, status_code=404)
