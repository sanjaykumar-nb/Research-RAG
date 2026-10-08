"""Unit tests for evaluation framework."""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
import json
import uuid

from rag.services.evaluation import (
    EvaluationRunner,
    FaithfulnessEvaluator,
    AnswerRelevancyEvaluator,
    ContextPrecisionEvaluator,
    ContextRecallEvaluator,
    ContextEntityRecallEvaluator,
    NoiseSensitivityEvaluator,
    ResponseCompletenessEvaluator,
    TestCase,
    EvaluationResult,
    EvaluationSummary,
    MetricType,
    load_test_cases,
    create_sample_test_cases,
    evaluation_runner,
)


class TestMetricType:
    """Test MetricType enum."""

    def test_metric_type_values(self):
        """Test MetricType enum values."""
        assert MetricType.FAITHFULNESS.value == "faithfulness"
        assert MetricType.ANSWER_RELEVANCY.value == "answer_relevancy"
        assert MetricType.CONTEXT_PRECISION.value == "context_precision"
        assert MetricType.CONTEXT_RECALL.value == "context_recall"
        assert MetricType.CONTEXT_ENTITY_RECALL.value == "context_entity_recall"
        assert MetricType.NOISE_SENSITIVITY.value == "noise_sensitivity"
        assert MetricType.RESPONSE_COMPLETENESS.value == "response_completeness"


class TestTestCase:
    """Test TestCase dataclass."""

    def test_test_case_creation(self):
        """Test TestCase creation."""
        tc = TestCase(
            id="tc-1",
            question="What is Python?",
            ground_truth="Python is a programming language.",
            context=["Python is a high-level language."],
            expected_entities=["Python", "programming language"],
            metadata={"domain": "code"},
            project_id="proj-1",
        )
        
        assert tc.id == "tc-1"
        assert tc.question == "What is Python?"
        assert tc.ground_truth == "Python is a programming language."
        assert len(tc.context) == 1
        assert len(tc.expected_entities) == 2

    def test_test_case_defaults(self):
        """Test TestCase with default values."""
        tc = TestCase(
            id="tc-2",
            question="Test question",
            ground_truth="",
        )
        
        assert tc.context == []
        assert tc.expected_entities == []
        assert tc.metadata == {}
        assert tc.project_id is None


class TestFaithfulnessEvaluator:
    """Test FaithfulnessEvaluator."""

    @pytest.mark.asyncio
    async def test_evaluate_faithful_answer(self):
        """Test evaluating a faithful answer."""
        evaluator = FaithfulnessEvaluator()
        
        tc = TestCase(
            id="tc-1",
            question="What is Python?",
            ground_truth="Python is a programming language.",
            context=["Python is a high-level programming language."],
        )
        
        answer = "Python is a high-level programming language used for many purposes."
        score = await evaluator.evaluate(tc, answer, ["Python is a high-level programming language."])
        
        assert 0.0 <= score <= 1.0

    @pytest.mark.asyncio
    async def test_evaluate_hallucinated_answer(self):
        """Test evaluating a hallucinated answer."""
        evaluator = FaithfulnessEvaluator()
        
        tc = TestCase(
            id="tc-1",
            question="What is Python?",
            ground_truth="Python is a programming language.",
            context=["Python is a high-level programming language."],
        )
        
        # Answer contains info not in context
        answer = "Python was created by Guido van Rossum in 1991 and is used for web development."
        score = await evaluator.evaluate(tc, answer, ["Python is a high-level programming language."])
        
        assert 0.0 <= score <= 1.0

    @pytest.mark.asyncio
    async def test_evaluate_empty_context(self):
        """Test evaluating with empty context."""
        evaluator = FaithfulnessEvaluator()
        
        tc = TestCase(
            id="tc-1",
            question="What is Python?",
            ground_truth="Python is a programming language.",
            context=[],
        )
        
        answer = "Python is a snake."
        score = await evaluator.evaluate(tc, answer, [])
        
        assert 0.0 <= score <= 1.0


