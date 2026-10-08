"""Middleware for request processing, logging, and tenant resolution."""
import hashlib
import time
import uuid

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from .config import settings
from .security import rate_limiter
from .services.logging import (
    get_logger, set_request_context, clear_request_context,
    log_request, log_response, log_error
)
from .services.metrics import record_http_request, record_rate_limit

# Health/metrics endpoints are never rate-limited or tenant-resolved.
_UNGATED_PATHS = {"/health", "/healthz", "/ready", "/health/live", "/health/deep", "/metrics", "/metrics/json"}


class RequestIDMiddleware(BaseHTTPMiddleware):
    """Add request ID to all requests for tracing."""
    
    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
        request.state.request_id = request_id
        
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response


class TenantResolutionMiddleware(BaseHTTPMiddleware):
    """Resolve tenant context from JWT or API key."""

    async def dispatch(self, request: Request, call_next):
        # Skip for health checks and auth endpoints
        if request.url.path in _UNGATED_PATHS:
            return await call_next(request)

        if request.url.path.startswith("/api/v1/auth"):
            return await call_next(request)

        # Tenant resolution happens in dependencies
        # This middleware just ensures project_id is available
        return await call_next(request)


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Rate limiting middleware."""

    async def dispatch(self, request: Request, call_next):
        if request.url.path in _UNGATED_PATHS:
            return await call_next(request)

        auth_header = request.headers.get("Authorization", "")
        token = auth_header[7:] if auth_header.lower().startswith("bearer ") else ""

        if token:
            # Authenticated caller (JWT or API key): key by a hash of the
            # token itself so every caller gets an independent bucket
            # regardless of shared IPs/NAT/proxies.
            identifier = f"token:{hashlib.sha256(token.encode()).hexdigest()[:32]}"
            identifier_type = "apikey" if token.startswith(settings.API_KEY_PREFIX) else "user"
            limit = settings.RATE_LIMIT_REQUESTS_PER_MINUTE
        else:
            # Unauthenticated: key by the direct client IP. Deliberately NOT
            # trusting X-Forwarded-For here - without a configured, trusted
            # proxy hop count that header is attacker-controlled and trivial
            # to spoof to dodge rate limiting entirely.
            ip = request.client.host if request.client else "unknown"
            identifier = f"ip:{ip}"
            identifier_type = "ip"
            limit = 20  # Stricter limit for unauthenticated

        allowed = await rate_limiter.is_allowed(identifier, limit)
        if not allowed:
            remaining = await rate_limiter.get_remaining(identifier, limit)
            record_rate_limit(identifier_type)

            return JSONResponse(
                status_code=429,
                content={"error": {"code": "RateLimitError", "message": "Rate limit exceeded"}},
                headers={
                    "X-RateLimit-Limit": str(limit),
                    "X-RateLimit-Remaining": str(remaining),
                    "Retry-After": "60",
                },
            )

        response = await call_next(request)
        remaining = await rate_limiter.get_remaining(identifier, limit)
        response.headers["X-RateLimit-Limit"] = str(limit)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Add security headers to responses."""
    
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        
        # Security headers
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        
        # CSP for API
        if request.url.path.startswith("/api/"):
            response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
        
        return response


class LoggingMiddleware(BaseHTTPMiddleware):
    """Request/response logging with structured output."""
    
    async def dispatch(self, request: Request, call_next):
        start_time = time.time()
        request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
        
        # Set context for structured logging
        set_request_context(request_id=request_id)
        
        # Get request size
        request_size = 0
        if request.headers.get("content-length"):
            try:
                request_size = int(request.headers["content-length"])
            except ValueError:
                pass
        
        # Log request
        log_request(
            method=request.method,
            path=request.url.path,
            request_id=request_id,
            query_params=dict(request.query_params),
        )
        
        try:
            response = await call_next(request)
            process_time = time.time() - start_time
            duration_ms = process_time * 1000
            
            # Get response size
            response_size = 0
            if response.headers.get("content-length"):
                try:
                    response_size = int(response.headers["content-length"])
                except ValueError:
                    pass
            
            # Add timing header
            response.headers["X-Process-Time"] = f"{process_time:.4f}"
            
            # Record HTTP metrics
            record_http_request(
                method=request.method,
                path=request.url.path,
                status_code=response.status_code,
                duration=process_time,
                request_size=request_size,
                response_size=response_size,
            )
            
            # Log response
            log_response(
                method=request.method,
                path=request.url.path,
                status_code=response.status_code,
                duration_ms=duration_ms,
                request_id=request_id,
            )
            
            return response
        except Exception as e:
            process_time = time.time() - start_time
            duration_ms = process_time * 1000
            
            # Record error metrics
            record_http_request(
                method=request.method,
                path=request.url.path,
                status_code=500,
                duration=process_time,
                request_size=request_size,
            )
            
            log_error(
                e,
                request_id=request_id,
                method=request.method,
                path=request.url.path,
            )
            raise
        finally:
            clear_request_context()


def setup_middleware(app):
    """Setup all middleware in correct order."""
    # Order matters: outer to inner
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(LoggingMiddleware)
    app.add_middleware(RequestIDMiddleware)
    app.add_middleware(TenantResolutionMiddleware)
    app.add_middleware(RateLimitMiddleware)