"""Unit tests for multimodal services."""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
import base64
import io
from PIL import Image

from rag.services.multimodal import (
    OCRService,
    TableExtractionService,
    DiagramAnalysisService,
    ImageFormat,
    OCRResult,
    TableResult,
    DiagramResult,
    ocr_service,
    table_extraction_service,
    diagram_analysis_service,
)


class TestImageFormat:
    """Test ImageFormat enum."""

    def test_image_format_values(self):
        """Test ImageFormat enum values."""
        assert ImageFormat.PNG.value == "png"
        assert ImageFormat.JPEG.value == "jpeg"
        assert ImageFormat.JPG.value == "jpg"
        assert ImageFormat.PDF.value == "pdf"
        assert ImageFormat.TIFF.value == "tiff"
        assert ImageFormat.BMP.value == "bmp"


class TestOCRResult:
    """Test OCRResult dataclass."""

    def test_ocr_result_creation(self):
        """Test OCRResult creation."""
        result = OCRResult(
            text="Extracted text",
            confidence=0.95,
            language="en",
            blocks=[{"bbox": [[0,0],[100,100]], "text": "Extracted text", "confidence": 0.95}],
            image_size=(800, 600),
            processing_time_ms=500,
        )
        
        assert result.text == "Extracted text"
        assert result.confidence == 0.95
        assert result.language == "en"
        assert len(result.blocks) == 1
        assert result.image_size == (800, 600)


class TestTableResult:
    """Test TableResult dataclass."""

    def test_table_result_creation(self):
        """Test TableResult creation."""
        result = TableResult(
            tables=[{"page": 1, "rows": 3, "cols": 4, "data": [["a","b"],["c","d"]]}],
            page_count=1,
            processing_time_ms=300,
        )
        
        assert len(result.tables) == 1
        assert result.page_count == 1
        assert result.tables[0]["rows"] == 3


class TestDiagramResult:
    """Test DiagramResult dataclass."""

    def test_diagram_result_creation(self):
        """Test DiagramResult creation."""
        result = DiagramResult(
            description="A flow chart",
            elements=[{"id": "1", "label": "Start", "shape": "circle"}],
            relationships=[{"source": "1", "target": "2", "label": "next"}],
            mermaid_code="graph TD\n  1((Start)) --> 2[Process]",
            processing_time_ms=400,
        )
        
        assert result.description == "A flow chart"
        assert len(result.elements) == 1
        assert "graph TD" in result.mermaid_code


class TestOCRService:
    """Test OCRService."""

    @pytest.fixture
    def sample_image(self):
        """Create a sample test image."""
        img = Image.new('RGB', (200, 100), color='white')
        # Add some text-like pattern
        from PIL import ImageDraw
        draw = ImageDraw.Draw(img)
        draw.text((10, 10), "Test OCR", fill='black')
        
        buf = io.BytesIO()
        img.save(buf, format='PNG')
        return buf.getvalue()

    @pytest.fixture
    def ocr_service_mock(self):
        """Create OCR service with mocked engines."""
        with patch("rag.services.multimodal.easyocr") as mock_easyocr, \
             patch("rag.services.multimodal.pytesseract") as mock_tesseract:
            
            # Mock EasyOCR reader
            mock_reader = MagicMock()
            mock_reader.readtext.return_value = [
                ([[10,10], [100,10], [100,30], [10,30]], "Test OCR", 0.95)
            ]
            mock_easyocr.Reader.return_value = mock_reader
            
            # Mock Tesseract
            mock_tesseract.get_tesseract_version.return_value = "5.0.0"
            mock_tesseract.image_to_data.return_value = {
                'text': ['Test', 'OCR'],
                'conf': [95, 95],
                'left': [10, 60],
                'top': [10, 10],
                'width': [50, 40],
                'height': [20, 20],
            }
            
            service = OCRService()
            yield service

    @pytest.mark.asyncio
    async def test_extract_text_with_easyocr(self, ocr_service_mock, sample_image):
        """Test OCR extraction with EasyOCR."""
        result = await ocr_service_mock.extract_text(
            sample_image,
            format=ImageFormat.PNG,
            languages=['en'],
        )
        
        assert isinstance(result, OCRResult)
        assert result.text == "Test OCR"
        assert result.confidence > 0
        assert result.language == "multi"

    @pytest.mark.asyncio
    async def test_extract_text_with_tesseract_fallback(self, sample_image):
        """Test OCR falls back to Tesseract when EasyOCR unavailable."""
        with patch("rag.services.multimodal.easyocr") as mock_easyocr, \
             patch("rag.services.multimodal.pytesseract") as mock_tesseract:
            
            # Make EasyOCR fail
            mock_easyocr.Reader.side_effect = ImportError("EasyOCR not installed")
            
            # Mock Tesseract
            mock_tesseract.get_tesseract_version.return_value = "5.0.0"
            mock_tesseract.image_to_data.return_value = {
                'text': ['Fallback', 'text'],
                'conf': [90, 90],
                'left': [10, 70],
                'top': [10, 10],
                'width': [50, 40],
                'height': [20, 20],
            }
            
            service = OCRService()
            result = await service.extract_text(sample_image, format=ImageFormat.PNG)
            
            assert isinstance(result, OCRResult)
            assert result.text == "Fallback text"

    @pytest.mark.asyncio
    async def test_extract_text_no_engine(self):
        """Test OCR when no engine available."""
        with patch("rag.services.multimodal.easyocr") as mock_easyocr, \
             patch("rag.services.multimodal.pytesseract") as mock_tesseract:
            
            mock_easyocr.Reader.side_effect = ImportError("EasyOCR not installed")
            mock_tesseract.get_tesseract_version.side_effect = Exception("Tesseract not installed")
            
            service = OCRService()
            
            # Create minimal image
            img = Image.new('RGB', (10, 10), color='white')
            buf = io.BytesIO()
            img.save(buf, format='PNG')
            image_data = buf.getvalue()
            
            result = await service.extract_text(image_data, format=ImageFormat.PNG)
            
            assert isinstance(result, OCRResult)
            assert result.text == ""
            assert result.confidence == 0.0

    @pytest.mark.asyncio
    async def test_extract_text_caching(self, ocr_service_mock, sample_image):
        """Test OCR result caching."""
        from rag.services.cache import cache_manager
        
        # Clear cache first
        await cache_manager.delete("ocr", "test_key")
        
        with patch.object(cache_manager, 'get') as mock_get, \
             patch.object(cache_manager, 'set') as mock_set:
            
            mock_get.return_value = None
            
            result = await ocr_service_mock.extract_text(sample_image)
            
            # Should cache the result
            mock_set.assert_called_once()

    @pytest.mark.asyncio
    async def test_extract_text_with_detail(self, ocr_service_mock, sample_image):
        """Test OCR with detailed output."""
        result = await ocr_service_mock.extract_text(
            sample_image,
            format=ImageFormat.PNG,
            detail=1,
        )
        
        assert isinstance(result.blocks, list)
        assert len(result.blocks) > 0
        assert "bbox" in result.blocks[0]
        assert "text" in result.blocks[0]
        assert "confidence" in result.blocks[0]


