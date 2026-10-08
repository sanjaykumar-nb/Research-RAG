"""Main FastAPI application entry point."""
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import FastAPI, Depends, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from .config import settings
from .database import init_db, close_db, get_db
from .models.orm_models import User, APIKey, Project, ProjectMember, ProjectRole
from .security import (
    get_current_user,
    get_current_project,
    verify_password,
    hash_password,
    create_access_token,
    create_refresh_token,
    create_token_pair,
    generate_api_key,
    decode_token,
)
from .middleware import setup_middleware
from .exceptions import (
    register_exception_handlers,
    AuthenticationError,
    AuthorizationError,
    NotFoundError,
    ValidationError,
    ConflictError,
    QuotaExceededError,
)
from .services.cache import cache_manager
from .services.health import health_checker
from .services.logging import setup_logging
from .services.metrics import get_metrics_text
from .api.routes.documents import router as documents_router
from .api.routes.query import router as query_router
from .api.routes.admin import router as admin_router


# Setup structured logging
setup_logging()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager."""
    # Startup
    await init_db()
    await cache_manager.connect()
    # Qdrant client is lazily initialized on first use (see services/embedding.py)
    yield
    # Shutdown
    await cache_manager.close()
    await close_db()


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="RAG Platform API - Hybrid Search with Agentic Workflows",
    docs_url="/docs" if settings.DEBUG else None,
    redoc_url="/redoc" if settings.DEBUG else None,
    lifespan=lifespan,
)

# Setup middleware
setup_middleware(app)

# Register exception handlers
register_exception_handlers(app)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ═══════════════════════════════════════════════════════════════════════════
# Metrics & health
# ═══════════════════════════════════════════════════════════════════════════

@app.get("/metrics", include_in_schema=False)
async def metrics():
    """Prometheus metrics endpoint."""
    return Response(content=get_metrics_text(), media_type="text/plain")


@app.get("/metrics/json", include_in_schema=False)
async def metrics_json():
    """Prometheus metrics as JSON."""
    return {"metrics": get_metrics_text()}


@app.get("/health", include_in_schema=False)
async def health_check():
    """Basic health check (liveness probe)."""
    return {
        "status": "healthy",
        "timestamp": time.time(),
        "version": settings.APP_VERSION,
    }


@app.get("/ready", include_in_schema=False)
async def readiness_check():
    """Deep health check (readiness probe)."""
    result = await health_checker.run_all_checks()
    status_code = 200 if result["status"] == "healthy" else 503
    return JSONResponse(content=result, status_code=status_code)


@app.get("/health/live", include_in_schema=False)
async def liveness_check():
    """Kubernetes liveness probe."""
    return {"status": "alive"}


@app.get("/health/deep", include_in_schema=False)
async def deep_health_check():
    """Comprehensive health check with all service details."""
    return await health_checker.run_all_checks()


# ═══════════════════════════════════════════════════════════════════════════
# Auth endpoints
# ═══════════════════════════════════════════════════════════════════════════

class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    full_name: Optional[str] = Field(default=None, max_length=255)


class LoginRequest(BaseModel):
    email: str
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


class CreateAPIKeyRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    expires_days: Optional[int] = Field(default=None, ge=1, le=365)


@app.post("/api/v1/auth/register", status_code=status.HTTP_201_CREATED)
async def register(
    request: RegisterRequest,
    db: AsyncSession = Depends(get_db),
):
    """Register a new user."""
    result = await db.execute(select(User).where(User.email == request.email))
    if result.scalar_one_or_none():
        raise ConflictError("Email already registered")

    user = User(
        email=request.email,
        hashed_password=hash_password(request.password),
        full_name=request.full_name,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    tokens = create_token_pair(user.id)
    return {"user": {"id": str(user.id), "email": user.email, "full_name": user.full_name}, **tokens}


@app.post("/api/v1/auth/login")
async def login(
    request: LoginRequest,
    db: AsyncSession = Depends(get_db),
):
    """Login with email and password."""
    result = await db.execute(select(User).where(User.email == request.email))
    user = result.scalar_one_or_none()

    if not user or not verify_password(request.password, user.hashed_password):
        raise AuthenticationError("Invalid credentials")

    if not user.is_active:
        raise AuthenticationError("Account is disabled")

    user.last_login = datetime.now(timezone.utc)
    await db.commit()

    tokens = create_token_pair(user.id)
    return {"user": {"id": str(user.id), "email": user.email, "full_name": user.full_name}, **tokens}


@app.post("/api/v1/auth/refresh")
async def refresh_token(
    request: RefreshRequest,
    db: AsyncSession = Depends(get_db),
):
    """Refresh access token."""
    try:
        payload = decode_token(request.refresh_token)
        if payload.type != "refresh":
            raise AuthenticationError("Invalid token type")

        user_id = uuid.UUID(payload.sub)
        result = await db.execute(select(User).where(User.id == user_id, User.is_active == True))
        user = result.scalar_one_or_none()

        if not user:
            raise AuthenticationError("User not found")

        return create_token_pair(user_id)
    except AuthenticationError:
        raise
    except Exception:
        raise AuthenticationError("Invalid refresh token")


@app.post("/api/v1/auth/api-keys", status_code=status.HTTP_201_CREATED)
async def create_api_key(
    request: CreateAPIKeyRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a new API key."""
    count_result = await db.execute(
        select(func.count(APIKey.id)).where(APIKey.user_id == current_user.id, APIKey.is_active == True)
    )
    if (count_result.scalar() or 0) >= settings.FREE_TIER_API_KEYS_PER_USER:
        raise QuotaExceededError("API keys", settings.FREE_TIER_API_KEYS_PER_USER)

    full_key, prefix, hashed = generate_api_key()
    expires_at = (
        datetime.now(timezone.utc) + timedelta(days=request.expires_days)
        if request.expires_days else None
    )

    api_key = APIKey(
        user_id=current_user.id,
        name=request.name,
        key_prefix=prefix,
        hashed_key=hashed,
        expires_at=expires_at,
    )
    db.add(api_key)
    await db.commit()
    await db.refresh(api_key)

    # Return full key only once
    return {
        "id": str(api_key.id),
        "name": api_key.name,
        "prefix": api_key.key_prefix,
        "key": full_key,  # Only returned once!
        "expires_at": api_key.expires_at.isoformat() if api_key.expires_at else None,
        "created_at": api_key.created_at.isoformat(),
    }


