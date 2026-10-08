"""Deep health checks for all services."""
import asyncio
import time
from typing import Dict, Any, Optional
from dataclasses import dataclass
from enum import Enum

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..database import async_session_maker
from ..services.cache import cache_manager
from ..services.embedding import embedding_service, vector_store
from ..services.logging import get_logger


logger = get_logger(__name__)


class HealthStatus(str, Enum):
    """Health check status."""
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"


@dataclass
class HealthCheckResult:
    """Result of a health check."""
    name: str
    status: HealthStatus
    message: str
    duration_ms: float
    details: Dict[str, Any] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "status": self.status.value,
            "message": self.message,
            "duration_ms": self.duration_ms,
            "details": self.details or {},
        }


class HealthChecker:
    """Comprehensive health checker for all services."""
    
    def __init__(self):
        self.checks = []
    
    async def check_database(self) -> HealthCheckResult:
        """Check database connectivity."""
        start = time.time()
        try:
            async with async_session_maker() as session:
                result = await session.execute(text("SELECT 1"))
                result.scalar()
            
            duration = (time.time() - start) * 1000
            return HealthCheckResult(
                name="database",
                status=HealthStatus.HEALTHY,
                message="Database connection successful",
                duration_ms=duration,
                details={"pool_size": settings.DATABASE_POOL_SIZE},
            )
        except Exception as e:
            duration = (time.time() - start) * 1000
            return HealthCheckResult(
                name="database",
                status=HealthStatus.UNHEALTHY,
                message=f"Database connection failed: {str(e)}",
                duration_ms=duration,
                details={"error": str(e)},
            )
    
    async def check_redis(self) -> HealthCheckResult:
        """Check Redis connectivity."""
        start = time.time()
        try:
            if not cache_manager._connected:
                await cache_manager.connect()
            
            if cache_manager._connected and cache_manager._redis:
                await cache_manager._redis.ping()
                duration = (time.time() - start) * 1000
                return HealthCheckResult(
                    name="redis",
                    status=HealthStatus.HEALTHY,
                    message="Redis connection successful",
                    duration_ms=duration,
                    details={"max_connections": settings.REDIS_MAX_CONNECTIONS},
                )
            else:
                duration = (time.time() - start) * 1000
                return HealthCheckResult(
                    name="redis",
                    status=HealthStatus.UNHEALTHY,
                    message="Redis not connected",
                    duration_ms=duration,
                )
        except Exception as e:
            duration = (time.time() - start) * 1000
            return HealthCheckResult(
                name="redis",
                status=HealthStatus.UNHEALTHY,
                message=f"Redis connection failed: {str(e)}",
                duration_ms=duration,
                details={"error": str(e)},
            )
    
    async def check_qdrant(self) -> HealthCheckResult:
        """Check Qdrant connectivity."""
        start = time.time()
        try:
            collections = vector_store.client.get_collections()
            duration = (time.time() - start) * 1000
            return HealthCheckResult(
                name="qdrant",
                status=HealthStatus.HEALTHY,
                message="Qdrant connection successful",
                duration_ms=duration,
                details={
                    "collections_count": len(collections.collections),
                    "url": settings.QDRANT_URL,
                },
            )
        except Exception as e:
            duration = (time.time() - start) * 1000
            return HealthCheckResult(
                name="qdrant",
                status=HealthStatus.UNHEALTHY,
                message=f"Qdrant connection failed: {str(e)}",
                duration_ms=duration,
                details={"error": str(e), "url": settings.QDRANT_URL},
            )
    
    async def check_embedding_model(self) -> HealthCheckResult:
        """Check embedding model."""
        start = time.time()
        try:
            # Test embedding generation
            test_embedding = await embedding_service.embed_single("health check test")

            if test_embedding is not None and len(test_embedding) == settings.QDRANT_VECTOR_SIZE:
                duration = (time.time() - start) * 1000
                return HealthCheckResult(
                    name="embedding_model",
                    status=HealthStatus.HEALTHY,
                    message="Embedding model loaded and working",
                    duration_ms=duration,
                    details={
                        "model": settings.EMBEDDING_MODEL,
                        "vector_size": len(test_embedding),
                        "device": settings.EMBEDDING_DEVICE,
                    },
                )
            else:
                duration = (time.time() - start) * 1000
                return HealthCheckResult(
                    name="embedding_model",
                    status=HealthStatus.UNHEALTHY,
                    message="Embedding model returned invalid output",
                    duration_ms=duration,
                )
        except Exception as e:
            duration = (time.time() - start) * 1000
            return HealthCheckResult(
                name="embedding_model",
                status=HealthStatus.UNHEALTHY,
                message=f"Embedding model failed: {str(e)}",
                duration_ms=duration,
                details={"error": str(e)},
            )
    
    async def check_llm(self) -> HealthCheckResult:
        """Check LLM availability (Groq)."""
        start = time.time()
        try:
            if not settings.GROQ_API_KEY:
                duration = (time.time() - start) * 1000
                return HealthCheckResult(
                    name="llm",
                    status=HealthStatus.UNHEALTHY,
                    message="No LLM API key configured",
                    duration_ms=duration,
                )

            from groq import AsyncGroq
            client = AsyncGroq(api_key=settings.GROQ_API_KEY)
            await client.chat.completions.create(
                model=settings.GROQ_MODEL_FAST,
                messages=[{"role": "user", "content": "Hi"}],
                temperature=0,
                max_tokens=10,
            )

            duration = (time.time() - start) * 1000
            return HealthCheckResult(
                name="llm",
                status=HealthStatus.HEALTHY,
                message="LLM (groq) responding",
                duration_ms=duration,
                details={"provider": "groq"},
            )
        except Exception as e:
            duration = (time.time() - start) * 1000
            return HealthCheckResult(
                name="llm",
                status=HealthStatus.UNHEALTHY,
                message=f"LLM check failed: {str(e)}",
                duration_ms=duration,
                details={"error": str(e)},
            )

    async def check_r2(self) -> HealthCheckResult:
        """Check object storage (S3-compatible: B2/R2/MinIO) connectivity."""
        start = time.time()
        try:
            from ..services.storage import r2_storage
            # Test by listing bucket (lightweight)
            result = r2_storage.client.list_objects_v2(
                Bucket=settings.S3_BUCKET,
                MaxKeys=1
            )

            duration = (time.time() - start) * 1000
            return HealthCheckResult(
                name="object_storage",
                status=HealthStatus.HEALTHY,
                message="Object storage connection successful",
                duration_ms=duration,
                details={
                    "bucket": settings.S3_BUCKET,
                    "endpoint": settings.S3_ENDPOINT_URL,
                },
            )
        except Exception as e:
            duration = (time.time() - start) * 1000
            return HealthCheckResult(
                name="object_storage",
                status=HealthStatus.UNHEALTHY,
                message=f"Object storage connection failed: {str(e)}",
                duration_ms=duration,
                details={"error": str(e)},
            )

    async def _with_timeout(self, coro, name: str, timeout: float = 5.0) -> HealthCheckResult:
        """Bound one check's runtime so a single slow dependency can't hang
        the whole probe - a health endpoint that can itself hang is useless
        exactly when you need it most (during an outage)."""
        start = time.time()
        try:
            return await asyncio.wait_for(coro, timeout=timeout)
        except asyncio.TimeoutError:
            return HealthCheckResult(
                name=name,
                status=HealthStatus.UNHEALTHY,
                message=f"Check timed out after {timeout}s",
                duration_ms=(time.time() - start) * 1000,
            )

    async def run_all_checks(self) -> Dict[str, Any]:
        """Run all health checks."""
        checks = [
            self._with_timeout(self.check_database(), "database"),
            self._with_timeout(self.check_redis(), "redis"),
            self._with_timeout(self.check_qdrant(), "qdrant"),
            # HF Inference API can cold-start a model for 10-20s; give this
            # one more room than the others so a routine warmup isn't
            # reported as an outage.
            self._with_timeout(self.check_embedding_model(), "embedding_model", timeout=20.0),
            self._with_timeout(self.check_llm(), "llm"),
            self._with_timeout(self.check_r2(), "object_storage"),
        ]

        results = await asyncio.gather(*checks, return_exceptions=True)
        
        health_results = []
        overall_status = HealthStatus.HEALTHY
        
        for result in results:
            if isinstance(result, Exception):
                health_results.append(HealthCheckResult(
                    name="unknown",
                    status=HealthStatus.UNHEALTHY,
                    message=f"Check failed with exception: {str(result)}",
                    duration_ms=0,
                ).to_dict())
                overall_status = HealthStatus.UNHEALTHY
            else:
                health_results.append(result.to_dict())
                if result.status == HealthStatus.UNHEALTHY:
                    overall_status = HealthStatus.UNHEALTHY
                elif result.status == HealthStatus.DEGRADED and overall_status == HealthStatus.HEALTHY:
                    overall_status = HealthStatus.DEGRADED
        
        return {
            "status": overall_status.value,
            "timestamp": time.time(),
            "checks": health_results,
            "version": settings.APP_VERSION,
            "environment": settings.ENVIRONMENT,
        }


# Global health checker
health_checker = HealthChecker()