class TestTableExtractionService:
    """Test TableExtractionService."""

    @pytest.fixture
    def sample_pdf_with_tables(self):
        """Create a sample PDF with tables (minimal)."""
        # Just return minimal PDF bytes
        return b"%PDF-1.4\n1 0 obj\n<</Type/Catalog>>\nendobj\nxref\n0 1\n0000000000\n%%EOF"

    @pytest.fixture
    def table_service_mock(self):
        """Create table service with mocked transformer."""
        with patch("rag.services.multimodal.TableTransformerForObjectDetection") as mock_transformer, \
             patch("rag.services.multimodal.AutoImageProcessor") as mock_processor, \
             patch("rag.services.multimodal.pdfplumber") as mock_pdfplumber:
            
            # Mock transformer
            mock_model = MagicMock()
            mock_model.config.id2label = {0: "table"}
            
            # Mock processor
            mock_proc = MagicMock()
            mock_proc.post_process_object_detection.return_value = [{
                "scores": MagicMock(item=lambda: 0.9),
                "labels": MagicMock(item=lambda: 0),
                "boxes": MagicMock(tolist=lambda: [[10,10,100,100]]),
            }]
            
            mock_transformer.from_pretrained.return_value = mock_model
            mock_processor.from_pretrained.return_value = mock_proc
            
            # Mock pdfplumber
            mock_pdfplumber.open.return_value.__enter__.return_value.pages = [
                MagicMock(extract_tables=MagicMock(return_value=[
                    [["A", "B"], ["1", "2"]]
                ]))
            ]
            
            service = TableExtractionService()
            yield service

    @pytest.mark.asyncio
    async def test_extract_tables_from_image(self, table_service_mock):
        """Test table extraction from image."""
        img = Image.new('RGB', (200, 200), color='white')
        buf = io.BytesIO()
        img.save(buf, format='PNG')
        image_data = buf.getvalue()
        
        result = await table_service_mock.extract_tables(image_data, format=ImageFormat.PNG)
        
        assert isinstance(result, TableResult)
        assert result.page_count >= 0
        assert isinstance(result.tables, list)

    @pytest.mark.asyncio
    async def test_extract_tables_from_pdf(self, table_service_mock, sample_pdf_with_tables):
        """Test table extraction from PDF."""
        result = await table_service_mock.extract_tables(
            sample_pdf_with_tables,
            format=ImageFormat.PDF,
        )
        
        assert isinstance(result, TableResult)
        assert result.page_count >= 0


