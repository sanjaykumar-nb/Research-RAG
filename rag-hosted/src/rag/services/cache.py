"""Redis caching layer for embeddings, search results, and LLM responses."""
import json
import hashlib
import pickle
from typing import Any, Optional, List, Dict, Callable
from functools import wraps
from datetime import timedelta

import redis.asyncio as redis
from redis.asyncio import Redis

from ..config import settings
from ..services.metrics import cache_size, record_cache
from ..services.logging import get_logger


logger = get_logger(__name__)


class CacheManager:
    """Redis cache manager with multiple namespaces."""
    
    def __init__(self):
        self._redis: Optional[Redis] = None
        self._connected = False
    
    async def connect(self):
        """Initialize Redis connection."""
        if self._connected:
            return
        
        try:
            self._redis = redis.from_url(
                settings.REDIS_URL,
                encoding="utf-8",
                decode_responses=True,
                max_connections=settings.REDIS_MAX_CONNECTIONS,
            )
            # Test connection
            await self._redis.ping()
            self._connected = True
            logger.info("Redis cache connected")
        except Exception as e:
            logger.error(f"Failed to connect to Redis: {e}")
            self._connected = False
    
    async def close(self):
        """Close Redis connection."""
        if self._redis:
            await self._redis.close()
            self._connected = False
            logger.info("Redis cache disconnected")
    
    def _make_key(self, namespace: str, key: str) -> str:
        """Create namespaced cache key."""
        return f"rag:{namespace}:{key}"
    
    def _hash_key(self, namespace: str, data: Any) -> str:
        """Create a hash-based key from data."""
        if isinstance(data, (dict, list)):
            data_str = json.dumps(data, sort_keys=True)
        else:
            data_str = str(data)
        hash_obj = hashlib.sha256(data_str.encode())
        return self._make_key(namespace, hash_obj.hexdigest()[:32])
    
    async def get(self, namespace: str, key: str) -> Optional[Any]:
        """Get value from cache."""
        if not self._connected:
            await self.connect()
            if not self._connected:
                return None
        
        try:
            full_key = self._make_key(namespace, key)
            value = await self._redis.get(full_key)
            if value:
                record_cache(namespace, hit=True)
                cache_size.labels(cache_type=namespace).inc()
                return json.loads(value)
            else:
                record_cache(namespace, hit=False)
                return None
        except Exception as e:
            logger.error(f"Cache get error: {e}")
            record_cache(namespace, hit=False)
            return None
    
    async def set(
        self,
        namespace: str,
        key: str,
        value: Any,
        ttl: int = 3600,
    ) -> bool:
        """Set value in cache with TTL."""
        if not self._connected:
            await self.connect()
            if not self._connected:
                return False
        
        try:
            full_key = self._make_key(namespace, key)
            serialized = json.dumps(value, default=str)
            await self._redis.setex(full_key, ttl, serialized)
            cache_size.labels(cache_type=namespace).inc()
            return True
        except Exception as e:
            logger.error(f"Cache set error: {e}")
            return False
    
    async def delete(self, namespace: str, key: str) -> bool:
        """Delete value from cache."""
        if not self._connected:
            await self.connect()
            if not self._connected:
                return False
        
        try:
            full_key = self._make_key(namespace, key)
            await self._redis.delete(full_key)
            cache_size.labels(cache_type=namespace).dec()
            return True
        except Exception as e:
            logger.error(f"Cache delete error: {e}")
            return False
    
    async def delete_pattern(self, namespace: str, pattern: str) -> int:
        """Delete all keys matching pattern in namespace."""
        if not self._connected:
            await self.connect()
            if not self._connected:
                return 0
        
        try:
            full_pattern = self._make_key(namespace, pattern)
            keys = await self._redis.keys(full_pattern)
            if keys:
                deleted = await self._redis.delete(*keys)
                cache_size.labels(cache_type=namespace).dec(deleted)
                return deleted
            return 0
        except Exception as e:
            logger.error(f"Cache delete pattern error: {e}")
            return 0
    
    async def exists(self, namespace: str, key: str) -> bool:
        """Check if key exists in cache."""
        if not self._connected:
            await self.connect()
            if not self._connected:
                return False
        
        try:
            full_key = self._make_key(namespace, key)
            return await self._redis.exists(full_key) > 0
        except Exception as e:
            logger.error(f"Cache exists error: {e}")
            return False
    
    async def get_or_set(
        self,
        namespace: str,
        key: str,
        factory: Callable,
        ttl: int = 3600,
    ) -> Any:
        """Get from cache or compute and store."""
        value = await self.get(namespace, key)
        if value is not None:
            return value
        
        # Compute value
        if callable(factory):
            value = await factory() if hasattr(factory, '__call__') else factory
        else:
            value = factory
        
        await self.set(namespace, key, value, ttl)
        return value


