"""Prometheus metrics for observability."""
from functools import wraps
from time import time
from typing import Callable, Optional

from prometheus_client import Counter, Histogram, Gauge, Info, CollectorRegistry, generate_latest
from prometheus_client.openmetrics.exposition import CONTENT_TYPE_LATEST

from ..config import settings


# Create custom registry
registry = CollectorRegistry()

# Application info
app_info = Info(
    "rag_app_info",
    "RAG Platform application information",
    registry=registry
)
app_info.info({
    "version": settings.APP_VERSION,
    "environment": settings.ENVIRONMENT,
})

# HTTP Metrics
http_requests_total = Counter(
    "rag_http_requests_total",
    "Total HTTP requests",
    ["method", "path", "status_code"],
    registry=registry
)

http_request_duration_seconds = Histogram(
    "rag_http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "path"],
    buckets=[0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0],
    registry=registry
)

http_request_size_bytes = Histogram(
    "rag_http_request_size_bytes",
    "HTTP request size in bytes",
    ["method", "path"],
    buckets=[100, 1000, 10000, 100000, 1000000],
    registry=registry
)

http_response_size_bytes = Histogram(
    "rag_http_response_size_bytes",
    "HTTP response size in bytes",
    ["method", "path"],
    buckets=[100, 1000, 10000, 100000, 1000000],
    registry=registry
)

# Authentication Metrics
auth_login_total = Counter(
    "rag_auth_login_total",
    "Total login attempts",
    ["status"],  # success, failure
    registry=registry
)

auth_token_refresh_total = Counter(
    "rag_auth_token_refresh_total",
    "Total token refresh attempts",
    ["status"],
    registry=registry
)

auth_api_key_total = Counter(
    "rag_auth_api_key_total",
    "Total API key authentications",
    ["status"],
    registry=registry
)

# Query Metrics
query_total = Counter(
    "rag_query_total",
    "Total queries processed",
    ["mode", "status"],  # quick, hybrid, research, code, legal
    registry=registry
)

query_duration_seconds = Histogram(
    "rag_query_duration_seconds",
    "Query processing latency in seconds",
    ["mode"],
    buckets=[0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0],
    registry=registry
)

query_tokens_used = Histogram(
    "rag_query_tokens_used",
    "Tokens used per query",
    ["mode"],
    buckets=[100, 500, 1000, 2000, 4000, 8000, 16000, 32000],
    registry=registry
)

query_search_results = Histogram(
    "rag_query_search_results",
    "Number of search results returned",
    ["mode"],
    buckets=[1, 5, 10, 20, 50, 100],
    registry=registry
)

# Search Metrics
search_vector_total = Counter(
    "rag_search_vector_total",
    "Total vector searches",
    ["status"],
    registry=registry
)

search_keyword_total = Counter(
    "rag_search_keyword_total",
    "Total keyword searches",
    ["status"],
    registry=registry
)

search_hybrid_total = Counter(
    "rag_search_hybrid_total",
    "Total hybrid searches",
    ["status"],
    registry=registry
)

search_kg_total = Counter(
    "rag_search_kg_total",
    "Total knowledge graph searches",
    ["status"],
    registry=registry
)

search_duration_seconds = Histogram(
    "rag_search_duration_seconds",
    "Search latency in seconds",
    ["type"],  # vector, keyword, hybrid, kg
    buckets=[0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0],
    registry=registry
)

# Document Processing Metrics
document_upload_total = Counter(
    "rag_document_upload_total",
    "Total document uploads",
    ["status"],  # success, failure
    registry=registry
)

document_processing_total = Counter(
    "rag_document_processing_total",
    "Total documents processed",
    ["status"],  # success, failure
    registry=registry
)

document_processing_duration_seconds = Histogram(
    "rag_document_processing_duration_seconds",
    "Document processing latency in seconds",
    buckets=[1, 5, 10, 30, 60, 120, 300, 600],
    registry=registry
)

document_chunks_created = Histogram(
    "rag_document_chunks_created",
    "Number of chunks created per document",
    buckets=[1, 5, 10, 25, 50, 100, 250, 500],
    registry=registry
)

document_size_bytes = Histogram(
    "rag_document_size_bytes",
    "Document size in bytes",
    buckets=[1000, 10000, 100000, 1000000, 10000000, 50000000],
    registry=registry
)

# Embedding Metrics
embedding_generation_total = Counter(
    "rag_embedding_generation_total",
    "Total embeddings generated",
    ["status"],
    registry=registry
)