class TestDiagramAnalysisService:
    """Test DiagramAnalysisService."""

    @pytest.fixture
    def diagram_service_mock(self):
        """Create diagram service with mocked LLM."""
        with patch("rag.services.multimodal.ChatGoogleGenerativeAI") as mock_gemini:
            mock_llm = AsyncMock()
            mock_llm.ainvoke.return_value = MagicMock(content=json.dumps({
                "description": "A simple flowchart",
                "elements": [
                    {"id": "1", "label": "Start", "shape": "circle"},
                    {"id": "2", "label": "Process", "shape": "rect"},
                ],
                "relationships": [
                    {"source": "1", "target": "2", "label": "next"},
                ],
            }))
            mock_gemini.return_value = mock_llm
            
            with patch("rag.services.multimodal.settings") as mock_settings:
                mock_settings.GEMINI_API_KEY = "test-key"
                
                service = DiagramAnalysisService()
                yield service

    @pytest.mark.asyncio
    async def test_analyze_diagram(self, diagram_service_mock):
        """Test diagram analysis."""
        img = Image.new('RGB', (200, 200), color='white')
        buf = io.BytesIO()
        img.save(buf, format='PNG')
        image_data = buf.getvalue()
        
        result = await diagram_service_mock.analyze_diagram(image_data, format=ImageFormat.PNG)
        
        assert isinstance(result, DiagramResult)
        assert result.description == "A simple flowchart"
        assert len(result.elements) == 2
        assert len(result.relationships) == 1
        assert result.mermaid_code is not None
        assert "graph TD" in result.mermaid_code

    @pytest.mark.asyncio
    async def test_analyze_diagram_no_gemini(self):
        """Test diagram analysis without Gemini API key."""
        with patch("rag.services.multimodal.settings") as mock_settings:
            mock_settings.GEMINI_API_KEY = None
            
            service = DiagramAnalysisService()
            
            img = Image.new('RGB', (100, 100), color='white')
            buf = io.BytesIO()
            img.save(buf, format='PNG')
            image_data = buf.getvalue()
            
            result = await service.analyze_diagram(image_data)
            
            assert isinstance(result, DiagramResult)
            assert result.description == "Diagram analysis not available"
            assert result.mermaid_code is None

    def test_generate_mermaid(self):
        """Test Mermaid code generation."""
        service = DiagramAnalysisService()
        
        elements = [
            {"id": "1", "label": "Start", "shape": "circle"},
            {"id": "2", "label": "Decision", "shape": "diamond"},
            {"id": "3", "label": "End", "shape": "rect"},
        ]
        relationships = [
            {"source": "1", "target": "2", "label": "yes"},
            {"source": "2", "target": "3", "label": "no"},
        ]
        
        mermaid = service._generate_mermaid(elements, relationships)
        
        assert mermaid is not None
        assert "graph TD" in mermaid
        assert "1((Start))" in mermaid
        assert "2{Decision}" in mermaid
        assert "3[End]" in mermaid
        assert "1 -->|yes| 2" in mermaid
        assert "2 -->|no| 3" in mermaid


class TestMultimodalIntegration:
    """Integration tests for multimodal services."""

    @pytest.mark.asyncio
    async def test_ocr_then_table_extraction(self):
        """Test OCR then table extraction pipeline."""
        with patch("rag.services.multimodal.easyocr") as mock_easyocr, \
             patch("rag.services.multimodal.TableTransformerForObjectDetection") as mock_transformer, \
             patch("rag.services.multimodal.AutoImageProcessor") as mock_processor:
            
            # Mock OCR
            mock_reader = MagicMock()
            mock_reader.readtext.return_value = [
                ([[10,10], [100,10], [100,30], [10,30]], "Table Data", 0.95)
            ]
            mock_easyocr.Reader.return_value = mock_reader
            
            # Mock table extraction
            mock_model = MagicMock()
            mock_model.config.id2label = {0: "table"}
            mock_transformer.from_pretrained.return_value = mock_model
            
            mock_proc = MagicMock()
            mock_proc.post_process_object_detection.return_value = [{
                "scores": MagicMock(item=lambda: 0.9),
                "labels": MagicMock(item=lambda: 0),
                "boxes": MagicMock(tolist=lambda: [[10,10,100,100]]),
            }]
            mock_processor.from_pretrained.return_value = mock_proc
            
            # Run pipeline
            img = Image.new('RGB', (200, 200), color='white')
            buf = io.BytesIO()
            img.save(buf, format='PNG')
            image_data = buf.getvalue()
            
            ocr_result = await ocr_service.extract_text(image_data)
            table_result = await table_extraction_service.extract_tables(image_data)
            
            assert isinstance(ocr_result, OCRResult)
            assert isinstance(table_result, TableResult)

    @pytest.mark.asyncio
    async def test_diagram_to_mermaid(self):
        """Test diagram analysis to Mermaid conversion."""
        with patch("rag.services.multimodal.ChatGoogleGenerativeAI") as mock_gemini, \
             patch("rag.services.multimodal.settings") as mock_settings:
            
            mock_settings.GEMINI_API_KEY = "test-key"
            mock_llm = AsyncMock()
            mock_llm.ainvoke.return_value = MagicMock(content=json.dumps({
                "description": "Test diagram",
                "elements": [{"id": "1", "label": "A", "shape": "rect"}],
                "relationships": [],
            }))
            mock_gemini.return_value = mock_llm
            
            img = Image.new('RGB', (200, 200), color='white')
            buf = io.BytesIO()
            img.save(buf, format='PNG')
            image_data = buf.getvalue()
            
            result = await diagram_analysis_service.analyze_diagram(image_data)
            
            assert result.mermaid_code is not None
            assert "graph TD" in result.mermaid_code