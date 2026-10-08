"""Usage tracking and free-tier quota enforcement, backed by UsageLog."""
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..models.orm_models import UsageLog, User
from ..exceptions import QuotaExceededError


async def enforce_daily_query_quota(db: AsyncSession, user: User) -> None:
    """Raise QuotaExceededError if the user has hit their daily query limit."""
    since = datetime.now(timezone.utc) - timedelta(days=1)
    result = await db.execute(
        select(func.count(UsageLog.id)).where(
            UsageLog.user_id == user.id,
            UsageLog.endpoint == "query",
            UsageLog.created_at >= since,
        )
    )
    count = result.scalar() or 0
    if count >= settings.FREE_TIER_QUERIES_PER_DAY:
        raise QuotaExceededError("daily queries", settings.FREE_TIER_QUERIES_PER_DAY)


async def log_usage(
    db: AsyncSession,
    user: User,
    endpoint: str,
    project_id: Optional[uuid.UUID] = None,
    tokens_used: int = 0,
    latency_ms: int = 0,
    status_code: int = 200,
) -> None:
    """Record a usage event for quota tracking and analytics."""
    db.add(UsageLog(
        user_id=user.id,
        project_id=project_id,
        endpoint=endpoint,
        tokens_used=tokens_used,
        latency_ms=latency_ms,
        status_code=status_code,
    ))
    await db.commit()
