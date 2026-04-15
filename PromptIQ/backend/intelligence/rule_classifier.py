"""Rule-based prompt classifier using pattern matching."""

import re
from dataclasses import dataclass
from backend.routing.config import ModelTier


@dataclass
class ClassificationResult:
    """Result of prompt classification."""
    tier: ModelTier
    confidence: float
    reasoning: str


class RuleBasedClassifier:
    """Fast rule-based classifier using heuristics."""

    # Keywords indicating complexity
    PREMIUM_KEYWORDS = [
        "debug", "analyze", "architecture", "design pattern", "optimize",
        "refactor", "algorithm", "complex", "advanced", "explain in detail",
        "step by step", "comprehensive", "deep dive", "technical analysis",
        "code review", "performance", "scalability", "security audit"
    ]

    MID_KEYWORDS = [
        "explain", "how does", "why", "compare", "difference between",
        "implement", "create", "build", "develop", "write code",
        "best practices", "example", "tutorial", "guide", "fix", "generate"
    ]

    BUDGET_KEYWORDS = [
        "summarize", "what is", "define", "list", "simple question",
        "yes or no", "quick", "basic", "translate", "convert",
        "format", "extract", "find", "search", "count"
    ]

    # Length thresholds (characters)
    SHORT_PROMPT_THRESHOLD = 5000
    LONG_PROMPT_THRESHOLD = 10000

    # Code detection patterns
    CODE_PATTERN = re.compile(r'```|`[^`]+`|class |def |function |import |from ')

    def classify(self, prompt: str) -> ClassificationResult:
        """
        Classify a prompt using rule-based heuristics.

        Args:
            prompt: The user prompt to classify

        Returns:
            ClassificationResult with tier, confidence, and reasoning
        """
        prompt_lower = prompt.lower()
        prompt_length = len(prompt)

        # Calculate scores for each tier
        premium_score = self._calculate_premium_score(prompt_lower, prompt_length)
        mid_score = self._calculate_mid_score(prompt_lower, prompt_length)
        budget_score = self._calculate_budget_score(prompt_lower, prompt_length)

        # Determine tier and confidence
        scores = {
            ModelTier.PREMIUM: premium_score,
            ModelTier.MID: mid_score,
            ModelTier.BUDGET: budget_score
        }
        tier = max(scores, key=scores.get)
        confidence = scores[tier]
        reasoning = self._get_reasoning(tier, prompt_lower, prompt_length)

        return ClassificationResult(
            tier=tier,
            confidence=confidence,
            reasoning=reasoning
        )

    def _calculate_premium_score(self, prompt: str, length: int) -> float:
        """Calculate premium tier score."""
        score = 0.0

        # Check for premium keywords
        keyword_matches = sum(1 for kw in self.PREMIUM_KEYWORDS if kw in prompt)
        score += min(keyword_matches * 0.55, 0.7)

        # Long prompts tend to be complex
        if length > self.LONG_PROMPT_THRESHOLD:
            score += 0.2

        # Code present suggests complexity
        if self.CODE_PATTERN.search(prompt):
            score += 0.2

        # Multiple questions or requirements
        question_marks = prompt.count('?')
        if question_marks >= 3:
            score += 0.1

        return min(score, 1.0)

    def _calculate_mid_score(self, prompt: str, length: int) -> float:
        """Calculate mid tier score."""
        score = 0.3  # Base score for mid

        # Check for mid keywords
        keyword_matches = sum(1 for kw in self.MID_KEYWORDS if kw in prompt)
        score += min(keyword_matches * 0.25, 0.5)

        # Medium length prompts
        if self.SHORT_PROMPT_THRESHOLD < length <= self.LONG_PROMPT_THRESHOLD:
            score += 0.1

        # Single code snippet or example request
        if self.CODE_PATTERN.search(prompt):
            score += 0.25

        return min(score, 1.0)

    def _calculate_budget_score(self, prompt: str, length: int) -> float:
        """Calculate budget tier score."""
        score = 0.0

        # Check for budget keywords
        keyword_matches = sum(1 for kw in self.BUDGET_KEYWORDS if kw in prompt)
        score += min(keyword_matches * 0.25, 0.75)

        # Short prompts are usually simple
        if length < self.SHORT_PROMPT_THRESHOLD:
            score += 0.3

        # Simple questions
        if prompt.count('?') == 1 and length < 1000:
            score += 0.1

        return min(score, 1.0)

    def _get_reasoning(self, tier: ModelTier, prompt: str, length: int) -> str:
        """Generate human-readable reasoning for classification."""
        reasons = []

        if tier == ModelTier.PREMIUM:
            if any(kw in prompt for kw in self.PREMIUM_KEYWORDS):
                reasons.append("contains premium keywords (debug, analyze, architecture)")
            if length > self.LONG_PROMPT_THRESHOLD:
                reasons.append("long prompt suggests complexity")
            if self.CODE_PATTERN.search(prompt):
                reasons.append("contains code requiring analysis")

        elif tier == ModelTier.MID:
            if any(kw in prompt for kw in self.MID_KEYWORDS):
                reasons.append("contains mid-tier keywords (explain, implement, compare)")
            if self.SHORT_PROMPT_THRESHOLD < length <= self.LONG_PROMPT_THRESHOLD:
                reasons.append("medium length prompt")

        elif tier == ModelTier.BUDGET:
            if any(kw in prompt for kw in self.BUDGET_KEYWORDS):
                reasons.append("contains budget keywords (summarize, what is, list)")
            if length < self.SHORT_PROMPT_THRESHOLD:
                reasons.append("short, simple prompt")

        if not reasons:
            reasons.append("default classification based on heuristics")

        return "; ".join(reasons)
