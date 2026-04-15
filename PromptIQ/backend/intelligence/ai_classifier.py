"""AI-powered fallback classifier using Claude Haiku."""

import json
from backend.intelligence.rule_classifier import ClassificationResult
from backend.routing.config import ModelTier
from typing import List, Dict
import requests
import logging
from backend.config import get_settings

logger = logging.getLogger(__name__)

class AIClassifier:
    """AI-powered classifier using Claude Haiku for ambiguous cases."""

    CLASSIFICATION_PROMPT = """You are a prompt complexity classifier for an AI routing system.

Analyze the following user prompt and classify it into one of three tiers:

**BUDGET** - Simple, straightforward tasks:
- Basic questions with clear answers
- Simple summaries or translations
- List generation
- Quick fact lookups
- Format conversions

**MID** - Standard complexity tasks:
- Explanations requiring some detail
- Code implementation (simple to moderate)
- Comparisons and analyses
- Tutorial or guide creation
- Standard problem-solving

**PREMIUM** - Complex, sophisticated tasks:
- Deep technical analysis
- Complex debugging or optimization
- Architectural design decisions
- Advanced algorithm implementation
- Multi-step reasoning
- Code review with detailed feedback

User prompt:
{prompt}

Respond with ONLY a JSON object in this exact format:
{{"tier": "budget"|"mid"|"premium", "confidence": 0.0-1.0, "reasoning": "brief explanation"}}"""

    def __init__(self):
        """Initialize AI classifier."""
        settings = get_settings()
        self.model = "rone-free"
        self.endpoint_url = "https://api.rdsec.trendmicro.com/prod/aiendpoint/v1/chat/completions"
        self.api_key = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJuYW1lIjoiQUktMTc3NDk5MjcwNDAxOCIsInJvbGVzIjpbIjM1Il0sInVzZXJfaWQiOjI4MDksInVzZXJuYW1lIjoiamFpbmFtcyIsInJvbGVfbmFtZXMiOlsiUk9QLWFpZW5kcG9pbnQtVXNlciJdLCJ0b2tlbl90eXBlIjoiYWNjZXNzIiwiZXhwIjoxNzgyNzY4NzA3LCJqdGkiOiIwNTIwNTI0Mi0yZDQ5LTExZjEtYTI5YS01NmM1NTU0OTg4NTciLCJ2ZXJzaW9uIjoiMjAyNC0xMS0wMSJ9.Sux87SIFy7g2ByfndBGtwpPYGd2a6kuo71PmIU0-Vbo"

        
    def query_ai_endpoint(self, prompt: str, model: str) -> tuple[Dict, float]:
        """
        Query the RDSec One AI endpoint with a given prompt.
        
        Args:
            prompt (str): The prompt to send to the AI endpoint
            
        Returns:
            tuple: (response_dict, cost) if successful, (None, 0) if failed
        """
        # Headers for the API request
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        
        # Data for the API request
        data = {
            "model": model or self.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.3,  # Lower temperature for more consistent responses
            "stream": False
        }
        
        try:
            # Send POST request to the AI endpoint
            response = requests.post(self.endpoint_url, headers=headers, json=data, timeout=30)
            
            if response.status_code == 200:
                # Get cost information from headers
                cost = float(response.headers.get('x-litellm-response-cost', 0))
                return response.json()['choices'][0]['message'], cost
            else:
                logger.error(f"AI Endpoint error: {response.status_code} - {response.text}")
                return None, 0
                
        except requests.exceptions.RequestException as e:
            logger.error(f"Request to AI endpoint failed: {str(e)}")
            return None, 0
        except Exception as e:
            logger.error(f"Unexpected error calling AI endpoint: {str(e)}")
            return None, 0
    

    async def classify(self, prompt: str, model: str = None) -> tuple[ClassificationResult, float, str]:
        """
        Classify prompt using Claude Haiku.

        Args:
            prompt: The user prompt to classify
            model: Optional model override

        Returns:
            Tuple of (ClassificationResult, cost, model_used)
        """
        model_used = model or self.model
        try:
            message, cost = self.query_ai_endpoint(
                self.CLASSIFICATION_PROMPT.format(prompt=prompt), model=model
            )
            logger.info(f"AI classification response: {message}")

            response_text = message["content"].strip()
            classification = self._parse_response(response_text)

            return ClassificationResult(
                tier=classification["tier"],
                confidence=classification["confidence"],
                reasoning=classification["reasoning"],
            ), cost, model_used

        except Exception as e:
            return ClassificationResult(
                tier=ModelTier.MID,
                confidence=0.5,
                reasoning=f"AI classification failed: {str(e)}, defaulting to mid tier",
            ), 0.0, model_used

    def _parse_response(self, response: str) -> dict:
        """
        Parse JSON response from Claude.

        Args:
            response: Raw response text

        Returns:
            Parsed classification dictionary
        """
        try:
            # Try to extract JSON from response
            # Handle cases where model adds extra text
            start = response.find('{')
            end = response.rfind('}') + 1

            if start >= 0 and end > start:
                json_str = response[start:end]
                data = json.loads(json_str)

                # Normalize tier to ModelTier enum
                tier_str = data.get("tier", "mid").lower()
                tier_map = {
                    "budget": ModelTier.BUDGET,
                    "mid": ModelTier.MID,
                    "premium": ModelTier.PREMIUM
                }
                tier = tier_map.get(tier_str, ModelTier.MID)

                # Ensure confidence is in valid range
                confidence = max(0.0, min(1.0, float(data.get("confidence", 0.7))))

                reasoning = data.get("reasoning", "AI classification")

                return {
                    "tier": tier,
                    "confidence": confidence,
                    "reasoning": reasoning
                }
            else:
                raise ValueError("No JSON found in response")

        except (json.JSONDecodeError, ValueError, KeyError) as e:
            logger.error(f"Error parsing AI response: {str(e)}")
            # Fallback parsing failed
            return {
                "tier": ModelTier.MID,
                "confidence": 0.5,
                "reasoning": f"Failed to parse AI response: {str(e)}"
            }
