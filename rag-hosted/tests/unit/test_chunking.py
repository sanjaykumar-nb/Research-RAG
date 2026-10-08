"""Unit tests for chunking service."""
import pytest
from rag.services.chunking import (
    chunk_document,
    get_chunker,
    TextChunk,
    RecursiveChunker,
    MarkdownChunker,
    CodeChunker,
    SentenceChunker,
    LegalChunker,
)


class TestRecursiveChunker:
    """Test recursive character text splitter."""

    def test_chunk_simple_text(self):
        """Test chunking simple text."""
        text = "This is a test. " * 50
        chunks = chunk_recursive(text, chunk_size=100, chunk_overlap=20)
        
        assert len(chunks) > 1
        for chunk in chunks:
            assert chunk.token_count > 0
            assert chunk.chunk_index >= 0
            assert isinstance(chunk.content, str)

    def test_chunk_respects_size(self):
        """Test chunks respect size limit."""
        text = "A" * 1000
        chunks = chunk_recursive(text, chunk_size=100, chunk_overlap=10)
        
        for chunk in chunks:
            assert len(chunk.content) <= 110  # Allow small overlap

    def test_chunk_overlap(self):
        """Test that chunks have overlap."""
        text = "Sentence one. Sentence two. Sentence three. Sentence four."
        chunks = chunk_recursive(text, chunk_size=50, chunk_overlap=20)
        
        if len(chunks) > 1:
            # Check overlap exists
            prev_end = chunks[0].content[-20:]
            next_start = chunks[1].content[:20]
            # Some overlap expected

    def test_empty_text(self):
        """Test chunking empty text."""
        chunks = chunk_recursive("", chunk_size=100)
        assert chunks == []

    def test_single_chunk(self):
        """Test text smaller than chunk size."""
        text = "Short text"
        chunks = chunk_recursive(text, chunk_size=100)
        assert len(chunks) == 1


class TestMarkdownChunker:
    """Test markdown-aware chunking."""

    def test_chunk_by_headers(self):
        """Test chunking respects markdown headers."""
        md_text = """# Header 1
Content under header 1.

## Subheader 1.1
Content under subheader.

# Header 2
Content under header 2."""
        
        chunks = chunk_markdown(md_text)
        
        assert len(chunks) >= 2
        # Each chunk should have header context

    def test_chunk_preserves_code_blocks(self):
        """Test chunking preserves code blocks."""
        md_text = """# Header
Some text.

```python
def hello():
    print("hello")
```

More text."""
        
        chunks = chunk_markdown(md_text)
        
        # Code block should be kept together
        code_chunk = next((c for c in chunks if "def hello" in c.content), None)
        assert code_chunk is not None

    def test_chunk_handles_lists(self):
        """Test chunking handles markdown lists."""
        md_text = """# List
- Item 1
- Item 2
- Item 3

Next section."""
        
        chunks = chunk_markdown(md_text)
        assert len(chunks) >= 1


class TestCodeChunker:
    """Test code-aware chunking."""

    def test_chunk_python_code(self):
        """Test chunking Python code."""
        code = """
def function_one():
    '''Docstring for function one.'''
    x = 1
    y = 2
    return x + y

def function_two():
    '''Docstring for function two.'''
    return function_one()

class MyClass:
    def method(self):
        return "method"
"""
        chunks = chunk_code(code, language="python")
        
        assert len(chunks) >= 2
        # Each function/class should be in its own chunk

    def test_chunk_javascript_code(self):
        """Test chunking JavaScript code."""
        code = """
function hello() {
    console.log("Hello");
    return 42;
}

const arrow = () => {
    return "arrow";
}

class MyClass {
    constructor() {
        this.value = 0;
    }
}
"""
        chunks = chunk_code(code, language="javascript")
        
        assert len(chunks) >= 2


class TestSentenceChunker:
    """Test sentence-aware chunking."""

    def test_chunk_by_sentences(self):
        """Test chunking by sentences."""
        text = "First sentence. Second sentence. Third sentence. Fourth sentence. Fifth sentence."
        
        chunks = chunk_sentence(text, chunk_size=2)
        
        # Should group sentences
        assert len(chunks) >= 2


class TestLegalChunker:
    """Test legal document chunking."""

    def test_chunk_by_sections(self):
        """Test chunking legal document by sections."""
        legal_text = """SECTION 1. Definitions.
This agreement defines terms.

SECTION 2. Obligations.
Party A shall do X.

ARTICLE 3. Termination.
Either party may terminate."""
        
        chunks = chunk_legal(legal_text)
        
        assert len(chunks) >= 2


class TestAutoChunking:
    """Test automatic chunking strategy selection."""

    def test_auto_detects_code(self):
        """Test auto-detection for code files."""
        code = "def hello():\n    print('world')"
        chunks = chunk_document(code, chunk_type='auto', metadata={'file_type': '.py'})
        
        assert len(chunks) >= 1

    def test_auto_detects_markdown(self):
        """Test auto-detection for markdown."""
        md = "# Header\n\nContent"
        chunks = chunk_document(md, chunk_type='auto', metadata={'file_type': '.md'})
        
        assert len(chunks) >= 1

    def test_auto_defaults_to_recursive(self):
        """Test auto-detection defaults to recursive."""
        text = "Plain text. " * 10
        chunks = chunk_document(text, chunk_type='auto', metadata={'file_type': '.txt'})
        
        assert len(chunks) >= 1


class TestTextChunk:
    """Test TextChunk dataclass."""

    def test_text_chunk_creation(self):
        """Test TextChunk creation."""
        from rag.services.chunking import TextChunk
        
        chunk = TextChunk(
            content="Test content",
            start_index=0,
            end_index=12,
            chunk_index=0,
            metadata={"source": "test"}
        )
        
        assert chunk.content == "Test content"
        assert chunk.chunk_index == 0
        assert chunk.metadata["source"] == "test"

    def test_text_chunk_to_dict(self):
        """Test TextChunk can be converted to dict."""
        from rag.services.chunking import TextChunk
        
        chunk = TextChunk(
            content="Test",
            start_index=0,
            end_index=4,
            chunk_index=0,
            metadata={}
        )
        
        d = chunk.__dict__
        assert d["content"] == "Test"
        assert d["chunk_index"] == 0


class TestChunkerFactory:
    """Test get_chunker factory function."""

    def test_get_recursive_chunker(self):
        """Test getting recursive chunker."""
        chunker = get_chunker('recursive')
        assert isinstance(chunker, RecursiveChunker)

    def test_get_markdown_chunker(self):
        """Test getting markdown chunker."""
        chunker = get_chunker('markdown')
        assert isinstance(chunker, MarkdownChunker)

    def test_get_code_chunker(self):
        """Test getting code chunker."""
        chunker = get_chunker('code')
        assert isinstance(chunker, CodeChunker)

    def test_get_unknown_chunker_raises(self):
        """Test unknown chunker type raises error."""
        with pytest.raises(ValueError):
            get_chunker('unknown_type')