class TestAnswerRelevancyEvaluator:
    """Test AnswerRelevancyEvaluator."""

    @pytest.mark.asyncio
    async def test_evaluate_relevant_answer(self):
        """Test evaluating a relevant answer."""
        evaluator = AnswerRelevancyEvaluator()
        
        tc = TestCase(
            id="tc-1",
            question="What is Python?",
            ground_truth="",
            context=[],
        )
        
        answer = "Python is a high-level programming language used for web development and data science."
        score = await evaluator.evaluate(tc, answer, [])
        
        assert 0.0 <= score <= 1.0

    @pytest.mark.asyncio
    async def test_evaluate_irrelevant_answer(self):
        """Test evaluating an irrelevant answer."""
        evaluator = AnswerRelevancyEvaluator()
        
        tc = TestCase(
            id="tc-1",
            question="What is Python?",
            ground_truth="",
            context=[],
        )
        
        answer = "The weather is nice today."
        score = await evaluator.evaluate(tc, answer, [])
        
        assert 0.0 <= score <= 1.0

    @pytest.mark.asyncio
    async def test_evaluate_empty_question(self):
        """Test evaluating with empty question."""
        evaluator = AnswerRelevancyEvaluator()
        
        tc = TestCase(
            id="tc-1",
            question="",
            ground_truth="",
            context=[],
        )
        
        answer = "Some answer."
        score = await evaluator.evaluate(tc, answer, [])
        
        assert score == 0.5  # Default for empty question


class TestContextPrecisionEvaluator:
    """Test ContextPrecisionEvaluator."""

    @pytest.mark.asyncio
    async def test_evaluate_high_precision(self):
        """Test evaluating high precision context."""
        evaluator = ContextPrecisionEvaluator()
        
        tc = TestCase(
            id="tc-1",
            question="What is Python?",
            ground_truth="Python is a programming language.",
            context=[],
        )
        
        retrieved = [
            "Python is a high-level programming language.",
            "It was created by Guido van Rossum.",
            "Python is used for web development.",
        ]
        
        score = await evaluator.evaluate(tc, "Python is a programming language.", retrieved)
        
        assert 0.0 <= score <= 1.0

    @pytest.mark.asyncio
    async def test_evaluate_low_precision(self):
        """Test evaluating low precision context."""
        evaluator = ContextPrecisionEvaluator()
        
        tc = TestCase(
            id="tc-1",
            question="What is Python?",
            ground_truth="Python is a programming language.",
            context=[],
        )
        
        retrieved = [
            "Java is a programming language.",
            "C++ is used for systems programming.",
            "The weather is nice.",
        ]
        
        score = await evaluator.evaluate(tc, "Python is a programming language.", retrieved)
        
        assert 0.0 <= score <= 1.0

    @pytest.mark.asyncio
    async def test_evaluate_empty_retrieved(self):
        """Test evaluating empty retrieved context."""
        evaluator = ContextPrecisionEvaluator()
        
        tc = TestCase(
            id="tc-1",
            question="What is Python?",
            ground_truth="",
            context=[],
        )
        
        score = await evaluator.evaluate(tc, "Answer", [])
        
        assert score == 0.0


class TestContextRecallEvaluator:
    """Test ContextRecallEvaluator."""

    @pytest.mark.asyncio
    async def test_evaluate_high_recall(self):
        """Test evaluating high recall context."""
        evaluator = ContextRecallEvaluator()
        
        tc = TestCase(
            id="tc-1",
            question="What is Python?",
            ground_truth="Python is a high-level programming language created by Guido van Rossum.",
            context=[],
        )
        
        retrieved = [
            "Python is a high-level programming language.",
            "It was created by Guido van Rossum in 1991.",
        ]
        
        score = await evaluator.evaluate(tc, "Answer", retrieved)
        
        assert 0.0 <= score <= 1.0

    @pytest.mark.asyncio
    async def test_evaluate_low_recall(self):
        """Test evaluating low recall context."""
        evaluator = ContextRecallEvaluator()
        
        tc = TestCase(
            id="tc-1",
            question="What is Python?",
            ground_truth="Python is a high-level programming language created by Guido van Rossum in 1991.",
            context=[],
        )
        
        retrieved = [
            "Python is a snake.",
            "It lives in the jungle.",
        ]
        
        score = await evaluator.evaluate(tc, "Answer", retrieved)
        
        assert 0.0 <= score <= 1.0


class TestContextEntityRecallEvaluator:
    """Test ContextEntityRecallEvaluator."""

    @pytest.mark.asyncio
    async def test_evaluate_entities_found(self):
        """Test evaluating when expected entities are found."""
        evaluator = ContextEntityRecallEvaluator()
        
        tc = TestCase(
            id="tc-1",
            question="What is Python?",
            ground_truth="",
            context=[],
            expected_entities=["Python", "Guido van Rossum", "programming language"],
        )
        
        retrieved = [
            "Python is a programming language created by Guido van Rossum.",
        ]
        
        score = await evaluator.evaluate(tc, "Answer", retrieved)
        
        assert 0.0 <= score <= 1.0

    @pytest.mark.asyncio
    async def test_evaluate_no_entities(self):
        """Test evaluating with no expected entities."""
        evaluator = ContextEntityRecallEvaluator()
        
        tc = TestCase(
            id="tc-1",
            question="What is Python?",
            ground_truth="",
            context=[],
            expected_entities=[],
        )
        
        score = await evaluator.evaluate(tc, "Answer", [])
        
        assert score == 0.5  # Default when no entities to check


