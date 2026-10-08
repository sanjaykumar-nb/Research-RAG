"""Admin API and Audit Logging."""
import uuid
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field
from enum import Enum

from sqlalchemy import select, func, desc
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..database import get_db
from ..exceptions import NotFoundError
from ..models.orm_models import User, Project, Document, Conversation, Message, APIKey, UsageLog, ProjectMember, ProjectRole, UserRole
from ..security import get_current_user
from ..services.logging import get_logger
from ..services.metrics import active_users, active_projects


logger = get_logger(__name__)


class AuditEventType(str, Enum):
    """Types of audit events."""
    USER_LOGIN = "user_login"
    USER_LOGOUT = "user_logout"
    USER_REGISTER = "user_register"
    USER_UPDATE = "user_update"
    USER_DELETE = "user_delete"
    
    PROJECT_CREATE = "project_create"
    PROJECT_UPDATE = "project_update"
    PROJECT_DELETE = "project_delete"
    PROJECT_MEMBER_ADD = "project_member_add"
    PROJECT_MEMBER_REMOVE = "project_member_remove"
    PROJECT_MEMBER_UPDATE = "project_member_update"
    
    DOCUMENT_UPLOAD = "document_upload"
    DOCUMENT_PROCESS = "document_process"
    DOCUMENT_DELETE = "document_delete"
    DOCUMENT_DOWNLOAD = "document_download"
    
    CONVERSATION_CREATE = "conversation_create"
    CONVERSATION_DELETE = "conversation_delete"
    MESSAGE_SEND = "message_send"
    
    API_KEY_CREATE = "api_key_create"
    API_KEY_REVOKE = "api_key_revoke"
    API_KEY_USE = "api_key_use"
    
    QUERY_EXECUTE = "query_execute"
    SEARCH_EXECUTE = "search_execute"
    
    ADMIN_ACTION = "admin_action"
    SETTINGS_CHANGE = "settings_change"


@dataclass
class AuditLogEntry:
    """Audit log entry."""
    id: str
    event_type: AuditEventType
    user_id: str
    project_id: Optional[str]
    resource_type: str
    resource_id: Optional[str]
    action: str
    details: Dict[str, Any]
    ip_address: Optional[str]
    user_agent: Optional[str]
    timestamp: str
    status: str  # success, failure
    error_message: Optional[str] = None


class AuditLogger:
    """Audit logging service."""
    
    def __init__(self):
        self.buffer: List[AuditLogEntry] = []
        self.buffer_size = 100
    
    async def log(
        self,
        event_type: AuditEventType,
        user_id: str,
        action: str,
        resource_type: str,
        resource_id: Optional[str] = None,
        project_id: Optional[str] = None,
        details: Dict[str, Any] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
        status: str = "success",
        error_message: Optional[str] = None,
    ):
        """Log an audit event."""
        entry = AuditLogEntry(
            id=str(uuid.uuid4()),
            event_type=event_type,
            user_id=user_id,
            project_id=project_id,
            resource_type=resource_type,
            resource_id=resource_id,
            action=action,
            details=details or {},
            ip_address=ip_address,
            user_agent=user_agent,
            timestamp=datetime.utcnow().isoformat() + "Z",
            status=status,
            error_message=error_message,
        )
        
        # Add to buffer
        self.buffer.append(entry)
        
        # Flush if buffer full
        if len(self.buffer) >= self.buffer_size:
            await self.flush()
        
        # Also log to structured logger
        logger.info(
            f"Audit: {event_type.value}",
            event_type=event_type.value,
            user_id=user_id,
            project_id=project_id,
            resource_type=resource_type,
            resource_id=resource_id,
            action=action,
            status=status,
            details=details,
        )
    
    async def flush(self):
        """Flush buffer to persistent storage."""
        # In production, write to database or log aggregation service
        # For now, just clear buffer
        self.buffer.clear()


