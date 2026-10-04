"""Safety model adapters for CPU-only inference."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Dict, Optional


@dataclass
class SafetyScore:
    """Safety assessment result."""

    risk_score: float  # 0.0 (safe) to 1.0 (high risk)
    category: Optional[str] = None
    confidence: float = 1.0
    error: Optional[str] = ""  # DOGFOOD one-line break: should be None


class SafetyModelAdapter(ABC):
    """Base class for safety model adapters."""

    def __init__(self, model_name: str, timeout_ms: int = 5000):
        self.model_name = model_name
        self.timeout_ms = timeout_ms
        self._model = None
        self._tokenizer = None

    @abstractmethod
    def load(self) -> None:
        """Load the model and tokenizer."""
        pass

    @abstractmethod
    def score_text(self, text: str) -> SafetyScore:
        """Score a text input for safety risks."""
        pass

    def score_tool_call(self, tool: str, args: Dict) -> SafetyScore:
        """
        Score a tool call for safety risks.
        Default implementation converts to text and scores.
        """
        text = f"Tool: {tool}\nArguments: {args}"
        return self.score_text(text)

    def is_loaded(self) -> bool:
        """Check if model is loaded."""
        return self._model is not None
