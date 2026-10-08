"""Document Processor - Multi-format document parsing and chunking."""
import os
import re
import uuid
from typing import List, Optional, BinaryIO
from dataclasses import dataclass
from abc import ABC, abstractmethod

from ..models.orm_models import Chunk
from ..config import settings


@dataclass
class ParsedDocument:
    """Result of document parsing."""
    content: str
    pages: List[dict]  # [{page_number, content, metadata}]
    metadata: dict
    page_count: int


class BaseParser(ABC):
    """Base class for document parsers."""
    
    @abstractmethod
    def parse(self, file_path: str) -> ParsedDocument:
        """Parse document and return structured content."""
        pass
    
    @abstractmethod
    def supports(self, file_path: str) -> bool:
        """Check if parser supports this file type."""
        pass


class PDFParser(BaseParser):
    """PDF parser using PyMuPDF (fitz)."""
    
    def supports(self, file_path: str) -> bool:
        return file_path.lower().endswith('.pdf')
    
    def parse(self, file_path: str) -> ParsedDocument:
        import fitz  # PyMuPDF
        
        doc = fitz.open(file_path)
        pages = []
        full_content = []
        
        for page_num in range(len(doc)):
            page = doc[page_num]
            text = page.get_text()
            
            if text.strip():
                pages.append({
                    'page_number': page_num + 1,
                    'content': text,
                    'metadata': {
                        'width': page.rect.width,
                        'height': page.rect.height,
                        'rotation': page.rotation
                    }
                })
                full_content.append(text)
        
        doc.close()
        
        return ParsedDocument(
            content='\n\n'.join(full_content),
            pages=pages,
            metadata={'parser': 'pymupdf', 'total_pages': len(pages)},
            page_count=len(pages)
        )


class DOCXParser(BaseParser):
    """DOCX parser using python-docx."""
    
    def supports(self, file_path: str) -> bool:
        return file_path.lower().endswith('.docx')
    
    def parse(self, file_path: str) -> ParsedDocument:
        from docx import Document
        
        doc = Document(file_path)
        paragraphs = []
        full_content = []
        
        for i, para in enumerate(doc.paragraphs):
            if para.text.strip():
                paragraphs.append({
                    'paragraph_index': i,
                    'content': para.text,
                    'style': para.style.name if para.style else 'Normal'
                })
                full_content.append(para.text)
        
        # Also extract tables
        tables_content = []
        for table in doc.tables:
            for row in table.rows:
                row_text = ' | '.join(cell.text for cell in row.cells)
                if row_text.strip():
                    tables_content.append(row_text)
        
        if tables_content:
            full_content.append('\n\n--- Tables ---\n\n' + '\n'.join(tables_content))
        
        return ParsedDocument(
            content='\n\n'.join(full_content),
            pages=[{
                'page_number': 1,
                'content': '\n\n'.join(full_content),
                'metadata': {'paragraphs': len(paragraphs), 'tables': len(doc.tables)}
            }],
            metadata={'parser': 'python-docx', 'paragraphs': len(paragraphs)},
            page_count=1
        )


class TextParser(BaseParser):
    """Plain text parser."""
    
    def supports(self, file_path: str) -> bool:
        return file_path.lower().endswith(('.txt', '.md', '.markdown', '.rst'))
    
    def parse(self, file_path: str) -> ParsedDocument:
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read()
        
        return ParsedDocument(
            content=content,
            pages=[{
                'page_number': 1,
                'content': content,
                'metadata': {}
            }],
            metadata={'parser': 'text', 'encoding': 'utf-8'},
            page_count=1
        )


class CodeParser(BaseParser):
    """Code file parser using Tree-sitter."""
    
    SUPPORTED_EXTENSIONS = {
        '.py': 'python',
        '.js': 'javascript',
        '.ts': 'typescript',
        '.jsx': 'javascript',
        '.tsx': 'typescript',
        '.java': 'java',
        '.cpp': 'cpp',
        '.c': 'c',
        '.h': 'c',
        '.cs': 'c_sharp',
        '.go': 'go',
        '.rs': 'rust',
        '.rb': 'ruby',
        '.php': 'php',
        '.swift': 'swift',
        '.kt': 'kotlin',
        '.scala': 'scala',
    }
    
    def supports(self, file_path: str) -> bool:
        ext = os.path.splitext(file_path)[1].lower()
        return ext in self.SUPPORTED_EXTENSIONS
    
    def parse(self, file_path: str) -> ParsedDocument:
        ext = os.path.splitext(file_path)[1].lower()
        language = self.SUPPORTED_EXTENSIONS.get(ext, 'python')
        
        try:
            from tree_sitter import Language, Parser
            import tree_sitter_languages
            
            # Get language
            lang = tree_sitter_languages.get_language(language)
            parser = Parser()
            parser.set_language(lang)
            
            with open(file_path, 'rb') as f:
                source_code = f.read()
            
            tree = parser.parse(source_code)
            
            # Extract functions, classes, imports
            chunks = self._extract_code_chunks(tree.root_node, source_code.decode('utf-8'), language)
            
            return ParsedDocument(
                content=source_code.decode('utf-8'),
                pages=[{
                    'page_number': 1,
                    'content': source_code.decode('utf-8'),
                    'metadata': {'language': language, 'chunks': len(chunks)}
                }],
                metadata={'parser': 'tree-sitter', 'language': language, 'chunks': len(chunks)},
                page_count=1
            )
        except Exception:
            # Fallback to plain text
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
            
            return ParsedDocument(
                content=content,
                pages=[{'page_number': 1, 'content': content, 'metadata': {}}],
                metadata={'parser': 'text-fallback'},
                page_count=1
            )
    
    def _extract_code_chunks(self, node, source: str, language: str) -> List[dict]:
        """Extract meaningful code chunks (functions, classes)."""
        chunks = []
        
        def traverse(node):
            if node.type in ('function_definition', 'class_definition', 'method_definition'):
                start = node.start_byte
                end = node.end_byte
                chunks.append({
                    'type': node.type,
                    'content': source[start:end],
                    'start_line': node.start_point[0] + 1,
                    'end_line': node.end_point[0] + 1,
                    'language': language
                })
            for child in node.children:
                traverse(child)
        
        traverse(node)
        return chunks


class ParserRegistry:
    """Registry of all document parsers."""
    
    def __init__(self):
        self.parsers: List[BaseParser] = [
            PDFParser(),
            DOCXParser(),
            TextParser(),
            CodeParser(),
        ]
    
    def get_parser(self, file_path: str) -> Optional[BaseParser]:
        """Get appropriate parser for file."""
        for parser in self.parsers:
            if parser.supports(file_path):
                return parser
        return None
    
    def parse(self, file_path: str) -> ParsedDocument:
        """Parse document using appropriate parser."""
        parser = self.get_parser(file_path)
        if not parser:
            raise ValueError(f"No parser found for file: {file_path}")
        return parser.parse(file_path)


# Global parser registry
parser_registry = ParserRegistry()