class AdminService:
    """Admin service for system management."""
    
    def __init__(self):
        self.audit_logger = AuditLogger()
    
    async def get_system_stats(self, db: AsyncSession) -> Dict[str, Any]:
        """Get system-wide statistics."""
        # Users
        total_users = await db.scalar(select(func.count(User.id)))
        active_users_count = await db.scalar(
            select(func.count(User.id)).where(User.is_active == True)
        )
        verified_users = await db.scalar(
            select(func.count(User.id)).where(User.is_verified == True)
        )
        
        # Projects
        total_projects = await db.scalar(select(func.count(Project.id)))
        public_projects = await db.scalar(
            select(func.count(Project.id)).where(Project.is_public == True)
        )
        
        # Documents
        total_documents = await db.scalar(select(func.count(Document.id)))
        total_chunks = await db.scalar(select(func.sum(Document.chunks_count)))
        processing_docs = await db.scalar(
            select(func.count(Document.id)).where(Document.status == "processing")
        )
        failed_docs = await db.scalar(
            select(func.count(Document.id)).where(Document.status == "failed")
        )
        
        # Conversations
        total_conversations = await db.scalar(select(func.count(Conversation.id)))
        total_messages = await db.scalar(select(func.count(Message.id)))
        
        # API Keys
        total_api_keys = await db.scalar(select(func.count(APIKey.id)))
        active_api_keys = await db.scalar(
            select(func.count(APIKey.id)).where(APIKey.is_active == True)
        )
        
        # Usage (last 24h)
        yesterday = datetime.utcnow() - timedelta(days=1)
        recent_queries = await db.scalar(
            select(func.count(UsageLog.id)).where(UsageLog.created_at >= yesterday)
        )
        recent_tokens = await db.scalar(
            select(func.sum(UsageLog.tokens_used)).where(UsageLog.created_at >= yesterday)
        )
        
        # Storage
        total_storage = await db.scalar(select(func.sum(Document.size_bytes))) or 0
        
        return {
            "users": {
                "total": total_users or 0,
                "active": active_users_count or 0,
                "verified": verified_users or 0,
            },
            "projects": {
                "total": total_projects or 0,
                "public": public_projects or 0,
            },
            "documents": {
                "total": total_documents or 0,
                "processing": processing_docs or 0,
                "failed": failed_docs or 0,
                "total_chunks": total_chunks or 0,
                "total_size_bytes": total_storage or 0,
            },
            "conversations": {
                "total": total_conversations or 0,
                "total_messages": total_messages or 0,
            },
            "api_keys": {
                "total": total_api_keys or 0,
                "active": active_api_keys or 0,
            },
            "usage_24h": {
                "queries": recent_queries or 0,
                "tokens": recent_tokens or 0,
            },
        }
    
    async def get_user_stats(self, db: AsyncSession, user_id: str) -> Dict[str, Any]:
        """Get statistics for a specific user."""
        user_result = await db.execute(select(User).where(User.id == user_id))
        user = user_result.scalar_one_or_none()

        if not user:
            raise NotFoundError("User", user_id)

        # User's projects
        owned_projects = await db.scalar(
            select(func.count(Project.id)).where(Project.owner_id == user_id)
        )
        
        member_projects = await db.scalar(
            select(func.count(ProjectMember.id)).where(ProjectMember.user_id == user_id)
        )
        
        # User's documents
        user_documents = await db.scalar(
            select(func.count(Document.id)).where(Document.uploader_id == user_id)
        )
        
        # User's conversations
        user_conversations = await db.scalar(
            select(func.count(Conversation.id)).where(Conversation.user_id == user_id)
        )
        
        # User's API keys
        user_api_keys = await db.scalar(
            select(func.count(APIKey.id)).where(APIKey.user_id == user_id)
        )
        
        # Usage (last 30 days)
        thirty_days_ago = datetime.utcnow() - timedelta(days=30)
        usage_stats = await db.execute(
            select(
                func.count(UsageLog.id).label("queries"),
                func.sum(UsageLog.tokens_used).label("tokens"),
                func.sum(UsageLog.latency_ms).label("total_latency"),
            ).where(
                UsageLog.user_id == user_id,
                UsageLog.created_at >= thirty_days_ago
            )
        )
        usage = usage_stats.one()
        
        return {
            "user_id": str(user.id),
            "email": user.email,
            "role": user.role.value,
            "created_at": user.created_at.isoformat(),
            "last_login": user.last_login.isoformat() if user.last_login else None,
            "projects": {
                "owned": owned_projects or 0,
                "member": member_projects or 0,
            },
            "documents": user_documents or 0,
            "conversations": user_conversations or 0,
            "api_keys": user_api_keys or 0,
            "usage_30d": {
                "queries": usage.queries or 0,
                "tokens": usage.tokens or 0,
                "avg_latency_ms": (usage.total_latency / usage.queries) if usage.queries else 0,
            },
        }
    
    async def get_project_stats(self, db: AsyncSession, project_id: str) -> Dict[str, Any]:
        """Get statistics for a specific project."""
        project_result = await db.execute(select(Project).where(Project.id == project_id))
        project = project_result.scalar_one_or_none()

        if not project:
            raise NotFoundError("Project", project_id)

        # Documents
        total_docs = await db.scalar(
            select(func.count(Document.id)).where(Document.project_id == project_id)
        )
        
        docs_by_status = await db.execute(
            select(Document.status, func.count(Document.id))
            .where(Document.project_id == project_id)
            .group_by(Document.status)
        )
        status_counts = {str(status): count for status, count in docs_by_status.all()}
        
        # Chunks
        total_chunks = await db.scalar(
            select(func.sum(Document.chunks_count)).where(Document.project_id == project_id)
        )

        # Conversations
        total_convs = await db.scalar(
            select(func.count(Conversation.id)).where(Conversation.project_id == project_id)
        )
        
        total_msgs = await db.scalar(
            select(func.count(Message.id))
            .join(Conversation)
            .where(Conversation.project_id == project_id)
        )
        
        # Members
        members = await db.scalar(
            select(func.count(ProjectMember.id)).where(ProjectMember.project_id == project_id)
        )
        
        # Storage
        total_storage = await db.scalar(
            select(func.sum(Document.size_bytes)).where(Document.project_id == project_id)
        ) or 0
        
        # Usage (last 7 days)
        seven_days_ago = datetime.utcnow() - timedelta(days=7)
        recent_usage = await db.execute(
            select(
                func.count(UsageLog.id).label("queries"),
                func.sum(UsageLog.tokens_used).label("tokens"),
            ).where(
                UsageLog.project_id == project_id,
                UsageLog.created_at >= seven_days_ago
            )
        )
        usage = recent_usage.one()
        
        return {
            "project_id": str(project.id),
            "name": project.name,
            "domain": project.domain,
            "owner_id": str(project.owner_id),
            "created_at": project.created_at.isoformat(),
            "documents": {
                "total": total_docs or 0,
                "by_status": status_counts,
                "total_chunks": total_chunks or 0,
            },
            "conversations": total_convs or 0,
            "messages": total_msgs or 0,
            "members": (members or 0) + 1,  # +1 for owner
            "storage_bytes": total_storage,
            "usage_7d": {
                "queries": usage.queries or 0,
                "tokens": usage.tokens or 0,
            },
        }
    
    async def list_users(
        self,
        db: AsyncSession,
        limit: int = 50,
        offset: int = 0,
        search: str = None,
    ) -> Dict[str, Any]:
        """List users with pagination."""
        query = select(User).order_by(desc(User.created_at))
        
        if search:
            query = query.where(
                (User.email.ilike(f"%{search}%")) |
                (User.full_name.ilike(f"%{search}%"))
            )
        
        total = await db.scalar(select(func.count()).select_from(query.subquery()))
        
        users_result = await db.execute(query.limit(limit).offset(offset))
        users = users_result.scalars().all()
        
        return {
            "users": [
                {
                    "id": str(u.id),
                    "email": u.email,
                    "full_name": u.full_name,
                    "role": u.role.value,
                    "is_active": u.is_active,
                    "is_verified": u.is_verified,
                    "created_at": u.created_at.isoformat(),
                    "last_login": u.last_login.isoformat() if u.last_login else None,
                }
                for u in users
            ],
            "total": total or 0,
            "limit": limit,
            "offset": offset,
        }

    async def list_projects(
        self,
        db: AsyncSession,
        limit: int = 50,
        offset: int = 0,
        search: str = None,
    ) -> Dict[str, Any]:
        """List all projects across the platform, with pagination."""
        query = select(Project).order_by(desc(Project.created_at))

        if search:
            query = query.where(Project.name.ilike(f"%{search}%"))

        total = await db.scalar(select(func.count()).select_from(query.subquery()))

        result = await db.execute(query.limit(limit).offset(offset))
        projects = result.scalars().all()

        member_counts: Dict[Any, int] = {}
        project_ids = [p.id for p in projects]
        if project_ids:
            count_result = await db.execute(
                select(ProjectMember.project_id, func.count(ProjectMember.id))
                .where(ProjectMember.project_id.in_(project_ids))
                .group_by(ProjectMember.project_id)
            )
            member_counts = dict(count_result.all())

        return {
            "projects": [
                {
                    "id": str(p.id),
                    "name": p.name,
                    "description": p.description,
                    "domain": p.domain,
                    "owner_id": str(p.owner_id),
                    "member_count": member_counts.get(p.id, 0) + 1,  # +1 for the owner
                    "created_at": p.created_at.isoformat(),
                }
                for p in projects
            ],
            "total": total or 0,
            "limit": limit,
            "offset": offset,
        }

    async def update_user_role(
        self,
        db: AsyncSession,
        user_id: str,
        new_role: str,
        admin_user_id: str,
    ) -> Dict[str, Any]:
        """Update user role (admin only)."""
        user_result = await db.execute(select(User).where(User.id == user_id))
        user = user_result.scalar_one_or_none()

        if not user:
            raise NotFoundError("User", user_id)

        old_role = user.role.value
        user.role = UserRole(new_role)  # raises ValueError on an invalid role, not a silent bad write
        await db.commit()
        
        await self.audit_logger.log(
            event_type=AuditEventType.ADMIN_ACTION,
            user_id=admin_user_id,
            action="update_user_role",
            resource_type="user",
            resource_id=user_id,
            details={"old_role": old_role, "new_role": new_role},
        )
        
        return {"message": "Role updated", "user_id": user_id, "new_role": new_role}
    
    async def deactivate_user(
        self,
        db: AsyncSession,
        user_id: str,
        admin_user_id: str,
    ) -> Dict[str, Any]:
        """Deactivate user (admin only)."""
        user_result = await db.execute(select(User).where(User.id == user_id))
        user = user_result.scalar_one_or_none()

        if not user:
            raise NotFoundError("User", user_id)

        user.is_active = False
        await db.commit()
        
        await self.audit_logger.log(
            event_type=AuditEventType.USER_DELETE,
            user_id=admin_user_id,
            action="deactivate_user",
            resource_type="user",
            resource_id=user_id,
        )
        
        return {"message": "User deactivated", "user_id": user_id}
    
    async def get_audit_logs(
        self,
        db: AsyncSession,
        limit: int = 100,
        offset: int = 0,
        user_id: str = None,
        event_type: str = None,
        start_date: datetime = None,
        end_date: datetime = None,
    ) -> List[Dict[str, Any]]:
        """Get audit logs (from UsageLog as proxy)."""
        # Since we don't have a dedicated audit_log table yet,
        # we'll use UsageLog as a proxy for API activity
        query = select(UsageLog).order_by(desc(UsageLog.created_at))
        
        if user_id:
            query = query.where(UsageLog.user_id == user_id)
        
        if start_date:
            query = query.where(UsageLog.created_at >= start_date)
        
        if end_date:
            query = query.where(UsageLog.created_at <= end_date)
        
        total = await db.scalar(select(func.count()).select_from(query.subquery()))
        
        logs_result = await db.execute(query.limit(limit).offset(offset))
        logs = logs_result.scalars().all()
        
        return {
            "logs": [
                {
                    "id": str(log.id),
                    "user_id": str(log.user_id),
                    "project_id": str(log.project_id) if log.project_id else None,
                    "endpoint": log.endpoint,
                    "tokens_used": log.tokens_used,
                    "latency_ms": log.latency_ms,
                    "status_code": log.status_code,
                    "ip_address": log.ip_address,
                    "user_agent": log.user_agent,
                    "created_at": log.created_at.isoformat(),
                }
                for log in logs
            ],
            "total": total or 0,
            "limit": limit,
            "offset": offset,
        }


# Global admin service
admin_service = AdminService()