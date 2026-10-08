"""Custom exceptions and error handlers."""
from typing import Any, Dict, Optional
from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import IntegrityError
from pydantic import ValidationError

from .config import settings


class AppException(Exception):
    """Base application exception."""
    
    def __init__(
        self,
        message: str,
        status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR,
        details: Optional[Dict[str, Any]] = None,
    ):
        self.message = message
        self.status_code = status_code
        self.details = details or {}
        super().__init__(message)


class AuthenticationError(AppException):
    """Authentication failed."""
    def __init__(self, message: str = "Authentication failed", details: Optional[Dict] = None):
        super().__init__(message, status.HTTP_401_UNAUTHORIZED, details)


class AuthorizationError(AppException):
    """Authorization failed."""
    def __init__(self, message: str = "Not authorized", details: Optional[Dict] = None):
        super().__init__(message, status.HTTP_403_FORBIDDEN, details)


class NotFoundError(AppException):
    """Resource not found."""
    def __init__(self, resource: str, resource_id: str, details: Optional[Dict] = None):
        super().__init__(
            f"{resource} not found",
            status.HTTP_404_NOT_FOUND,
            {"resource": resource, "resource_id": resource_id, **(details or {})}
        )


class ValidationError(AppException):
    """Validation error."""
    def __init__(self, message: str, details: Optional[Dict] = None):
        super().__init__(message, status.HTTP_422_UNPROCESSABLE_ENTITY, details)


class ConflictError(AppException):
    """Resource conflict."""
    def __init__(self, message: str, details: Optional[Dict] = None):
        super().__init__(message, status.HTTP_409_CONFLICT, details)


class RateLimitError(AppException):
    """Rate limit exceeded."""
    def __init__(self, message: str = "Rate limit exceeded", retry_after: int = 60):
        super().__init__(
            message,
            status.HTTP_429_TOO_MANY_REQUESTS,
            {"retry_after": retry_after}
        )


class QuotaExceededError(AppException):
    """Usage quota exceeded."""
    def __init__(self, resource: str, limit: int, details: Optional[Dict] = None):
        super().__init__(
            f"{resource} quota exceeded",
            status.HTTP_403_FORBIDDEN,
            {"resource": resource, "limit": limit, **(details or {})}
        )


class ExternalServiceError(AppException):
    """External service unavailable."""
    def __init__(self, service: str, details: Optional[Dict] = None):
        super().__init__(
            f"External service unavailable: {service}",
            status.HTTP_503_SERVICE_UNAVAILABLE,
            {"service": service, **(details or {})}
        )


def register_exception_handlers(app: FastAPI) -> None:
    """Register all exception handlers."""
    
    @app.exception_handler(AppException)
    async def app_exception_handler(request: Request, exc: AppException):
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.__class__.__name__,
                    "message": exc.message,
                    "details": exc.details,
                }
            },
        )
    
    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={
                "error": {
                    "code": "ValidationError",
                    "message": "Request validation failed",
                    "details": exc.errors(),
                }
            },
        )
    
    @app.exception_handler(ValidationError)
    async def pydantic_validation_handler(request: Request, exc: ValidationError):
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={
                "error": {
                    "code": "ValidationError",
                    "message": "Data validation failed",
                    "details": exc.errors(),
                }
            },
        )
    
    @app.exception_handler(IntegrityError)
    async def integrity_error_handler(request: Request, exc: IntegrityError):
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={
                "error": {
                    "code": "ConflictError",
                    "message": "Resource conflict",
                    "details": {"db_error": str(exc.orig) if exc.orig else str(exc)},
                }
            },
        )
    
    @app.exception_handler(Exception)
    async def generic_exception_handler(request: Request, exc: Exception):
        # Log the exception here (in production, use structured logging)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error": {
                    "code": "InternalServerError",
                    "message": "An unexpected error occurred",
                    "details": {"type": type(exc).__name__} if settings.DEBUG else {},
                }
            },
        )