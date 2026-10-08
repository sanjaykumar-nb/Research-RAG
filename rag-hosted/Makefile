# Makefile for RAG Platform development
# Usage: make <target>

.PHONY: help install dev test test-unit test-integration test-load lint format typecheck security clean

# Default target
help:
	@echo "RAG Platform - Development Commands"
	@echo ""
	@echo "Setup:"
	@echo "  make install       - Install all dependencies"
	@echo "  make dev           - Install with dev dependencies"
	@echo "  make pre-commit    - Install pre-commit hooks"
	@echo ""
	@echo "Testing:"
	@echo "  make test          - Run all tests"
	@echo "  make test-unit     - Run unit tests only"
	@echo "  make test-integration - Run integration tests (requires Docker)"
	@echo "  make test-load     - Run load tests"
	@echo "  make test-cov      - Run tests with coverage report"
	@echo ""
	@echo "Code Quality:"
	@echo "  make lint          - Run ruff linter"
	@echo "  make format        - Format code with ruff"
	@echo "  make typecheck     - Run mypy type checker"
	@echo "  make security      - Run security scans"
	@echo ""
	@echo "Development:"
	@echo "  make run           - Run development server"
	@echo "  make migrate       - Run database migrations"
	@echo "  make shell         - Open Python shell with app context"
	@echo ""
	@echo "Docker:"
	@echo "  make docker-build  - Build Docker image"
	@echo "  make docker-run    - Run with Docker Compose"
	@echo "  make docker-stop   - Stop Docker Compose"
	@echo ""
	@echo "Database:"
	@echo "  make db-create     - Create database tables"
	@echo "  make db-drop       - Drop database tables"
	@echo "  make db-reset      - Reset database"
	@echo ""
	@echo "Cleanup:"
	@echo "  make clean         - Clean build artifacts"

# =============================================================================
# Setup
# =============================================================================

install:
	pip install --upgrade pip
	pip install -e .

dev:
	pip install --upgrade pip
	pip install -e ".[dev]"
	pre-commit install

pre-commit:
	pre-commit install
	pre-commit autoupdate

# =============================================================================
# Testing
# =============================================================================

test: test-unit test-integration

test-unit:
	pytest tests/unit/ -v --tb=short -x --cov=src/rag --cov-report=term-missing

test-integration:
	@echo "Starting test containers..."
	docker compose -f docker-compose.test.yml up -d
	@echo "Waiting for services..."
	sleep 15
	pytest tests/integration/ -v --tb=short -x --cov=src/rag --cov-report=term-missing
	docker compose -f docker-compose.test.yml down

test-load:
	locust -f tests/load/locustfile.py --headless -u 20 -r 2 --run-time 1m --host http://localhost:8000

test-cov:
	pytest tests/ -v --tb=short --cov=src/rag --cov-report=html --cov-report=term-missing --cov-report=xml

# =============================================================================
# Code Quality
# =============================================================================

lint:
	ruff check src/ tests/

format:
	ruff format src/ tests/
	ruff check --fix src/ tests/

typecheck:
	mypy src/ --ignore-missing-imports

security:
	bandit -r src/ -f json -o bandit-report.json
	safety check --json --output safety-report.json
	pip-audit --format=json --output=pip-audit-report.json

# =============================================================================
# Development Server
# =============================================================================

run:
	uvicorn rag.main:app --host 0.0.0.0 --port 8000 --reload

run-prod:
	uvicorn rag.main:app --host 0.0.0.0 --port 8000 --workers 4

shell:
	python -c "import asyncio; from rag.main import app; print('App loaded:', app.title)"

# =============================================================================
# Docker
# =============================================================================

docker-build:
	docker build -t rag-platform:latest .

docker-build-dev:
	docker build -f Dockerfile.dev -t rag-platform:dev .

docker-run:
	docker compose up -d

docker-stop:
	docker compose down

docker-logs:
	docker compose logs -f

docker-shell:
	docker compose exec app bash

# =============================================================================
# Database
# =============================================================================

migrate:
	alembic upgrade head

migrate-create:
	@read -p "Migration message: " msg; \
	alembic revision --autogenerate -m "$$msg"

db-create:
	python -c "import asyncio; from rag.database import init_db; asyncio.run(init_db())"

db-drop:
	python -c "import asyncio; from rag.database import Base, async_engine; from sqlalchemy import text; asyncio.run(Base.metadata.drop_all(async_engine))"

db-reset: db-drop db-create

# =============================================================================
# Cleanup
# =============================================================================

clean:
	rm -rf __pycache__ .pytest_cache .mypy_cache .ruff_cache .coverage htmlcov
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete
	find . -type f -name "*.pyo" -delete
	find . -type f -name ".coverage" -delete
	rm -rf htmlcov .pytest_cache .mypy_cache .ruff_cache dist build *.egg-info
	docker compose down -v 2>/dev/null || true

# =============================================================================
# CI Helpers
# =============================================================================

ci-test: lint test-unit

ci-all: lint test-unit test-integration security

# =============================================================================
# Release
# =============================================================================

version-patch:
	bump2version patch

version-minor:
	bump2version minor

version-major:
	bump2version major