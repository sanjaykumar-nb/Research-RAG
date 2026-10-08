"""Chunking Strategies for document segmentation."""
import re
from typing import List, Optional
from dataclasses import dataclass
from abc import ABC, abstractmethod

from ..config import settings


@dataclass
class TextChunk:
    """A chunk of text with metadata."""
    content: str
    start_index: int
    end_index: int
    chunk_index: int
    metadata: dict


class BaseChunker(ABC):
    """Base class for text chunking strategies."""
    
    def __init__(self, chunk_size: int = None, chunk_overlap: int = None):
        self.chunk_size = chunk_size or getattr(settings, 'CHUNK_SIZE', 1000)
        self.chunk_overlap = chunk_overlap or getattr(settings, 'CHUNK_OVERLAP', 200)
    
    @abstractmethod
    def chunk(self, text: str, metadata: dict = None) -> List[TextChunk]:
        """Split text into chunks."""
        pass


class RecursiveChunker(BaseChunker):
    """Recursive character text splitter - splits by separators in order of preference."""
    
    def __init__(self, chunk_size: int = None, chunk_overlap: int = None, separators: List[str] = None):
        super().__init__(chunk_size, chunk_overlap)
        self.separators = separators or [
            "\n\n",      # Paragraphs
            "\n",        # Lines
            ". ",        # Sentences
            "! ",        # Exclamation
            "? ",        # Questions
            "; ",        # Semicolons
            ", ",        # Commas
            " ",         # Words
            ""           # Characters
        ]
    
    def chunk(self, text: str, metadata: dict = None) -> List[dict]:
        if not text or not text.strip():
            return []
        
        chunks = self._split_text(text)
        
        # Merge small chunks with overlap
        merged_chunks = self._merge_chunks(chunks)
        
        result = []
        for i, chunk in enumerate(merged_chunks):
            result.append({
                'content': chunk,
                'chunk_index': i,
                'token_count': len(chunk.split()),  # Rough token estimate
                'metadata': {
                    **(metadata or {}),
                    'chunk_method': 'recursive',
                    'chunk_size': self.chunk_size,
                    'chunk_overlap': self.chunk_overlap
                }
            })
        
        return result
    
    def _split_text(self, text: str) -> List[str]:
        """Recursively split text by separators."""
        if len(text) <= self.chunk_size:
            return [text]
        
        for separator in self.separators:
            if separator == "":
                # Character-level split
                return [text[i:i + self.chunk_size] for i in range(0, len(text), self.chunk_size - self.chunk_overlap)]
            
            parts = text.split(separator)
            if len(parts) > 1:
                # Rejoin with separator and recurse
                result = []
                current = ""
                
                for part in parts:
                    if current and len(current) + len(separator) + len(part) > self.chunk_size:
                        if current:
                            result.append(current)
                        current = part
                    else:
                        if current:
                            current += separator + part
                        else:
                            current = part
                
                if current:
                    result.append(current)
                
                # Recurse on parts that are still too large
                final_result = []
                for part in result:
                    if len(part) > self.chunk_size:
                        final_result.extend(self._split_text(part))
                    else:
                        final_result.append(part)
                
                return final_result
        
        # No separator worked, force split
        return [text[i:i + self.chunk_size] for i in range(0, len(text), self.chunk_size - self.chunk_overlap)]
    
    def _merge_chunks(self, chunks: List[str]) -> List[str]:
        """Merge chunks with overlap."""
        if not chunks:
            return []
        
        if len(chunks) == 1:
            return chunks
        
        merged = [chunks[0]]
        
        for chunk in chunks[1:]:
            last = merged[-1]
            
            # Try to find overlap
            overlap_size = min(self.chunk_overlap, len(last), len(chunk))
            overlap_found = False
            
            for i in range(overlap_size, 0, -1):
                if last[-i:] == chunk[:i]:
                    merged[-1] = last + chunk[i:]
                    overlap_found = True
                    break
            
            if not overlap_found:
                merged.append(chunk)
        
        return merged