class TestResponseCompletenessEvaluator:
    """Test ResponseCompletenessEvaluator."""

    @pytest.mark.asyncio
    async def test_evaluate_complete_answer(self):
        """Test evaluating complete answer."""
        evaluator = ResponseCompletenessEvaluator()
        
        tc = TestCase(
            id="tc-1",
            question="Explain what Python is and its main features.",
            ground_truth="Python is a high-level programming language with dynamic typing, garbage collection, and extensive standard library.",
            context=[],
        )
        
        answer = "Python is a high-level programming language with dynamic typing, automatic garbage collection, and an extensive standard library. It supports multiple paradigms including procedural, object-oriented, and functional programming."
        
        score = await evaluator.evaluate(tc, answer, [])
        
        assert 0.0 <= score <= 1.0

    @pytest.mark.asyncio
    async def test_evaluate_incomplete_answer(self):
        """Test evaluating incomplete answer."""
        evaluator = ResponseCompletenessEvaluator()
        
        tc = TestCase(
            id="tc-1",
            question="Explain Python's features.",
            ground_truth="Python has dynamic typing, garbage collection, and extensive library.",
            context=[],
        )
        
        answer = "Python is a language."
        
        score = await evaluator.evaluate(tc, answer, [])
        
        assert 0.0 <= score <= 1.0


class TestEvaluationRunner:
    """Test EvaluationRunner."""

    @pytest.fixture
    def mock_query_func(self):
        """Mock query function for testing."""
        async def query_func(question: str, project_id: str):
            return {
                "answer": f"Answer to: {question}",
                "context": [f"Context for: {question}"],
                "citations": [{"preview": f"Context for: {question}"}],
                "tokens_used": 100,
            }
        return query_func

    @pytest.mark.asyncio
    async def test_run_evaluation_single_case(self, mock_query_func):
        """Test running evaluation on single test case."""
        runner = EvaluationRunner()
        
        test_cases = [
            TestCase(
                id="tc-1",
                question="What is Python?",
                ground_truth="Python is a programming language.",
                context=["Python is a high-level language."],
            )
        ]
        
        summary = await runner.run_evaluation(test_cases, mock_query_func, "proj-1")
        
        assert isinstance(summary, EvaluationSummary)
        assert summary.total_cases == 1
        assert summary.run_id is not None
        assert len(runner.results) == 1

    @pytest.mark.asyncio
    async def test_run_evaluation_multiple_cases(self, mock_query_func):
        """Test running evaluation on multiple test cases."""
        runner = EvaluationRunner()
        
        test_cases = [
            TestCase(id="tc-1", question="Q1", ground_truth="A1"),
            TestCase(id="tc-2", question="Q2", ground_truth="A2"),
            TestCase(id="tc-3", question="Q3", ground_truth="A3"),
        ]
        
        summary = await runner.run_evaluation(test_cases, mock_query_func, "proj-1")
        
        assert summary.total_cases == 3
        assert len(runner.results) == 3

    @pytest.mark.asyncio
    async def test_run_evaluation_computes_metrics(self, mock_query_func):
        """Test that evaluation computes all metrics."""
        runner = EvaluationRunner()
        
        test_cases = [
            TestCase(
                id="tc-1",
                question="What is Python?",
                ground_truth="Python is a programming language.",
            )
        ]
        
        summary = await runner.run_evaluation(test_cases, mock_query_func, "proj-1")
        
        assert "faithfulness" in summary.avg_metrics
        assert "answer_relevancy" in summary.avg_metrics
        assert "context_precision" in summary.avg_metrics
        assert "context_recall" in summary.avg_metrics
        assert "context_entity_recall" in summary.avg_metrics
        assert "noise_sensitivity" in summary.avg_metrics
        assert "response_completeness" in summary.avg_metrics

    @pytest.mark.asyncio
    async def test_run_evaluation_handles_errors(self, mock_query_func):
        """Test that evaluation handles query errors gracefully."""
        runner = EvaluationRunner()
        
        async def failing_query(question, project_id):
            raise Exception("Query failed")
        
        test_cases = [
            TestCase(id="tc-1", question="Q1", ground_truth="A1"),
        ]
        
        summary = await runner.run_evaluation(test_cases, failing_query, "proj-1")
        
        assert summary.total_cases == 1
        assert summary.failed_cases == 1
        assert summary.passed_cases == 0

    def test_export_results(self, tmp_path):
        """Test exporting results to JSON."""
        runner = EvaluationRunner()
        runner.results = [
            EvaluationResult(
                test_case_id="tc-1",
                question="Test",
                generated_answer="Answer",
                retrieved_context=["Context"],
                metrics={"faithfulness": 0.9},
                passed=True,
                latency_ms=100,
                tokens_used=50,
            )
        ]
        
        output_file = tmp_path / "results.json"
        runner.export_results(str(output_file))
        
        assert output_file.exists()
        with open(output_file) as f:
            data = json.load(f)
        
        assert "summary" in data
        assert "results" in data
        assert len(data["results"]) == 1


