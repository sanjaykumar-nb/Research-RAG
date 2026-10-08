"""Structured logging with correlation IDs and JSON output."""
import json
import logging
import sys
import uuid
from datetime import datetime
from typing import Any, Dict, Optional
from contextvars import ContextVar
from functools import wraps

from ..config import settings


# Context variables for correlation IDs
request_id_var: ContextVar[Optional[str]] = ContextVar("request_id", default=None)
user_id_var: ContextVar[Optional[str]] = ContextVar("user_id", default=None)
project_id_var: ContextVar[Optional[str]] = ContextVar("project_id", default=None)


class JSONFormatter(logging.Formatter):
    """JSON log formatter with correlation IDs."""
    
    def format(self, record: logging.LogRecord) -> str:
        log_data = {
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "function": record.funcName,
            "line": record.lineno,
        }
        
        # Add correlation IDs
        request_id = request_id_var.get()
        if request_id:
            log_data["request_id"] = request_id
        
        user_id = user_id_var.get()
        if user_id:
            log_data["user_id"] = user_id
        
        project_id = project_id_var.get()
        if project_id:
            log_data["project_id"] = project_id
        
        # Add extra fields
        for key, value in record.__dict__.items():
            if key not in {
                "name", "msg", "args", "created", "filename", "funcName",
                "levelname", "levelno", "lineno", "module", "msecs",
                "message", "msg", "pathname", "process", "processName",
                "relativeCreated", "thread", "threadName", "exc_info",
                "exc_text", "stack_info"
            }:
                log_data[key] = value
        
        # Add exception info
        if record.exc_info:
            log_data["exception"] = self.formatException(record.exc_info)
        
        return json.dumps(log_data, default=str)


class StructuredLogger:
    """Structured logger with context support."""
    
    def __init__(self, name: str):
        self.logger = logging.getLogger(name)
        # Don't add handler - use root logger's handler
        self.logger.setLevel(getattr(logging, settings.LOG_LEVEL.upper()))
    
    def _log(self, level: int, message: str, **kwargs):
        extra = {"extra_fields": kwargs} if kwargs else {}
        self.logger.log(level, message, extra=extra)
    
    def debug(self, message: str, **kwargs):
        self._log(logging.DEBUG, message, **kwargs)
    
    def info(self, message: str, **kwargs):
        self._log(logging.INFO, message, **kwargs)
    
    def warning(self, message: str, **kwargs):
        self._log(logging.WARNING, message, **kwargs)
    
    def error(self, message: str, **kwargs):
        self._log(logging.ERROR, message, **kwargs)
    
    def critical(self, message: str, **kwargs):
        self._log(logging.CRITICAL, message, **kwargs)
    
    def exception(self, message: str, **kwargs):
        self._log(logging.ERROR, message, **kwargs)


def get_logger(name: str) -> StructuredLogger:
    """Get a structured logger instance."""
    return StructuredLogger(name)


def set_request_context(request_id: str = None, user_id: str = None, project_id: str = None):
    """Set correlation IDs for current context."""
    if request_id:
        request_id_var.set(request_id)
    if user_id:
        user_id_var.set(user_id)
    if project_id:
        project_id_var.set(project_id)


def clear_request_context():
    """Clear correlation IDs."""
    request_id_var.set(None)
    user_id_var.set(None)
    project_id_var.set(None)


def log_request(
    method: str,
    path: str,
    request_id: str = None,
    user_id: str = None,
    project_id: str = None,
    **kwargs
):
    """Log request start."""
    logger = get_logger("rag.request")
    logger.info(
        "Request started",
        method=method,
        path=path,
        request_id=request_id,
        user_id=user_id,
        project_id=project_id,
        **kwargs
    )


def log_response(
    method: str,
    path: str,
    status_code: int,
    duration_ms: float,
    request_id: str = None,
    user_id: str = None,
    project_id: str = None,
    **kwargs
):
    """Log request completion."""
    logger = get_logger("rag.request")
    logger.info(
        "Request completed",
        method=method,
        path=path,
        status_code=status_code,
        duration_ms=duration_ms,
        request_id=request_id,
        user_id=user_id,
        project_id=project_id,
        **kwargs
    )


def log_error(
    error: Exception,
    request_id: str = None,
    user_id: str = None,
    project_id: str = None,
    **kwargs
):
    """Log error with context."""
    logger = get_logger("rag.error")
    logger.error(
        f"Error: {type(error).__name__}: {str(error)}",
        error_type=type(error).__name__,
        error_message=str(error),
        request_id=request_id,
        user_id=user_id,
        project_id=project_id,
        **kwargs
    )


class LogContext:
    """Context manager for logging with correlation IDs."""
    
    def __init__(
        self,
        request_id: str = None,
        user_id: str = None,
        project_id: str = None,
    ):
        self.request_id = request_id or str(uuid.uuid4())
        self.user_id = user_id
        self.project_id = project_id
        self.tokens = []
    
    def __enter__(self):
        self.tokens.append(request_id_var.set(self.request_id))
        if self.user_id:
            self.tokens.append(user_id_var.set(self.user_id))
        if self.project_id:
            self.tokens.append(project_id_var.set(self.project_id))
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        for token in reversed(self.tokens):
            if isinstance(token, tuple):
                var, old_value = token
                var.set(old_value)
            else:
                request_id_var.set(None)
                user_id_var.set(None)
                project_id_var.set(None)
        return False


# Decorator for automatic request logging
def log_async_function(logger_name: str = None):
    """Decorator to log async function calls."""
    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            logger = get_logger(logger_name or func.__module__)
            func_name = func.__name__
            start_time = datetime.utcnow()
            
            logger.debug(f"Function {func_name} started", args_count=len(args), kwargs_keys=list(kwargs.keys()))
            
            try:
                result = await func(*args, **kwargs)
                duration = (datetime.utcnow() - start_time).total_seconds() * 1000
                logger.debug(f"Function {func_name} completed", duration_ms=duration)
                return result
            except Exception as e:
                duration = (datetime.utcnow() - start_time).total_seconds() * 1000
                logger.error(f"Function {func_name} failed", error=str(e), duration_ms=duration)
                raise
        return wrapper
    return decorator


# Configure root logger
def setup_logging():
    """Setup application-wide structured logging."""
    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JSONFormatter())
    root_logger.addHandler(handler)
    root_logger.setLevel(getattr(logging, settings.LOG_LEVEL.upper()))
    
    # Prevent propagation to root for our loggers to avoid duplicates
    logging.getLogger("rag").propagate = True
    
    # Reduce noise from third-party libraries
    logging.getLogger("uvicorn").setLevel(logging.WARNING)
    logging.getLogger("sqlalchemy").setLevel(logging.WARNING)
    logging.getLogger("qdrant_client").setLevel(logging.WARNING)
    logging.getLogger("neo4j").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)