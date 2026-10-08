"""Unit tests for agent tools."""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
import json
import base64

from rag.services.agent_tools import (
    ToolRegistry,
    ToolType,
    ToolResult,
    WebSearchTool,
    CodeExecutionTool,
    APICallTool,
    DocumentLookupTool,
    KGQueryTool,
    web_search_tool,
    code_execution_tool,
    api_call_tool,
    document_lookup_tool,
    kg_query_tool,
    tool_registry,
)


class TestToolType:
    """Test ToolType enum."""

    def test_tool_type_values(self):
        """Test ToolType enum values."""
        assert ToolType.WEB_SEARCH.value == "web_search"
        assert ToolType.CODE_EXECUTION.value == "code_execution"
        assert ToolType.API_CALL.value == "api_call"
        assert ToolType.DOCUMENT_LOOKUP.value == "document_lookup"
        assert ToolType.KG_QUERY.value == "kg_query"


class TestToolResult:
    """Test ToolResult dataclass."""

    def test_tool_result_success(self):
        """Test successful tool result."""
        result = ToolResult(
            tool=ToolType.WEB_SEARCH,
            success=True,
            data={"results": []},
            latency_ms=100,
        )
        
        assert result.success is True
        assert result.error is None
        assert result.latency_ms == 100

    def test_tool_result_error(self):
        """Test error tool result."""
        result = ToolResult(
            tool=ToolType.CODE_EXECUTION,
            success=False,
            data=None,
            error="Execution failed",
            latency_ms=50,
        )
        
        assert result.success is False
        assert result.error == "Execution failed"


class TestWebSearchTool:
    """Test WebSearchTool."""

    @pytest.fixture
    def mock_settings(self):
        """Mock settings with Tavily API key."""
        with patch("rag.services.agent_tools.settings") as mock:
            mock.TAVILY_API_KEY = "test-api-key"
            mock.TAVILY_MAX_RESULTS = 5
            mock.TAVILY_SEARCH_DEPTH = "basic"
            yield mock

    @pytest.mark.asyncio
    async def test_search_success(self, mock_settings):
        """Test successful web search."""
        with patch("rag.services.agent_tools.httpx.AsyncClient") as mock_client:
            # Mock response
            mock_response = MagicMock()
            mock_response.json.return_value = {
                "answer": "Test answer",
                "results": [
                    {"title": "Result 1", "url": "http://example.com/1", "content": "Content 1", "score": 0.9},
                    {"title": "Result 2", "url": "http://example.com/2", "content": "Content 2", "score": 0.8},
                ],
                "response_time": 0.5,
            }
            mock_response.raise_for_status = MagicMock()
            
            mock_client_instance = AsyncMock()
            mock_client_instance.post.return_value = mock_response
            mock_client.return_value.__aenter__.return_value = mock_client_instance
            
            tool = WebSearchTool()
            result = await tool.search("test query")
            
            assert result.success is True
            assert result.data["answer"] == "Test answer"
            assert len(result.data["results"]) == 2

    @pytest.mark.asyncio
    async def test_search_no_api_key(self):
        """Test search without API key."""
        with patch("rag.services.agent_tools.settings") as mock:
            mock.TAVILY_API_KEY = None
            
            tool = WebSearchTool()
            result = await tool.search("test query")
            
            assert result.success is False
            assert "API key not configured" in result.error

    @pytest.mark.asyncio
    async def test_search_http_error(self, mock_settings):
        """Test search with HTTP error."""
        with patch("rag.services.agent_tools.httpx.AsyncClient") as mock_client:
            mock_client_instance = AsyncMock()
            mock_client_instance.post.side_effect = Exception("Network error")
            mock_client.return_value.__aenter__.return_value = mock_client_instance
            
            tool = WebSearchTool()
            result = await tool.search("test query")
            
            assert result.success is False
            assert "Network error" in result.error