class TestSampleTestCases:
    """Test sample test case generation."""

    def test_create_sample_test_cases(self):
        """Test creating sample test cases."""
        cases = create_sample_test_cases()
        
        assert len(cases) == 3
        assert all(isinstance(c, TestCase) for c in cases)
        assert all(c.question for c in cases)

    def test_load_test_cases(self, tmp_path):
        """Test loading test cases from file."""
        test_data = [
            {
                "id": "tc-1",
                "question": "Test question",
                "ground_truth": "Test answer",
                "context": ["Context 1"],
                "expected_entities": ["Entity1"],
            }
        ]
        
        file_path = tmp_path / "test_cases.json"
        with open(file_path, "w") as f:
            json.dump(test_data, f)
        
        cases = load_test_cases(str(file_path))
        
        assert len(cases) == 1
        assert cases[0].id == "tc-1"
        assert cases[0].question == "Test question"


class TestEvaluatorIntegration:
    """Integration tests for evaluators working together."""

    @pytest.mark.asyncio
    async def test_all_evaluators_on_same_case(self):
        """Test running all evaluators on same test case."""
        evaluators = [
            FaithfulnessEvaluator(),
            AnswerRelevancyEvaluator(),
            ContextPrecisionEvaluator(),
            ContextRecallEvaluator(),
            ContextEntityRecallEvaluator(),
            NoiseSensitivityEvaluator(),
            ResponseCompletenessEvaluator(),
        ]
        
        tc = TestCase(
            id="tc-1",
            question="What is Python?",
            ground_truth="Python is a high-level programming language created by Guido van Rossum.",
            context=["Python is a high-level language.", "Created by Guido van Rossum in 1991."],
            expected_entities=["Python", "Guido van Rossum"],
        )
        
        answer = "Python is a high-level programming language created by Guido van Rossum in 1991."
        context = ["Python is a high-level language.", "Created by Guido van Rossum in 1991."]
        
        scores = {}
        for evaluator in evaluators:
            score = await evaluator.evaluate(tc, answer, context)
            scores[evaluator.name] = score
            assert 0.0 <= score <= 1.0
        
        assert len(scores) == 7


class TestEvaluationSummary:
    """Test EvaluationSummary dataclass."""

    def test_evaluation_summary_creation(self):
        """Test EvaluationSummary creation."""
        summary = EvaluationSummary(
            run_id="run-123",
            timestamp="2024-01-01T00:00:00",
            total_cases=10,
            passed_cases=8,
            failed_cases=2,
            avg_metrics={
                "faithfulness": 0.85,
                "answer_relevancy": 0.90,
            },
            metric_details={
                "faithfulness": [0.9, 0.8, 0.85],
            },
            duration_seconds=30.5,
        )
        
        assert summary.run_id == "run-123"
        assert summary.total_cases == 10
        assert summary.passed_cases == 8
        assert summary.failed_cases == 2
        assert summary.avg_metrics["faithfulness"] == 0.85

    def test_evaluation_summary_pass_rate(self):
        """Test pass rate calculation."""
        summary = EvaluationSummary(
            run_id="run-1",
            timestamp="2024-01-01T00:00:00",
            total_cases=10,
            passed_cases=7,
            failed_cases=3,
            avg_metrics={},
            metric_details={},
            duration_seconds=10.0,
        )
        
        pass_rate = summary.passed_cases / summary.total_cases
        assert pass_rate == 0.7