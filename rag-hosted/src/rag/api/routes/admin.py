"""Admin API Routes."""
import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel, Field

from ...config import settings
from ...database import get_db
from ...models.orm_models import User, UserRole
from ...security import get_current_user
from ...services.admin import admin_service, AuditEventType
from ...exceptions import NotFoundError, AuthorizationError


router = APIRouter(prefix="/admin", tags=["Admin"])


# Request/Response Models
class UserRoleUpdate(BaseModel):
    role: UserRole


class SystemStatsResponse(BaseModel):
    users: dict
    projects: dict
    documents: dict
    conversations: dict
    api_keys: dict
    usage_24h: dict


class UserStatsResponse(BaseModel):
    user_id: str
    email: str
    role: str
    created_at: str
    last_login: Optional[str]
    projects: dict
    documents: int
    conversations: int
    api_keys: int
    usage_30d: dict


class ProjectStatsResponse(BaseModel):
    project_id: str
    name: str
    domain: str
    owner_id: str
    created_at: str
    documents: dict
    conversations: int
    messages: int
    members: int
    storage_bytes: int
    usage_7d: dict


class UserListResponse(BaseModel):
    users: List[dict]
    total: int
    limit: int
    offset: int


class ProjectListResponse(BaseModel):
    projects: List[dict]
    total: int
    limit: int
    offset: int


class AuditLogResponse(BaseModel):
    logs: List[dict]
    total: int
    limit: int
    offset: int


async def verify_admin(current_user: User = Depends(get_current_user)):
    """Verify user is admin."""
    if current_user.role != UserRole.ADMIN:
        raise AuthorizationError("Admin access required")
    return current_user


@router.get("/stats", response_model=SystemStatsResponse)
async def get_system_stats(
    admin_user: User = Depends(verify_admin),
    db: AsyncSession = Depends(get_db),
):
    """Get system-wide statistics."""
    return await admin_service.get_system_stats(db)


@router.get("/users", response_model=UserListResponse)
async def list_users(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    search: Optional[str] = Query(default=None),
    admin_user: User = Depends(verify_admin),
    db: AsyncSession = Depends(get_db),
):
    """List all users with pagination."""
    return await admin_service.list_users(db, limit, offset, search)


@router.get("/users/{user_id}/stats", response_model=UserStatsResponse)
async def get_user_stats(
    user_id: uuid.UUID,
    admin_user: User = Depends(verify_admin),
    db: AsyncSession = Depends(get_db),
):
    """Get statistics for a specific user."""
    return await admin_service.get_user_stats(db, str(user_id))


@router.patch("/users/{user_id}/role")
async def update_user_role(
    user_id: uuid.UUID,
    request: UserRoleUpdate,
    admin_user: User = Depends(verify_admin),
    db: AsyncSession = Depends(get_db),
):
    """Update user role (admin only)."""
    return await admin_service.update_user_role(db, str(user_id), request.role.value, str(admin_user.id))


@router.post("/users/{user_id}/deactivate")
async def deactivate_user(
    user_id: uuid.UUID,
    admin_user: User = Depends(verify_admin),
    db: AsyncSession = Depends(get_db),
):
    """Deactivate user (admin only)."""
    if user_id == admin_user.id:
        raise HTTPException(status_code=400, detail="Cannot deactivate yourself")
    
    return await admin_service.deactivate_user(db, str(user_id), str(admin_user.id))


@router.get("/projects", response_model=ProjectListResponse)
async def list_projects(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    search: Optional[str] = Query(default=None),
    admin_user: User = Depends(verify_admin),
    db: AsyncSession = Depends(get_db),
):
    """List all projects across the platform (admin only)."""
    return await admin_service.list_projects(db, limit, offset, search)


@router.get("/projects/{project_id}/stats", response_model=ProjectStatsResponse)
async def get_project_stats(
    project_id: uuid.UUID,
    admin_user: User = Depends(verify_admin),
    db: AsyncSession = Depends(get_db),
):
    """Get statistics for a specific project."""
    return await admin_service.get_project_stats(db, str(project_id))


@router.get("/audit-logs", response_model=AuditLogResponse)
async def get_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    user_id: Optional[uuid.UUID] = Query(default=None),
    start_date: Optional[datetime] = Query(default=None),
    end_date: Optional[datetime] = Query(default=None),
    admin_user: User = Depends(verify_admin),
    db: AsyncSession = Depends(get_db),
):
    """Get audit logs."""
    return await admin_service.get_audit_logs(
        db,
        limit=limit,
        offset=offset,
        user_id=str(user_id) if user_id else None,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/audit-event-types")
async def get_audit_event_types():
    """Get list of audit event types."""
    return {
        "event_types": [
            {"value": e.value, "description": e.value.replace("_", " ").title()}
            for e in AuditEventType
        ]
    }