class SentenceChunker(BaseChunker):
    """Sentence-aware chunking using regex."""
    
    def __init__(self, chunk_size: int = None, chunk_overlap: int = None):
        super().__init__(chunk_size, chunk_overlap)
        # Sentence boundary pattern
        self.sentence_pattern = re.compile(r'(?<=[.!?])\s+(?=[A-Z])')
    
    def chunk(self, text: str, metadata: dict = None) -> List[dict]:
        if not text or not text.strip():
            return []
        
        # Split into sentences
        sentences = self.sentence_pattern.split(text)
        sentences = [s.strip() for s in sentences if s.strip()]
        
        if not sentences:
            return []
        
        chunks = []
        current_chunk = ""
        current_tokens = 0
        chunk_index = 0
        
        for sentence in sentences:
            sentence_tokens = len(sentence.split())
            
            if current_tokens + sentence_tokens > self.chunk_size and current_chunk:
                # Save current chunk
                chunks.append({
                    'content': current_chunk.strip(),
                    'chunk_index': chunk_index,
                    'token_count': current_tokens,
                    'metadata': {
                        'chunk_method': 'sentence',
                        'chunk_size': self.chunk_size,
                        'chunk_overlap': self.chunk_overlap
                    }
                })
                chunk_index += 1
                
                # Start new chunk with overlap
                overlap_text = self._get_overlap(current_chunk)
                current_chunk = overlap_text + " " + sentence
                current_tokens = len(current_chunk.split())
            else:
                if current_chunk:
                    current_chunk += " " + sentence
                else:
                    current_chunk = sentence
                current_tokens += sentence_tokens
        
        # Add final chunk
        if current_chunk.strip():
            chunks.append({
                'content': current_chunk.strip(),
                'chunk_index': chunk_index,
                'token_count': len(current_chunk.split()),
                'metadata': {
                    'chunk_method': 'sentence',
                    'chunk_size': self.chunk_size,
                    'chunk_overlap': self.chunk_overlap
                }
            })
        
        return chunks
    
    def _get_overlap(self, text: str) -> str:
        """Get last N words for overlap."""
        words = text.split()
        overlap_words = min(self.chunk_overlap, len(words))
        return " ".join(words[-overlap_words:]) if overlap_words > 0 else ""


class CodeChunker(BaseChunker):
    """AST-aware code chunking."""
    
    def __init__(self, chunk_size: int = None, chunk_overlap: int = None):
        super().__init__(chunk_size, chunk_overlap)
    
    def chunk(self, text: str, metadata: dict = None) -> List[dict]:
        """Chunk code by functions/classes with fallback to recursive."""
        language = (metadata or {}).get('language', 'python')
        
        try:
            from tree_sitter import Language, Parser
            import tree_sitter_languages
            
            lang = tree_sitter_languages.get_language(metadata.get('language', 'python'))
            parser = Parser()
            parser.set_language(Language(lang))
            
            tree = parser.parse(text.encode('utf-8'))
            chunks = self._extract_code_chunks(tree.root_node, text, language)
            
            if chunks:
                return chunks
        except Exception:
            pass
        
        # Fallback to recursive chunking
        recursive = RecursiveChunker(self.chunk_size, self.chunk_overlap)
        return recursive.chunk(text, metadata)
    
    def _extract_code_chunks(self, node, source: str, language: str) -> List[dict]:
        """Extract code chunks by AST nodes (functions, classes)."""
        chunks = []
        
        def traverse(node):
            if node.type in ('function_definition', 'class_definition', 'method_definition', 'function_declaration', 'class_declaration'):
                start = node.start_byte
                end = node.end_byte
                content = source[start:end]
                
                # Get name
                name = "unknown"
                for child in node.children:
                    if child.type in ('identifier', 'name'):
                        name = source[child.start_byte:child.end_byte]
                        break
                
                chunks.append({
                    'content': content,
                    'chunk_index': len(chunks),
                    'token_count': len(content.split()),
                    'metadata': {
                        'chunk_method': 'ast',
                        'node_type': node.type,
                        'name': name,
                        'language': language,
                        'start_line': node.start_point[0] + 1,
                        'end_line': node.end_point[0] + 1
                    }
                })
            
            for child in node.children:
                traverse(child)
        
        chunks = []
        traverse(node)
        return chunks


class MarkdownChunker(BaseChunker):
    """Markdown-aware chunking by headers."""
    
    def chunk(self, text: str, metadata: dict = None) -> List[dict]:
        """Split markdown by headers while preserving hierarchy."""
        # Split by headers
        header_pattern = re.compile(r'^(#{1,6})\s+(.+)$', re.MULTILINE)
        
        matches = list(header_pattern.finditer(text))
        
        if not matches:
            # No headers, fall back to recursive
            recursive = RecursiveChunker(self.chunk_size, self.chunk_overlap)
            return recursive.chunk(text, metadata)
        
        chunks = []
        last_end = 0
        chunk_index = 0
        
        for i, match in enumerate(matches):
            start = match.start()
            
            if start > last_end:
                # Content before header
                content = text[last_end:start].strip()
                if content:
                    chunks.append({
                        'content': content,
                        'chunk_index': len(chunks),
                        'token_count': len(content.split()),
                        'metadata': {'chunk_method': 'markdown', 'section': 'preamble'}
                    })
            
            # Find next header or end
            next_start = matches[i + 1].start() if i + 1 < len(matches) else len(text)
            section_content = text[match.start():next_start].strip()
            
            if section_content:
                # If section is too large, split recursively
                if len(section_content) > self.chunk_size:
                    recursive = RecursiveChunker(self.chunk_size, self.chunk_overlap)
                    sub_chunks = recursive.chunk(section_content, {'chunk_method': 'markdown-recursive'})
                    for sc in sub_chunks:
                        sc['chunk_index'] = len(chunks)
                        chunks.append(sc)
                else:
                    chunks.append({
                        'content': section_content,
                        'chunk_index': len(chunks),
                        'token_count': len(section_content.split()),
                        'metadata': {
                            'chunk_method': 'markdown',
                            'header': match.group(2),
                            'level': len(match.group(1))
                        }
                    })
            
            last_end = match.end()
        
        # Handle content after last header
        if last_end < len(text):
            content = text[last_end:].strip()
            if content:
                chunks.append({
                    'content': content,
                    'chunk_index': len(chunks),
                    'token_count': len(content.split()),
                    'metadata': {'chunk_method': 'markdown', 'section': 'postamble'}
                })
        
        # Update chunk indices
        for i, chunk in enumerate(chunks):
            chunk['chunk_index'] = i
        
        return chunks