embedding_generation_duration_seconds = Histogram(
    "rag_embedding_generation_duration_seconds",
    "Embedding generation latency in seconds",
    buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0],
    registry=registry
)

embedding_batch_size = Histogram(
    "rag_embedding_batch_size",
    "Embedding batch size",
    buckets=[1, 5, 10, 20, 32, 50, 100],
    registry=registry
)

# Vector Store Metrics
vector_store_upsert_total = Counter(
    "rag_vector_store_upsert_total",
    "Total vector store upserts",
    ["status"],
    registry=registry
)

vector_store_search_total = Counter(
    "rag_vector_store_search_total",
    "Total vector store searches",
    ["status"],
    registry=registry
)

vector_store_duration_seconds = Histogram(
    "rag_vector_store_duration_seconds",
    "Vector store operation latency in seconds",
    ["operation"],  # upsert, search, delete
    buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0],
    registry=registry
)

# Knowledge Graph Metrics
kg_operation_total = Counter(
    "rag_kg_operation_total",
    "Total knowledge graph operations",
    ["operation", "status"],  # build, query, extract
    registry=registry
)

kg_nodes_created = Histogram(
    "rag_kg_nodes_created",
    "Number of KG nodes created",
    buckets=[1, 5, 10, 50, 100, 500, 1000],
    registry=registry
)

kg_duration_seconds = Histogram(
    "rag_kg_duration_seconds",
    "Knowledge graph operation latency in seconds",
    ["operation"],
    buckets=[0.1, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0],
    registry=registry
)

# Cache Metrics
cache_hits_total = Counter(
    "rag_cache_hits_total",
    "Total cache hits",
    ["cache_type"],  # embedding, search, llm
    registry=registry
)

cache_misses_total = Counter(
    "rag_cache_misses_total",
    "Total cache misses",
    ["cache_type"],
    registry=registry
)

cache_size = Gauge(
    "rag_cache_size",
    "Current cache size in entries",
    ["cache_type"],
    registry=registry
)

# Queue Metrics (Celery)
queue_size = Gauge(
    "rag_queue_size",
    "Current queue size",
    ["queue_name"],
    registry=registry
)

queue_jobs_total = Counter(
    "rag_queue_jobs_total",
    "Total jobs processed",
    ["queue_name", "status"],
    registry=registry
)

queue_job_duration_seconds = Histogram(
    "rag_queue_job_duration_seconds",
    "Job processing latency in seconds",
    ["queue_name"],
    buckets=[1, 5, 10, 30, 60, 120, 300, 600],
    registry=registry
)

# Database Metrics
db_connections_active = Gauge(
    "rag_db_connections_active",
    "Active database connections",
    registry=registry
)

db_query_duration_seconds = Histogram(
    "rag_db_query_duration_seconds",
    "Database query latency in seconds",
    ["operation"],
    buckets=[0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0],
    registry=registry
)

db_query_total = Counter(
    "rag_db_query_total",
    "Total database queries",
    ["operation", "status"],
    registry=registry
)

# LLM Metrics
llm_requests_total = Counter(
    "rag_llm_requests_total",
    "Total LLM requests",
    ["model", "status"],
    registry=registry
)

llm_request_duration_seconds = Histogram(
    "rag_llm_request_duration_seconds",
    "LLM request latency in seconds",
    ["model"],
    buckets=[0.1, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0, 120.0],
    registry=registry
)

llm_tokens_total = Counter(
    "rag_llm_tokens_total",
    "Total tokens used",
    ["model", "type"],  # prompt, completion
    registry=registry
)

# Error Metrics
errors_total = Counter(
    "rag_errors_total",
    "Total errors",
    ["component", "error_type"],
    registry=registry
)

# Rate Limiting
rate_limit_exceeded_total = Counter(
    "rag_rate_limit_exceeded_total",
    "Total rate limit exceeded",
    ["identifier_type"],  # apikey, ip
    registry=registry
)

# Active users/projects
active_users = Gauge(
    "rag_active_users",
    "Number of active users",
    registry=registry
)

active_projects = Gauge(
    "rag_active_projects",
    "Number of active projects",
    registry=registry
)


def record_http_request(method: str, path: str, status_code: int, duration: float, request_size: int = 0, response_size: int = 0):
    """Record HTTP request metrics."""
    http_requests_total.labels(method=method, path=path, status_code=str(status_code)).inc()
    http_request_duration_seconds.labels(method=method, path=path).observe(duration)
    if request_size:
        http_request_size_bytes.labels(method=method, path=path).observe(request_size)
    if response_size:
        http_response_size_bytes.labels(method=method, path=path).observe(response_size)