@app.get("/api/v1/auth/api-keys")
async def list_api_keys(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List user's API keys."""
    result = await db.execute(
        select(APIKey).where(APIKey.user_id == current_user.id, APIKey.is_active == True)
    )
    keys = result.scalars().all()

    return [
        {
            "id": str(k.id),
            "name": k.name,
            "prefix": k.key_prefix,
            "last_used_at": k.last_used_at.isoformat() if k.last_used_at else None,
            "expires_at": k.expires_at.isoformat() if k.expires_at else None,
            "created_at": k.created_at.isoformat(),
        }
        for k in keys
    ]


@app.delete("/api/v1/auth/api-keys/{key_id}")
async def revoke_api_key(
    key_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Revoke an API key."""
    result = await db.execute(
        select(APIKey).where(APIKey.id == key_id, APIKey.user_id == current_user.id)
    )
    api_key = result.scalar_one_or_none()

    if not api_key:
        raise NotFoundError("API Key", str(key_id))

    api_key.is_active = False
    await db.commit()

    return {"message": "API key revoked"}


# ═══════════════════════════════════════════════════════════════════════════
# Project endpoints
# ═══════════════════════════════════════════════════════════════════════════

class CreateProjectRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    domain: str = Field(default="general", max_length=50)


class UpdateProjectRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    description: Optional[str] = None
    domain: Optional[str] = Field(default=None, max_length=50)
    settings: Optional[dict] = None


class AddProjectMemberRequest(BaseModel):
    email: str
    role: ProjectRole = ProjectRole.VIEWER


@app.post("/api/v1/projects", status_code=status.HTTP_201_CREATED)
async def create_project(
    request: CreateProjectRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a new project."""
    project = Project(
        owner_id=current_user.id,
        name=request.name,
        description=request.description,
        domain=request.domain,
    )
    db.add(project)
    await db.flush()

    # Add owner as member
    member = ProjectMember(
        project_id=project.id,
        user_id=current_user.id,
        role=ProjectRole.OWNER,
    )
    db.add(member)
    await db.commit()
    await db.refresh(project)

    return {
        "id": str(project.id),
        "name": project.name,
        "description": project.description,
        "domain": project.domain,
        "created_at": project.created_at.isoformat(),
    }


@app.get("/api/v1/projects")
async def list_projects(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List user's projects."""
    result = await db.execute(
        select(Project)
        .join(ProjectMember, Project.id == ProjectMember.project_id)
        .where(ProjectMember.user_id == current_user.id)
        .order_by(Project.updated_at.desc())
    )
    projects = result.scalars().all()

    return [
        {
            "id": str(p.id),
            "name": p.name,
            "description": p.description,
            "domain": p.domain,
            "is_owner": p.owner_id == current_user.id,
            "created_at": p.created_at.isoformat(),
            "updated_at": p.updated_at.isoformat(),
        }
        for p in projects
    ]


@app.get("/api/v1/projects/{project_id}")
async def get_project(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get project details."""
    await get_current_project(project_id, current_user, db)

    result = await db.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()

    if not project:
        raise NotFoundError("Project", str(project_id))

    members_result = await db.execute(
        select(ProjectMember, User)
        .join(User, ProjectMember.user_id == User.id)
        .where(ProjectMember.project_id == project_id)
    )
    members = [
        {
            "user_id": str(m.ProjectMember.user_id),
            "email": m.User.email,
            "full_name": m.User.full_name,
            "role": m.ProjectMember.role.value,
            "joined_at": m.ProjectMember.joined_at.isoformat(),
        }
        for m in members_result
    ]

    return {
        "id": str(project.id),
        "name": project.name,
        "description": project.description,
        "domain": project.domain,
        "settings": project.settings,
        "members": members,
        "created_at": project.created_at.isoformat(),
        "updated_at": project.updated_at.isoformat(),
    }


@app.patch("/api/v1/projects/{project_id}")
async def update_project(
    project_id: uuid.UUID,
    request: UpdateProjectRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update project (owner only)."""
    result = await db.execute(
        select(Project).where(Project.id == project_id, Project.owner_id == current_user.id)
    )
    project = result.scalar_one_or_none()

    if not project:
        raise NotFoundError("Project", str(project_id))

    if request.name is not None:
        project.name = request.name
    if request.description is not None:
        project.description = request.description
    if request.domain is not None:
        project.domain = request.domain
    if request.settings is not None:
        project.settings = {**project.settings, **request.settings}

    project.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(project)

    return {
        "id": str(project.id),
        "name": project.name,
        "description": project.description,
        "domain": project.domain,
        "settings": project.settings,
        "updated_at": project.updated_at.isoformat(),
    }


@app.delete("/api/v1/projects/{project_id}")
async def delete_project(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete project (owner only)."""
    result = await db.execute(
        select(Project).where(Project.id == project_id, Project.owner_id == current_user.id)
    )
    project = result.scalar_one_or_none()

    if not project:
        raise NotFoundError("Project", str(project_id))

    await db.delete(project)
    await db.commit()

    return {"message": "Project deleted"}


# ═══════════════════════════════════════════════════════════════════════════
# Project members
# ═══════════════════════════════════════════════════════════════════════════

@app.post("/api/v1/projects/{project_id}/members")
async def add_project_member(
    project_id: uuid.UUID,
    request: AddProjectMemberRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Add member to project (owner/editor)."""
    member_result = await db.execute(
        select(ProjectMember).where(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == current_user.id
        )
    )
    current_member = member_result.scalar_one_or_none()

    if not current_member or current_member.role not in [ProjectRole.OWNER, ProjectRole.EDITOR]:
        raise AuthorizationError("Insufficient permissions to add members")

    user_result = await db.execute(select(User).where(User.email == request.email))
    user = user_result.scalar_one_or_none()

    if not user:
        raise NotFoundError("User", request.email)

    existing = await db.execute(
        select(ProjectMember).where(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == user.id
        )
    )
    if existing.scalar_one_or_none():
        raise ConflictError("User is already a member")

    member = ProjectMember(
        project_id=project_id,
        user_id=user.id,
        role=request.role,
    )
    db.add(member)
    await db.commit()

    return {"message": "Member added", "user_id": str(user.id), "role": request.role.value}


@app.delete("/api/v1/projects/{project_id}/members/{user_id}")
async def remove_project_member(
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Remove member from project (owner only)."""
    result = await db.execute(
        select(Project).where(Project.id == project_id, Project.owner_id == current_user.id)
    )
    if not result.scalar_one_or_none():
        raise AuthorizationError("Only project owner can remove members")

    if user_id == current_user.id:
        raise ValidationError("Cannot remove yourself")

    result = await db.execute(
        select(ProjectMember).where(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == user_id
        )
    )
    member = result.scalar_one_or_none()

    if not member:
        raise NotFoundError("Member", str(user_id))

    await db.delete(member)
    await db.commit()

    return {"message": "Member removed"}


# ═══════════════════════════════════════════════════════════════════════════
# Routers
# ═══════════════════════════════════════════════════════════════════════════

app.include_router(documents_router, prefix="/api/v1", tags=["Documents"])
app.include_router(query_router, prefix="/api/v1", tags=["Query"])
app.include_router(admin_router, prefix="/api/v1", tags=["Admin"])
