"""SessionBuilder accumulates per-request data and writes one sessions row."""

import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Optional

from backend.routing.model_costs import get_cost_for_tokens

if TYPE_CHECKING:
    from backend.analytics.cost_tracker import CostTracker


@dataclass
class SessionBuilder:
    """Accumulates data for one request and writes a single sessions row on finalize()."""

    # Populated at route_request time
    session_id: str
    user_id: Optional[str]
    prompt: str
    user_selected_model: Optional[str]
    promptiq_classifier: str        # "rulebase" or model name e.g. "claude-haiku-4-5"
    classifier_confidence: Optional[float]
    cost_for_promptiq_classifier: Optional[float]
    trend_ai_model: str
    start_time: float               # time.time() at request start

    # Populated by response method after receiving the response
    cost_for_trend_ai_model: float = 0.0
    total_input_tokens: Optional[int] = None
    total_output_tokens: Optional[int] = None

    def finalize(self, cost_tracker: "CostTracker") -> None:
        """Compute derived fields and write one row to the sessions table."""
        time_taken_ms = (time.time() - self.start_time) * 1000
        total_cost = (self.cost_for_promptiq_classifier or 0.0) + self.cost_for_trend_ai_model
        estimated_savings = self._calculate_savings()
        timestamp = datetime.now(timezone.utc).isoformat()

        cost_tracker.record_session(
            timestamp=timestamp,
            session_id=self.session_id,
            user_id=self.user_id,
            prompt=self.prompt,
            user_selected_model=self.user_selected_model,
            promptiq_classifier=self.promptiq_classifier,
            classifier_confidence=self.classifier_confidence,
            cost_for_promptiq_classifier=self.cost_for_promptiq_classifier,
            trend_ai_model=self.trend_ai_model,
            time_taken_ms=time_taken_ms,
            cost_for_trend_ai_model=self.cost_for_trend_ai_model,
            total_cost_incurred=total_cost,
            total_input_tokens=self.total_input_tokens,
            total_output_tokens=self.total_output_tokens,
            estimated_savings=estimated_savings,
        )

    def _calculate_savings(self) -> Optional[float]:
        if self.total_input_tokens is None or self.total_output_tokens is None:
            return None
        if not self.user_selected_model:
            return None
        self.user_selected_model =  "claude-4.6-opus"
        original_cost = get_cost_for_tokens(
            self.user_selected_model,
            self.total_input_tokens,
            self.total_output_tokens,
        )
        if original_cost is None:
            return None
        return original_cost - self.cost_for_trend_ai_model - (self.cost_for_promptiq_classifier or 0.0)