def record_query(mode: str, status: str, duration: float, tokens: int, results: int):
    """Record query metrics."""
    query_total.labels(mode=mode, status=status).inc()
    query_duration_seconds.labels(mode=mode).observe(duration)
    query_tokens_used.labels(mode=mode).observe(tokens)
    query_search_results.labels(mode=mode).observe(results)


def record_search(search_type: str, status: str, duration: float):
    """Record search metrics."""
    if search_type == "vector":
        search_vector_total.labels(status=status).inc()
    elif search_type == "keyword":
        search_keyword_total.labels(status=status).inc()
    elif search_type == "hybrid":
        search_hybrid_total.labels(status=status).inc()
    elif search_type == "kg":
        search_kg_total.labels(status=status).inc()
    search_duration_seconds.labels(type=search_type).observe(duration)


def record_document_upload(status: str):
    """Record document upload."""
    document_upload_total.labels(status=status).inc()


def record_document_processing(status: str, duration: float, chunks: int, size: int):
    """Record document processing."""
    document_processing_total.labels(status=status).inc()
    document_processing_duration_seconds.observe(duration)
    document_chunks_created.observe(chunks)
    document_size_bytes.observe(size)


def record_embedding_generation(status: str, duration: float, batch_size: int):
    """Record embedding generation."""
    embedding_generation_total.labels(status=status).inc()
    embedding_generation_duration_seconds.observe(duration)
    embedding_batch_size.observe(batch_size)


def record_vector_store(operation: str, status: str, duration: float):
    """Record vector store operation."""
    if operation == "upsert":
        vector_store_upsert_total.labels(status=status).inc()
    elif operation == "search":
        vector_store_search_total.labels(status=status).inc()
    vector_store_duration_seconds.labels(operation=operation).observe(duration)


def record_kg_operation(operation: str, status: str, duration: float, nodes: int = 0):
    """Record knowledge graph operation."""
    kg_operation_total.labels(operation=operation, status=status).inc()
    kg_duration_seconds.labels(operation=operation).observe(duration)
    if nodes:
        kg_nodes_created.observe(nodes)


def record_cache(cache_type: str, hit: bool):
    """Record cache hit/miss."""
    if hit:
        cache_hits_total.labels(cache_type=cache_type).inc()
    else:
        cache_misses_total.labels(cache_type=cache_type).inc()


def record_llm(model: str, status: str, duration: float, prompt_tokens: int = 0, completion_tokens: int = 0):
    """Record LLM request."""
    llm_requests_total.labels(model=model, status=status).inc()
    llm_request_duration_seconds.labels(model=model).observe(duration)
    if prompt_tokens:
        llm_tokens_total.labels(model=model, type="prompt").inc(prompt_tokens)
    if completion_tokens:
        llm_tokens_total.labels(model=model, type="completion").inc(completion_tokens)


def record_error(component: str, error_type: str):
    """Record error."""
    errors_total.labels(component=component, error_type=error_type).inc()


def record_rate_limit(identifier_type: str):
    """Record rate limit exceeded."""
    rate_limit_exceeded_total.labels(identifier_type=identifier_type).inc()


def get_metrics() -> bytes:
    """Get Prometheus metrics in OpenMetrics format."""
    return generate_latest(registry)


def get_metrics_text() -> str:
    """Get Prometheus metrics as text."""
    return generate_latest(registry).decode("utf-8")


# Decorator for timing functions
def time_metric(histogram: Histogram, labels: dict = None):
    """Decorator to time a function and record to histogram."""
    def decorator(func: Callable):
        @wraps(func)
        async def async_wrapper(*args, **kwargs):
            start = time()
            try:
                result = await func(*args, **kwargs)
                duration = time() - start
                histogram.labels(**labels or {}).observe(duration)
                return result
            except Exception as e:
                duration = time() - start
                histogram.labels(**labels or {}).observe(duration)
                raise
        @wraps(func)
        def sync_wrapper(*args, **kwargs):
            start = time()
            try:
                result = func(*args, **kwargs)
                duration = time() - start
                histogram.labels(**labels or {}).observe(duration)
                return result
            except Exception as e:
                duration = time() - start
                histogram.labels(**labels or {}).observe(duration)
                raise
        
        import asyncio
        if asyncio.iscoroutinefunction(func):
            return async_wrapper
        return sync_wrapper
    return decorator