class LegalChunker(BaseChunker):
    """Legal document chunking - preserves clauses, sections, articles."""
    
    def __init__(self, chunk_size: int = None, chunk_overlap: int = None):
        super().__init__(chunk_size, chunk_overlap)
        # Legal document patterns
        self.section_pattern = re.compile(
            r'(?:^|\n)(?:Article|Section|Clause|Article\s+\d+|Section\s+\d+\.?\d*|Clause\s+\d+)\s*[.:]\s*',
            re.IGNORECASE | re.MULTILINE
        )
        self.numbered_pattern = re.compile(r'(?:^|\n)(\d+\.\d+(?:\.\d+)*)\s+', re.MULTILINE)
    
    def chunk(self, text: str, metadata: dict = None) -> List[dict]:
        # Find legal structure markers
        sections = []
        
        # Find section headers
        for match in self.section_pattern.finditer(text):
            sections.append(('section', match.start(), match.group()))
        
        # Find numbered clauses
        for match in self.numbered_pattern.finditer(text):
            sections.append(('numbered', match.start(), match.group(1)))
        
        # Sort by position
        sections.sort(key=lambda x: x[1])
        
        if not sections:
            # No legal structure found, fall back to recursive
            recursive = RecursiveChunker(self.chunk_size, self.chunk_overlap)
            return recursive.chunk(text, metadata)
        
        chunks = []
        last_end = 0
        chunk_index = 0
        
        for i, (stype, start, label) in enumerate(sections):
            if start > last_end:
                content = text[last_end:start].strip()
                if content:
                    chunks.append({
                        'content': content,
                        'chunk_index': len(chunks),
                        'token_count': len(content.split()),
                        'metadata': {'chunk_method': 'legal', 'type': 'preamble'}
                    })
            
            # Find end of this section
            next_start = sections[i + 1][1] if i + 1 < len(sections) else len(text)
            content = text[start:next_start].strip()
            
            if content:
                # If too large, split
                if len(content) > self.chunk_size:
                    recursive = RecursiveChunker(self.chunk_size, self.chunk_overlap)
                    sub = recursive.chunk(content, {'chunk_method': 'legal-recursive'})
                    for sc in sub:
                        sc['chunk_index'] = len(chunks)
                        chunks.append(sc)
                else:
                    chunks.append({
                        'content': content,
                        'chunk_index': len(chunks),
                        'token_count': len(content.split()),
                        'metadata': {
                            'chunk_method': 'legal',
                            'type': stype,
                            'label': label
                        }
                    })
            
            last_end = start
        
        # Handle remaining content
        if last_end < len(text):
            content = text[last_end:].strip()
            if content:
                chunks.append({
                    'content': content,
                    'chunk_index': len(chunks),
                    'token_count': len(content.split()),
                    'metadata': {'chunk_method': 'legal', 'type': 'postamble'}
                })
        
        # Renumber chunks
        for i, chunk in enumerate(chunks):
            chunk['chunk_index'] = i
        
        return chunks


def get_chunker(chunk_type: str = 'recursive', **kwargs) -> BaseChunker:
    """Factory function to get chunker by type."""
    chunkers = {
        'recursive': RecursiveChunker,
        'sentence': SentenceChunker,
        'code': CodeChunker,
        'markdown': MarkdownChunker,
        'legal': LegalChunker,
    }
    
    chunker_class = chunkers.get(chunk_type, RecursiveChunker)
    return chunker_class(**kwargs)


def chunk_document(text: str, chunk_type: str = 'auto', metadata: dict = None, **kwargs) -> List[dict]:
    """Main entry point for document chunking."""
    # Auto-detect chunker type
    if chunk_type == 'auto':
        if metadata:
            file_type = metadata.get('file_type', '').lower()
            parser = metadata.get('parser', '').lower()
            
            if parser == 'tree-sitter' or file_type in ('.py', '.js', '.ts', '.java', '.cpp', '.cs', '.go', '.rs'):
                chunk_type = 'code'
            elif file_type in ('.md', '.markdown'):
                chunk_type = 'markdown'
            elif metadata.get('domain') == 'legal' or file_type in ('.legal', '.contract'):
                chunk_type = 'legal'
            elif parser in ('sentence', 'nltk', 'spacy'):
                chunk_type = 'sentence'
            else:
                chunk_type = 'recursive'
        else:
            chunk_type = 'recursive'
    
    chunker = get_chunker(chunk_type, **kwargs)
    return chunker.chunk(text, metadata)