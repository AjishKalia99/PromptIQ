import pytest
from unittest.mock import patch
from backend.intelligence.ai_classifier import AIClassifier
from backend.intelligence.intelligence_layer import IntelligenceLayer


async def test_classify_returns_cost():
    classifier = AIClassifier()

    mock_message = {"role": "assistant", "content": '{"tier": "mid", "confidence": 0.7, "reasoning": "test"}'}
    with patch.object(classifier, "query_ai_endpoint", return_value=(mock_message, 0.0005)):
        result, cost, model_used = await classifier.classify("explain how async works")

    assert cost == pytest.approx(0.0005)
    assert result.tier is not None


async def test_classify_returns_cost_from_endpoint():
    classifier = AIClassifier()

    mock_message = {"role": "assistant", "content": '{"tier": "budget", "confidence": 0.8, "reasoning": "simple"}'}
    with patch.object(classifier, "query_ai_endpoint", return_value=(mock_message, 0.001)):
        result, cost, model_used = await classifier.classify("what is python?")

    assert result.tier is not None
    assert cost == pytest.approx(0.001)


async def test_classify_returns_zero_cost_on_exception(tmp_path):
    from backend.intelligence.ai_classifier import AIClassifier
    classifier = AIClassifier()
    with patch.object(classifier, "query_ai_endpoint", side_effect=Exception("network error")):
        result, cost, model_used = await classifier.classify("explain async")
    assert cost == 0.0
    assert result.tier is not None  # falls back to MID


async def test_intelligence_layer_initialises_without_args():
    layer = IntelligenceLayer()
    assert layer.ai_classifier is not None
    assert layer.rule_classifier is not None


async def test_intelligence_result_has_classifier_fields():
    layer = IntelligenceLayer()
    result = await layer.classify("what is python?")
    assert hasattr(result, "classifier_model")
    assert hasattr(result, "classification_cost")


async def test_rulebase_sets_classifier_model_and_zero_cost():
    layer = IntelligenceLayer()
    result = await layer.classify("what is python?")
    if result.method == "rules":
        assert result.classifier_model == "rulebase"
        assert result.classification_cost == 0.0


async def test_ai_classifier_returns_cost_tuple(tmp_path):
    from unittest.mock import patch
    from backend.intelligence.ai_classifier import AIClassifier

    classifier = AIClassifier()
    mock_message = {"role": "assistant", "content": '{"tier": "mid", "confidence": 0.7, "reasoning": "test"}'}
    with patch.object(classifier, "query_ai_endpoint", return_value=(mock_message, 0.0005)):
        result, cost, model_used = await classifier.classify("explain async")

    assert cost == pytest.approx(0.0005)
    assert result.tier is not None