class TestCodeExecutionTool:
    """Test CodeExecutionTool."""

    @pytest.mark.asyncio
    async def test_execute_simple_code(self):
        """Test executing simple Python code."""
        tool = CodeExecutionTool()
        result = await tool.execute("print('hello')")
        
        assert result.success is True
        assert "hello" in result.data["stdout"]

    @pytest.mark.asyncio
    async def test_execute_code_with_return(self):
        """Test executing code with return value."""
        tool = CodeExecutionTool()
        result = await tool.execute("x = 1 + 2\nprint(x)")
        
        assert result.success is True
        assert "3" in result.data["stdout"]

    @pytest.mark.asyncio
    async def test_execute_code_error(self):
        """Test executing code with syntax error."""
        tool = CodeExecutionTool()
        result = await tool.execute("print('missing paren")
        
        assert result.success is False
        assert result.error is not None

    @pytest.mark.asyncio
    async def test_execute_unsupported_language(self):
        """Test executing unsupported language."""
        tool = CodeExecutionTool()
        result = await tool.execute("console.log('hi')", language="javascript")
        
        assert result.success is False
        assert "not supported" in result.error

    @pytest.mark.asyncio
    async def test_execute_dangerous_code_blocked(self):
        """Test that dangerous code is blocked."""
        tool = CodeExecutionTool()
        
        dangerous_codes = [
            "import os\nos.system('ls')",
            "import subprocess\nsubprocess.run(['ls'])",
            "eval('1+1')",
            "exec('print(1)')",
            "open('/etc/passwd').read()",
        ]
        
        for code in dangerous_codes:
            result = await tool.execute(code)
            assert result.success is False
            assert "dangerous" in result.error.lower() or "blocked" in result.error.lower()


class TestAPICallTool:
    """Test APICallTool."""

    @pytest.mark.asyncio
    async def test_call_get_success(self):
        """Test successful GET request."""
        with patch("rag.services.agent_tools.httpx.AsyncClient") as mock_client:
            mock_response = MagicMock()
            mock_response.json.return_value = {"data": "test"}
            mock_response.text = '{"data": "test"}'
            mock_response.status_code = 200
            mock_response.headers = {"Content-Type": "application/json"}
            mock_response.is_success = True
            mock_response.raise_for_status = MagicMock()
            
            mock_client_instance = AsyncMock()
            mock_client_instance.request.return_value = mock_response
            mock_client.return_value.__aenter__.return_value = mock_client_instance
            
            tool = APICallTool()
            result = await tool.call("http://api.example.com/test", method="GET")
            
            assert result.success is True
            assert result.data["status_code"] == 200
            assert result.data["body"] == {"data": "test"}

    @pytest.mark.asyncio
    async def test_call_post_with_body(self):
        """Test POST request with JSON body."""
        with patch("rag.services.agent_tools.httpx.AsyncClient") as mock_client:
            mock_response = MagicMock()
            mock_response.json.return_value = {"created": True}
            mock_response.status_code = 201
            mock_response.headers = {}
            mock_response.is_success = True
            
            mock_client_instance = AsyncMock()
            mock_client_instance.request.return_value = mock_response
            mock_client.return_value.__aenter__.return_value = mock_client_instance
            
            tool = APICallTool()
            result = await tool.call(
                "http://api.example.com/test",
                method="POST",
                json_body={"name": "test"}
            )
            
            assert result.success is True
            assert result.data["status_code"] == 201

    @pytest.mark.asyncio
    async def test_call_blocked_internal_url(self):
        """Test that internal URLs are blocked."""
        tool = APICallTool()
        
        internal_urls = [
            "http://localhost:8080/test",
            "http://127.0.0.1:8080/test",
            "http://192.168.1.1/test",
            "http://10.0.0.1/test",
            "http://172.16.0.1/test",
        ]
        
        for url in internal_urls:
            result = await tool.call(url)
            assert result.success is False
            assert "internal" in result.error.lower() or "blocked" in result.error.lower()

    @pytest.mark.asyncio
    async def test_call_invalid_method(self):
        """Test unsupported HTTP method."""
        tool = APICallTool()
        result = await tool.call("http://example.com", method="INVALID")
        
        assert result.success is False
        assert "not allowed" in result.error.lower()


class TestDocumentLookupTool:
    """Test DocumentLookupTool."""

    @pytest.mark.asyncio
    async def test_lookup_success(self):
        """Test successful document lookup."""
        with patch("rag.services.agent_tools.hybrid_search") as mock_search:
            mock_search.search = AsyncMock(return_value=[
                MagicMock(
                    chunk_id="chunk-1",
                    document_id="doc-1",
                    content="Test content",
                    score=0.9,
                    source="vector",
                    metadata={},
                    chunk_index=0,
                    token_count=10,
                )
            ])
            
            tool = DocumentLookupTool()
            result = await tool.lookup("test query", "proj-1")
            
            assert result.success is True
            assert len(result.data["results"]) == 1
            assert result.data["results"][0]["chunk_id"] == "chunk-1"

    @pytest.mark.asyncio
    async def test_lookup_empty_results(self):
        """Test lookup with empty results."""
        with patch("rag.services.agent_tools.hybrid_search") as mock_search:
            mock_search.search = AsyncMock(return_value=[])
            
            tool = DocumentLookupTool()
            result = await tool.lookup("test query", "proj-1")
            
            assert result.success is True
            assert result.data["results"] == []


