class AppError(Exception):
    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


class NotFoundError(AppError):
    pass


class ConflictError(AppError):
    pass


class BusinessRuleError(AppError):
    pass


class ForbiddenError(AppError):
    pass


class UnauthorizedError(AppError):
    pass


class ExternalServiceError(AppError):
    pass


class DatabaseError(AppError):
    pass


class ServiceUnavailableError(ExternalServiceError):
    pass


class RateLimitError(ExternalServiceError):
    pass


class GatewayTimeoutError(ExternalServiceError):
    pass


class BadGatewayError(ExternalServiceError):
    pass


class StorageError(ExternalServiceError):
    pass


class MailerError(ExternalServiceError):
    pass
