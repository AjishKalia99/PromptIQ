"""Hybrid intelligence layer orchestrating rule-based and AI classification."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional
from backend.config import get_settings
from backend.intelligence.rule_classifier import RuleBasedClassifier, ClassificationResult
from backend.intelligence.ai_classifier import AIClassifier
# from backend.intelligence.cache import ClassificationCache
from backend.routing.config import ModelTier


@dataclass
class IntelligenceResult:
    """Extended classification result with metadata."""
    tier: ModelTier
    confidence: float
    reasoning: str
    method: str  # "rules", "ai", or "cache"
    cached: bool
    classifier_model: str = "rulebase"
    classification_cost: float = 0.0


class IntelligenceLayer:
    """
    Hybrid intelligence layer that orchestrates classification.

    Strategy:
    1. Check cache first
    2. Try rule-based classifier
    3. If confidence < threshold, use AI fallback
    4. Cache the result
    """

    # Confidence threshold for AI fallback
    CONFIDENCE_THRESHOLD = 0.7

    def __init__(
        self,
        rule_classifier: RuleBasedClassifier | None = None,
        ai_classifier: AIClassifier | None = None,
        confidence_threshold: float = CONFIDENCE_THRESHOLD
    ):
        """
        Initialize intelligence layer.

        Args:
            rule_classifier: Rule-based classifier instance
            ai_classifier: AI classifier instance
            confidence_threshold: Threshold for triggering AI fallback
        """
        self.rule_classifier = rule_classifier or RuleBasedClassifier()
        self.ai_classifier = ai_classifier or AIClassifier()
        self.confidence_threshold = confidence_threshold

    async def classify(self, prompt: str) -> IntelligenceResult:
        """
        Classify a prompt using hybrid approach.

        Args:
            prompt: The user prompt to classify

        Returns:
            IntelligenceResult with tier, confidence, reasoning, and metadata
        """
        # 1. Check cache first
        # cached_result = self.cache.get(prompt)
        # if cached_result is not None:
        #     return IntelligenceResult(
        #         tier=cached_result.tier,
        #         confidence=cached_result.confidence,
        #         reasoning=cached_result.reasoning,
        #         method="cache",
        #         cached=True
        #     )

        # 2. Try rule-based classification
        rule_result = self.rule_classifier.classify(prompt)

        # 3. Use AI fallback if confidence is low
        if rule_result.confidence < self.confidence_threshold:
            classifier_model = None
            if rule_result.tier == ModelTier.MID:
                classifier_model = "rone-general"
            ai_result, ai_cost, used_model = await self.ai_classifier.classify(prompt, classifier_model)

            # Cache and return AI result
            # self.cache.set(prompt, ai_result)

            return IntelligenceResult(
                tier=ai_result.tier,
                confidence=ai_result.confidence,
                reasoning=ai_result.reasoning,
                method="ai",
                cached=False,
                classifier_model=used_model,
                classification_cost=ai_cost,
            )

        # 4. Cache and return rule-based result
        # self.cache.set(prompt, rule_result)

        return IntelligenceResult(
            tier=rule_result.tier,
            confidence=rule_result.confidence,
            reasoning=rule_result.reasoning,
            method="rules",
            cached=False,
            classifier_model="rulebase",
            classification_cost=0.0,
        )

    # def clear_cache(self) -> None:
    #     """Clear the classification cache."""
    #     self.cache.clear()

    # def get_cache_stats(self) -> dict:
    #     """
    #     Get cache statistics.

    #     Returns:
    #         Dictionary with cache stats
    #     """
    #     return {
    #         "size": self.cache.size(),
    #         "max_size": self.cache.max_size,
    #         "ttl": self.cache.ttl
    #     }