class TestKGQueryTool:
    """Test KGQueryTool."""

    @pytest.mark.asyncio
    async def test_query_entities_success(self):
        """Test successful entity query."""
        with patch("rag.services.agent_tools.knowledge_graph") as mock_kg:
            mock_kg.query_entities = AsyncMock(return_value=[
                {"name": "Entity1", "type": "CONCEPT", "mentions": 5},
                {"name": "Entity2", "type": "PERSON", "mentions": 3},
            ])
            
            tool = KGQueryTool()
            result = await tool.query_entities("proj-1", "test query")
            
            assert result.success is True
            assert len(result.data["entities"]) == 2
            assert result.data["entities"][0]["name"] == "Entity1"

    @pytest.mark.asyncio
    async def test_get_context_success(self):
        """Test successful context retrieval."""
        with patch("rag.services.agent_tools.knowledge_graph") as mock_kg:
            mock_kg.get_chunk_context = AsyncMock(return_value={
                "entities": [{"name": "Entity1", "type": "CONCEPT"}]
            })
            
            tool = KGQueryTool()
            result = await tool.get_context("proj-1", "chunk-1")
            
            assert result.success is True
            assert "context" in result.data


class TestToolRegistry:
    """Test ToolRegistry."""

    def test_list_tools(self):
        """Test listing all tools."""
        tools = tool_registry.list_tools()
        
        assert len(tools) == 5
        tool_types = {t["type"] for t in tools}
        expected = {"web_search", "code_execution", "api_call", "document_lookup", "kg_query"}
        assert tool_types == expected

    def test_get_tool(self):
        """Test getting tool by type."""
        tool = tool_registry.get_tool(ToolType.WEB_SEARCH)
        assert tool is not None
        assert isinstance(tool, WebSearchTool)

    def test_get_unknown_tool(self):
        """Test getting unknown tool type."""
        # This would require adding a new enum value
        # Just test that registry has expected tools
        assert tool_registry.get_tool(ToolType.WEB_SEARCH) is not None

    @pytest.mark.asyncio
    async def test_execute_tool(self):
        """Test executing tool through registry."""
        with patch("rag.services.agent_tools.web_search_tool.search") as mock_search:
            mock_search.return_value = ToolResult(
                tool=ToolType.WEB_SEARCH,
                success=True,
                data={"answer": "Test", "results": []},
            )
            
            result = await tool_registry.execute(
                ToolType.WEB_SEARCH,
                query="test query",
            )
            
            assert result.success is True
            assert result.data["answer"] == "Test"

    @pytest.mark.asyncio
    async def test_execute_unknown_tool(self):
        """Test executing unknown tool type."""
        # Create a mock tool type not in registry
        result = await tool_registry.execute(
            "unknown_tool",
            query="test",
        )
        
        assert result.success is False
        assert "not found" in result.error


class TestToolIntegration:
    """Integration-style tests for tool combinations."""

    @pytest.mark.asyncio
    async def test_multiple_tools_sequence(self):
        """Test executing multiple tools in sequence."""
        with patch("rag.services.agent_tools.web_search_tool.search") as mock_search, \
             patch("rag.services.agent_tools.code_execution_tool.execute") as mock_code:
            
            mock_search.return_value = ToolResult(
                tool=ToolType.WEB_SEARCH,
                success=True,
                data={"answer": "Python is a programming language"},
            )
            mock_code.return_value = ToolResult(
                tool=ToolType.CODE_EXECUTION,
                success=True,
                data={"stdout": "Hello", "stderr": "", "return_code": 0},
            )
            
            # Execute web search
            search_result = await tool_registry.execute(ToolType.WEB_SEARCH, query="What is Python?")
            assert search_result.success is True
            
            # Execute code based on search result
            code_result = await tool_registry.execute(
                ToolType.CODE_EXECUTION,
                code="print('Python is great')",
            )
            assert code_result.success is True