# Cache namespaces and TTLs
class CacheNamespace:
    """Cache namespace configurations."""
    EMBEDDING = "embedding"           # TTL: 24 hours
    SEARCH = "search"                 # TTL: 1 hour (quick), 15 min (research)
    LLM_RESPONSE = "llm_response"     # TTL: 6 hours
    DOCUMENT_METADATA = "doc_meta"    # TTL: 1 hour
    QUERY_REWRITE = "query_rewrite"   # TTL: 1 hour
    KG_ENTITIES = "kg_entities"       # TTL: 6 hours


# TTL mapping per namespace and mode
CACHE_TTL = {
    CacheNamespace.EMBEDDING: 86400,        # 24 hours
    CacheNamespace.SEARCH: {
        "quick": 3600,       # 1 hour
        "hybrid": 1800,      # 30 min
        "research": 900,     # 15 min
        "code": 3600,        # 1 hour
        "legal": 3600,       # 1 hour
    },
    CacheNamespace.LLM_RESPONSE: 21600,   # 6 hours
    CacheNamespace.DOCUMENT_METADATA: 3600,  # 1 hour
    CacheNamespace.QUERY_REWRITE: 3600,      # 1 hour
    CacheNamespace.KG_ENTITIES: 21600,       # 6 hours
}


def get_cache_ttl(namespace: str, mode: str = None) -> int:
    """Get TTL for namespace and mode."""
    ttl = CACHE_TTL.get(namespace, 3600)
    if isinstance(ttl, dict) and mode:
        return ttl.get(mode, 3600)
    return ttl


# Global cache manager instance
cache_manager = CacheManager()


# Decorators for automatic caching
def cached_embedding(ttl: int = None):
    """Cache embedding results."""
    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            # Create cache key from input text
            text = args[0] if args else kwargs.get("text", "")
            key = cache_manager._hash_key(CacheNamespace.EMBEDDING, text)
            
            # Try cache
            cached = await cache_manager.get(CacheNamespace.EMBEDDING, key)
            if cached is not None:
                return cached
            
            # Compute
            result = await func(*args, **kwargs)
            
            # Store
            await cache_manager.set(
                CacheNamespace.EMBEDDING,
                key,
                result,
                ttl or get_cache_ttl(CacheNamespace.EMBEDDING),
            )
            return result
        return wrapper
    return decorator


def cached_search(mode: str = "hybrid", ttl: int = None):
    """Cache search results."""
    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            query = args[0] if args else kwargs.get("query", "")
            project_id = args[1] if len(args) > 1 else kwargs.get("project_id", "")
            filters = kwargs.get("filters", {})
            
            # Create cache key
            cache_data = {"query": query, "project_id": project_id, "filters": filters}
            key = cache_manager._hash_key(CacheNamespace.SEARCH, cache_data)
            
            # Try cache
            cached = await cache_manager.get(CacheNamespace.SEARCH, key)
            if cached is not None:
                return cached
            
            # Compute
            result = await func(*args, **kwargs)
            
            # Store
            await cache_manager.set(
                CacheNamespace.SEARCH,
                key,
                result,
                ttl or get_cache_ttl(CacheNamespace.SEARCH, mode),
            )
            return result
        return wrapper
    return decorator


def cached_llm_response(ttl: int = None):
    """Cache LLM responses."""
    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            # Create cache key from prompt/messages
            prompt = args[0] if args else kwargs.get("prompt", "")
            model = kwargs.get("model", "default")
            key = cache_manager._hash_key(CacheNamespace.LLM_RESPONSE, f"{model}:{prompt}")
            
            # Try cache
            cached = await cache_manager.get(CacheNamespace.LLM_RESPONSE, key)
            if cached is not None:
                return cached
            
            # Compute
            result = await func(*args, **kwargs)
            
            # Store
            await cache_manager.set(
                CacheNamespace.LLM_RESPONSE,
                key,
                result,
                ttl or get_cache_ttl(CacheNamespace.LLM_RESPONSE),
            )
            return result
        return wrapper
    return decorator


def invalidate_document_cache(document_id: str, project_id: str):
    """Invalidate all caches related to a document."""
    # This would be called when a document is updated/deleted
    patterns = [
        f"search:*{project_id}*",
        f"llm_response:*{project_id}*",
    ]
    for pattern in patterns:
        cache_manager.delete_pattern("search", pattern)
        cache_manager.delete_pattern("llm_response", pattern)


def invalidate_project_cache(project_id: str):
    """Invalidate all caches for a project."""
    cache_manager.delete_pattern("search", f"*{project_id}*")
    cache_manager.delete_pattern("llm_response", f"*{project_id}*")
    cache_manager.delete_pattern("kg_entities", f"*{project_id}*")